"""Steady Tide Momentum sandbox entrypoint.

The live bot trades from the entrant's own machine; this offline
sandbox only has to hand the bind receipt to the scorer, so it copies
PREDICTED.json into the output folder and reports the result.
"""

import os
import shutil
import sys
from pathlib import Path


def receipt_source() -> Path:
    bot_home = os.environ.get("MAKEFUN_BOT_DIR", "/bot")
    return Path(bot_home) / "PREDICTED.json"


def receipt_destination() -> Path:
    out_home = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    return Path(out_home) / "PREDICTED.json"


def deliver_receipt() -> int:
    source = receipt_source()
    destination = receipt_destination()
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copyfile(source, destination)
    except OSError as error:
        print(f"could not deliver {source} to {destination}: {error}", file=sys.stderr)
        return 1
    print(f"delivered bind receipt to {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(deliver_receipt())
