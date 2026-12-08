"""System tray / menu-bar icon (MENU-1, MENU-2, MENU-3).

Linux and Windows only: on macOS the CFRunLoop event tap occupies the main
thread, making it unsafe to run a second NSApplication run loop on a background
thread.  On macOS we log an informational message and skip the tray entirely —
the native Swift edition handles the macOS menu-bar item.

``pystray`` is an optional dependency ([gui] extra).  If it is not installed, or
no display is available (headless CI / SSH), the tray is silently disabled.
"""
from __future__ import annotations

import logging
import sys
import threading
import webbrowser
from typing import Callable

logger = logging.getLogger(__name__)

# Placeholder URL — replace with real checkout URL when the license server exists.
_BUY_URL = "https://supercopypaste.app/buy"


def _make_icon():
    """Return a minimal 16×16 PIL Image for the tray icon (blue square placeholder)."""
    try:
        from PIL import Image
        img = Image.new("RGB", (16, 16), color=(0, 112, 224))
        return img
    except Exception:
        return None


class TrayController:
    """Thin tray wrapper.  All slot operations are delegated to the coordinator.

    ``paused`` is a threading.Event: *set* = slot hotkeys suspended,
    *clear* (default) = running.  Normal OS Ctrl+C / ⌘C / Ctrl+V / ⌘V are
    never registered by SuperCopyPaste and are unaffected in all cases.
    """

    def __init__(self, coord, slots, stop_event: threading.Event,
                 open_panel_fn: Callable[[], None]):
        self._coord = coord
        self._slots = slots
        self._stop = stop_event
        self._open_panel = open_panel_fn
        self.paused = threading.Event()   # set = paused

    # ------------------------------------------------------------------ public

    def run(self) -> None:
        """Block until the stop event fires.  Call on a daemon thread."""
        if sys.platform == "darwin":
            logger.info("tray not supported on macOS Python edition — deferred to native Swift")
            return
        try:
            import pystray  # noqa: F401
        except ImportError:
            logger.warning("pystray not installed — tray icon disabled (pip install pystray)")
            return
        self._run_pystray()

    # ----------------------------------------------------------------- private

    def _paste_slot(self, slot: int) -> Callable:
        from .engine import Job

        def _do(icon, item):  # pystray callback signature
            self._coord.run(Job("paste", slot, "hotkey"))
        return _do

    def _build_menu(self):
        import pystray

        slot_items = []
        for i in range(10):
            s = self._slots.get(i)
            if s is None:
                label = f"Slot {i}  (empty)"
            else:
                preview = s.text[:30].replace("\n", "↵")
                if len(s.text) > 30:
                    preview += "…"
                label = f"Slot {i}  {preview}"
            slot_items.append(pystray.MenuItem(label, self._paste_slot(i)))

        def _toggle_pause(icon, item):
            if self.paused.is_set():
                self.paused.clear()
            else:
                self.paused.set()

        def _pause_label(item):
            return "Resume Hotkeys" if self.paused.is_set() else "Pause Hotkeys"

        return pystray.Menu(
            *slot_items,
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Open SuperCopyPaste…", lambda icon, item: self._open_panel()),
            pystray.MenuItem(_pause_label, _toggle_pause),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Buy / License…", lambda icon, item: webbrowser.open(_BUY_URL)),
            pystray.MenuItem("Quit", self._quit),
        )

    def _quit(self, icon, item) -> None:
        self._stop.set()
        icon.stop()

    def _run_pystray(self) -> None:
        import pystray

        image = _make_icon()
        if image is None:
            logger.warning("tray icon: PIL/Pillow not installed — icon will be blank")

        icon = pystray.Icon(
            "supercopypaste",
            image or _make_fallback_icon(),
            "SuperCopyPaste",
            menu=self._build_menu(),
        )
        # pystray rebuilds the menu on each click (dynamic labels).
        icon.run(setup=lambda _icon: None)


def _make_fallback_icon():
    """Absolute fallback when Pillow is missing: a tiny 1×1 black PNG decoded inline."""
    import io
    _TINY_PNG = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00"
        b"\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    try:
        from PIL import Image
        return Image.open(io.BytesIO(_TINY_PNG))
    except Exception:
        return None
