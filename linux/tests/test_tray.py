"""Unit tests for TrayController pause gate (MENU-2).

These tests do not require pystray to be installed: they exercise the pause
logic directly without spinning up a real tray icon.
"""
import threading
from unittest.mock import MagicMock, call

import pytest

from supercopypaste.tray import TrayController


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_tray():
    coord = MagicMock()
    slots = MagicMock()
    slots.get.return_value = None  # all slots empty
    stop = threading.Event()
    tray = TrayController(coord, slots, stop, open_panel_fn=MagicMock())
    return tray, coord, stop


def _make_hotkey_cb(tray, coordinator):
    """Reproduce the same lambda that cli.py builds around the coordinator."""
    def _hotkey_cb(action, slot, mods):
        if tray.paused.is_set():
            return
        coordinator(action, slot, mods)
    return _hotkey_cb


# ---------------------------------------------------------------------------
# Pause gate
# ---------------------------------------------------------------------------

def test_hotkey_cb_calls_coordinator_when_not_paused():
    tray, coord, _ = _make_tray()
    cb = _make_hotkey_cb(tray, coord)
    cb("store", 1, frozenset())
    coord.assert_called_once_with("store", 1, frozenset())


def test_hotkey_cb_suppressed_when_paused():
    tray, coord, _ = _make_tray()
    tray.paused.set()
    cb = _make_hotkey_cb(tray, coord)
    cb("paste", 3, frozenset())
    coord.assert_not_called()


def test_hotkey_cb_resumes_after_unpause():
    tray, coord, _ = _make_tray()
    cb = _make_hotkey_cb(tray, coord)

    tray.paused.set()
    cb("paste", 1, frozenset())
    coord.assert_not_called()

    tray.paused.clear()
    cb("paste", 2, frozenset())
    coord.assert_called_once_with("paste", 2, frozenset())


def test_pause_does_not_affect_non_slot_os_shortcuts():
    """Normal OS Ctrl+C / ⌘C / Ctrl+V / ⌘V are never routed through the
    hotkey callback at all — they go straight to the OS.  This test asserts
    that the callback only guards the actions it receives, never injects extra
    blocks for OS-level shortcuts."""
    tray, coord, _ = _make_tray()
    tray.paused.set()
    cb = _make_hotkey_cb(tray, coord)

    # Store and paste are blocked while paused.
    cb("store", 0, frozenset())
    cb("paste", 0, frozenset())
    coord.assert_not_called()

    # Clearing the pause flag restores dispatch.
    tray.paused.clear()
    cb("store", 0, frozenset())
    coord.assert_called_once()


# ---------------------------------------------------------------------------
# TrayController.run() on macOS is a no-op
# ---------------------------------------------------------------------------

def test_tray_run_skips_on_macos(monkeypatch):
    import sys
    monkeypatch.setattr(sys, "platform", "darwin")
    tray, _, _ = _make_tray()
    tray.run()  # must return immediately without raising


# ---------------------------------------------------------------------------
# TrayController.run() warns and returns when pystray is missing
# ---------------------------------------------------------------------------

def test_tray_run_warns_when_pystray_missing(monkeypatch, caplog):
    import sys
    import builtins
    monkeypatch.setattr(sys, "platform", "linux")
    real_import = builtins.__import__

    def _mock_import(name, *args, **kwargs):
        if name == "pystray":
            raise ImportError("No module named 'pystray'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _mock_import)
    tray, _, _ = _make_tray()
    import logging
    with caplog.at_level(logging.WARNING, logger="supercopypaste.tray"):
        tray.run()
    assert "pystray" in caplog.text.lower()
