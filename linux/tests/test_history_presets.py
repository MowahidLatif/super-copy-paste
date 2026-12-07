import pytest

from supercopypaste.config import parse_config
from supercopypaste.engine import Engine
from supercopypaste.events import EventBus
from supercopypaste.history import HistoryStore
from supercopypaste.platform.fake import make_backend
from supercopypaste.presets import PresetStore
from supercopypaste.slots import SlotStore


@pytest.fixture
def engine(tmp_path):
    cfg = parse_config("")
    b = make_backend(cfg)
    return Engine(cfg, b, SlotStore(tmp_path / "s.json"), EventBus(), sleep=lambda s: None,
                  history=HistoryStore(tmp_path / "h.json", per_slot=3))


def test_history_per_slot_newest_first(engine, tmp_path):
    b = engine.backend
    for t in ("a", "b", "c", "d"):
        b.injector.selection = t
        engine.store(2)
    entries = engine.history.list(2)
    assert [e.text for e in entries] == ["d", "c", "b"]  # capped at per_slot
    assert entries[0].origin == "selection"
    assert engine.history.list(3) == []
    # persisted
    assert [e.text for e in HistoryStore(tmp_path / "h.json").list(2)] == ["d", "c", "b"]


def test_history_dedupes_repeats(engine):
    engine.assign(1, "same")
    engine.assign(1, "same")
    assert len(engine.history.list(1)) == 1


def test_assign_overwrites_and_is_overwritable(engine):
    engine.assign(4, "typed in the UI")
    s = engine.slots.get(4)
    assert s.text == "typed in the UI" and s.origin == "assigned"
    engine.backend.injector.selection = "new copy"
    engine.store(4)
    assert engine.slots.get(4).text == "new copy" and engine.slots.get(4).origin == "selection"
    assert [e.text for e in engine.history.list(4)] == ["new copy", "typed in the UI"]


def test_presets_apply_at_launch_and_can_be_overwritten(engine, tmp_path):
    presets = PresetStore(tmp_path / "p.json")
    presets.set(0, "me@example.com")
    presets.set(9, "Kind regards,\nMoe")
    engine.apply_presets(presets.all())
    assert engine.slots.get(0).text == "me@example.com" and engine.slots.get(0).origin == "preset"
    engine.backend.injector.selection = "temporary"
    engine.store(0)
    assert engine.slots.get(0).text == "temporary"
    # "next launch": preset comes back
    engine.apply_presets(PresetStore(tmp_path / "p.json").all())
    assert engine.slots.get(0).text == "me@example.com"
    presets.remove(9)
    assert PresetStore(tmp_path / "p.json").all() == {0: "me@example.com"}


def test_clear(engine):
    engine.assign(1, "x")
    engine.clear(1)
    assert engine.slots.get(1) is None
