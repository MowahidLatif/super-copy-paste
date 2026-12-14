"""EventBus + structured events + subscribers (JSONL file logger, live console printer)."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import paths

STORE, PASTE, ERROR, INFO = "STORE", "PASTE", "ERROR", "INFO"

# Error codes (stable strings so they can be filtered / tested)
E_SLOT_EMPTY = "slot_empty"
E_CLIPBOARD_EMPTY = "clipboard_empty"
E_CLIPBOARD_NOT_TEXT = "clipboard_not_text"
E_CLIPBOARD_UNAVAILABLE = "clipboard_unavailable"
E_SECURE_INPUT = "secure_input_blocked"
E_PASTE_FAILED = "paste_injection_failed"
E_RESTORE_SKIPPED = "restore_skipped_clipboard_changed"
E_RESTORE_FAILED = "restore_failed"
E_HOTKEY_CONFLICT = "hotkey_conflict"
E_PERMISSION = "permission_missing"
E_SLOT_LOCKED = "slot_locked"
E_INTERNAL = "internal_error"
E_HOTKEYS_UNAVAILABLE = "hotkeys_unavailable"
E_LICENSE_REQUIRED = "license_required"

PREVIEW_CHARS = 60


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="milliseconds")


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:10]


def make_preview(text: str) -> str:
    flat = text.replace("\r", "").replace("\n", "⏎").replace("\t", "→")
    return flat if len(flat) <= PREVIEW_CHARS else flat[: PREVIEW_CHARS - 1] + "…"


@dataclass
class Event:
    eventType: str
    status: str = "success"  # success | fail
    slotIndex: int | None = None
    sourceApp: str | None = None  # STORE: app the user was in
    targetApp: str | None = None  # PASTE: app that received the paste
    contentType: str | None = None
    contentLength: int | None = None
    contentHash: str | None = None
    contentPreview: str | None = None
    errorCode: str | None = None
    errorDetail: str | None = None
    durationMs: float | None = None
    trigger: str | None = None  # hotkey | cli
    captured: str | None = None  # STORE: "selection" (copied for you) | "clipboard"
    message: str | None = None  # INFO events
    timestamp: str = field(default_factory=_now_iso)

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}

    @classmethod
    def from_dict(cls, d: dict) -> "Event":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    def attach_content(self, text: str, show_preview: bool) -> "Event":
        self.contentType = "text"
        self.contentLength = len(text)
        self.contentHash = content_hash(text)
        if show_preview:
            self.contentPreview = make_preview(text)
        return self


Subscriber = Callable[[Event], None]


class EventBus:
    def __init__(self) -> None:
        self._subs: list[Subscriber] = []
        self._lock = threading.Lock()

    def subscribe(self, fn: Subscriber) -> Callable[[], None]:
        with self._lock:
            self._subs.append(fn)

        def unsubscribe() -> None:
            with self._lock:
                if fn in self._subs:
                    self._subs.remove(fn)

        return unsubscribe

    def emit(self, event: Event) -> Event:
        with self._lock:
            subs = list(self._subs)
        for fn in subs:
            try:
                fn(event)
            except Exception as e:  # a broken subscriber must never break paste
                print(f"[supercopypaste] subscriber error: {e!r}", file=sys.stderr)
        return event


class JsonlFileLogger:
    """Append-only local log with simple size-based rotation (keeps one .1 backup)."""

    def __init__(self, path: Path | None = None, max_bytes: int = 5_000_000):
        self.path = path or paths.log_file()
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        paths.ensure_private_dir(self.path.parent)

    def __call__(self, event: Event) -> None:
        line = json.dumps(event.to_dict(), ensure_ascii=False) + "\n"
        with self._lock:
            try:
                if self.path.exists() and self.path.stat().st_size > self.max_bytes:
                    os.replace(self.path, self.path.with_suffix(".jsonl.1"))
            except OSError as e:
                print(f"[scp-log] rotation failed, continuing with same file: {e!r}", file=sys.stderr)
            try:
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                with os.fdopen(fd, "a", encoding="utf-8") as fh:
                    fh.write(line)
            except OSError as e:
                print(f"[scp-log] event write failed (event lost): {e!r}", file=sys.stderr)


# ------------------------------------------------------------- console view ---

_COLORS = {STORE: "\033[36m", PASTE: "\033[32m", ERROR: "\033[31m", INFO: "\033[90m"}
_RESET = "\033[0m"


def _use_color(stream) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if sys.platform == "win32":
        os.system("")  # enables ANSI escape processing in Windows 10+ consoles
    return hasattr(stream, "isatty") and stream.isatty()


def format_event(e: Event, color: bool = False, show_preview: bool = True) -> str:
    ts = e.timestamp[11:23] if len(e.timestamp) >= 23 else e.timestamp
    kind = e.eventType.ljust(5)
    if color:
        kind = _COLORS.get(e.eventType, "") + kind + _RESET
    parts = [ts, kind]
    if e.slotIndex is not None:
        parts.append(f"slot {e.slotIndex}")
    app = e.targetApp or e.sourceApp
    if app:
        parts.append(f"app={app}")
    if e.contentLength is not None:
        parts.append(f"len={e.contentLength}")
    if e.contentHash:
        parts.append(f"hash={e.contentHash}")
    if show_preview and e.contentPreview is not None:
        parts.append(f'"{e.contentPreview}"')
    if e.durationMs is not None:
        parts.append(f"{e.durationMs:.0f}ms")
    if e.captured:
        parts.append({"selection": "from selection", "clipboard": "from clipboard", "assigned": "assigned",
                      "preset": "launch value", "restored": "from history"}.get(e.captured, e.captured))
    if e.trigger:
        parts.append(f"via {e.trigger}")
    if e.errorCode:
        parts.append(f"error={e.errorCode}")
    if e.errorDetail:
        parts.append(f"({e.errorDetail})")
    if e.message:
        parts.append(e.message)
    return "  ".join(parts)


class ConsolePrinter:
    def __init__(self, stream=None, show_preview: bool = True):
        self.stream = stream or sys.stdout
        self.color = _use_color(self.stream)
        self.show_preview = show_preview

    def __call__(self, event: Event) -> None:
        print(format_event(event, self.color, self.show_preview), file=self.stream, flush=True)


class EventRing:
    """Keeps the last N events in memory with increasing ids, so the UI can poll
    "everything since id X"."""

    def __init__(self, maxlen: int = 300):
        from collections import deque
        self._items: deque = deque(maxlen=maxlen)
        self._next = 1
        self._lock = threading.Lock()

    def __call__(self, event: Event) -> None:
        with self._lock:
            self._items.append((self._next, event.to_dict()))
            self._next += 1

    def since(self, last_id: int) -> tuple[list[dict], int]:
        with self._lock:
            items = [{"id": i, **d} for i, d in self._items if i > last_id]
            return items, self._next - 1
