"""Tests for modifier/injection safety and store-fallback observability.

Covers:
- INFO event emitted before each of the 3 silent fallbacks in _store_selection()
- E_RESTORE_FAILED / E_RESTORE_SKIPPED emitted BEFORE the main PASTE result
- held_mods propagate from coordinator through to injector.send()
"""
import pytest

from supercopypaste import events as ev
from supercopypaste.config import parse_config
from supercopypaste.engine import Engine, Job, SlotCoordinator
from supercopypaste.events import EventBus
from supercopypaste.platform.base import ClipboardUnavailable, InjectionError
from supercopypaste.platform.fake import make_backend
from supercopypaste.slots import SlotStore


_COPY_CFG = '[paste]\nkeys="ctrl+v"\nrestore_delay_ms=0\n[store]\nmode="copy_selection"\ncopy_keys="ctrl+c"\ncopy_timeout_ms=100\n'


@pytest.fixture
def copy_rig(tmp_path):
    cfg = parse_config(_COPY_CFG)
    backend = make_backend(cfg)
    bus = EventBus()
    seen = []
    bus.subscribe(seen.append)
    engine = Engine(cfg, backend, SlotStore(tmp_path / "slots.json"), bus, sleep=lambda _: None)
    return engine, backend, seen


def test_inject_failure_in_store_emits_info_before_store(copy_rig):
    """When copy key inject fails in _store_selection(), an INFO diagnostic is emitted
    before the STORE result, explaining the fallback to clipboard."""
    engine, b, seen = copy_rig
    b.clipboard.user_copies("clipboard content")
    b.injector.fail = True

    result = engine.store(2, trigger="hotkey", held_mods=frozenset({"ctrl", "alt"}))

    # Operation still succeeds (falls back to clipboard)
    assert result.eventType == ev.STORE
    assert result.status == "success"
    # INFO diagnostic was emitted before the STORE result
    assert len(seen) >= 2
    info_idx = next((i for i, e in enumerate(seen) if e.eventType == ev.INFO and "inject failed" in (e.message or "")), None)
    store_idx = next(i for i, e in enumerate(seen) if e.eventType == ev.STORE)
    assert info_idx is not None, "INFO event not emitted"
    assert info_idx < store_idx, "INFO should appear before STORE result"


def test_copy_timeout_emits_info_before_store(copy_rig):
    """When clipboard doesn't change within copy_timeout_ms, an INFO event explaining
    the timeout is emitted before the STORE result."""
    engine, b, seen = copy_rig
    b.clipboard.user_copies("clipboard content")
    # injector.selection is None → copy keystroke does nothing → timeout fires

    result = engine.store(2, trigger="hotkey", held_mods=frozenset())

    assert result.eventType == ev.STORE
    assert result.status == "success"
    info_idx = next((i for i, e in enumerate(seen) if e.eventType == ev.INFO and "fell back" in (e.message or "")), None)
    store_idx = next(i for i, e in enumerate(seen) if e.eventType == ev.STORE)
    assert info_idx is not None, "INFO timeout event not emitted"
    assert info_idx < store_idx


def test_snapshot_failure_in_store_selection_emits_info(copy_rig):
    """When clip.snapshot() raises in _store_selection(), an INFO diagnostic appears
    before the STORE result, explaining the fallback."""
    engine, b, seen = copy_rig
    b.clipboard.user_copies("clipboard content")
    b.clipboard.raise_on_snapshot = ClipboardUnavailable("disk full")

    result = engine.store(2, trigger="hotkey", held_mods=frozenset())

    assert result.eventType == ev.STORE
    assert result.status == "success"
    info_idx = next((i for i, e in enumerate(seen) if e.eventType == ev.INFO and "snapshot failed" in (e.message or "")), None)
    store_idx = next(i for i, e in enumerate(seen) if e.eventType == ev.STORE)
    assert info_idx is not None, "INFO snapshot-failure event not emitted"
    assert info_idx < store_idx


def test_restore_failed_emitted_before_paste_result(tmp_path):
    """E_RESTORE_FAILED side event must appear BEFORE the PASTE result in the event stream."""
    cfg = parse_config('[paste]\nkeys="ctrl+v"\nrestore_delay_ms=0\n[store]\ncopy_keys="ctrl+c"\n')
    backend = make_backend(cfg)
    bus = EventBus()
    seen = []
    bus.subscribe(seen.append)
    engine = Engine(cfg, backend, SlotStore(tmp_path / "slots.json"), bus, sleep=lambda _: None)

    backend.clipboard.user_copies("user original")
    engine.slots.set(3, "slot text")
    backend.clipboard.raise_on_restore = ClipboardUnavailable("disk full")

    result = engine.paste(3)

    assert result.eventType == ev.PASTE
    restore_fail_idx = next(
        (i for i, e in enumerate(seen) if getattr(e, "errorCode", None) == ev.E_RESTORE_FAILED), None)
    paste_idx = next(i for i, e in enumerate(seen) if e.eventType == ev.PASTE)
    assert restore_fail_idx is not None, "E_RESTORE_FAILED event not emitted"
    assert restore_fail_idx < paste_idx, "E_RESTORE_FAILED should appear before PASTE result"


def test_held_mods_propagate_to_injector(tmp_path):
    """held_mods passed to coordinator are forwarded to injector.send() unchanged."""
    cfg = parse_config('[paste]\nkeys="ctrl+v"\nrestore_delay_ms=0\n[store]\ncopy_keys="ctrl+c"\n')
    backend = make_backend(cfg)
    bus = EventBus()
    bus.subscribe(lambda _: None)
    engine = Engine(cfg, backend, SlotStore(tmp_path / "slots.json"), bus, sleep=lambda _: None)
    coord = SlotCoordinator(engine)

    backend.clipboard.user_copies("content")
    engine.slots.set(1, "slot text")

    expected_mods = frozenset({"ctrl", "alt"})
    coord.run(Job("paste", 1, "hotkey", expected_mods), timeout=5.0)

    assert backend.injector.held_mods_sent, "injector.send() was never called"
    assert backend.injector.held_mods_sent[-1] == expected_mods
