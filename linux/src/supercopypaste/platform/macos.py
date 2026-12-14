"""macOS backend (PyObjC).

* Hotkeys: a Quartz event tap on the main thread's run loop. Matching ⌃⌥N / ⌃⌘N
  key-downs (and their key-ups) are swallowed so the focused app never sees them.
* Clipboard: NSPasteboard. Snapshots keep EVERY item and type (rich text, images,
  files...), so restore is lossless. Our temporary write is tagged
  org.nspasteboard.TransientType so clipboard managers (Maccy, Raycast, Alfred,
  Paste...) don't record slot content.
* Paste: CGEvent ⌘V with explicit flags, so the still-held ⌃ doesn't leak in.
* Needs Accessibility permission (System Settings → Privacy & Security →
  Accessibility) for the app that runs us: Terminal/iTerm/VS Code during
  development, or the bundled .app once packaged.
"""
from __future__ import annotations

import ctypes
import threading
from typing import Any

from ..config import Config, KeyCombo
from .base import (Backend, BackendUnavailable, ClipboardUnavailable, HotkeyError, InjectionError,
                   PermissionMissing)

try:
    import objc
    import AppKit
    import Quartz
    from ApplicationServices import AXIsProcessTrusted, AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
except ImportError as e:  # pragma: no cover - only on macOS
    raise BackendUnavailable(
        "PyObjC is missing. Run: pip install pyobjc-framework-Cocoa pyobjc-framework-Quartz "
        "pyobjc-framework-ApplicationServices"
    ) from e

TRANSIENT_TYPE = "org.nspasteboard.TransientType"

# ANSI virtual keycodes
DIGIT_KEYCODES = {29: 0, 18: 1, 19: 2, 20: 3, 21: 4, 23: 5, 22: 6, 26: 7, 28: 8, 25: 9}
LETTER_KEYCODES = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11,
    "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "o": 31, "u": 32, "i": 34, "p": 35,
    "l": 37, "j": 38, "k": 40, "n": 45, "m": 46,
}
FLAGS = {
    "ctrl": Quartz.kCGEventFlagMaskControl,
    "alt": Quartz.kCGEventFlagMaskAlternate,
    "shift": Quartz.kCGEventFlagMaskShift,
    "meta": Quartz.kCGEventFlagMaskCommand,
}
# Device-dependent "left key" bits; some apps check these as well.
DEVICE_BITS = {"ctrl": 0x01, "shift": 0x02, "alt": 0x20, "meta": 0x08}


def _mods_from_flags(flags: int) -> frozenset[str]:
    return frozenset(m for m, bit in FLAGS.items() if flags & bit)


def accessibility_trusted(prompt: bool = False) -> bool:
    if prompt:
        return bool(AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True}))
    return bool(AXIsProcessTrusted())


PERMISSION_HELP = (
    "Accessibility permission is required. Open System Settings → Privacy & Security → "
    "Accessibility and enable the app running SuperCopyPaste (Terminal, iTerm, VS Code, or "
    "SuperCopyPaste.app), then restart it."
)


class MacClipboard:
    def __init__(self) -> None:
        self.pb = AppKit.NSPasteboard.generalPasteboard()

    def read_text(self) -> str | None:
        with objc.autorelease_pool():
            s = self.pb.stringForType_(AppKit.NSPasteboardTypeString)
            return str(s) if s is not None else None

    def has_content(self) -> bool:
        with objc.autorelease_pool():
            items = self.pb.pasteboardItems()
            return bool(items) and len(items) > 0

    def snapshot(self) -> Any:
        with objc.autorelease_pool():
            out: list[list[tuple[str, bytes]]] = []
            for item in self.pb.pasteboardItems() or []:
                entry = []
                for t in item.types():
                    data = item.dataForType_(t)
                    if data is not None:
                        entry.append((str(t), bytes(data)))
                if entry:
                    out.append(entry)
            return out

    def _write_items(self, items: list[list[tuple[str, bytes]]]) -> None:
        objs = []
        for entry in items:
            item = AppKit.NSPasteboardItem.alloc().init()
            for t, data in entry:
                item.setData_forType_(AppKit.NSData.dataWithBytes_length_(data, len(data)), t)
            item.setData_forType_(AppKit.NSData.data(), TRANSIENT_TYPE)
            objs.append(item)
        if objs and not self.pb.writeObjects_(objs):
            raise ClipboardUnavailable("NSPasteboard rejected the write")

    def restore(self, snap: Any) -> None:
        with objc.autorelease_pool():
            self.pb.clearContents()
            self._write_items(snap or [])

    def write_text(self, text: str) -> Any:
        with objc.autorelease_pool():
            self.pb.clearContents()
            item = AppKit.NSPasteboardItem.alloc().init()
            item.setString_forType_(text, AppKit.NSPasteboardTypeString)
            item.setData_forType_(AppKit.NSData.data(), TRANSIENT_TYPE)
            if not self.pb.writeObjects_([item]):
                raise ClipboardUnavailable("NSPasteboard rejected the write")
            return self.pb.changeCount()

    def changed_since(self, token: Any) -> bool:
        return self.pb.changeCount() != token

    def current_token(self) -> Any:
        return self.pb.changeCount()


class MacInjector:
    def send(self, combo: KeyCombo, held_mods: frozenset[str]) -> None:
        if not accessibility_trusted():
            raise InjectionError("permission missing: " + PERMISSION_HELP)
        kc = LETTER_KEYCODES.get(combo.key)
        if kc is None:
            raise InjectionError(f"no keycode for {combo.key!r}")
        flags = 0
        for m in combo.modifiers:
            flags |= FLAGS[m] | DEVICE_BITS[m]
        with objc.autorelease_pool():
            # kCGEventSourceStatePrivate gives the synthesized event a fresh modifier
            # bitmask with no inherited state from physically held keys (PASTE-5).
            # Previously used kCGEventSourceStateCombinedSessionState which could
            # allow a held Ctrl to bleed into the synthesized ⌘V (arriving as ⌃⌘V).
            src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStatePrivate)
            # Create both events before sending either so key-up is guaranteed even
            # if something raises after key-down (stuck-key prevention).
            e_dn = Quartz.CGEventCreateKeyboardEvent(src, kc, True)
            Quartz.CGEventSetFlags(e_dn, flags)  # replaces, not merges
            e_up = Quartz.CGEventCreateKeyboardEvent(src, kc, False)
            Quartz.CGEventSetFlags(e_up, flags)
            Quartz.CGEventPost(Quartz.kCGSessionEventTap, e_dn)
            try:
                pass  # reserved: future work between key-down and key-up goes here
            finally:
                Quartz.CGEventPost(Quartz.kCGSessionEventTap, e_up)


class MacAppInfo:
    def __init__(self) -> None:
        self._carbon = None
        try:
            self._carbon = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/Carbon.framework/Carbon")
            self._carbon.IsSecureEventInputEnabled.restype = ctypes.c_bool
        except OSError:
            pass

    def frontmost(self) -> str | None:
        with objc.autorelease_pool():
            # The window list is always current, even without an NSApplication run loop.
            pid = None
            info = Quartz.CGWindowListCopyWindowInfo(
                Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
                Quartz.kCGNullWindowID) or []
            for w in info:
                if w.get(Quartz.kCGWindowLayer, 1) == 0:
                    pid = w.get(Quartz.kCGWindowOwnerPID)
                    break
            app = (AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid) if pid
                   else AppKit.NSWorkspace.sharedWorkspace().frontmostApplication())
            if app is None:
                return None
            ident = app.bundleIdentifier() or app.localizedName()
            return str(ident).lower() if ident else None

    def secure_input_active(self) -> bool:
        return bool(self._carbon and self._carbon.IsSecureEventInputEnabled())


class MacHotkeys:
    def run(self, bindings, on_hotkey, stop: threading.Event, on_ready) -> None:
        if not accessibility_trusted(prompt=True):
            raise PermissionMissing(PERMISSION_HELP)

        action_by_mods = {mods: action for action, mods in bindings.items()}
        swallowed_up: set[int] = set()
        state: dict[str, Any] = {}

        def callback(proxy, etype, event, refcon):
            try:
                return handle(etype, event)
            except Exception as e:  # never let an exception kill keyboard input
                print(f"[supercopypaste] event tap error: {e!r}")
                return event

        def handle(etype, event):
            if etype in (Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput):
                Quartz.CGEventTapEnable(state["tap"], True)  # macOS turned us off; turn back on
                return event
            keycode = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
            if etype == Quartz.kCGEventKeyUp:
                if keycode in swallowed_up:
                    swallowed_up.discard(keycode)
                    return None
                return event
            digit = DIGIT_KEYCODES.get(keycode)
            if digit is None:
                return event
            mods = _mods_from_flags(Quartz.CGEventGetFlags(event))
            action = action_by_mods.get(mods)
            if action is None:
                return event
            swallowed_up.add(keycode)
            if not Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventAutorepeat):
                on_hotkey(action, digit, mods)  # only enqueues; must stay fast
            return None  # swallow

        mask = Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown) | Quartz.CGEventMaskBit(Quartz.kCGEventKeyUp)
        tap = Quartz.CGEventTapCreate(Quartz.kCGSessionEventTap, Quartz.kCGHeadInsertEventTap,
                                      Quartz.kCGEventTapOptionDefault, mask, callback, None)
        if tap is None:
            raise PermissionMissing("could not create the keyboard event tap. " + PERMISSION_HELP)
        state["tap"] = tap
        source = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
        loop = Quartz.CFRunLoopGetCurrent()
        Quartz.CFRunLoopAddSource(loop, source, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(tap, True)
        on_ready([])
        try:
            while not stop.is_set():
                # Short slices so Ctrl+C / `supercopypaste stop` are noticed.
                Quartz.CFRunLoopRunInMode(Quartz.kCFRunLoopDefaultMode, 0.25, False)
        finally:
            Quartz.CGEventTapEnable(tap, False)
            Quartz.CFRunLoopRemoveSource(loop, source, Quartz.kCFRunLoopCommonModes)


class _MacBackend(Backend):
    def check_permissions(self) -> list[str]:
        return [] if accessibility_trusted() else [PERMISSION_HELP]


def make_backend(cfg: Config) -> Backend:
    if threading.current_thread() is not threading.main_thread():
        raise HotkeyError("the macOS backend must be created on the main thread")
    return _MacBackend(
        name="macos",
        clipboard=MacClipboard(),
        injector=MacInjector(),
        appinfo=MacAppInfo(),
        hotkeys=MacHotkeys(),
        notes=[] if accessibility_trusted() else ["Accessibility permission not granted yet"],
    )
