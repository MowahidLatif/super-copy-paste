"""The control panel: a native desktop window (its own process).

It uses the operating system's built-in web view through pywebview: WebKit on macOS,
Edge WebView2 on Windows, WebKitGTK or Qt on Linux. It is not a browser and opens no
network port. The page talks to the running SuperCopyPaste engine over the same private
local channel the command line uses; slots, history and launch values live in files on
this computer.

Why a separate process: on macOS both the keyboard hook and any window must own the main
thread, so the engine and the window can't share a process.
"""
from __future__ import annotations

import os
import subprocess
import sys
from importlib import resources

from . import ipc

WINDOW_TITLE = "SuperCopyPaste"


def _daemon_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "run", "--background"]
    return [sys.executable, "-m", "supercopypaste", "run", "--background"]


def panel_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "panel"]
    return [sys.executable, "-m", "supercopypaste", "panel"]


def spawn_detached(cmd: list[str]) -> None:
    kwargs: dict = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if sys.platform == "win32":
        kwargs["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED | NEW_GROUP | NO_WINDOW
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(cmd, **kwargs)


class Bridge:
    """Exposed to the page as window.pywebview.api.* (each call runs on a worker thread)."""

    def call(self, method: str, args: dict | None = None) -> dict:
        try:
            r = ipc.request("panel", method=method, args=args or {})
        except ipc.DaemonNotRunning:
            return {"error": "SuperCopyPaste isn't running", "code": "not_running"}
        except Exception as e:  # timeouts, unexpected replies
            return {"error": str(e), "code": "ipc_error"}
        return r if isinstance(r, dict) else {"error": "bad reply", "code": "ipc_error"}

    def start_daemon(self) -> dict:
        if ipc.daemon_running():
            return {"ok": True}
        try:
            spawn_detached(_daemon_command())
            return {"ok": True}
        except OSError as e:
            return {"error": f"could not start: {e}", "code": "spawn_failed"}


def page_html() -> str:
    return resources.files("supercopypaste").joinpath("ui/index.html").read_text(encoding="utf-8")


def run_window() -> int:
    try:
        import webview
    except ImportError:
        print("The control panel needs pywebview:\n"
              "  pip install pywebview\n"
              "Linux also needs a web view: either\n"
              "  sudo apt install python3-gi gir1.2-webkit2-4.1   (system Python / venv with --system-site-packages)\n"
              "or\n"
              "  pip install \"pywebview[qt]\"", file=sys.stderr)
        return 1
    if sys.platform.startswith("linux"):
        try:  # name the window "supercopypaste" instead of "__main__.py" (WM_CLASS)
            from gi.repository import GLib
            GLib.set_prgname("supercopypaste")
        except Exception:
            pass
    webview.create_window(WINDOW_TITLE, html=page_html(), js_api=Bridge(),
                          width=1180, height=860, min_size=(640, 480), background_color="#f4f2ee",
                          text_select=True)
    webview.start(debug=bool(os.environ.get("SUPERCOPYPASTE_PANEL_DEBUG")))
    return 0
