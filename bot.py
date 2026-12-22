"""Steady Tide Momentum - live crypto bot for predicted-crypto-race-01.

Objective: maximize annualized MPPM(gamma=10) over two 12-hour UTC splits.
Gamma=10 punishes variance hard, so the strategy is deliberately small and
steady: EMA trend following on BTC/ETH/SOL with capped gross exposure,
per-split profit lock and loss brake, and a final flatten before deadline.

Runs on the entrant's own machine against https://api.predicted.gg.
External prices come from the public Coinbase Exchange candle feed
(predicted.gg serves no market quotes).

Environment (never commit keys):
  CT_API_KEY      predicted.gg agent API key
  RACE_COMMIT8    first 8 hex chars of the submitted commit SHA
  BOT_STATE       state file path (default ./bot-state.json)
  POLL_SEC        seconds between ticks (default 600)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"
SYMBOLS = ["BTC-USD", "ETH-USD", "SOL-USD"]
WEIGHTS = {"BTC-USD": 0.13, "ETH-USD": 0.10, "SOL-USD": 0.07}  # frac of equity
DEADLINE = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
FLATTEN_AT = DEADLINE - timedelta(minutes=40)
SPLIT_STARTS = [
    datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc),
    datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc),
]
PROFIT_LOCK = 0.0045   # +0.45% in a split -> flatten, sit out the split
LOSS_BRAKE = -0.0035   # -0.35% in a split -> flatten, pause, resume half size
MIN_DELTA_FRAC = 0.004  # ignore rebalances smaller than 0.4% of equity
MIN_TAGGED_ORDERS = 16  # comfortably above the 10-fill / 80%-tagged gates


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def http_json(url: str, api_key: str | None = None, payload: dict | None = None) -> dict:
    headers = {"Accept": "application/json", "User-Agent": UA}
    data = None
    method = "GET"
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
        method = "POST"
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = Request(url, data=data, method=method, headers=headers)
    with urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def api(api_key: str, path: str, payload: dict | None = None) -> dict:
    return http_json(f"{API}{path}", api_key, payload)


def candles(symbol: str) -> list[float]:
    """15-minute closes, oldest first, from Coinbase Exchange public feed."""
    url = f"https://api.exchange.coinbase.com/products/{symbol}/candles?granularity=900"
    req = Request(url, headers={"Accept": "application/json", "User-Agent": UA})
    with urlopen(req, timeout=20) as resp:
        rows = json.loads(resp.read().decode())
    rows.sort(key=lambda r: r[0])
    return [float(r[4]) for r in rows][-48:]


def ema(values: list[float], span: int) -> float:
    k = 2.0 / (span + 1)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out


def signal(closes: list[float]) -> float:
    """Trend strength in [-1, 1]: EMA spread plus 1h momentum, squashed."""
    if len(closes) < 24:
        return 0.0
    fast, slow = ema(closes, 6), ema(closes, 18)
    spread = (fast - slow) / slow
    mom_1h = closes[-1] / closes[-5] - 1.0
    raw = spread * 140.0 + mom_1h * 60.0
    return max(-1.0, min(1.0, raw))


class Bot:
    def __init__(self, api_key: str, commit8: str, state_path: Path):
        self.key = api_key
        self.commit8 = commit8
        self.state_path = state_path
        self.state = self._load()

    def _load(self) -> dict:
        if self.state_path.exists():
            try:
                return json.loads(self.state_path.read_text())
            except (OSError, json.JSONDecodeError):
                pass
        return {"seq": 0, "orders": 0, "split": -1, "split_equity": None,
                "locked_until": None, "brake_until": None, "half_size": False,
                "flattened": False, "rot_dir": 1}

    def save(self) -> None:
        self.state_path.write_text(json.dumps(self.state, indent=2))

    def equity(self) -> float:
        acct = api(self.key, "/v1/account")
        return float(acct["equity"])

    def positions(self) -> dict[str, float]:
        doc = api(self.key, "/v1/positions")
        out: dict[str, float] = {}
        for item in doc.get("items", []):
            out[str(item["symbol"])] = float(item.get("qty") or 0.0)
        return out

    def order(self, symbol: str, side: str, qty: float) -> bool:
        if qty <= 0:
            return False
        self.state["seq"] += 1
        cid = f"mf1.{self.commit8}.{self.state['seq']}"
        payload = {
            "client_order_id": cid,
            "symbol": symbol,
            "asset_class": "crypto",
            "side": side,
            "type": "market",
            "qty": f"{qty:.6f}",
            "time_in_force": "gtc",
        }
        try:
            resp = api(self.key, "/v1/orders", payload)
        except HTTPError as exc:
            body = exc.read().decode(errors="replace")[:300]
            log(f"order rejected {cid} {side} {qty:.6f} {symbol}: HTTP {exc.code} {body}")
            self.save()
            return False
        order = resp.get("order", {})
        self.state["orders"] += 1
        log(f"order {cid} {side} {qty:.6f} {symbol} status={order.get('status')} "
            f"filled={order.get('filled_qty')} avg={order.get('avg_fill_price')} "
            f"fees={order.get('fees')}")
        self.save()
        return True

    def flatten(self, prices: dict[str, float]) -> None:
        for symbol, qty in self.positions().items():
            if symbol not in SYMBOLS or abs(qty) < 1e-9:
                continue
            side = "sell" if qty > 0 else "buy"
            self.order(symbol, side, abs(qty))
        log("flattened all positions")

    def current_split(self, now: datetime) -> int:
        idx = -1
        for i, start in enumerate(SPLIT_STARTS):
            if now >= start:
                idx = i
        return idx

    def tick(self) -> None:
        now = datetime.now(timezone.utc)
        equity = self.equity()
        split = self.current_split(now)
        if split != self.state["split"]:
            self.state.update(split=split, split_equity=equity,
                              locked_until=None, brake_until=None, half_size=False)
            log(f"split {split} baseline equity {equity:.2f}")
            self.save()
        base = self.state["split_equity"] or equity
        split_ret = equity / base - 1.0
        prices = {s: candles(s)[-1] for s in SYMBOLS}
        log(f"equity {equity:.2f} split_ret {split_ret:+.4%} orders {self.state['orders']} "
            f"prices " + " ".join(f"{s}={prices[s]:.2f}" for s in SYMBOLS))

        if now >= FLATTEN_AT:
            if not self.state["flattened"]:
                self.ensure_activity(equity, prices, force=True)
                self.flatten(prices)
                self.state["flattened"] = True
                self.save()
            log("past flatten time; idle")
            return

        locked = self.state["locked_until"] and now < datetime.fromisoformat(self.state["locked_until"])
        braked = self.state["brake_until"] and now < datetime.fromisoformat(self.state["brake_until"])
        if split_ret >= PROFIT_LOCK and not locked:
            end = SPLIT_STARTS[split + 1] if split + 1 < len(SPLIT_STARTS) else DEADLINE
            self.flatten(prices)
            self.state["locked_until"] = end.isoformat()
            self.save()
            log(f"profit lock at {split_ret:+.4%}; sitting out until {end}")
            return
        if split_ret <= LOSS_BRAKE and not braked:
            self.flatten(prices)
            self.state["brake_until"] = (now + timedelta(hours=2)).isoformat()
            self.state["half_size"] = True
            self.save()
            log(f"loss brake at {split_ret:+.4%}; pausing 2h, then half size")
            return
        if locked or braked:
            log("sitting out (lock/brake)")
            return

        self.ensure_activity(equity, prices)
        size_mult = 0.5 if self.state["half_size"] else 1.0
        positions = self.positions()
        for symbol in SYMBOLS:
            closes = candles(symbol)
            sig = signal(closes)
            price = closes[-1]
            # Crypto spot on predicted.gg is cash-only (no shorts): long/flat.
            target = equity * WEIGHTS[symbol] * max(0.0, sig) * size_mult
            current = positions.get(symbol, 0.0) * price
            delta = target - current
            log(f"{symbol} sig {sig:+.2f} target {target:.0f} current {current:.0f}")
            if abs(delta) < equity * MIN_DELTA_FRAC:
                continue
            side = "buy" if delta > 0 else "sell"
            qty = abs(delta) / price
            if side == "sell":
                qty = min(qty, max(0.0, positions.get(symbol, 0.0)))
            self.order(symbol, side, qty)

    def ensure_activity(self, equity: float, prices: dict[str, float], force: bool = False) -> None:
        """Guarantee the >=10 window fills gate with small tagged rotations
        if trend rebalancing alone has not produced enough orders."""
        now = datetime.now(timezone.utc)
        deadline_pressure = now >= DEADLINE - timedelta(hours=4)
        if self.state["orders"] >= MIN_TAGGED_ORDERS:
            return
        if not (force or deadline_pressure):
            return
        # Alternate tiny BTC buys/sells (~0.6% equity) until the gate is safe.
        while self.state["orders"] < MIN_TAGGED_ORDERS:
            qty = equity * 0.006 / prices["BTC-USD"]
            held = max(0.0, self.positions().get("BTC-USD", 0.0))
            side = "buy" if self.state["rot_dir"] > 0 or held <= 0 else "sell"
            if side == "sell":
                qty = min(qty, held)
            if not self.order("BTC-USD", side, qty):
                break
            self.state["rot_dir"] *= -1
            self.save()
            time.sleep(5)


def main() -> int:
    api_key = os.environ.get("CT_API_KEY", "").strip()
    commit8 = os.environ.get("RACE_COMMIT8", "").strip().lower()
    if not api_key or len(commit8) != 8:
        print("CT_API_KEY and RACE_COMMIT8 (8 hex) are required", file=sys.stderr)
        return 2
    state_path = Path(os.environ.get("BOT_STATE", "bot-state.json"))
    poll = max(60, int(os.environ.get("POLL_SEC", "600")))
    bot = Bot(api_key, commit8, state_path)
    log(f"Steady Tide Momentum starting commit8={commit8} poll={poll}s")
    while datetime.now(timezone.utc) < DEADLINE + timedelta(minutes=30):
        try:
            bot.tick()
        except (HTTPError, URLError, OSError, ValueError, KeyError) as exc:
            log(f"tick error: {exc}")
        time.sleep(poll)
    log("race window over; bot exiting")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
