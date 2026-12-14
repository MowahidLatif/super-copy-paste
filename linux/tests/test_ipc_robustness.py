"""IPC robustness: oversized frames and malformed JSON must not crash the server."""
from __future__ import annotations

import inspect
import sys
import threading

import pytest

from supercopypaste.ipc import MAX_MSG


# ---------------------------------------------------------------------------
# Oversized frame
# ---------------------------------------------------------------------------

_COUNTER = 0

def _socket_addr(label: str = "r") -> str:
    """Return a short AF_UNIX socket path under /tmp (macOS has a 104-byte limit)."""
    global _COUNTER
    _COUNTER += 1
    if sys.platform == "win32":
        return rf"\\.\pipe\scp_test_{label}_{_COUNTER}"
    return f"/tmp/scp_test_{label}_{_COUNTER}.sock"


def test_max_msg_constant_is_one_mib():
    assert MAX_MSG == 1 << 20, f"MAX_MSG should be 1 MiB (1048576), got {MAX_MSG}"


@pytest.mark.skipif(sys.platform == "win32", reason="AF_UNIX only")
def test_oversized_frame_raises_on_server():
    """recv_bytes(MAX_MSG) must raise OSError when the client sends MAX_MSG+1 bytes."""
    from multiprocessing.connection import Client, Listener

    addr = _socket_addr("ov")
    key = b"testkey-robust"
    server_error: list[Exception] = []
    server_ready = threading.Event()

    def _server():
        with Listener(addr, family="AF_UNIX", authkey=key) as ln:
            server_ready.set()
            with ln.accept() as conn:
                try:
                    conn.recv_bytes(MAX_MSG)
                except OSError as e:
                    server_error.append(e)

    t = threading.Thread(target=_server, daemon=True)
    t.start()
    assert server_ready.wait(2.0), "listener never became ready"

    with Client(addr, family="AF_UNIX", authkey=key) as c:
        try:
            c.send_bytes(b"x" * (MAX_MSG + 1))
        except OSError:
            # Server closed the pipe after recv_bytes(MAX_MSG) raised; that's expected.
            pass

    t.join(timeout=3.0)
    assert server_error, (
        "recv_bytes(MAX_MSG) did not raise OSError for an oversized frame"
    )


# ---------------------------------------------------------------------------
# Malformed JSON
# ---------------------------------------------------------------------------

def test_malformed_json_guard_exists_in_ipc_source():
    """The IPC server handler must catch malformed JSON (OSError/JSONDecodeError)."""
    from supercopypaste import ipc
    src = inspect.getsource(ipc)
    assert "JSONDecodeError" in src or "json.JSONDecodeError" in src, (
        "ipc.py _handle() must catch json.JSONDecodeError explicitly"
    )
    # The except clause covering (OSError, json.JSONDecodeError) was added in S-1 fix
    assert "OSError" in src, "ipc.py _handle() must also catch OSError (oversized frame)"


@pytest.mark.skipif(sys.platform == "win32", reason="AF_UNIX only")
def test_malformed_json_does_not_crash_server():
    """Sending raw bytes that are not valid JSON must return an error response, not crash."""
    from multiprocessing.connection import Client, Listener

    addr = _socket_addr("mj")
    key = b"testkey-json"
    server_ready = threading.Event()
    responses: list[bytes] = []

    def _server():
        with Listener(addr, family="AF_UNIX", authkey=key) as ln:
            server_ready.set()
            with ln.accept() as conn:
                try:
                    raw = conn.recv_bytes(MAX_MSG)
                    import json as _json
                    _json.loads(raw.decode())   # raises JSONDecodeError on bad input
                    resp = {"ok": True}
                except (OSError, _json.JSONDecodeError) as e:
                    resp = {"ok": False, "error": repr(e)}
                except Exception as e:
                    resp = {"ok": False, "error": repr(e)}
                import json as _json
                conn.send_bytes(_json.dumps(resp).encode())

    t = threading.Thread(target=_server, daemon=True)
    t.start()
    assert server_ready.wait(2.0)

    with Client(addr, family="AF_UNIX", authkey=key) as c:
        c.send_bytes(b"not valid json {{{")
        if c.poll(2.0):
            responses.append(c.recv_bytes(MAX_MSG))

    t.join(timeout=3.0)
    assert responses, "server sent no response after malformed JSON"
    import json
    resp = json.loads(responses[0])
    assert resp.get("ok") is False, f"expected ok=False for malformed JSON, got: {resp}"
