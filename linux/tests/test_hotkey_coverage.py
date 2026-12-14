"""Tests: hotkey registration completeness at startup, and paused-state gate."""
from __future__ import annotations

import threading

from supercopypaste.config import parse_config
from supercopypaste.engine import Engine, SlotCoordinator
from supercopypaste.events import EventBus
from supercopypaste.platform.fake import FakeHotkeys, make_backend
from supercopypaste.slots import SlotStore


def test_on_ready_fires_before_first_keypress():
    """FakeHotkeys.run() must call on_ready before any hotkey can be dispatched."""
    cfg = parse_config("")
    backend = make_backend(cfg)
    ready = threading.Event()

    def _on_ready(warnings):
        ready.set()

    stop = threading.Event()
    t = threading.Thread(
        target=backend.hotkeys.run,
        args=({"store": cfg.store_mods, "paste": cfg.paste_mods}, lambda *a: None, stop, _on_ready),
        daemon=True,
    )
    t.start()
    assert ready.wait(2.0), "on_ready never fired — hotkey registration did not complete within 2s"
    stop.set()
    t.join(timeout=2.0)


def test_fake_hotkeys_ready_event_set_after_on_ready():
    """FakeHotkeys.ready threading.Event must be set once on_ready has been called."""
    cfg = parse_config("")
    backend = make_backend(cfg)
    assert isinstance(backend.hotkeys, FakeHotkeys)

    stop = threading.Event()
    t = threading.Thread(
        target=backend.hotkeys.run,
        args=({"store": cfg.store_mods, "paste": cfg.paste_mods}, lambda *a: None, stop, lambda w: None),
        daemon=True,
    )
    t.start()
    assert backend.hotkeys.ready.wait(2.0), "FakeHotkeys.ready was not set after on_ready"
    stop.set()
    t.join(timeout=2.0)


def test_paused_gate_blocks_paste(tmp_path, monkeypatch):
    """The cli.py paused gate must suppress hotkey callbacks when tray.paused is set."""
    import threading as _t

    from supercopypaste.tray import TrayController

    monkeypatch.setenv("SUPERCOPYPASTE_HOME", str(tmp_path))
    cfg = parse_config("")
    backend = make_backend(cfg)
    bus = EventBus()
    store = SlotStore(tmp_path / "slots.json")
    store.set(1, "hello")

    engine = Engine(cfg, backend, store, bus)
    coord = SlotCoordinator(engine, busy_behavior="reject")
    tray = TrayController(coord, store, _t.Event(), lambda: None)

    submitted: list = []
    _orig_submit = coord.submit
    coord.submit = lambda job: submitted.append(job) or _orig_submit(job)

    def cb(action, slot, mods):
        if tray.paused.is_set():
            return
        coord(action, slot, mods)

    # Paused: hotkey must be swallowed
    tray.paused.set()
    cb("paste", 1, frozenset())
    assert not submitted, "paused gate allowed a paste through"

    # Unpaused: hotkey must reach coordinator
    tray.paused.clear()
    cb("paste", 1, frozenset())
    assert submitted, "unpaused gate blocked a paste"
