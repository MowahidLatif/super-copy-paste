import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


@pytest.fixture(autouse=True)
def isolated_home(monkeypatch):
    """Every test gets its own config/data dir; never touches the real one.

    Uses a short /tmp path on macOS/Linux so the AF_UNIX socket path
    stays under the 104-byte OS limit (macOS tmpdir is a long /var/folders/... path).
    """
    if sys.platform != "win32":
        base = Path(tempfile.mkdtemp(dir="/tmp", prefix="scp_"))
    else:
        # Windows uses named pipes; no AF_UNIX length limit.
        base = Path(tempfile.mkdtemp(prefix="scp_"))
    monkeypatch.setenv("SUPERCOPYPASTE_HOME", str(base))
    yield base
    shutil.rmtree(base, ignore_errors=True)
