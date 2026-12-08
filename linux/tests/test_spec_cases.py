"""Runs the language-neutral scenarios in /spec/test-cases against the Python engine
(fake platform). Every edition has an equivalent runner; see spec/test-cases/README.md."""
import json
import threading
import time
from pathlib import Path

import pytest

from supercopypaste.config import parse_config
from supercopypaste.engine import Engine, Job, SlotCoordinator
from supercopypaste.events import EventBus
from supercopypaste.history import HistoryStore
from supercopypaste.license import LicenseManager
from supercopypaste.panel_api import PanelAPI, PanelContext
from supercopypaste.events import EventRing
from supercopypaste.platform.fake import make_backend
from supercopypaste.presets import PresetStore
from supercopypaste.slots import SlotStore

CASES_DIR = Path(__file__).resolve().parents[2] / "spec" / "test-cases"
FIELD = {"type": "eventType", "captured": "captured", "errorCode": "errorCode", "status": "status"}


def _load_cases():
    if not CASES_DIR.is_dir():
        return []
    out = []
    for f in sorted(CASES_DIR.glob("*.json")):
        for case in json.loads(f.read_text(encoding="utf-8"))["cases"]:
            out.append(pytest.param(case, id=f"{f.stem}:{case['id']}"))
    return out


def _toml(cfg: dict) -> str:
    def q(v):
        return json.dumps(v) if isinstance(v, str) else str(v).lower() if isinstance(v, bool) else str(v)
    lines = ["[paste]", "restore_delay_ms = 0", "pre_paste_delay_ms = 0", "[store]"]
    lines.append(f"mode = {q(cfg.get('store_mode', 'copy_selection'))}")
    lines.append(f"copy_timeout_ms = {cfg.get('copy_timeout_ms', 300)}")
    lines += ["[locking]", f"busy_behavior = {q(cfg.get('busy_behavior', 'wait'))}",
              f"wait_timeout_ms = {cfg.get('wait_timeout_ms', 3000)}",
              "[history]", f"per_slot = {cfg.get('history_per_slot', 25)}",
              "[privacy]", f"show_previews = {q(cfg.get('show_previews', False))}"]
    if "store_mods" in cfg:
        lines += ["[hotkeys]", f"store = {q(cfg['store_mods'])}", f"paste = {q(cfg['paste_mods'])}"]
    for app, o in (cfg.get("apps") or {}).items():
        lines.append(f"[apps.{json.dumps(app)}]")
        for k, v in o.items():
            lines.append(f"{k} = {q(v)}")
    return "\n".join(lines) + "\n"


def _match(event_dict: dict, expected: dict) -> bool:
    return all(event_dict.get(FIELD.get(k, k)) == v for k, v in expected.items())


def _wait(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False


class Rig:
    def __init__(self, case: dict, tmp: Path):
        cfg = parse_config(_toml(case.get("config") or {}))
        self.b = make_backend(cfg)
        self.events: list[dict] = []
        bus = EventBus()
        bus.subscribe(lambda e: self.events.append(e.to_dict()))
        ring = EventRing()
        bus.subscribe(ring)
        self.slots = SlotStore(tmp / "slots.json")
        # copy polling uses the injected sleep; keep it real but tiny so timeouts still elapse
        self.engine = Engine(cfg, self.b, self.slots, bus, sleep=lambda s: time.sleep(min(s, 0.001)),
                             history=HistoryStore(tmp / "history.json", per_slot=cfg.history_per_slot))
        # License manager with a fixed "now" so tests are time-independent by default.
        # set_trial steps call debug_set_elapsed() to simulate elapsed time.
        self._fixed_now = [time.time()]
        import datetime as _dt
        self.license = LicenseManager(
            tmp / "license.json",
            _now_fn=lambda: _dt.datetime.fromtimestamp(self._fixed_now[0], tz=_dt.timezone.utc),
        )
        self.coord = SlotCoordinator(self.engine, busy_behavior=cfg.busy_behavior,
                                     wait_timeout_ms=cfg.lock_wait_timeout_ms,
                                     license=self.license)
        self.panel = PanelAPI(PanelContext(self.coord, self.slots, self.engine.history,
                                           PresetStore(tmp / "presets.json"), ring, {}, False, "fake",
                                           cfg.store_mode, write_clipboard=self.engine.copy_to_clipboard))
        self.gate: threading.Event | None = None
        # Wire FakeHotkeys so press_hotkey steps exercise the full dispatch chain.
        self._hk_stop = threading.Event()
        threading.Thread(
            target=self.b.hotkeys.run,
            args=({"store": cfg.store_mods, "paste": cfg.paste_mods},
                  self.coord, self._hk_stop, lambda _: None),
            daemon=True,
        ).start()
        self.b.hotkeys.ready.wait(2.0)

    def step(self, s: dict):
        do = s["do"]
        clip, inj, app = self.b.clipboard, self.b.injector, self.b.appinfo
        if do == "copy":
            clip.user_copies(s["text"])
        elif do == "copy_rich":
            clip.user_copies(s["text"], **{m: b"x" for m in s.get("extra", [])})
        elif do == "copy_image":
            clip.user_copies(None, **{"image/png": b"\x89PNG"})
        elif do == "clear_clipboard":
            clip.user_copies(None)
        elif do == "select":
            inj.selection = None if s.get("none") else (b"\x89PNG" if s.get("image") else s["text"])
        elif do == "focus":
            app.app = s["app"]
        elif do == "secure_input":
            app.secure = bool(s["on"])
        elif do == "keys_fail":
            inj.fail = bool(s["on"])
        elif do == "copy_during_paste":
            text = s["text"]

            def once():
                inj.on_send = None
                clip.user_copies(text)
            inj.on_send = once
        elif do == "set_trial":
            self.license.debug_set_elapsed(s["days_elapsed"])
        elif do in ("store", "paste"):
            return self.coord.run(Job(do, s["slot"], s.get("trigger", "hotkey")))
        elif do == "assign":
            r = self.panel.handle("assign", {"slot": s["slot"], "text": s["text"]})
            return r["event"]
        elif do == "restore":
            return self.panel.handle("restore", {"slot": s["slot"], "index": s["index"]})["event"]
        elif do == "clear":
            return self.panel.handle("clear", {"slot": s.get("slot")})["event"]
        elif do == "launch":
            self.engine.apply_presets({int(k): v for k, v in s["presets"].items()})
        elif do == "clear_history":
            self.engine.history.clear(s.get("slot"))
        elif do == "hold_next_paste":
            self.gate = gate = threading.Event()

            def hold():
                inj.on_send = None
                gate.wait(5)
            inj.on_send = hold
        elif do == "press":
            job = self.coord.submit(Job(s["action"], s["slot"], "hotkey"))
            return job.result if job.done.is_set() else None
        elif do == "press_hotkey":
            # Exercises the full FakeHotkeys → coordinator → engine chain.
            # Async: always follow with wait_idle (or wait_busy for concurrency tests).
            self.b.hotkeys.press(s["action"], s["slot"])
        elif do == "wait_busy":
            assert _wait(lambda: self.coord.state()["active"] is not None), "never became busy"
        elif do == "wait_idle":
            assert _wait(lambda: (st := self.coord.state())["active"] is None and not st["pending"]), "never idle"
            time.sleep(0.02)
        elif do == "expect_lock":
            st = self.coord.state()
            if "active" in s:
                a = st["active"]
                assert a and a["action"] == s["active"]["action"] and a["slot"] == s["active"]["slot"], st
            if "pending" in s:
                assert [j["slot"] for j in st["pending"]] == s["pending"], st
        elif do == "release":
            assert self.gate is not None
            self.gate.set()
        elif do == "sleep":
            time.sleep(s["ms"] / 1000)
        else:
            raise AssertionError(f"unknown step {do!r}")
        return None

    def close(self):
        if self.gate:
            self.gate.set()
        self._hk_stop.set()
        self.coord.close()


@pytest.mark.parametrize("case", _load_cases())
def test_spec_case(case, tmp_path):
    rig = Rig(case, tmp_path)
    try:
        for s in case["steps"]:
            result = rig.step(s)
            if "expect" in s:
                d = result.to_dict() if hasattr(result, "to_dict") else result
                assert d is not None, f"step {s} produced no event"
                assert _match(d, s["expect"]), f"step {s['do']}: got {d}"
        ex = case.get("expect", {})
        b = rig.b
        for k, v in (ex.get("slots") or {}).items():
            got = rig.slots.get(int(k))
            assert (got.text if got else None) == v, f"slot {k}: {got}"
        for k, v in (ex.get("origins") or {}).items():
            assert rig.slots.get(int(k)).origin == v
        if "clipboard" in ex:
            assert b.clipboard.read_text() == ex["clipboard"]
        if "clipboard_formats" in ex:
            assert sorted(b.clipboard.items) == sorted(ex["clipboard_formats"])
        if "pasted" in ex:
            assert [t for _, t in b.injector.pasted] == ex["pasted"]
        if "copy_keystrokes" in ex:
            assert len(b.injector.copies) == ex["copy_keystrokes"]
        if "copy_combos" in ex:
            assert b.injector.copies == ex["copy_combos"]
        for k, v in (ex.get("history") or {}).items():
            assert [e.text for e in rig.engine.history.list(int(k))] == v
        if "events" in ex:
            seen = [e for e in rig.events if e["eventType"] != "INFO"]
            it = iter(seen)
            for want in ex["events"]:
                assert any(_match(e, want) for e in it), f"missing event {want} in {seen}"
        for s in ex.get("events_never_contain", []):
            assert s not in json.dumps(rig.events), f"event leaked {s!r}"
        for s in ex.get("events_must_contain", []):
            assert s in json.dumps(rig.events), f"event missing {s!r}"
    finally:
        rig.close()
