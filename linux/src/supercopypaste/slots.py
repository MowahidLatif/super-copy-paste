"""SlotStore: ten text slots (0-9), optionally persisted to a user-only JSON file."""
from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from . import paths

NUM_SLOTS = 10
SCHEMA_VERSION = 1


# How a slot got its value
ORIGINS = ("selection", "clipboard", "assigned", "preset", "restored")


@dataclass
class Slot:
    text: str
    stored_at: float
    source_app: str | None = None
    origin: str | None = None  # one of ORIGINS


class SlotStore:
    def __init__(self, path: Path | None = None, persist: bool = True):
        self.path = path or paths.slots_file()
        self.persist = persist
        self._lock = threading.Lock()
        self._slots: list[Slot | None] = [None] * NUM_SLOTS
        if persist:
            self._load()

    @staticmethod
    def _check(index: int) -> None:
        if not isinstance(index, int) or not 0 <= index < NUM_SLOTS:
            raise IndexError(f"slot must be 0-{NUM_SLOTS - 1}, got {index!r}")

    def get(self, index: int) -> Slot | None:
        self._check(index)
        with self._lock:
            return self._slots[index]

    def set(self, index: int, text: str, source_app: str | None = None, origin: str | None = None) -> Slot:
        self._check(index)
        slot = Slot(text=text, stored_at=time.time(), source_app=source_app, origin=origin)
        with self._lock:
            self._slots[index] = slot
            self._save_locked()
        return slot

    def clear(self, index: int | None = None) -> None:
        with self._lock:
            if index is None:
                self._slots = [None] * NUM_SLOTS
            else:
                self._check(index)
                self._slots[index] = None
            self._save_locked()

    def all(self) -> list[Slot | None]:
        with self._lock:
            return list(self._slots)

    # ---- persistence ----
    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            # Corrupt file: keep a copy for debugging and start empty rather than crash.
            try:
                self.path.replace(self.path.with_suffix(".corrupt.json"))
            except OSError:
                pass
            return
        for key, value in (raw.get("slots") or {}).items():
            try:
                idx = int(key)
                self._check(idx)
                if value and isinstance(value.get("text"), str):
                    self._slots[idx] = Slot(
                        text=value["text"],
                        stored_at=float(value.get("stored_at", 0)),
                        source_app=value.get("source_app"),
                        origin=value.get("origin"),
                    )
            except (ValueError, IndexError, AttributeError, TypeError):
                continue

    def _save_locked(self) -> None:
        if not self.persist:
            return
        payload = {
            "version": SCHEMA_VERSION,
            "slots": {str(i): asdict(s) for i, s in enumerate(self._slots) if s is not None},
        }
        try:
            paths.write_private_file(self.path, json.dumps(payload, ensure_ascii=False, indent=1).encode("utf-8"))
        except OSError as e:
            import sys
            print(f"[scp-slots] disk write failed (in-memory state preserved): {e!r}", file=sys.stderr)

    def reload(self) -> None:
        with self._lock:
            self._slots = [None] * NUM_SLOTS
            if self.persist:
                self._load()
