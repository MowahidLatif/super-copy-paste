"""Control-panel API, served by the daemon over the local IPC channel (no network port).

The panel window calls these through ``ipc.request("panel", method=..., args=...)``.
Every method returns a JSON-able dict; bad input raises ValueError (sent back as
{"error": ...}).
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from . import __version__
from .engine import Job, SlotCoordinator
from .events import EventRing
from .history import HistoryStore
from .presets import PresetStore
from .slots import NUM_SLOTS, SlotStore

MAX_TEXT_IN_STATE = 20_000  # per slot, per poll; the full text is still stored


@dataclass
class PanelContext:
    coordinator: SlotCoordinator
    slots: SlotStore
    history: HistoryStore
    presets: PresetStore
    ring: EventRing
    labels: dict           # {"store": "⌃⌥", "paste": "⌃⌘"}
    notify: bool
    backend_name: str
    store_mode: str
    write_clipboard: object = None  # callable(text) -> None, for the Copy button


def _slot(v) -> int:
    try:
        i = int(v)
    except (TypeError, ValueError):
        raise ValueError("slot must be 0-9") from None
    if not 0 <= i < NUM_SLOTS:
        raise ValueError("slot must be 0-9")
    return i


def _ev(e) -> dict | None:
    return e.to_dict() if e else None


class PanelAPI:
    def __init__(self, ctx: PanelContext):
        self.ctx = ctx

    def handle(self, method: str, args: dict | None) -> dict:
        fn = getattr(self, "m_" + str(method), None)
        if fn is None:
            raise ValueError(f"unknown panel method {method!r}")
        return fn(**(args or {}))

    # ------------------------------------------------------------- reading
    def _slot_json(self, i: int) -> dict:
        c = self.ctx
        s = c.slots.get(i)
        preset = c.presets.get(i)
        d = {"slot": i, "empty": s is None, "preset": preset is not None,
             "presetText": preset, "historyCount": len(c.history.list(i))}
        if s is not None:
            d.update(text=s.text[:MAX_TEXT_IN_STATE], truncated=len(s.text) > MAX_TEXT_IN_STATE,
                     length=len(s.text), storedAt=s.stored_at, sourceApp=s.source_app, origin=s.origin)
        return d

    def m_state(self, since: int = 0) -> dict:
        c = self.ctx
        events, last = c.ring.since(int(since))
        return {"version": __version__, "backend": c.backend_name, "storeMode": c.store_mode,
                "labels": c.labels, "notify": c.notify, "lock": c.coordinator.state(),
                "slots": [self._slot_json(i) for i in range(NUM_SLOTS)],
                "events": events, "lastEventId": last, "serverTime": time.time()}

    def m_history(self, slot) -> dict:
        slot = _slot(slot)
        return {"slot": slot, "entries": [
            {"index": n, "text": e.text, "at": e.at, "origin": e.origin, "sourceApp": e.source_app}
            for n, e in enumerate(self.ctx.history.list(slot))]}

    # ------------------------------------------------------------- writing
    def m_assign(self, slot, text, preset: bool = False) -> dict:
        slot = _slot(slot)
        if not isinstance(text, str) or not text:
            raise ValueError("type a value first")
        e = self.ctx.coordinator.run(Job("assign", slot, "panel", text=text))
        if preset is True:
            self.ctx.presets.set(slot, text)
        return {"ok": bool(e and e.status == "success"), "event": _ev(e)}

    def m_restore(self, slot, index) -> dict:
        slot = _slot(slot)
        entries = self.ctx.history.list(slot)
        idx = int(index)
        if not 0 <= idx < len(entries):
            raise ValueError("no such history entry")
        e = self.ctx.coordinator.run(Job("assign", slot, "panel", text=entries[idx].text, origin="restored"))
        return {"ok": bool(e and e.status == "success"), "event": _ev(e)}

    def m_clear(self, slot=None) -> dict:
        slot = None if slot is None else _slot(slot)
        e = self.ctx.coordinator.run(Job("clear", slot, "panel"))
        return {"ok": True, "event": _ev(e)}

    def m_preset(self, slot, enabled: bool, text: str | None = None) -> dict:
        slot = _slot(slot)
        if enabled:
            if not isinstance(text, str) or not text:
                current = self.ctx.slots.get(slot)
                text = current.text if current else ""
            if not text:
                raise ValueError("this slot is empty; assign a value first")
            self.ctx.presets.set(slot, text)
        else:
            self.ctx.presets.remove(slot)
        return {"ok": True}

    def m_clear_history(self, slot=None) -> dict:
        self.ctx.history.clear(None if slot is None else _slot(slot))
        return {"ok": True}

    def m_copy(self, slot) -> dict:
        """Copy a slot's value onto the system clipboard (the panel's Copy button)."""
        slot = _slot(slot)
        s = self.ctx.slots.get(slot)
        if s is None:
            raise ValueError(f"slot {slot} is empty")
        if not self.ctx.write_clipboard:
            raise ValueError("clipboard not available")
        self.ctx.write_clipboard(s.text)
        return {"ok": True}
