"""Load settings.toml once and expose it as plain dicts.

The project root is the folder that holds config/settings.toml. Paths in the
config are relative to that root.
"""
from __future__ import annotations

import os
import tomllib
from functools import lru_cache
from pathlib import Path

ROOT = Path(os.environ.get("TRADELAB_ROOT", Path(__file__).resolve().parent.parent))
DISCLAIMER = "For personal education and research only. Not investment advice. Paper trading only."


@lru_cache(maxsize=1)
def settings() -> dict:
    with open(ROOT / "config" / "settings.toml", "rb") as fh:
        return tomllib.load(fh)


def path(key: str) -> Path:
    """Absolute path for a key under [paths]; parent folders are created."""
    p = ROOT / settings()["paths"][key]
    (p if key.endswith("_dir") else p.parent).mkdir(parents=True, exist_ok=True)
    return p
