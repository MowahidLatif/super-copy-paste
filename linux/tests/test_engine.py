"""Engine behaviour against the in-memory fake backend (no OS access needed)."""
import json

import pytest

from supercopypaste import events as ev
from supercopypaste.config import parse_config
from supercopypaste.engine import Engine, HotkeyDispatcher
from supercopypaste.events import EventBus, JsonlFileLogger
from supercopypaste.platform.fake import make_backend
from supercopypaste.slots import SlotStore


@pytest.fixture
def rig(tmp_path):
    cfg = parse_config('[paste]\nkeys="ctrl+v"\nrestore_delay_ms=250\n[store]\ncopy_keys="ctrl+c"\n')
    backend = make_backend(cfg)
    bus = EventBus()
    seen = []
    bus.subscribe(seen.append)
    log = JsonlFileLogger(tmp_path / "events.jsonl")
    bus.subscribe(log)
    sleeps = []
    engine = Engine(cfg, backend, SlotStore(tmp_path / "slots.json"), bus, sleep=sleeps.append)
    return engine, backend, seen, log, sleeps


def test_store_and_paste_preserves_clipboard(rig):
    engine, b, seen, _, sleeps = rig
    b.clipboard.user_copies("first")
    assert engine.store(1).status == "success"
    b.clipboard.user_copies("second")
    engine.store(2)

    # user's real clipboard right now: rich content, not just text
    b.clipboard.user_copies("ORIGINAL", **{"text/html": b"<b>ORIGINAL</b>", "image/png": b"\x89PNG"})
    before = b.clipboard.snapshot()

    sleeps.clear()
    e = engine.paste(1)
    assert e.eventType == ev.PASTE and e.status == "success"
    assert b.injector.pasted == [("ctrl+v", "first")]  # slot text was on the clipboard at paste time
    assert b.clipboard.snapshot() == before  # every format restored
    assert sleeps == [0.25]  # waited restore_delay before restoring

    engine.paste(2)
    assert b.injector.pasted[-1] == ("ctrl+v", "second")
    assert b.clipboard.read_text() == "ORIGINAL"


def test_paste_in_order_6_slots(rig):
    engine, b, *_ = rig
    for i in range(1, 7):
        b.clipboard.user_copies(f"item {i}")
        engine.store(i)
    b.clipboard.user_copies("keep me")
    for i in range(1, 7):
        engine.paste(i)
    assert [t for _, t in b.injector.pasted] == [f"item {i}" for i in range(1, 7)]
    assert b.clipboard.read_text() == "keep me"


def test_empty_slot(rig):
    engine, b, *_ = rig
    b.clipboard.user_copies("x")
    e = engine.paste(7)
    assert e.eventType == ev.ERROR and e.errorCode == ev.E_SLOT_EMPTY
    assert b.injector.pasted == [] and b.clipboard.writes == []


def test_store_empty_and_non_text(rig):
    engine, b, *_ = rig
    assert engine.store(0).errorCode == ev.E_CLIPBOARD_EMPTY
    b.clipboard.user_copies(None, **{"image/png": b"\x89PNG"})
    assert engine.store(0).errorCode == ev.E_CLIPBOARD_NOT_TEXT
    assert engine.slots.get(0) is None


def test_secure_input_blocks(rig):
    engine, b, *_ = rig
    b.clipboard.user_copies("pw")
    engine.store(0)
    b.appinfo.secure = True
    e = engine.paste(0)
    assert e.errorCode == ev.E_SECURE_INPUT
    assert b.injector.pasted == []


def test_injection_failure_restores_clipboard(rig):
    engine, b, *_ = rig
    b.clipboard.user_copies("slot")
    engine.store(0)
    b.clipboard.user_copies("mine")
    b.injector.fail = True
    e = engine.paste(0)
    assert e.errorCode == ev.E_PASTE_FAILED
    assert b.clipboard.read_text() == "mine"


def test_clipboard_changed_during_paste_is_kept(rig):
    engine, b, seen, *_ = rig
    b.clipboard.user_copies("slot")
    engine.store(0)
    b.clipboard.user_copies("old")
    b.injector.on_send = lambda: b.clipboard.user_copies("user copied something new")
    e = engine.paste(0)
    assert e.eventType == ev.PASTE
    assert b.clipboard.read_text() == "user copied something new"
    assert any(x.errorCode == ev.E_RESTORE_SKIPPED for x in seen)


def test_privacy_no_content_in_events_or_log(rig):
    engine, b, seen, log, _ = rig
    b.clipboard.user_copies("TOP-SECRET-TOKEN")
    engine.store(4)
    engine.paste(4)
    for e in seen:
        assert e.contentPreview is None
    text = log.path.read_text()
    assert "TOP-SECRET" not in text
    records = [json.loads(line) for line in text.splitlines() if line]
    store_rec = next((r for r in records if r["eventType"] == "STORE"), None)
    assert store_rec is not None, "STORE record not found in log"
    assert store_rec["contentLength"] == 16 and len(store_rec["contentHash"]) == 10
    assert store_rec["sourceApp"] == "fake.app"


def test_previews_when_enabled(tmp_path):
    cfg = parse_config("[privacy]\nshow_previews=true\n")
    b = make_backend(cfg)
    bus = EventBus()
    engine = Engine(cfg, b, SlotStore(tmp_path / "s.json"), bus, sleep=lambda s: None)
    b.clipboard.user_copies("line1\nline2")
    assert engine.store(0).contentPreview == "line1⏎line2"


def test_per_app_override(tmp_path):
    cfg = parse_config('[apps."term"]\nkeys="ctrl+shift+v"\nrestore_delay_ms=900\n')
    b = make_backend(cfg)
    sleeps = []
    engine = Engine(cfg, b, SlotStore(tmp_path / "s.json"), EventBus(), sleep=sleeps.append)
    b.clipboard.user_copies("x")
    engine.store(0)
    b.appinfo.app = "term"
    engine.paste(0)
    assert b.injector.pasted[-1][0] == "ctrl+shift+v" and sleeps[-1] == 0.9


def test_dispatcher_runs_in_order(rig):
    import time
    engine, b, seen, *_ = rig
    b.clipboard.user_copies("a")
    d = HotkeyDispatcher(engine)
    d("store", 1, frozenset())
    d("paste", 1, frozenset())
    deadline = time.time() + 2
    while len([e for e in seen if e.eventType == ev.PASTE]) < 1 and time.time() < deadline:
        time.sleep(0.01)
    d.close()
    assert [e.eventType for e in seen if e.eventType != ev.INFO] == [ev.STORE, ev.PASTE]
    assert any('paused' in (e.message or '') for e in seen)  # paste waited for the store


# ------------------------------------------------------------- copy-and-store ---

def test_store_copies_selection_and_keeps_clipboard(rig):
    engine, b, seen, _, _ = rig
    b.clipboard.user_copies("MY CLIPBOARD", **{"image/png": b"\x89PNG"})
    before = b.clipboard.snapshot()
    b.injector.selection = "selected words"

    e = engine.store(3)
    assert e.eventType == ev.STORE and e.captured == "selection"
    assert engine.slots.get(3).text == "selected words"
    assert b.injector.copies == ["ctrl+c"]
    assert b.clipboard.snapshot() == before  # storing didn't change what Ctrl+V pastes


def test_store_without_selection_uses_clipboard(rig):
    engine, b, *_ = rig
    b.clipboard.user_copies("copied earlier")
    b.injector.selection = None
    e = engine.store(4)
    assert e.captured == "clipboard"
    assert engine.slots.get(4).text == "copied earlier"
    assert b.injector.copies == ["ctrl+c"]  # we tried, nothing was selected


def test_slot_kept_until_overwritten(rig):
    engine, b, *_ = rig
    b.injector.selection = "first"
    engine.store(5)
    b.injector.selection = "unrelated"
    engine.store(6)
    assert engine.slots.get(5).text == "first"
    b.injector.selection = "second"
    engine.store(5)
    assert engine.slots.get(5).text == "second"


def test_selection_without_text_falls_back_to_clipboard(rig):
    engine, b, *_ = rig
    b.clipboard.user_copies("keep")
    b.injector.selection = b"\x89PNG"  # e.g. an image, or a web view copying nothing useful
    e = engine.store(1)
    assert e.eventType == ev.STORE and e.captured == "clipboard"
    assert engine.slots.get(1).text == "keep"
    assert b.clipboard.read_text() == "keep"  # clipboard put back


def test_cli_store_never_sends_copy(rig):
    engine, b, *_ = rig
    b.clipboard.user_copies("from cli")
    b.injector.selection = "terminal text"
    e = engine.store(2, trigger="cli")
    assert e.captured == "clipboard" and b.injector.copies == []
    assert engine.slots.get(2).text == "from cli"


def test_clipboard_mode_and_per_app_copy_keys(tmp_path):
    cfg = parse_config('[store]\nmode="clipboard"\n'
                       '[apps."term"]\nstore_mode="copy_selection"\ncopy_keys="ctrl+shift+c"\n')
    b = make_backend(cfg)
    engine = Engine(cfg, b, SlotStore(tmp_path / "s.json"), EventBus(), sleep=lambda s: None)
    b.clipboard.user_copies("clip")
    b.injector.selection = "sel"
    assert engine.store(0).captured == "clipboard" and b.injector.copies == []
    b.appinfo.app = "term"
    assert engine.store(1).captured == "selection"
    assert b.injector.copies == ["ctrl+shift+c"]


def test_copy_injection_failure_falls_back(rig):
    engine, b, *_ = rig
    b.clipboard.user_copies("fallback")
    b.injector.fail = True
    e = engine.store(0)
    assert e.eventType == ev.STORE and e.captured == "clipboard"
