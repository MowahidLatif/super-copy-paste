"""Linux / Wayland backend (experimental).

Wayland deliberately gives apps no global hotkeys and no way to see the focused
window, so here:
* Hotkeys: none. Bind your desktop's custom shortcuts (GNOME Settings → Keyboard
  → Custom Shortcuts, KDE System Settings → Shortcuts) to
  `supercopypaste store N` and `supercopypaste paste N`.
* Clipboard: wl-clipboard (wl-copy / wl-paste).
* Paste keystroke: ydotool (works on GNOME, KDE, wlroots; needs ydotoold running)
  or wtype (wlroots/KDE only — GNOME doesn't support it).
"""
from __future__ import annotations

import shutil
from typing import Any

from ..config import Config, KeyCombo
from . import _proc
from .base import Backend, BackendUnavailable, ClipboardUnavailable, InjectionError

HINT = "sudo apt install wl-clipboard ydotool   (or wtype on wlroots/KDE)"
TEXT_TARGETS = ("text/plain;charset=utf-8", "text/plain", "UTF8_STRING", "STRING", "TEXT")
_MAX_SNAP_BYTES = 50_000_000  # 50 MB; snapshots are held in memory per paste operation


class WlClipboard:
    def __init__(self) -> None:
        self.paste = _proc.require("wl-paste", HINT)
        self.copy = _proc.require("wl-copy", HINT)

    def _types(self) -> list[str]:
        rc, data = _proc.out([self.paste, "--list-types"])
        return [t.strip() for t in data.decode(errors="replace").splitlines() if t.strip()] if rc == 0 else []

    def read_text(self) -> str | None:
        types = self._types()
        if not any(t in types for t in TEXT_TARGETS):
            return None
        rc, data = _proc.out([self.paste, "--no-newline", "--type", "text/plain"])
        return data.decode("utf-8", errors="replace") if rc == 0 else None

    def has_content(self) -> bool:
        return bool(self._types())

    def snapshot(self) -> Any:
        target = _proc.best_restore_target(self._types(), TEXT_TARGETS)
        if target is None:
            return None
        rc, data = _proc.out([self.paste, "--no-newline", "--type", target])
        if rc != 0:
            raise ClipboardUnavailable(f"could not read clipboard type {target}")
        if len(data) > _MAX_SNAP_BYTES:
            raise ClipboardUnavailable(f"clipboard payload {len(data) // 1_000_000} MB exceeds limit")
        return (target, data)

    def restore(self, snap: Any) -> None:
        if snap is None:
            rc, err = _proc.run([self.copy, "--clear"])
            if rc != 0:
                raise ClipboardUnavailable(f"wl-copy --clear failed: {err}")
            return
        target, data = snap
        if _proc.feed([self.copy, "--type", target], data) != 0:
            raise ClipboardUnavailable("wl-copy failed to restore clipboard")

    def write_text(self, text: str) -> Any:
        if _proc.feed([self.copy, "--type", "text/plain;charset=utf-8"], text.encode()) != 0:
            raise ClipboardUnavailable("wl-copy failed")
        return text

    def changed_since(self, token: Any) -> bool:
        return self.read_text() != token

    def current_token(self) -> Any:
        # No change counter on X11/Wayland: compare text (also catches "now holds non-text").
        return self.read_text()


# Linux input-event codes for ydotool
_EV = {"ctrl": 29, "shift": 42, "alt": 56, "meta": 125}
_EV_KEYS = {c: code for c, code in zip("qwertyuiop", range(16, 26))}
_EV_KEYS.update({c: code for c, code in zip("asdfghjkl", range(30, 39))})
_EV_KEYS.update({c: code for c, code in zip("zxcvbnm", range(44, 51))})


class WaylandInjector:
    def __init__(self) -> None:
        self.ydotool = shutil.which("ydotool")
        self.wtype = shutil.which("wtype")
        if not (self.ydotool or self.wtype):
            raise BackendUnavailable(f"need ydotool or wtype to send the paste keystroke: {HINT}")

    def send(self, combo: KeyCombo, held_mods: frozenset[str]) -> None:
        mods = [m for m in ("ctrl", "alt", "shift", "meta") if m in combo.modifiers]
        if self.ydotool:
            seq = [f"{_EV[m]}:1" for m in mods] + [f"{_EV_KEYS[combo.key]}:1", f"{_EV_KEYS[combo.key]}:0"] \
                + [f"{_EV[m]}:0" for m in reversed(mods)]
            rc, err = _proc.run([self.ydotool, "key", *seq])
            if rc == 0:
                return
            if not self.wtype:
                raise InjectionError(f"ydotool failed ({err}); is ydotoold running?")
        names = {"ctrl": "ctrl", "alt": "alt", "shift": "shift", "meta": "logo"}
        cmd = [self.wtype]
        for m in mods:
            cmd += ["-M", names[m]]
        cmd += ["-k", combo.key]
        for m in reversed(mods):
            cmd += ["-m", names[m]]
        rc, err = _proc.run(cmd)
        if rc != 0:
            raise InjectionError(f"wtype failed: {err}")


class WaylandAppInfo:
    def frontmost(self) -> str | None:
        return None  # not exposed to apps on Wayland

    def secure_input_active(self) -> bool:
        return False


def make_backend(cfg: Config) -> Backend:
    return Backend(
        name="wayland",
        clipboard=WlClipboard(),
        injector=WaylandInjector(),
        appinfo=WaylandAppInfo(),
        hotkeys=None,
        # The shortcut that launched us is probably still held down; give the user
        # a moment to let go so the synthesized Ctrl+V isn't Ctrl+Super+V.
        min_pre_paste_delay_ms=200,
        notes=["Wayland (experimental): bind desktop shortcuts to `supercopypaste store N` / `paste N`",
               "Wayland: per-app overrides don't apply (the focused app can't be detected)"],
    )
