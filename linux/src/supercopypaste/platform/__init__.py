"""Backend selection."""
from __future__ import annotations

import os
import sys

from ..config import Config
from .base import Backend, BackendUnavailable


def detect_linux_session(cfg: Config | None = None) -> str:
    choice = cfg.linux_backend if cfg else "auto"
    if choice != "auto":
        return choice
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
        return "wayland"
    return "x11"


def get_backend(cfg: Config, name: str | None = None) -> Backend:
    """name overrides auto-detection: macos | windows | x11 | wayland | fake"""
    name = name or os.environ.get("SUPERCOPYPASTE_BACKEND")
    if not name:
        if sys.platform == "darwin":
            name = "macos"
        elif sys.platform == "win32":
            name = "windows"
        elif sys.platform.startswith("linux"):
            name = detect_linux_session(cfg)
        else:
            raise BackendUnavailable(f"unsupported platform {sys.platform}")

    if name == "fake":
        from .fake import make_backend
    elif name == "macos":
        from .macos import make_backend
    elif name == "windows":
        from .windows import make_backend
    elif name == "x11":
        from .linux_x11 import make_backend
    elif name == "wayland":
        from .linux_wayland import make_backend
    else:
        raise BackendUnavailable(f"unknown backend {name!r}")
    return make_backend(cfg)
