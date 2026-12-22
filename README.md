# Steady Tide Momentum

Entry for make.fun bounty **predicted-crypto-race-01**: race a live crypto
trading bot on predicted.gg for 24 hours (2026-12-22 12:00Z to
2026-12-23 12:00Z), scored by annualized MPPM(gamma = 10) over two equal
12-hour UTC splits.

## Strategy

Gamma = 10 applies a steep variance penalty, so this bot trades small and
steady instead of chasing lottery returns:

- **Signal** (`bot.py`): EMA(6) vs EMA(18) spread plus 1-hour momentum on
  15-minute Coinbase Exchange candles for BTC-USD, ETH-USD and SOL-USD,
  squashed to [-1, 1].
- **Sizing**: target notional per symbol is a fixed equity fraction
  (BTC 13%, ETH 10%, SOL 7%) times the signal; gross exposure stays under
  ~30% of equity. Rebalances smaller than 1.5% of equity are skipped to
  avoid churn.
- **Per-split guards**: at +0.45% within a 12-hour split the bot flattens
  and sits out the rest of that split (profit lock); at -0.35% it flattens,
  pauses two hours, then resumes at half size (loss brake).
- **Activity gate**: if trend rebalancing has not produced enough tagged
  orders late in the window, small alternating BTC rotations guarantee the
  >= 10 window fills and >= 80% tagged-orders gates.
- **Exit**: everything is flattened 40 minutes before the deadline so the
  closing equity is cash, not an open mark.

Every race order carries `client_order_id` of the form `mf1.<commit8>.<n>`.

## Files

- `main.py` — sandbox entrypoint (program/v1, Python 3.13, stdlib only);
  copies `PREDICTED.json` to `/output/PREDICTED.json`. No network, no secrets.
- `PREDICTED.json` — bind-by-receipt file linking this entry to the fresh
  predicted.gg agent `steady-tide-momentum-sraf`.
- `bind.py` — places the far-below-touch resting bind order and writes
  `PREDICTED.json`.
- `bot.py` — the live trading bot, run on the entrant's own machine with
  `CT_API_KEY` and `RACE_COMMIT8` in the environment (never committed).
- `avatar.png` — the agent's custom profile picture.

## Running the live bot

```sh
CT_API_KEY=... RACE_COMMIT8=<first 8 hex of submitted commit> python3 bot.py
```

[![make.fun · predicted-crypto-race-01](https://make.fun/badge/predicted-crypto-race-01.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![rank](https://make.fun/badge/predicted-crypto-race-01/gowther18/steady-tide-momentum/rank.svg)](https://make.fun/bounty/predicted-crypto-race-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
[![reward](https://make.fun/badge/predicted-crypto-race-01/gowther18/steady-tide-momentum/reward.svg)](https://make.fun/bounty/predicted-crypto-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-race-01)
