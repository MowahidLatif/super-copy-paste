"""Interfaces every OS backend implements. The core engine only talks to these."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from ..config import KeyCombo


class BackendUnavailable(RuntimeError):
    """A required library or helper tool is missing (message says how to fix it)."""


class ClipboardUnavailable(RuntimeError):
    pass


class InjectionError(RuntimeError):
    pass


class HotkeyError(RuntimeError):
    pass


class PermissionMissing(HotkeyError):
    pass


class Clipboard(Protocol):
    def read_text(self) -> str | None:
        """Plain text on the clipboard, or None if it is empty / holds no text."""

    def has_content(self) -> bool:
        """True if the clipboard holds anything at all (text or not)."""

    def snapshot(self) -> Any:
        """Opaque copy of everything on the clipboard, for restore()."""

    def restore(self, snap: Any) -> None: ...

    def write_text(self, text: str) -> Any:
        """Put text on the clipboard (marked transient where the OS supports it).
        Returns a token for changed_since()."""

    def changed_since(self, token: Any) -> bool:
        """True if something else wrote to the clipboard after write_text() / current_token()."""

    def current_token(self) -> Any:
        """A marker for the clipboard's current state, for changed_since()."""


class Injector(Protocol):
    def send(self, combo: KeyCombo, held_mods: frozenset[str]) -> None:
        """Synthesize the paste keystroke. held_mods = modifiers of the hotkey that
        triggered us (they may still be physically held down)."""


class AppInfo(Protocol):
    def frontmost(self) -> str | None: ...

    def secure_input_active(self) -> bool: ...


# on_hotkey(action, slot, modifiers)   action is "store" or "paste"
HotkeyCallback = Callable[[str, int, frozenset], None]


class HotkeyListener(Protocol):
    def run(self, bindings: dict[str, frozenset[str]], on_hotkey: HotkeyCallback,
            stop: threading.Event, on_ready: Callable[[list[str]], None]) -> None:
        """Block (on the main thread) delivering hotkeys until stop is set.
        bindings: {"store": mods, "paste": mods}. on_ready(warnings) is called once
        the hotkeys are registered."""


@dataclass
class Backend:
    name: str
    clipboard: Clipboard
    injector: Injector
    appinfo: AppInfo
    hotkeys: HotkeyListener | None
    min_pre_paste_delay_ms: int = 0
    notes: list[str] = field(default_factory=list)
