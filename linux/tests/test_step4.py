"""Step 4: Non-macOS Backend Edge Cases, Config/IPC Hardening.

Covers:
- Non-UTF-8 config file → ConfigError (not UnicodeDecodeError traceback)
- IPC unlink race: FileNotFoundError during socket cleanup doesn't crash __init__
- X11 snapshot with >50 MB payload → ClipboardUnavailable
- Wayland snapshot with >50 MB payload → ClipboardUnavailable
- X11 _targets() with 500 entries is capped at ≤ 200
- Windows restore() with one format failing → ClipboardUnavailable with partial message
"""
from __future__ import annotations

import sys
import types
from pathlib import Path
from unittest.mock import MagicMock, patch


# ---------------------------------------------------------------------------
# [4] config.py — non-UTF-8 file raises ConfigError
# ---------------------------------------------------------------------------

def test_load_config_non_utf8_raises_config_error(tmp_path):
    from supercopypaste.config import ConfigError, load_config

    bad = tmp_path / "config.toml"
    bad.write_bytes(b"\xff\xfe this is latin-1 garbage \x80\x81")

    try:
        load_config(bad, create=False)
    except ConfigError as e:
        assert "UTF-8" in str(e)
    except UnicodeDecodeError:
        raise AssertionError("UnicodeDecodeError leaked out of load_config(); expected ConfigError")


# ---------------------------------------------------------------------------
# [2] ipc.py — unlink race doesn't crash __init__
# ---------------------------------------------------------------------------

def test_ipc_unlink_race_no_crash(tmp_path, monkeypatch):
    """FileNotFoundError from os.unlink during socket cleanup must be swallowed."""
    import supercopypaste.ipc as _ipc

    # Patch daemon_running → False so we don't need a real socket
    monkeypatch.setattr(_ipc, "daemon_running", lambda: False)

    addr = str(tmp_path / "scp.sock")
    monkeypatch.setattr(_ipc.paths, "ipc_address", lambda: addr)
    monkeypatch.setattr(_ipc.paths, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(_ipc.paths, "ensure_private_dir", lambda p: None)
    monkeypatch.setattr(_ipc, "_load_key", lambda create=False: b"k" * 32)
    monkeypatch.setattr(_ipc, "FAMILY", "AF_UNIX")

    # Make os.path.exists return True so the unlink branch is entered, but
    # then unlink raises FileNotFoundError (simulating a race).
    monkeypatch.setattr(_ipc.os.path, "exists", lambda p: True)

    real_unlink = _ipc.os.unlink

    def _flaky_unlink(p):
        raise FileNotFoundError(f"already gone: {p}")

    monkeypatch.setattr(_ipc.os, "unlink", _flaky_unlink)

    # Listener itself will fail because there's no real socket infrastructure here;
    # we only need to confirm that the FileNotFoundError from unlink doesn't propagate.
    try:
        _ipc.IPCServer(lambda req: {})
    except _ipc.AlreadyRunning:
        pass  # expected — Listener() bound addr conflict or similar
    except FileNotFoundError:
        raise AssertionError("FileNotFoundError from os.unlink was not caught in IPCServer.__init__")
    except OSError:
        pass  # Listener() failing is fine — the race guard is what we're testing


# ---------------------------------------------------------------------------
# [5] linux_x11.py — large snapshot raises ClipboardUnavailable
# ---------------------------------------------------------------------------

def test_x11_snapshot_large_payload_raises():
    """XclipClipboard.snapshot() must raise ClipboardUnavailable for >50 MB payloads."""
    _linux_x11 = _import_x11()

    clip = _linux_x11.XclipClipboard.__new__(_linux_x11.XclipClipboard)
    clip.xclip = "xclip"
    clip._disp = None
    clip._clipboard_atom = None

    big = b"x" * (51 * 1_000_000)

    def _fake_targets(self):
        return ["UTF8_STRING"]

    def _fake_out(cmd):
        return (0, big)

    with patch.object(_linux_x11.XclipClipboard, "_targets", _fake_targets), \
         patch.object(_linux_x11._proc, "out", _fake_out), \
         patch.object(_linux_x11._proc, "best_restore_target", return_value="UTF8_STRING"):
        try:
            clip.snapshot()
            raise AssertionError("ClipboardUnavailable was not raised for 51 MB payload")
        except _linux_x11.ClipboardUnavailable as e:
            assert "MB" in str(e) or "limit" in str(e)


# ---------------------------------------------------------------------------
# [5] linux_wayland.py — large snapshot raises ClipboardUnavailable
# ---------------------------------------------------------------------------

def test_wayland_snapshot_large_payload_raises():
    """WlClipboard.snapshot() must raise ClipboardUnavailable for >50 MB payloads."""
    _wayland = _import_wayland()

    clip = _wayland.WlClipboard.__new__(_wayland.WlClipboard)
    clip.paste = "wl-paste"
    clip.copy = "wl-copy"

    big = b"x" * (51 * 1_000_000)

    def _fake_types(self):
        return ["text/plain"]

    def _fake_out(cmd):
        return (0, big)

    with patch.object(_wayland.WlClipboard, "_types", _fake_types), \
         patch.object(_wayland._proc, "out", _fake_out), \
         patch.object(_wayland._proc, "best_restore_target", return_value="text/plain"):
        try:
            clip.snapshot()
            raise AssertionError("ClipboardUnavailable was not raised for 51 MB payload")
        except _wayland.ClipboardUnavailable as e:
            assert "MB" in str(e) or "limit" in str(e)


# ---------------------------------------------------------------------------
# [6] linux_x11.py — _targets() result is capped at 200 entries
# ---------------------------------------------------------------------------

def test_x11_targets_list_capped():
    """XclipClipboard._targets() must return at most 200 entries."""
    _linux_x11 = _import_x11()

    clip = _linux_x11.XclipClipboard.__new__(_linux_x11.XclipClipboard)
    clip.xclip = "xclip"
    clip._disp = None
    clip._clipboard_atom = None

    # Build a TARGETS response with 500 unique mime types.
    many = b"\n".join(f"mime/type-{i}".encode() for i in range(500))

    with patch.object(_linux_x11._proc, "out", return_value=(0, many)):
        result = clip._targets()

    assert len(result) <= 200, f"_targets() returned {len(result)} entries, expected ≤ 200"


# ---------------------------------------------------------------------------
# [7] windows.py — partial restore failure raises ClipboardUnavailable
# ---------------------------------------------------------------------------

def test_windows_restore_partial_failure_raises():
    """WinClipboard.restore() must raise ClipboardUnavailable even when only some formats fail."""
    if sys.platform == "win32":
        _test_windows_restore_partial_live()
    else:
        _stub_windows_restore_partial_ast()


def _test_windows_restore_partial_live():
    from supercopypaste.platform import windows as _win

    clip = _win.WinClipboard.__new__(_win.WinClipboard)
    snap = [(1, b"data1"), (2, b"data2"), (13, b"data3")]

    call_count = 0

    def _mock_set(fmt, data):
        nonlocal call_count
        call_count += 1
        return call_count != 1  # first call fails

    mock_ctx = MagicMock()
    mock_ctx.__enter__ = MagicMock(return_value=None)
    mock_ctx.__exit__ = MagicMock(return_value=False)

    with patch.object(_win, "_clipboard", return_value=mock_ctx), \
         patch.object(_win, "EmptyClipboard"), \
         patch.object(_win, "_set", side_effect=_mock_set), \
         patch.object(_win, "_mark_private"):
        try:
            clip.restore(snap)
            raise AssertionError("ClipboardUnavailable was not raised for partial restore failure")
        except _win.ClipboardUnavailable as e:
            msg = str(e)
            assert "incomplete" in msg or "failed" in msg, f"Unexpected message: {msg}"


def _stub_windows_restore_partial_ast():
    """Off-Windows: verify via AST that restore() raises on `if failed:` not only total failure."""
    import ast

    src_file = Path(__file__).resolve().parents[1] / "src" / "supercopypaste" / "platform" / "windows.py"
    source = src_file.read_text(encoding="utf-8")
    tree = ast.parse(source)

    win_clipboard = next(
        (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == "WinClipboard"),
        None,
    )
    assert win_clipboard is not None, "WinClipboard class not found in windows.py"

    restore = next(
        (n for n in ast.walk(win_clipboard) if isinstance(n, ast.FunctionDef) and n.name == "restore"),
        None,
    )
    assert restore is not None, "WinClipboard.restore() not found"

    # Find all `if failed` / `if failed and ...` conditions in restore().
    if_nodes = [
        n for n in ast.walk(restore)
        if isinstance(n, ast.If)
        and isinstance(n.test, ast.Name)
        and n.test.id == "failed"
    ]

    # Must have at least one bare `if failed:` (not `if failed and len(failed) == len(...):`).
    assert if_nodes, (
        "restore() must have an `if failed:` guard that raises on partial failure; "
        "only found conditions: " + ", ".join(ast.unparse(n.test) for n in
            [x for x in ast.walk(restore) if isinstance(x, ast.If)])
    )


# ---------------------------------------------------------------------------
# Helpers — import platform modules with stubs so they work off-platform
# ---------------------------------------------------------------------------

def _import_x11():
    """Import linux_x11 with a minimal xclip/xlib stub if not on Linux."""
    if sys.platform == "linux":
        try:
            from supercopypaste.platform import linux_x11
            return linux_x11
        except Exception:
            pass
    return _stub_import_x11()


def _stub_import_x11():
    import importlib
    import supercopypaste.platform._proc as _proc_mod

    _stub_xlib()

    # Provide a fake 'xclip' binary so require() doesn't raise.
    orig_require = _proc_mod.require

    def _fake_require(cmd, hint=""):
        return cmd

    with patch.object(_proc_mod, "require", _fake_require):
        import importlib
        from supercopypaste.platform import linux_x11
        importlib.reload(linux_x11)
        return linux_x11


def _import_wayland():
    if sys.platform == "linux":
        try:
            from supercopypaste.platform import linux_wayland
            return linux_wayland
        except Exception:
            pass
    return _stub_import_wayland()


def _stub_import_wayland():
    import supercopypaste.platform._proc as _proc_mod

    orig_require = _proc_mod.require

    def _fake_require(cmd, hint=""):
        return cmd

    with patch.object(_proc_mod, "require", _fake_require):
        import importlib
        from supercopypaste.platform import linux_wayland
        importlib.reload(linux_wayland)
        return linux_wayland




def _stub_xlib():
    """Inject a minimal Xlib stub so linux_x11 can be imported off Linux."""
    if "Xlib" not in sys.modules:
        xlib = types.ModuleType("Xlib")
        xlib.display = types.ModuleType("Xlib.display")
        xlib.display.Display = MagicMock()
        xlib.X = types.ModuleType("Xlib.X")
        xlib.XK = types.ModuleType("Xlib.XK")
        xlib.Xatom = types.ModuleType("Xlib.Xatom")
        xlib.error = types.ModuleType("Xlib.error")
        xlib.error.CatchError = MagicMock()
        xlib.error.BadAccess = MagicMock()
        sys.modules["Xlib"] = xlib
        sys.modules["Xlib.display"] = xlib.display
        sys.modules["Xlib.X"] = xlib.X
        sys.modules["Xlib.XK"] = xlib.XK
        sys.modules["Xlib.Xatom"] = xlib.Xatom
        sys.modules["Xlib.error"] = xlib.error
