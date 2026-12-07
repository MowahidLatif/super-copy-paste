import json
import os
import sys

import pytest

from supercopypaste.slots import SlotStore


def test_set_get_persist(tmp_path):
    p = tmp_path / "slots.json"
    s = SlotStore(p)
    s.set(3, "hello ✨", source_app="com.apple.Safari")
    assert s.get(3).text == "hello ✨"
    assert s.get(4) is None
    again = SlotStore(p)
    assert again.get(3).text == "hello ✨"
    assert again.get(3).source_app == "com.apple.Safari"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_file_is_private(tmp_path):
    p = tmp_path / "slots.json"
    SlotStore(p).set(0, "secret")
    assert oct(os.stat(p).st_mode & 0o777) == "0o600"


def test_no_persist(tmp_path):
    p = tmp_path / "slots.json"
    SlotStore(p, persist=False).set(1, "x")
    assert not p.exists()


def test_bounds(tmp_path):
    s = SlotStore(tmp_path / "s.json")
    with pytest.raises(IndexError):
        s.set(10, "x")
    with pytest.raises(IndexError):
        s.get(-1)


def test_clear(tmp_path):
    s = SlotStore(tmp_path / "s.json")
    s.set(1, "a")
    s.set(2, "b")
    s.clear(1)
    assert s.get(1) is None and s.get(2).text == "b"
    s.clear()
    assert all(x is None for x in s.all())


def test_corrupt_file_recovers(tmp_path):
    p = tmp_path / "slots.json"
    p.write_text("{not json")
    s = SlotStore(p)
    assert all(x is None for x in s.all())
    assert (tmp_path / "slots.corrupt.json").exists()


def test_ignores_bad_entries(tmp_path):
    p = tmp_path / "slots.json"
    p.write_text(json.dumps({"slots": {"2": {"text": "ok"}, "99": {"text": "x"}, "x": {}, "5": {"text": 3}}}))
    s = SlotStore(p)
    assert s.get(2).text == "ok"
    assert s.get(5) is None
