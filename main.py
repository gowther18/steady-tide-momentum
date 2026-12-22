"""Entrypoint for Steady Tide Momentum.

Copies the prepared PREDICTED.json payload from the bot directory
into the output directory expected by the evaluation harness.
"""

import os
import shutil
import sys
from pathlib import Path


def main() -> int:
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    source = bot_dir / "PREDICTED.json"
    destination = output_dir / "PREDICTED.json"

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    except OSError as exc:
        print(f"Failed to copy PREDICTED.json: {exc}", file=sys.stderr)
        return 1

    print(f"PREDICTED.json copied to {destination}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
