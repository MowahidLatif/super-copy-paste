"""Local IPC so the CLI (`supercopypaste paste 3`) can drive the running daemon.

Unix socket (macOS/Linux) or named pipe (Windows), authenticated with a random
key stored in a user-only file. Messages are JSON (never pickle).
"""
from __future__ import annotations

import json
import os
import secrets
import sys
import threading
from multiprocessing.connection import Client, Listener
from multiprocessing import AuthenticationError
from typing import Callable

from . import paths

FAMILY = "AF_PIPE" if sys.platform == "win32" else "AF_UNIX"
MAX_MSG = 1 << 20  # 1 MiB — slots hold text, not blobs

_MAX_HANDLER_THREADS = 16  # cap concurrent IPC handler threads


class DaemonNotRunning(RuntimeError):
    pass


class AlreadyRunning(RuntimeError):
    pass


_key_cache: bytes | None = None  # cached after first successful read


def _load_key(create: bool) -> bytes | None:
    global _key_cache
    if _key_cache is not None and not create:
        return _key_cache
    kf = paths.ipc_key_file()
    if kf.exists():
        _key_cache = bytes.fromhex(kf.read_text().strip())
        return _key_cache
    if not create:
        return None
    key = secrets.token_bytes(32)
    paths.write_private_file(kf, key.hex().encode())
    _key_cache = key
    return key


def request(cmd: str, timeout_hint: float = 5.0, **params) -> dict:
    key = _load_key(create=False)
    if key is None:
        raise DaemonNotRunning("no daemon key found")
    try:
        conn = Client(paths.ipc_address(), family=FAMILY, authkey=key)
    except (FileNotFoundError, ConnectionRefusedError, OSError) as e:
        raise DaemonNotRunning(str(e)) from e
    except AuthenticationError as e:
        raise DaemonNotRunning(f"daemon rejected our key: {e}") from e
    with conn:
        conn.send_bytes(json.dumps({"cmd": cmd, **params}).encode())
        if not conn.poll(timeout_hint + 2.0):
            raise TimeoutError(f"daemon did not answer {cmd!r}")
        return json.loads(conn.recv_bytes(MAX_MSG).decode())


def daemon_running() -> bool:
    try:
        return bool(request("ping", timeout_hint=0.5).get("ok"))
    except Exception:
        return False


class IPCServer:
    def __init__(self, handler: Callable[[dict], dict]):
        self.handler = handler
        if daemon_running():
            raise AlreadyRunning("SuperCopyPaste is already running (try `supercopypaste status`)")
        addr = paths.ipc_address()
        if FAMILY == "AF_UNIX":
            paths.ensure_private_dir(paths.data_dir())
            if os.path.exists(addr):
                try:
                    os.unlink(addr)  # stale socket from a crashed run (we checked nobody answers)
                except FileNotFoundError:
                    pass  # another instance removed it in the same instant
        key = _load_key(create=True)
        try:
            self._listener = Listener(addr, family=FAMILY, authkey=key)
        except OSError as e:
            raise AlreadyRunning(f"failed to bind IPC socket (another instance starting?): {e}") from e
        if FAMILY == "AF_UNIX":
            os.chmod(addr, 0o600)
        self._closed = threading.Event()
        self._sem = threading.BoundedSemaphore(_MAX_HANDLER_THREADS)
        self._thread = threading.Thread(target=self._serve, name="scp-ipc", daemon=True)

    def start(self) -> "IPCServer":
        self._thread.start()
        return self

    def _serve(self) -> None:
        while not self._closed.is_set():
            try:
                conn = self._listener.accept()
            except AuthenticationError:
                continue
            except OSError:
                if self._closed.is_set():
                    return
                import time as _time
                _time.sleep(0.05)
                continue
            if not self._sem.acquire(blocking=False):
                # All handler slots busy; reject immediately so the client gets a fast error.
                try:
                    conn.send_bytes(json.dumps({"ok": False, "error": "server busy"}).encode())
                except OSError:
                    pass
                conn.close()
                continue
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn) -> None:
        try:
            with conn:
                try:
                    req = json.loads(conn.recv_bytes(MAX_MSG).decode())
                    resp = self.handler(req)
                except (OSError, json.JSONDecodeError) as e:
                    resp = {"ok": False, "error": repr(e)}
                except Exception as e:
                    resp = {"ok": False, "error": repr(e)}
                try:
                    conn.send_bytes(json.dumps(resp).encode())
                except OSError as _send_err:
                    # client disconnected before we could respond
                    print(f"[scp-ipc] response send failed: {_send_err!r}", file=sys.stderr)
        finally:
            self._sem.release()

    def close(self) -> None:
        self._closed.set()
        try:
            self._listener.close()
        except OSError:
            pass
        if FAMILY == "AF_UNIX":
            try:
                os.unlink(paths.ipc_address())
            except OSError:
                pass
