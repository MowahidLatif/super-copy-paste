"""Rapid successive pastes: 6 slots fired concurrently must all execute (LOCK-1)."""
from __future__ import annotations

import threading

from supercopypaste.config import parse_config
from supercopypaste.engine import Engine, Job, SlotCoordinator
from supercopypaste.events import EventBus
from supercopypaste.platform.fake import make_backend
from supercopypaste.slots import SlotStore


def test_rapid_six_slot_pastes_all_complete(tmp_path, monkeypatch):
    """Six concurrent paste requests (via run()) must all complete; none silently dropped."""
    monkeypatch.setenv("SUPERCOPYPASTE_HOME", str(tmp_path))
    cfg = parse_config("")
    backend = make_backend(cfg)
    bus = EventBus()
    store = SlotStore(tmp_path / "slots.json")
    for i in range(1, 7):
        store.set(i, f"slot{i}")

    engine = Engine(cfg, backend, store, bus)
    coord = SlotCoordinator(engine, busy_behavior="wait", wait_timeout_ms=10_000, max_pending=10)

    # All 6 threads release simultaneously then each blocks until its own job finishes.
    barrier = threading.Barrier(6)

    def _paste(slot):
        barrier.wait()
        coord.run(Job("paste", slot, "hotkey"), timeout=10.0)

    threads = [threading.Thread(target=_paste, args=(i,)) for i in range(1, 7)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15.0)

    pasted_texts = [text for _, text in backend.injector.pasted]
    assert len(pasted_texts) == 6, f"Expected 6 pastes, got {len(pasted_texts)}: {pasted_texts}"
    assert sorted(pasted_texts) == sorted([f"slot{i}" for i in range(1, 7)]), (
        f"Not all slots were pasted: {pasted_texts}"
    )


def test_rapid_paste_clipboard_restored_after_each(tmp_path, monkeypatch):
    """The user's original clipboard must survive rapid back-to-back pastes (PASTE-7)."""
    monkeypatch.setenv("SUPERCOPYPASTE_HOME", str(tmp_path))
    cfg = parse_config("")
    backend = make_backend(cfg)
    bus = EventBus()
    store = SlotStore(tmp_path / "slots.json")
    store.set(1, "alpha")
    store.set(2, "beta")

    backend.clipboard.user_copies("original")
    engine = Engine(cfg, backend, store, bus)
    coord = SlotCoordinator(engine, busy_behavior="wait", wait_timeout_ms=5_000)

    # Block until each paste completes so we can observe the final clipboard state.
    coord.run(Job("paste", 1, "hotkey"), timeout=5.0)
    coord.run(Job("paste", 2, "hotkey"), timeout=5.0)

    final = backend.clipboard.read_text()
    assert final == "original", (
        f"Clipboard not restored to 'original' after rapid pastes; got: {final!r}"
    )
