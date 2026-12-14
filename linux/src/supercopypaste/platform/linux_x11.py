"""Linux / X11 backend.

* Hotkeys: XGrabKey on the root window via python-xlib (keys are consumed, the
  focused app never sees them). Grabbed for every NumLock/CapsLock combination.
* Clipboard: xclip.  Paste: `xdotool key --clearmodifiers`.
* Known limit: xclip can re-offer only one format, so after a slot paste a rich
  clipboard (e.g. HTML + text from a browser) is restored as plain text, or as
  the image if it was image-only.
"""
from __future__ import annotations

import select
import threading
import time
from typing import Any

from ..config import Config, KeyCombo
from . import _proc
from .base import Backend, BackendUnavailable, ClipboardUnavailable, HotkeyError, InjectionError

APT_HINT = "sudo apt install xclip xdotool   (Fedora: sudo dnf install xclip xdotool)"
TEXT_TARGETS = ("UTF8_STRING", "text/plain;charset=utf-8", "STRING", "TEXT", "text/plain")
_MAX_SNAP_BYTES = 50_000_000  # 50 MB; snapshots are held in memory per paste operation


class XclipClipboard:
    def __init__(self) -> None:
        self.xclip = _proc.require("xclip", APT_HINT)
        # Lightweight X11 display for change-detection only (no clipboard data transfer).
        try:
            from Xlib import display as _xdisp, Xatom as _Xatom
            self._disp = _xdisp.Display()
            self._clipboard_atom = self._disp.intern_atom("CLIPBOARD")
        except Exception:
            self._disp = None
            self._clipboard_atom = None

    def _cmd(self, *args: str) -> list[str]:
        return [self.xclip, "-selection", "clipboard", *args]

    def _targets(self) -> list[str]:
        rc, data = _proc.out(self._cmd("-o", "-t", "TARGETS"))
        if rc != 0:
            return []
        return [t for t in data.decode(errors="replace").split()[:200] if t]

    def read_text(self) -> str | None:
        targets = self._targets()
        if not any(t in targets for t in TEXT_TARGETS):
            return None
        rc, data = _proc.out(self._cmd("-o", "-t", "UTF8_STRING"))
        if rc != 0:
            rc, data = _proc.out(self._cmd("-o"))
            if rc != 0:
                return None
        return data.decode("utf-8", errors="replace")

    def has_content(self) -> bool:
        return bool(self._targets())

    def snapshot(self) -> Any:
        targets = self._targets()
        target = _proc.best_restore_target(targets, TEXT_TARGETS)
        if target is None:
            return None  # clipboard was empty
        if target in TEXT_TARGETS:
            target = "UTF8_STRING"
        rc, data = _proc.out(self._cmd("-o", "-t", target))
        if rc != 0:
            raise ClipboardUnavailable(f"could not read clipboard target {target}")
        if len(data) > _MAX_SNAP_BYTES:
            raise ClipboardUnavailable(f"clipboard payload {len(data) // 1_000_000} MB exceeds limit")
        return (target, data)

    def restore(self, snap: Any) -> None:
        if snap is None:
            if _proc.feed(self._cmd("-i"), b"") != 0:
                raise ClipboardUnavailable("xclip failed to clear clipboard")
            return
        target, data = snap
        if _proc.feed(self._cmd("-t", target, "-i"), data) != 0:
            raise ClipboardUnavailable("xclip failed to restore clipboard")

    def write_text(self, text: str) -> Any:
        if _proc.feed(self._cmd("-t", "UTF8_STRING", "-i"), text.encode("utf-8")) != 0:
            raise ClipboardUnavailable("xclip failed to write clipboard")
        return text

    def _owner_id(self) -> int | None:
        """Return the CLIPBOARD selection owner window ID, or None on error.
        Uses one X11 round-trip (~0 ms) instead of one or two xclip subprocesses."""
        if self._disp is None:
            return None
        try:
            owner = self._disp.get_selection_owner(self._clipboard_atom)
            return owner.id if owner else 0
        except Exception:
            return None

    def changed_since(self, token: Any) -> bool:
        if isinstance(token, int):
            # Fast path: compare selection-owner IDs (no subprocess).
            current = self._owner_id()
            if current is not None:
                return current != token
        return self.read_text() != token

    def current_token(self) -> Any:
        # Prefer the lightweight owner-ID token; fall back to text comparison when
        # python-xlib is unavailable (also catches "now holds non-text" reliably).
        oid = self._owner_id()
        if oid is not None:
            return oid
        return self.read_text()


_XDO_MODS = {"ctrl": "ctrl", "alt": "alt", "shift": "shift", "meta": "super"}


class XdotoolInjector:
    def __init__(self) -> None:
        self.xdotool = _proc.require("xdotool", APT_HINT)

    def send(self, combo: KeyCombo, held_mods: frozenset[str]) -> None:
        keys = "+".join([_XDO_MODS[m] for m in ("ctrl", "alt", "shift", "meta") if m in combo.modifiers]
                        + [combo.key])
        # --clearmodifiers temporarily releases the still-held hotkey modifiers
        rc, err = _proc.run([self.xdotool, "key", "--clearmodifiers", keys])
        if rc != 0:
            raise InjectionError(f"xdotool failed: {err or rc}")


class X11AppInfo:
    """Uses its own X connection (python-xlib connections must not be shared across threads)."""

    def __init__(self) -> None:
        self._local = threading.local()

    def _display(self):
        d = getattr(self._local, "d", None)
        if d is None:
            from Xlib import display
            d = self._local.d = display.Display()
        return d

    def frontmost(self) -> str | None:
        d = self._display()
        root = d.screen().root
        atom = d.intern_atom("_NET_ACTIVE_WINDOW")
        prop = root.get_full_property(atom, 0)
        if not prop or not prop.value or not prop.value[0]:
            return None
        win = d.create_resource_object("window", prop.value[0])
        try:
            cls = win.get_wm_class()
        except Exception:
            cls = None
        if cls:
            return (cls[0] or cls[1]).lower()
        return None

    def secure_input_active(self) -> bool:
        return False  # X11 has no equivalent of macOS Secure Input


class X11Hotkeys:
    def __init__(self) -> None:
        try:
            from Xlib import X  # noqa: F401
        except ImportError as e:
            raise BackendUnavailable("python-xlib missing: pip install python-xlib") from e

    def run(self, bindings, on_hotkey, stop: threading.Event, on_ready) -> None:
        from Xlib import X, XK, display, error

        try:
            d = display.Display()
        except Exception as e:
            raise HotkeyError(f"cannot open X display ($DISPLAY not set?): {e}") from e
        root = d.screen().root
        modmask = {"ctrl": X.ControlMask, "alt": X.Mod1Mask, "shift": X.ShiftMask, "meta": X.Mod4Mask}
        relevant = X.ControlMask | X.Mod1Mask | X.ShiftMask | X.Mod4Mask
        lock_variants = (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask)  # CapsLock / NumLock

        digit_by_keycode: dict[int, int] = {}
        for digit in range(10):
            kc = d.keysym_to_keycode(XK.string_to_keysym(str(digit)))
            if kc:
                digit_by_keycode[kc] = digit

        action_by_mask: dict[int, str] = {}
        warnings: list[str] = []
        for action, mods in bindings.items():
            mask = 0
            for m in mods:
                mask |= modmask[m]
            action_by_mask[mask] = action
            catch = error.CatchError(error.BadAccess)
            for kc in digit_by_keycode:
                for extra in lock_variants:
                    root.grab_key(kc, mask | extra, True, X.GrabModeAsync, X.GrabModeAsync, onerror=catch)
            d.sync()
            if catch.get_error():
                warnings.append(f"some {action} hotkeys are already taken by another program "
                                f"(change [hotkeys].{action} in the config)")

        on_ready(warnings)
        last: dict[tuple[str, int], float] = {}
        try:
            while not stop.is_set():
                r, _, _ = select.select([d.fileno()], [], [], 0.1)
                while d.pending_events():
                    e = d.next_event()
                    if e.type != X.KeyPress:
                        continue
                    digit = digit_by_keycode.get(e.detail)
                    action = action_by_mask.get(e.state & relevant)
                    # Release the automatic keyboard grab right away, otherwise our
                    # synthesized Ctrl+V would be delivered to us instead of the app.
                    d.ungrab_keyboard(X.CurrentTime)
                    d.flush()
                    if digit is None or action is None:
                        continue
                    now = time.monotonic()
                    if now - last.get((action, digit), 0) < 0.3:  # X11 autorepeat
                        continue
                    last[(action, digit)] = now
                    on_hotkey(action, digit, bindings[action])
        finally:
            for kc in digit_by_keycode:
                for mask in action_by_mask:
                    for extra in lock_variants:
                        root.ungrab_key(kc, mask | extra)
            d.close()


def make_backend(cfg: Config) -> Backend:
    try:
        import Xlib  # noqa: F401
    except ImportError as e:
        raise BackendUnavailable("python-xlib missing: pip install python-xlib") from e
    return Backend(
        name="x11",
        clipboard=XclipClipboard(),
        injector=XdotoolInjector(),
        appinfo=X11AppInfo(),
        hotkeys=X11Hotkeys(),
        notes=["X11: rich clipboard content is restored as plain text (or image) after a slot paste"],
    )
