"""Per-OS locations for config, slot storage, logs and the IPC endpoint.

Every path can be redirected with SUPERCOPYPASTE_HOME (used by the tests and
handy for running a second, throwaway instance).
"""
from __future__ import annotations

import getpass
import hashlib
import os
import sys
from pathlib import Path

_AF_UNIX_MAXLEN = 104  # macOS limit; Linux is 108 — use the stricter bound

APP_DIR_NAME = "SuperCopyPaste"


def _home_override() -> Path | None:
    value = os.environ.get("SUPERCOPYPASTE_HOME")
    return Path(value).expanduser() if value else None


def config_dir() -> Path:
    if (o := _home_override()):
        return o
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP_DIR_NAME
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "supercopypaste"


def data_dir() -> Path:
    if (o := _home_override()):
        return o
    if sys.platform in ("darwin", "win32"):
        return config_dir()
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "supercopypaste"


def config_file() -> Path:
    return config_dir() / "config.toml"


def slots_file() -> Path:
    return data_dir() / "slots.json"


def log_file() -> Path:
    return data_dir() / "events.jsonl"


def ipc_key_file() -> Path:
    return data_dir() / "ipc.key"


def license_file() -> Path:
    return data_dir() / "license.json"


def ipc_address() -> str:
    """Named pipe on Windows, Unix socket elsewhere."""
    if sys.platform == "win32":
        suffix = "-test" if _home_override() else ""
        return rf"\\.\pipe\supercopypaste-{getpass.getuser()}{suffix}"
    path = str(data_dir() / "ipc.sock")
    if len(path.encode()) < _AF_UNIX_MAXLEN:
        return path
    # data_dir path too long for AF_UNIX; fall back to a hash-keyed /tmp socket.
    h = hashlib.sha256(path.encode()).hexdigest()[:10]
    return f"/tmp/scp_{h}.sock"


def ensure_private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform != "win32":
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass
    return path


def write_private_file(path: Path, data: bytes) -> None:
    """Atomic write, readable only by the current user (on POSIX)."""
    ensure_private_dir(path.parent)
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
