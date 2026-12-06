"""Point the package at a throw-away root (own config copy and database) before it is imported."""
import os
import shutil
import tempfile
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
_TMP = Path(tempfile.mkdtemp(prefix="tradelab-test-"))
(_TMP / "config").mkdir()
shutil.copy(_REPO / "config" / "settings.toml", _TMP / "config" / "settings.toml")
os.environ["TRADELAB_ROOT"] = str(_TMP)
os.environ["TRADELAB_OFFLINE"] = "1"      # never call outside services from tests

import pytest  # noqa: E402


@pytest.fixture()
def con():
    from tradelab.db import connect
    db = _TMP / f"t{os.getpid()}_{id(object())}.sqlite"
    c = connect(str(db))
    yield c
    c.close()
    db.unlink(missing_ok=True)
