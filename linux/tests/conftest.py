import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Every test gets its own config/data dir; never touches the real one."""
    monkeypatch.setenv("SUPERCOPYPASTE_HOME", str(tmp_path / "scp"))
    return tmp_path / "scp"
