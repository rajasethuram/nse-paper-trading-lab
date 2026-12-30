"""The phone has retired: since 28 December 2026 the paper test runs online (tradelab/online.py, scripts/cloud.sh).

A phone that still carries the old jobs gets this with its nightly code update. Whatever old job starts next ends all of them by itself, so nobody
has to type anything. Only Python's own library is used here: the switch-off must work even if the phone lacks something the rest needs.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from . import handover

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "android" / "setup.sh"


def retire() -> bool:
    """On the phone (Termux): end the old schedule, the runner, the website server and the wake lock. True on a phone: the command itself is not run."""
    if "com.termux" not in os.environ.get("PREFIX", ""):
        return False
    print("The paper test runs online now. This phone has nothing to do any more.", flush=True)
    try:
        print(handover.device("phone"), flush=True)                    # the website gets the phone's old practice trades first
    except Exception as exc:  # noqa: BLE001
        print(f"the old trades could not be handed over: {exc!r}")
    try:
        subprocess.run(["bash", str(SCRIPT)], capture_output=True, timeout=120)
    except Exception as exc:  # noqa: BLE001
        print(f"the old schedule could not be ended: {exc!r}")
    return True
