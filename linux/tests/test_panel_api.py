"""Control-window API (served over the private IPC channel, no network port)."""
import pytest

from supercopypaste.config import parse_config
from supercopypaste.engine import Engine, SlotCoordinator
from supercopypaste.events import EventBus, EventRing
from supercopypaste.history import HistoryStore
from supercopypaste.panel import Bridge
from supercopypaste.panel_api import PanelAPI, PanelContext
from supercopypaste.platform.fake import make_backend
from supercopypaste.presets import PresetStore
from supercopypaste.slots import SlotStore


@pytest.fixture
def api(tmp_path):
    cfg = parse_config("")
    b = make_backend(cfg)
    bus, ring = EventBus(), EventRing()
    bus.subscribe(ring)
    slots = SlotStore(tmp_path / "s.json")
    engine = Engine(cfg, b, slots, bus, sleep=lambda s: None, history=HistoryStore(tmp_path / "h.json"))
    coord = SlotCoordinator(engine)
    presets = PresetStore(tmp_path / "p.json")
    a = PanelAPI(PanelContext(coord, slots, engine.history, presets, ring, {"store": "⌃⌥", "paste": "⌃⌘"},
                              True, "fake", "copy_selection", write_clipboard=engine.copy_to_clipboard))
    yield a, engine, presets, b
    coord.close()


def test_state(api):
    a, *_ = api
    st = a.handle("state", {"since": 0})
    assert len(st["slots"]) == 10 and st["lock"]["active"] is None and st["labels"]["store"] == "⌃⌥"


def test_assign_history_restore_preset_clear(api):
    a, engine, presets, b = api
    assert a.handle("assign", {"slot": 3, "text": "hello there", "preset": True})["ok"]
    assert engine.slots.get(3).text == "hello there" and presets.get(3) == "hello there"
    a.handle("assign", {"slot": 3, "text": "second"})
    h = a.handle("history", {"slot": 3})["entries"]
    assert [e["text"] for e in h] == ["second", "hello there"]
    a.handle("restore", {"slot": 3, "index": 1})
    assert engine.slots.get(3).text == "hello there" and engine.slots.get(3).origin == "restored"
    s3 = a.handle("state", {})["slots"][3]
    assert s3["preset"] and s3["historyCount"] == 2
    a.handle("preset", {"slot": 3, "enabled": False})
    assert presets.get(3) is None
    a.handle("copy", {"slot": 3})
    assert b.clipboard.read_text() == "hello there"
    a.handle("clear", {"slot": 3})
    assert engine.slots.get(3) is None
    a.handle("clear_history", {"slot": 3})
    assert engine.history.list(3) == []


def test_events_since(api):
    a, *_ = api
    first = a.handle("state", {"since": 0})["lastEventId"]
    a.handle("assign", {"slot": 1, "text": "x"})
    st = a.handle("state", {"since": first})
    assert [e["eventType"] for e in st["events"]] == ["STORE"] and st["events"][0]["slotIndex"] == 1


def test_bad_input(api):
    a, *_ = api
    for method, args in [("assign", {"slot": 12, "text": "x"}), ("assign", {"slot": 1, "text": ""}),
                         ("preset", {"slot": 1, "enabled": True}), ("copy", {"slot": 2}),
                         ("restore", {"slot": 1, "index": 5}), ("nope", {})]:
        with pytest.raises((ValueError, TypeError)):
            a.handle(method, args)


def test_bridge_reports_not_running():
    r = Bridge().call("state", {})
    assert r["code"] == "not_running"
