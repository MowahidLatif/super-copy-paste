"""Launch defaults: values the user assigned to slots that are put back every time the
app starts. Storing into such a slot still overwrites it (until the next launch)."""
from __future__ import annotations

import json
import threading
from pathlib import Path

from . import paths
from .slots import NUM_SLOTS


def presets_file() -> Path:
    return paths.data_dir() / "presets.json"


class PresetStore:
    def __init__(self, path: Path | None = None):
        self.path = path or presets_file()
        self._lock = threading.Lock()
        self._values: dict[int, str] = {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            for k, v in (raw.get("presets") or {}).items():
                if isinstance(v, str) and v and 0 <= int(k) < NUM_SLOTS:
                    self._values[int(k)] = v
        except (OSError, ValueError, TypeError):
            pass

    def get(self, slot: int) -> str | None:
        with self._lock:
            return self._values.get(slot)

    def all(self) -> dict[int, str]:
        with self._lock:
            return dict(self._values)

    def set(self, slot: int, text: str) -> None:
        if not 0 <= slot < NUM_SLOTS or not text:
            raise ValueError("slot 0-9 and non-empty text required")
        with self._lock:
            self._values[slot] = text
            self._save_locked()

    def remove(self, slot: int) -> None:
        with self._lock:
            self._values.pop(slot, None)
            self._save_locked()

    def _save_locked(self) -> None:
        payload = {"version": 1, "presets": {str(k): v for k, v in sorted(self._values.items())}}
        paths.write_private_file(self.path, json.dumps(payload, ensure_ascii=False, indent=1).encode("utf-8"))
