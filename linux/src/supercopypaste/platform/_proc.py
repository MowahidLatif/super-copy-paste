"""Small subprocess helpers shared by the Linux backends."""
from __future__ import annotations

import shutil
import subprocess

from .base import BackendUnavailable

TIMEOUT = 2.0


def require(tool: str, install_hint: str) -> str:
    path = shutil.which(tool)
    if not path:
        raise BackendUnavailable(f"`{tool}` not found. Install it: {install_hint}")
    return path


def out(cmd: list[str], timeout: float = TIMEOUT) -> tuple[int, bytes]:
    try:
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=timeout)
        return r.returncode, r.stdout
    except subprocess.TimeoutExpired:
        return 124, b""


def feed(cmd: list[str], data: bytes, timeout: float = TIMEOUT) -> int:
    # stdout/stderr MUST be DEVNULL: xclip / wl-copy fork a child that keeps serving
    # the selection, and an inherited pipe would make us wait for it forever.
    try:
        r = subprocess.run(cmd, input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout)
        return r.returncode
    except subprocess.TimeoutExpired:
        return 124


def run(cmd: list[str], timeout: float = TIMEOUT) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.PIPE, timeout=timeout)
        return r.returncode, r.stderr.decode(errors="replace").strip()
    except subprocess.TimeoutExpired:
        return 124, "timed out"


# Clipboard target selection shared by X11 (xclip) and Wayland (wl-clipboard).
META_TARGETS = {"TARGETS", "TIMESTAMP", "MULTIPLE", "SAVE_TARGETS", "DELETE", "INSERT_SELECTION",
                "INSERT_PROPERTY", "CLIPBOARD_MANAGER"}
IMAGE_PREFS = ("image/png", "image/jpeg", "image/bmp", "image/tiff")


def best_restore_target(targets: list[str], text_targets: tuple[str, ...]) -> str | None:
    """Pick the single MIME type to restore after a paste (PASTE-5 — restore the snapshot).

    Both xclip (X11) and wl-clipboard (Wayland) can only serve ONE format per clipboard
    ownership.  This is an architectural constraint of the external tools, not a bug.
    We therefore prioritise: plain text (what every app asks for first) → image → anything
    else.  A rich clipboard that originally held HTML+text is restored as plain text; the
    original multi-format content remains in the OS clipboard history (the snapshot we
    wrote was tagged transient so managers don't re-record it, but the user's prior entry
    is still there).  Replacing xclip/wl-clipboard with a native X11/Wayland library
    would remove this limitation but is out of scope for v1."""
    for t in text_targets:
        if t in targets:
            return t
    for t in IMAGE_PREFS:
        if t in targets:
            return t
    for t in targets:
        if t not in META_TARGETS and not t.startswith("x-special/") and t.strip():
            return t
    return None
