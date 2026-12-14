"""In-memory backend for tests and for trying the CLI without OS permissions.

`SUPERCOPYPASTE_BACKEND=fake supercopypaste run --console` gives a daemon whose
clipboard is a Python variable and whose "paste" just records what was pasted.
"""
from __future__ import annotations

import threading
from typing import Any

from ..config import Config, KeyCombo
from .base import Backend, InjectionError


class FakeClipboard:
    def __init__(self) -> None:
        self.items: dict[str, bytes] = {}  # mime -> data
        self.seq = 0
        self.writes: list[str] = []
        # Set to an Exception instance to make the corresponding method raise.
        self.raise_on_snapshot: Exception | None = None
        self.raise_on_write: Exception | None = None
        self.raise_on_restore: Exception | None = None
        self.raise_on_changed_since: Exception | None = None

    # helpers for tests
    def user_copies(self, text: str | None = None, **other: bytes) -> None:
        self.items = {}
        if text is not None:
            self.items["text/plain"] = text.encode()
        self.items.update(other)
        self.seq += 1

    def read_text(self) -> str | None:
        data = self.items.get("text/plain")
        return data.decode() if data is not None else None

    def has_content(self) -> bool:
        return bool(self.items)

    def snapshot(self) -> Any:
        if self.raise_on_snapshot:
            raise self.raise_on_snapshot
        return dict(self.items)

    def restore(self, snap: Any) -> None:
        if self.raise_on_restore:
            raise self.raise_on_restore
        self.items = dict(snap)
        self.seq += 1

    def write_text(self, text: str) -> Any:
        if self.raise_on_write:
            raise self.raise_on_write
        self.items = {"text/plain": text.encode()}
        self.seq += 1
        self.writes.append(text)
        return self.seq

    def changed_since(self, token: Any) -> bool:
        if self.raise_on_changed_since:
            raise self.raise_on_changed_since
        return self.seq != token

    def current_token(self) -> Any:
        return self.seq


class FakeInjector:
    def __init__(self, clipboard: FakeClipboard) -> None:
        self.clipboard = clipboard
        self.pasted: list[tuple[str, str | None]] = []  # (combo, text that was on clipboard)
        self.copies: list[str] = []  # copy combos we were asked to send
        self.held_mods_sent: list[frozenset] = []  # held_mods recorded per send() call
        # What the focused app has selected. A copy keystroke puts it on the clipboard;
        # None = nothing selected, so a copy changes nothing (like real apps).
        self.selection: str | bytes | None = None
        self.fail = False
        self.on_send = None  # test hook

    def send(self, combo: KeyCombo, held_mods: frozenset[str]) -> None:
        if self.fail:
            raise InjectionError("simulated failure")
        self.held_mods_sent.append(held_mods)
        if combo.key == "c":
            self.copies.append(str(combo))
            if isinstance(self.selection, str):
                self.clipboard.user_copies(self.selection)
            elif isinstance(self.selection, bytes):
                self.clipboard.user_copies(None, **{"image/png": self.selection})
            return
        self.pasted.append((str(combo), self.clipboard.read_text()))
        if self.on_send:
            self.on_send()


class FakeAppInfo:
    def __init__(self) -> None:
        self.app: str | None = "fake.app"
        self.secure = False

    def frontmost(self) -> str | None:
        return self.app

    def secure_input_active(self) -> bool:
        return self.secure


class FakeHotkeys:
    """Lets tests (or a REPL) trigger hotkeys via .press(action, slot)."""

    def __init__(self) -> None:
        self._cb = None
        self.ready = threading.Event()

    def run(self, bindings, on_hotkey, stop, on_ready) -> None:
        self._cb = on_hotkey
        self.bindings = bindings
        on_ready([])
        self.ready.set()
        stop.wait()

    def press(self, action: str, slot: int) -> None:
        self._cb(action, slot, self.bindings[action])


def make_backend(cfg: Config) -> Backend:
    clip = FakeClipboard()
    return Backend(
        name="fake",
        clipboard=clip,
        injector=FakeInjector(clip),
        appinfo=FakeAppInfo(),
        hotkeys=FakeHotkeys(),
        notes=["fake backend: nothing touches the real clipboard or keyboard"],
    )
