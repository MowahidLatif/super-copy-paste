"""The central lock: one slot operation at a time, others paused or refused."""
import threading
import time

import pytest

from supercopypaste import events as ev
from supercopypaste.config import parse_config
from supercopypaste.engine import Engine, Job, SlotCoordinator
from supercopypaste.events import EventBus
from supercopypaste.history import HistoryStore
from supercopypaste.platform.fake import make_backend
from supercopypaste.slots import SlotStore


@pytest.fixture
def rig(tmp_path):
    cfg = parse_config("[paste]\nrestore_delay_ms=0\n")
    b = make_backend(cfg)
    bus = EventBus()
    seen = []
    bus.subscribe(seen.append)
    engine = Engine(cfg, b, SlotStore(tmp_path / "s.json"), bus, sleep=lambda s: None,
                    history=HistoryStore(tmp_path / "h.json"))
    return engine, b, seen


def slow_injector(b, gate: threading.Event, started: threading.Event):
    """Make the next paste block until `gate` is set, so we can observe the lock."""
    def on_send():
        started.set()
        gate.wait(5)
    b.injector.on_send = on_send


def test_other_slots_wait_while_one_is_pasting(rig):
    engine, b, seen = rig
    for i, t in ((1, "one"), (2, "two")):
        engine.assign(i, t)
    c = SlotCoordinator(engine, busy_behavior="wait")
    gate, started = threading.Event(), threading.Event()
    slow_injector(b, gate, started)

    c("paste", 1, frozenset())
    assert started.wait(2)
    st = c.state()
    assert st["active"]["slot"] == 1 and st["active"]["action"] == "paste"

    c("paste", 2, frozenset())            # pressed while slot 1 is busy
    assert c.state()["pending"][0]["slot"] == 2
    assert [t for _, t in b.injector.pasted] == ["one"]  # slot 2 has NOT run yet

    b.injector.on_send = None
    gate.set()
    deadline = time.time() + 3
    while len(b.injector.pasted) < 2 and time.time() < deadline:
        time.sleep(0.01)
    assert [t for _, t in b.injector.pasted] == ["one", "two"]   # then it ran, in order
    assert any("paused" in (e.message or "") for e in seen)
    c.close()


def test_reject_mode_refuses_while_busy(rig):
    engine, b, seen = rig
    engine.assign(1, "one")
    engine.assign(2, "two")
    c = SlotCoordinator(engine, busy_behavior="reject")
    gate, started = threading.Event(), threading.Event()
    slow_injector(b, gate, started)
    c("paste", 1, frozenset())
    assert started.wait(2)
    job = c.submit(Job("paste", 2, "hotkey"))
    assert job.done.is_set() and job.result.errorCode == ev.E_SLOT_LOCKED
    assert "slot 1" in job.result.errorDetail
    gate.set()
    c.close()


def test_store_locks_paste_too(rig):
    engine, b, seen = rig
    c = SlotCoordinator(engine, busy_behavior="reject")
    gate, started = threading.Event(), threading.Event()
    b.injector.selection = "picked"
    orig_send = b.injector.send

    def blocking_copy(combo, held):
        orig_send(combo, held)
        started.set()
        gate.wait(5)
    b.injector.send = blocking_copy
    c("store", 4, frozenset())
    assert started.wait(2)
    assert c.state()["active"]["action"] == "store"
    job = c.submit(Job("paste", 7, "hotkey"))
    assert job.result.errorCode == ev.E_SLOT_LOCKED
    gate.set()
    c.close()


def test_waiting_too_long_is_dropped(rig):
    engine, b, _ = rig
    engine.assign(1, "one")
    engine.assign(2, "two")
    c = SlotCoordinator(engine, busy_behavior="wait", wait_timeout_ms=100)
    gate, started = threading.Event(), threading.Event()
    slow_injector(b, gate, started)
    c("paste", 1, frozenset())
    assert started.wait(2)
    job = c.submit(Job("paste", 2, "hotkey"))
    time.sleep(0.3)
    gate.set()
    assert job.done.wait(3)
    assert job.result.errorCode == ev.E_SLOT_LOCKED and "too long" in job.result.errorDetail
    c.close()


def test_run_is_synchronous(rig):
    engine, b, _ = rig
    c = SlotCoordinator(engine)
    e = c.run(Job("assign", 5, "ui", text="hello"))
    assert e.eventType == ev.STORE and engine.slots.get(5).text == "hello"
    assert c.state()["active"] is None
    c.close()
