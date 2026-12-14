"""Tests verifying that synthesized paste keystrokes don't leak held hotkey
modifiers into the target app (PASTE-5).

macOS: MacInjector must use kCGEventSourceStatePrivate so the synthesized ⌘V
carries only the explicitly set flags, not any inherited state from physically
held keys (e.g. ⌃ from a ⌃⌥N store hotkey).

Windows: WinInjector must prepend a dummy-VK press + all held-modifier releases
to the SendInput sequence before the paste keystroke.
"""
from __future__ import annotations

import sys
import types
from unittest.mock import MagicMock, call, patch


# ---------------------------------------------------------------------------
# macOS: kCGEventSourceStatePrivate is used
# ---------------------------------------------------------------------------

def test_macos_injector_uses_private_source(monkeypatch):
    """MacInjector.send() must create its event source with
    kCGEventSourceStatePrivate, not kCGEventSourceStateHIDSystemState or
    kCGEventSourceStateCombinedSessionState."""
    if sys.platform == "darwin":
        # On a real macOS we import the actual module and patch Quartz.
        from supercopypaste.platform import macos as _macos
        import Quartz

        created_states: list[int] = []

        def _mock_create(state):
            created_states.append(state)
            return MagicMock()

        with patch.object(Quartz, "CGEventSourceCreate", side_effect=_mock_create), \
             patch.object(_macos, "accessibility_trusted", return_value=True), \
             patch.object(Quartz, "CGEventCreateKeyboardEvent", return_value=MagicMock()), \
             patch.object(Quartz, "CGEventSetFlags"), \
             patch.object(Quartz, "CGEventPost"):
            from supercopypaste.config import parse_config
            cfg = parse_config("")
            injector = _macos.MacInjector()
            injector.send(cfg.paste_keys, frozenset())

        assert created_states, "CGEventSourceCreate was not called"
        assert all(s == Quartz.kCGEventSourceStatePrivate for s in created_states), (
            f"Expected kCGEventSourceStatePrivate but got state(s): {created_states}"
        )
    else:
        # Off macOS: build a minimal stub environment and verify the constant chosen.
        _stub_macos_injector_uses_private_source_stub()


def _stub_macos_injector_uses_private_source_stub():
    """Verify the source-state constant in macos.py without real PyObjC.

    Uses AST inspection so comments mentioning historical constant names
    don't trigger false failures.
    """
    import ast
    from pathlib import Path

    src_file = Path(__file__).resolve().parents[1] / "src" / "supercopypaste" / "platform" / "macos.py"
    tree = ast.parse(src_file.read_text(encoding="utf-8"))

    # Find MacInjector.send in the AST.
    macos_injector = next(
        (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == "MacInjector"),
        None,
    )
    assert macos_injector is not None, "MacInjector class not found in macos.py"

    send_method = next(
        (n for n in ast.walk(macos_injector) if isinstance(n, ast.FunctionDef) and n.name == "send"),
        None,
    )
    assert send_method is not None, "MacInjector.send() not found in macos.py"

    # Collect all CGEventSourceCreate(…) calls in send().
    create_calls = [
        n for n in ast.walk(send_method)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "CGEventSourceCreate"
    ]
    assert create_calls, "CGEventSourceCreate not called in MacInjector.send()"

    for call_node in create_calls:
        assert call_node.args, "CGEventSourceCreate called with no arguments"
        arg = call_node.args[0]
        assert (
            isinstance(arg, ast.Attribute) and arg.attr == "kCGEventSourceStatePrivate"
        ), (
            f"CGEventSourceCreate must receive kCGEventSourceStatePrivate; "
            f"got: {ast.unparse(arg)!r}"
        )


# ---------------------------------------------------------------------------
# Windows: held modifier release sequence is prepended
# ---------------------------------------------------------------------------

def test_windows_injector_releases_held_mods_before_paste():
    """WinInjector.send() must release physically held modifier keys before
    the paste keystroke when GetAsyncKeyState reports them as held."""
    if sys.platform != "win32":
        _stub_windows_held_mod_release()
        return

    from supercopypaste.platform import windows as _win
    from supercopypaste.config import parse_config

    # Simulate: left Ctrl (0xA2) is physically held down.
    held_vk = 0xA2

    def _mock_async_key(vk):
        return 0x8000 if vk == held_vk else 0

    cfg = parse_config("")
    inputs_sent: list = []

    def _mock_send_input(count, arr, size):
        for i in range(count):
            inputs_sent.append((arr[i].ki.wVk, arr[i].ki.dwFlags))
        return count

    with patch.object(_win, "GetAsyncKeyState", side_effect=_mock_async_key), \
         patch.object(_win, "SendInput", side_effect=_mock_send_input):
        injector = _win.WinInjector()
        injector.send(cfg.paste_keys, frozenset())

    vks = [vk for vk, _ in inputs_sent]
    # VK_MASK_KEY (0xE8) must appear before the held Ctrl release (0xA2 key-up).
    assert _win.VK_MASK_KEY in vks, "dummy VK_MASK_KEY not in SendInput sequence"
    mask_idx = vks.index(_win.VK_MASK_KEY)
    ctrl_up_indices = [
        i for i, (vk, flags) in enumerate(inputs_sent)
        if vk == held_vk and (flags & _win.KEYEVENTF_KEYUP)
    ]
    assert ctrl_up_indices, "held Ctrl was not released"
    assert ctrl_up_indices[0] > mask_idx, "Ctrl release must come after dummy VK press"


def _stub_windows_held_mod_release():
    """Off-Windows: verify the modifier-release logic is present in windows.py source."""
    from pathlib import Path

    src_file = Path(__file__).resolve().parents[1] / "src" / "supercopypaste" / "platform" / "windows.py"
    source = src_file.read_text(encoding="utf-8")

    assert "VK_MASK_KEY" in source, "VK_MASK_KEY dummy key not found in windows.py"
    assert "GetAsyncKeyState" in source, "GetAsyncKeyState not found in windows.py"
    assert "HELD_VKS" in source, "HELD_VKS not found in windows.py"
    # Ensure held-key release happens before the paste key-down.
    held_idx = source.index("seq += [_key(vk, True) for vk in held]")
    paste_down_idx = source.index("seq += [_key(letter, False)")
    assert held_idx < paste_down_idx, (
        "Held-modifier release must precede the paste key-down in WinInjector.send()"
    )
