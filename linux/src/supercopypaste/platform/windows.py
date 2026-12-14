"""Windows backend (pure ctypes + Win32, no extra packages).

* Hotkeys: RegisterHotKey (MOD_NOREPEAT) on the main thread's message queue.
  The OS consumes the keystroke, so apps never see it.
* Clipboard: Win32 clipboard API. Snapshots copy every memory-backed format
  (text, RTF, HTML, DIB images, file lists, app-private registered formats).
  GDI-handle formats (CF_BITMAP, metafiles) are skipped; Windows re-synthesizes
  CF_BITMAP from CF_DIB automatically.
* Our temporary write is tagged so Win+V clipboard history and cloud clipboard
  ignore it.
* Paste: SendInput Ctrl+V after releasing the still-held hotkey modifiers (with a
  dummy "mask" key so releasing Alt/Win doesn't open menus or the Start menu).
* Limit: Windows blocks synthetic input into apps running as Administrator unless
  we also run elevated (UIPI).
"""
from __future__ import annotations

import ctypes
import os
import threading
import time
from contextlib import contextmanager
from ctypes import wintypes as W
from typing import Any

from ..config import Config, KeyCombo
from .base import Backend, ClipboardUnavailable, HotkeyError, InjectionError

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

ULONG_PTR = ctypes.c_size_t
HGLOBAL = W.HANDLE


def _fn(lib, name, res, *args):
    f = getattr(lib, name)
    f.restype = res
    f.argtypes = args
    return f


OpenClipboard = _fn(user32, "OpenClipboard", W.BOOL, W.HWND)
CloseClipboard = _fn(user32, "CloseClipboard", W.BOOL)
EmptyClipboard = _fn(user32, "EmptyClipboard", W.BOOL)
GetClipboardData = _fn(user32, "GetClipboardData", W.HANDLE, W.UINT)
SetClipboardData = _fn(user32, "SetClipboardData", W.HANDLE, W.UINT, W.HANDLE)
EnumClipboardFormats = _fn(user32, "EnumClipboardFormats", W.UINT, W.UINT)
CountClipboardFormats = _fn(user32, "CountClipboardFormats", ctypes.c_int)
GetClipboardSequenceNumber = _fn(user32, "GetClipboardSequenceNumber", W.DWORD)
RegisterClipboardFormatW = _fn(user32, "RegisterClipboardFormatW", W.UINT, W.LPCWSTR)
CreateWindowExW = _fn(user32, "CreateWindowExW", W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD,
                      ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                      W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID)
DestroyWindow = _fn(user32, "DestroyWindow", W.BOOL, W.HWND)
GlobalAlloc = _fn(kernel32, "GlobalAlloc", HGLOBAL, W.UINT, ctypes.c_size_t)
GlobalLock = _fn(kernel32, "GlobalLock", W.LPVOID, HGLOBAL)
GlobalUnlock = _fn(kernel32, "GlobalUnlock", W.BOOL, HGLOBAL)
GlobalSize = _fn(kernel32, "GlobalSize", ctypes.c_size_t, HGLOBAL)
GlobalFree = _fn(kernel32, "GlobalFree", HGLOBAL, HGLOBAL)
RegisterHotKey = _fn(user32, "RegisterHotKey", W.BOOL, W.HWND, ctypes.c_int, W.UINT, W.UINT)
UnregisterHotKey = _fn(user32, "UnregisterHotKey", W.BOOL, W.HWND, ctypes.c_int)
PeekMessageW = _fn(user32, "PeekMessageW", W.BOOL, ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT, W.UINT)
MsgWaitForMultipleObjects = _fn(user32, "MsgWaitForMultipleObjects", W.DWORD, W.DWORD, ctypes.c_void_p,
                                W.BOOL, W.DWORD, W.DWORD)
GetForegroundWindow = _fn(user32, "GetForegroundWindow", W.HWND)
GetWindowThreadProcessId = _fn(user32, "GetWindowThreadProcessId", W.DWORD, W.HWND, ctypes.POINTER(W.DWORD))
OpenProcess = _fn(kernel32, "OpenProcess", W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
QueryFullProcessImageNameW = _fn(kernel32, "QueryFullProcessImageNameW", W.BOOL, W.HANDLE, W.DWORD,
                                 W.LPWSTR, ctypes.POINTER(W.DWORD))
CloseHandle = _fn(kernel32, "CloseHandle", W.BOOL, W.HANDLE)
GetAsyncKeyState = _fn(user32, "GetAsyncKeyState", ctypes.c_short, ctypes.c_int)
MapVirtualKeyW = _fn(user32, "MapVirtualKeyW", W.UINT, W.UINT, W.UINT)

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
# Formats whose handle is NOT an HGLOBAL (GDI objects etc.) - can't be byte-copied.
SKIP_FORMATS = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E}
PRIVATE_RANGE = range(0x0200, 0x0400)  # CF_PRIVATEFIRST..CF_GDIOBJLAST

_CF_EXCLUDE = RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing")
_CF_HISTORY = RegisterClipboardFormatW("CanIncludeInClipboardHistory")
_CF_CLOUD = RegisterClipboardFormatW("CanUploadToCloudClipboard")


@contextmanager
def _clipboard():
    # A throwaway window owns the clipboard (OpenClipboard(NULL) + EmptyClipboard
    # leaves no owner, which makes SetClipboardData unreliable). Same trick as pyperclip.
    hwnd = CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)
    try:
        for _ in range(25):  # another app may hold the clipboard briefly
            if OpenClipboard(hwnd):
                break
            time.sleep(0.01)
        else:
            raise ClipboardUnavailable(f"clipboard is busy (error {ctypes.get_last_error()})")
        try:
            yield
        finally:
            CloseClipboard()
    finally:
        if hwnd:
            DestroyWindow(hwnd)


def _set(fmt: int, data: bytes) -> bool:
    h = GlobalAlloc(GMEM_MOVEABLE, max(len(data), 1))
    if not h:
        return False
    p = GlobalLock(h)
    if not p:
        GlobalFree(h)
        return False
    ctypes.memmove(p, data, len(data))
    GlobalUnlock(h)
    if not SetClipboardData(fmt, h):
        GlobalFree(h)  # ownership only transfers on success
        return False
    return True


def _mark_private() -> None:
    zero = (0).to_bytes(4, "little")
    _set(_CF_EXCLUDE, b"\0")
    _set(_CF_HISTORY, zero)
    _set(_CF_CLOUD, zero)


class WinClipboard:
    def read_text(self) -> str | None:
        with _clipboard():
            h = GetClipboardData(CF_UNICODETEXT)
            if not h:
                return None
            p = GlobalLock(h)
            if not p:
                return None
            try:
                raw = ctypes.wstring_at(p, GlobalSize(h) // 2)
            finally:
                GlobalUnlock(h)
        return raw.split("\0", 1)[0]

    def has_content(self) -> bool:
        return CountClipboardFormats() > 0

    def snapshot(self) -> Any:
        out: list[tuple[int, bytes]] = []
        with _clipboard():
            fmt = 0
            while True:
                fmt = EnumClipboardFormats(fmt)
                if not fmt:
                    break
                if fmt in SKIP_FORMATS or fmt in PRIVATE_RANGE:
                    continue
                h = GetClipboardData(fmt)
                if not h:
                    continue
                size = GlobalSize(h)
                if not size:
                    continue
                p = GlobalLock(h)
                if not p:
                    continue
                try:
                    out.append((fmt, ctypes.string_at(p, size)))
                finally:
                    GlobalUnlock(h)
        return out

    def restore(self, snap: Any) -> None:
        failed = []
        with _clipboard():
            EmptyClipboard()
            for fmt, data in snap or []:
                if not _set(fmt, data):
                    failed.append(fmt)
            _mark_private()  # the original is already in Win+V history; don't duplicate it
        if failed:
            total = len(snap or [])
            raise ClipboardUnavailable(
                f"clipboard restore incomplete: {len(failed)}/{total} formats failed {failed}"
            )

    def write_text(self, text: str) -> Any:
        with _clipboard():
            EmptyClipboard()
            if not _set(CF_UNICODETEXT, (text + "\0").encode("utf-16-le")):
                raise ClipboardUnavailable(f"SetClipboardData failed (error {ctypes.get_last_error()})")
            _mark_private()
        return GetClipboardSequenceNumber()

    def changed_since(self, token: Any) -> bool:
        return GetClipboardSequenceNumber() != token

    def current_token(self) -> Any:
        return GetClipboardSequenceNumber()


# ------------------------------------------------------------------ input ---

class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD), ("time", W.DWORD),
                ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD), ("dwFlags", W.DWORD),
                ("time", W.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", W.DWORD), ("wParamL", W.WORD), ("wParamH", W.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", W.DWORD), ("u", _INPUTUNION)]


SendInput = _fn(user32, "SendInput", W.UINT, W.UINT, ctypes.POINTER(INPUT), ctypes.c_int)

INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
VK_MASK_KEY = 0xE8  # unassigned; pressing it stops Alt/Win release from opening menus/Start
EXTENDED = {0xA3, 0xA5, 0x5B, 0x5C}  # RCtrl, RAlt, LWin, RWin
HELD_VKS = (0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C)  # L/R Shift, Ctrl, Alt, Win
MOD_VK = {"ctrl": 0xA2, "alt": 0xA4, "shift": 0xA0, "meta": 0x5B}
SCP_MARKER = 0x5C9  # dwExtraInfo tag so our own input is identifiable


def _key(vk: int, up: bool) -> INPUT:
    flags = (KEYEVENTF_KEYUP if up else 0) | (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED else 0)
    i = INPUT(type=INPUT_KEYBOARD)
    i.ki = KEYBDINPUT(wVk=vk, wScan=MapVirtualKeyW(vk, 0), dwFlags=flags, time=0, dwExtraInfo=SCP_MARKER)
    return i


class WinInjector:
    def send(self, combo: KeyCombo, held_mods: frozenset[str]) -> None:
        seq: list[INPUT] = []
        held = [vk for vk in HELD_VKS if GetAsyncKeyState(vk) & 0x8000]
        if held:
            seq += [_key(VK_MASK_KEY, False), _key(VK_MASK_KEY, True)]
            seq += [_key(vk, True) for vk in held]  # release the hotkey's modifiers
        mods = [MOD_VK[m] for m in ("ctrl", "alt", "shift", "meta") if m in combo.modifiers]
        letter = ord(combo.key.upper())
        seq += [_key(vk, False) for vk in mods]
        seq += [_key(letter, False), _key(letter, True)]
        seq += [_key(vk, True) for vk in reversed(mods)]
        arr = (INPUT * len(seq))(*seq)
        sent = SendInput(len(seq), arr, ctypes.sizeof(INPUT))
        if sent != len(seq):
            raise InjectionError(
                f"SendInput was blocked (error {ctypes.get_last_error()}). If the target app runs "
                "as Administrator, run SuperCopyPaste as Administrator too.")


class WinAppInfo:
    def frontmost(self) -> str | None:
        hwnd = GetForegroundWindow()
        if not hwnd:
            return None
        pid = W.DWORD()
        GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h = OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = W.DWORD(len(buf))
            if QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return os.path.basename(buf.value).lower()
        finally:
            CloseHandle(h)
        return None

    def secure_input_active(self) -> bool:
        return False  # no global equivalent; UAC prompts use the secure desktop and block input anyway


# ----------------------------------------------------------------- hotkeys ---

MOD_BITS = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "meta": 0x8}
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
PM_REMOVE = 0x0001
QS_ALLINPUT = 0x04FF


class WinHotkeys:
    def run(self, bindings, on_hotkey, stop: threading.Event, on_ready) -> None:
        table: dict[int, tuple[str, int, frozenset]] = {}
        failed: list[str] = []
        for a_idx, (action, mods) in enumerate(bindings.items()):
            bits = MOD_NOREPEAT
            for m in mods:
                bits |= MOD_BITS[m]
            for digit in range(10):
                hid = 1 + a_idx * 10 + digit
                if RegisterHotKey(None, hid, bits, 0x30 + digit):
                    table[hid] = (action, digit, mods)
                else:
                    failed.append(f"{action} {digit}")
        if not table:
            raise HotkeyError("every hotkey is already registered by another program; change [hotkeys] in the config")
        warnings = [f"already used by another program, not registered: {', '.join(failed)}"] if failed else []
        on_ready(warnings)
        msg = W.MSG()
        try:
            while not stop.is_set():
                MsgWaitForMultipleObjects(0, None, False, 250, QS_ALLINPUT)
                while PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
                    if msg.message == WM_HOTKEY and msg.wParam in table:
                        on_hotkey(*table[msg.wParam])
        finally:
            for hid in table:
                UnregisterHotKey(None, hid)


def make_backend(cfg: Config) -> Backend:
    return Backend(
        name="windows",
        clipboard=WinClipboard(),
        injector=WinInjector(),
        appinfo=WinAppInfo(),
        hotkeys=WinHotkeys(),
    )
