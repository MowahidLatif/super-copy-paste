"""Per-slot history: every value that was ever stored in each slot (newest first).

Unlike the event log, history keeps the actual text, because showing it is the point.
It lives in a user-only file next to the slots and can be turned off or cleared.
"""
from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from . import paths
from .slots import NUM_SLOTS


@dataclass
class HistoryEntry:
    text: str
    at: float
    origin: str | None = None
    source_app: str | None = None


def history_file() -> Path:
    return paths.data_dir() / "history.json"


class HistoryStore:
    def __init__(self, path: Path | None = None, per_slot: int = 25, persist: bool = True,
                 enabled: bool = True):
        self.path = path or history_file()
        self.per_slot = per_slot
        self.persist = persist
        self.enabled = enabled
        self._lock = threading.Lock()
        self._items: list[list[HistoryEntry]] = [[] for _ in range(NUM_SLOTS)]
        if persist and enabled:
            self._load()

    def add(self, slot: int, text: str, origin: str | None = None, source_app: str | None = None) -> None:
        if not self.enabled:
            return
        with self._lock:
            items = self._items[slot]
            # A value stored again moves to the top instead of appearing twice.
            items[:] = [e for e in items if e.text != text]
            items.insert(0, HistoryEntry(text, time.time(), origin, source_app))
            del items[self.per_slot:]
            self._save_locked()

    def list(self, slot: int) -> list[HistoryEntry]:
        with self._lock:
            return list(self._items[slot])

    def counts(self) -> list[int]:
        with self._lock:
            return [len(x) for x in self._items]

    def clear(self, slot: int | None = None) -> None:
        with self._lock:
            if slot is None:
                self._items = [[] for _ in range(NUM_SLOTS)]
            else:
                self._items[slot] = []
            self._save_locked()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            if self.path.exists():
                self.path.replace(self.path.with_suffix(".corrupt.json"))
            return
        for key, entries in (raw.get("slots") or {}).items():
            try:
                idx = int(key)
                if not 0 <= idx < NUM_SLOTS:
                    continue
                self._items[idx] = [HistoryEntry(**e) for e in entries if isinstance(e.get("text"), str)
                                    ][: self.per_slot]
            except (ValueError, TypeError, AttributeError):
                continue

    def _save_locked(self) -> None:
        if not self.persist:
            return
        payload = {"version": 1,
                   "slots": {str(i): [asdict(e) for e in items] for i, items in enumerate(self._items) if items}}
        try:
            paths.write_private_file(self.path, json.dumps(payload, ensure_ascii=False).encode("utf-8"))
        except OSError as e:
            import sys
            print(f"[scp-history] disk write failed (in-memory state preserved): {e!r}", file=sys.stderr)
