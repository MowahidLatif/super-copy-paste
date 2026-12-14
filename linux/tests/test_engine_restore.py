"""Tests for clipboard restore reliability and failure-path correctness.

Covers:
- snapshot() failure aborts paste without touching clipboard
- write_text() failure triggers immediate restore
- restore() failure after inject logs E_RESTORE_FAILED but returns PASTE event
- changed_since() failure during restore conservatively restores (does not skip)
- _save_locked() OSError degrades gracefully (store succeeds in memory)
"""
import io
import sys

import pytest

from supercopypaste import events as ev
from supercopypaste.config import parse_config
from supercopypaste.engine import Engine
from supercopypaste.events import EventBus
from supercopypaste.platform.base import ClipboardUnavailable
from supercopypaste.platform.fake import make_backend
from supercopypaste.slots import SlotStore


@pytest.fixture
def rig(tmp_path):
    cfg = parse_config('[paste]\nkeys="ctrl+v"\nrestore_delay_ms=0\n[store]\ncopy_keys="ctrl+c"\n')
    backend = make_backend(cfg)
    bus = EventBus()
    seen = []
    bus.subscribe(seen.append)
    engine = Engine(cfg, backend, SlotStore(tmp_path / "slots.json"), bus, sleep=lambda _: None)
    return engine, backend, seen


def test_snapshot_failure_aborts_paste(rig):
    """snapshot() raises → paste aborts with E_CLIPBOARD_UNAVAILABLE, clipboard untouched."""
    engine, b, seen = rig
    b.clipboard.user_copies("user original")
    b.clipboard.set_slot = None  # pre-state
    engine.slots.set(3, "slot text")

    b.clipboard.raise_on_snapshot = ClipboardUnavailable("disk full")
    e = engine.paste(3)

    assert e.eventType == ev.ERROR
    assert e.errorCode == ev.E_CLIPBOARD_UNAVAILABLE
    # clipboard must be untouched — we never called write_text
    assert b.clipboard.read_text() == "user original"
    assert b.injector.pasted == []


def test_write_failure_restores_clipboard(rig):
    """write_text() raises → clipboard is left in its original state."""
    engine, b, seen = rig
    b.clipboard.user_copies("user original")
    engine.slots.set(3, "slot text")

    b.clipboard.raise_on_write = ClipboardUnavailable("write failed")
    e = engine.paste(3)

    assert e.eventType == ev.ERROR
    assert e.errorCode == ev.E_CLIPBOARD_UNAVAILABLE
    # explicit _restore(snap, None) was called before returning
    assert b.clipboard.read_text() == "user original"
    assert b.injector.pasted == []


def test_restore_failure_after_inject_logs_and_returns_paste(rig):
    """restore() raises after a successful inject → E_RESTORE_FAILED event emitted,
    but the paste operation itself still returns a PASTE event."""
    engine, b, seen = rig
    b.clipboard.user_copies("user original")
    engine.slots.set(3, "slot text")

    b.clipboard.raise_on_restore = ClipboardUnavailable("restore failed")
    e = engine.paste(3)

    assert e.eventType == ev.PASTE
    assert e.status == "success"
    # Inject did happen
    assert b.injector.pasted[0][1] == "slot text"
    # A side-effect E_RESTORE_FAILED event was also emitted
    errors = [ev_ for ev_ in seen if ev_.eventType == ev.ERROR]
    assert any(ev_.errorCode == ev.E_RESTORE_FAILED for ev_ in errors)


def test_changed_since_failure_during_restore_still_restores(rig):
    """If changed_since() raises, _restore() must NOT skip the restore call.
    It should conservatively call clip.restore(snap) instead."""
    engine, b, seen = rig
    b.clipboard.user_copies("user original")
    engine.slots.set(3, "slot text")

    b.clipboard.raise_on_changed_since = RuntimeError("xlib error")
    e = engine.paste(3)

    assert e.eventType == ev.PASTE
    assert e.status == "success"
    # Clipboard must have been restored (not left with slot text)
    assert b.clipboard.read_text() == "user original"
    # No E_RESTORE_SKIPPED event emitted
    assert not any(ev_.errorCode == ev.E_RESTORE_SKIPPED for ev_ in seen if hasattr(ev_, "errorCode"))


def test_save_locked_oserror_degrades_gracefully(rig, tmp_path, capsys):
    """_save_locked() OSError → store operation succeeds in memory, warning printed."""
    engine, b, seen = rig
    b.clipboard.user_copies("some text")

    # Make the slots file unwritable by replacing its path with a directory.
    slots_path = tmp_path / "slots.json"
    slots_path.mkdir()  # write_private_file will fail with IsADirectoryError (subclass of OSError)

    e = engine.store(5)

    # In-memory succeeded
    assert e.eventType == ev.STORE
    assert e.status == "success"
    assert engine.slots.get(5) is not None
    assert engine.slots.get(5).text == "some text"

    # Warning was printed to stderr
    captured = capsys.readouterr()
    assert "scp-slots" in captured.err
    assert "disk write failed" in captured.err
