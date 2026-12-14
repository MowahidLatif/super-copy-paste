"""Config file (TOML) loading, defaults and key-combo parsing."""
from __future__ import annotations

import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import paths

# "meta" is the platform's OS key: Command on macOS, Windows key on Windows, Super on Linux.
MODIFIERS = ("ctrl", "alt", "shift", "meta")
_ALIASES = {
    "control": "ctrl", "ctl": "ctrl",
    "option": "alt", "opt": "alt",
    "cmd": "meta", "command": "meta", "win": "meta", "windows": "meta", "super": "meta",
}


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class KeyCombo:
    modifiers: frozenset[str]
    key: str | None = None  # a single letter (a-z) for paste combos; None for hotkey prefixes

    def __str__(self) -> str:
        parts = [m for m in MODIFIERS if m in self.modifiers]
        if self.key:
            parts.append(self.key)
        return "+".join(parts)


def _norm(token: str) -> str:
    token = token.strip().lower()
    return _ALIASES.get(token, token)


def parse_modifiers(spec: str) -> frozenset[str]:
    mods = set()
    for raw in spec.split("+"):
        tok = _norm(raw)
        if not tok:
            continue
        if tok not in MODIFIERS:
            raise ConfigError(f"unknown modifier {raw!r} in {spec!r} (use ctrl, alt, shift, cmd/win/super)")
        mods.add(tok)
    if not mods:
        raise ConfigError(f"hotkey {spec!r} needs at least one modifier")
    return frozenset(mods)


def parse_combo(spec: str) -> KeyCombo:
    """'cmd+v' / 'ctrl+shift+v' -> KeyCombo. Last token must be a letter."""
    tokens = [t for t in spec.split("+") if t.strip()]
    if not tokens:
        raise ConfigError("empty key combo")
    key = tokens[-1].strip().lower()
    if len(key) != 1 or not ("a" <= key <= "z"):
        raise ConfigError(f"key combo {spec!r} must end in a single letter, e.g. 'ctrl+v'")
    mods = frozenset(_norm(t) for t in tokens[:-1])
    bad = [m for m in mods if m not in MODIFIERS]
    if bad:
        raise ConfigError(f"unknown modifier(s) {bad} in {spec!r}")
    return KeyCombo(mods, key)


STORE_MODES = ("copy_selection", "clipboard")


@dataclass
class AppOverride:
    restore_delay_ms: int | None = None
    pre_paste_delay_ms: int | None = None
    paste_keys: KeyCombo | None = None
    store_mode: str | None = None
    copy_keys: KeyCombo | None = None


@dataclass
class PasteSettings:
    restore_delay_ms: int
    pre_paste_delay_ms: int
    paste_keys: KeyCombo


@dataclass
class StoreSettings:
    mode: str               # copy_selection | clipboard
    copy_keys: KeyCombo
    copy_timeout_ms: int


@dataclass
class Config:
    store_mods: frozenset[str]
    paste_mods: frozenset[str]
    hotkeys_enabled: bool = True
    restore_delay_ms: int = 250
    pre_paste_delay_ms: int = 0
    paste_keys: KeyCombo = field(default_factory=lambda: KeyCombo(frozenset({"ctrl"}), "v"))
    # "copy_selection": the store hotkey copies the current selection itself (falls back to
    # the existing clipboard when nothing is selected). "clipboard": store what's already copied.
    store_mode: str = "copy_selection"
    copy_keys: KeyCombo = field(default_factory=lambda: KeyCombo(frozenset({"ctrl"}), "c"))
    copy_timeout_ms: int = 300
    block_secure_input: bool = True
    persist_slots: bool = True
    show_previews: bool = False
    log_to_file: bool = True
    log_max_bytes: int = 5_000_000
    linux_backend: str = "auto"  # auto | x11 | wayland
    # central lock: what happens to a request made while another slot is busy
    busy_behavior: str = "wait"  # wait | reject
    lock_wait_timeout_ms: int = 3000
    history_enabled: bool = True
    history_per_slot: int = 25
    history_persist: bool = True
    ui_enabled: bool = True
    ui_open_on_launch: bool = True
    ui_notify: bool = True
    apps: dict[str, AppOverride] = field(default_factory=dict)

    def for_app(self, app: str | None) -> PasteSettings:
        s = PasteSettings(self.restore_delay_ms, self.pre_paste_delay_ms, self.paste_keys)
        if app:
            o = self.apps.get(app.lower())
            if o:
                if o.restore_delay_ms is not None:
                    s.restore_delay_ms = o.restore_delay_ms
                if o.pre_paste_delay_ms is not None:
                    s.pre_paste_delay_ms = o.pre_paste_delay_ms
                if o.paste_keys is not None:
                    s.paste_keys = o.paste_keys
        return s

    def store_for_app(self, app: str | None) -> StoreSettings:
        s = StoreSettings(self.store_mode, self.copy_keys, self.copy_timeout_ms)
        o = self.apps.get(app.lower()) if app else None
        if o:
            if o.store_mode is not None:
                s.mode = o.store_mode
            if o.copy_keys is not None:
                s.copy_keys = o.copy_keys
        return s


# ---------------------------------------------------------------- defaults ---

_COMMON_TAIL = """
[locking]
# Only one slot is saved or pasted at a time; while that happens every other slot is locked.
# wait:   hotkeys pressed meanwhile are paused, then run in order (dropped after wait_timeout_ms)
# reject: hotkeys pressed meanwhile are refused (logged as slot_locked)
busy_behavior = "wait"
wait_timeout_ms = 3000

[history]
enabled = true            # keep the last values of every slot (shown in the control panel)
per_slot = 25
persist = true            # saved locally with user-only permissions; false = memory only

[ui]
enabled = true            # the control window (`supercopypaste panel`)
open_on_launch = true     # open the window when the app starts (not when started at login)
notify = true             # show "Saved to slot 3" / "Pasted slot 3" pop-ups in the window

[slots]
persist = true            # keep slots across restarts (stored locally, user-only file permissions)

[privacy]
show_previews = false     # false: console/log show only length + short hash, never content

[logging]
file = true               # write events to events.jsonl (read it with `supercopypaste console`)
max_bytes = 5000000       # rotate the log at this size
"""

_MAC_DEFAULT = """# SuperCopyPaste config (macOS)
# Hotkeys are modifier combos; the digit 0-9 is appended automatically.
# Modifiers: ctrl, alt (option), shift, cmd

[hotkeys]
enabled = true
store = "ctrl+alt"        # ⌃⌥N  -> copy the selection into slot N
paste = "ctrl+cmd"        # ⌃⌘N  -> paste slot N (your clipboard is restored afterwards)

[paste]
keys = "cmd+v"
restore_delay_ms = 250    # wait this long after pasting before restoring your clipboard
pre_paste_delay_ms = 0
block_secure_input = true # refuse to paste while a password field has Secure Input on

[store]
# copy_selection: the store hotkey copies what you have selected and saves it to the slot,
#                 then puts your clipboard back. Nothing selected -> saves the current clipboard.
# clipboard:      the store hotkey only saves what you already copied.
mode = "copy_selection"
copy_keys = "cmd+c"
copy_timeout_ms = 300     # how long to wait for the app to copy (nothing selected = this much extra delay)
""" + _COMMON_TAIL + """
# Per-app overrides, keyed by bundle id.
[apps."com.microsoft.word"]
restore_delay_ms = 600

[apps."com.google.chrome"]
restore_delay_ms = 350
"""

_WIN_DEFAULT = """# SuperCopyPaste config (Windows)
# Hotkeys are modifier combos; the digit 0-9 is appended automatically.
# Modifiers: ctrl, alt, shift, win
# Note: Ctrl+Win+N is NOT the default because Windows already uses it for taskbar apps.

[hotkeys]
enabled = true
store = "ctrl+alt"        # Ctrl+Alt+N        -> copy the selection into slot N
paste = "ctrl+alt+shift"  # Ctrl+Alt+Shift+N  -> paste slot N

[paste]
keys = "ctrl+v"
restore_delay_ms = 300
pre_paste_delay_ms = 0
block_secure_input = true

[store]
# copy_selection: the store hotkey copies what you have selected and saves it to the slot,
#                 then puts your clipboard back. Nothing selected -> saves the current clipboard.
# clipboard:      the store hotkey only saves what you already copied.
mode = "copy_selection"
copy_keys = "ctrl+c"
copy_timeout_ms = 300     # how long to wait for the app to copy (nothing selected = this much extra delay)
""" + _COMMON_TAIL + """
# Per-app overrides, keyed by executable name.
[apps."winword.exe"]
restore_delay_ms = 600

# Consoles: Ctrl+C with nothing selected would interrupt the running program.
[apps."windowsterminal.exe"]
copy_keys = "ctrl+shift+c"
[apps."conhost.exe"]
store_mode = "clipboard"
[apps."openconsole.exe"]
store_mode = "clipboard"
"""

_LINUX_DEFAULT = """# SuperCopyPaste config (Linux)
# Hotkeys are modifier combos; the digit 0-9 is appended automatically.
# Modifiers: ctrl, alt, shift, super
# Global hotkeys work on X11. On Wayland, bind desktop shortcuts to
# `supercopypaste store N` / `supercopypaste paste N` instead (see README).

[hotkeys]
enabled = true
store = "ctrl+alt"        # Ctrl+Alt+N        -> copy the selection into slot N
paste = "ctrl+alt+shift"  # Ctrl+Alt+Shift+N  -> paste

[paste]
keys = "ctrl+v"
restore_delay_ms = 300
pre_paste_delay_ms = 0    # on Wayland the daemon waits at least 200ms so you can release the shortcut keys
block_secure_input = true

[store]
# copy_selection: the store hotkey copies what you have selected and saves it to the slot,
#                 then puts your clipboard back. Nothing selected -> saves the current clipboard.
# clipboard:      the store hotkey only saves what you already copied.
mode = "copy_selection"
copy_keys = "ctrl+c"
copy_timeout_ms = 300     # how long to wait for the app to copy (nothing selected = this much extra delay)

[platform]
linux_backend = "auto"    # auto | x11 | wayland
""" + _COMMON_TAIL + """
# Per-app overrides, keyed by WM_CLASS (X11). Terminals copy/paste with Ctrl+Shift+C/V
# (a plain Ctrl+C would interrupt the running program).
[apps."gnome-terminal-server"]
keys = "ctrl+shift+v"
copy_keys = "ctrl+shift+c"
[apps."konsole"]
keys = "ctrl+shift+v"
copy_keys = "ctrl+shift+c"
[apps."xfce4-terminal"]
keys = "ctrl+shift+v"
copy_keys = "ctrl+shift+c"
[apps."tilix"]
keys = "ctrl+shift+v"
copy_keys = "ctrl+shift+c"
[apps."terminator"]
keys = "ctrl+shift+v"
copy_keys = "ctrl+shift+c"
[apps."kitty"]
keys = "ctrl+shift+v"
copy_keys = "ctrl+shift+c"
[apps."alacritty"]
keys = "ctrl+shift+v"
copy_keys = "ctrl+shift+c"
[apps."org.wezfurlong.wezterm"]
keys = "ctrl+shift+v"
copy_keys = "ctrl+shift+c"
# xterm/urxvt have no copy shortcut: store what you already copied.
[apps."xterm"]
store_mode = "clipboard"
[apps."urxvt"]
store_mode = "clipboard"
"""


def default_config_text(platform: str | None = None) -> str:
    platform = platform or sys.platform
    if platform == "darwin":
        return _MAC_DEFAULT
    if platform == "win32":
        return _WIN_DEFAULT
    return _LINUX_DEFAULT


# ------------------------------------------------------------------ loading ---

def _int(table: dict, key: str, default: int | None, lo: int = 0, hi: int = 10_000) -> int | None:
    if key not in table:
        return default
    v = table[key]
    if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
        raise ConfigError(f"{key} must be an integer between {lo} and {hi}, got {v!r}")
    return v


def _bool(table: dict, key: str, default: bool) -> bool:
    v = table.get(key, default)
    if not isinstance(v, bool):
        raise ConfigError(f"{key} must be true or false, got {v!r}")
    return v


def _store_mode(v) -> str:
    if v not in STORE_MODES:
        raise ConfigError(f"store mode must be one of {STORE_MODES}, got {v!r}")
    return v


def parse_config(text: str) -> Config:
    try:
        raw = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"config is not valid TOML: {e}") from e

    hk = raw.get("hotkeys", {})
    paste = raw.get("paste", {})
    store = raw.get("store", {})
    slots = raw.get("slots", {})
    privacy = raw.get("privacy", {})
    logging = raw.get("logging", {})
    platform = raw.get("platform", {})

    defaults = tomllib.loads(default_config_text())
    store_mods = parse_modifiers(hk.get("store", defaults["hotkeys"]["store"]))
    paste_mods = parse_modifiers(hk.get("paste", defaults["hotkeys"]["paste"]))
    if store_mods == paste_mods:
        raise ConfigError("store and paste hotkeys must use different modifiers")

    locking = raw.get("locking", {})
    history = raw.get("history", {})
    ui = raw.get("ui", {})
    busy_behavior = locking.get("busy_behavior", "wait")
    if busy_behavior not in ("wait", "reject"):
        raise ConfigError("locking.busy_behavior must be wait or reject")

    linux_backend = platform.get("linux_backend", "auto")
    if linux_backend not in ("auto", "x11", "wayland"):
        raise ConfigError("platform.linux_backend must be auto, x11 or wayland")

    apps: dict[str, AppOverride] = {}
    for name, table in (raw.get("apps") or {}).items():
        if not isinstance(table, dict):
            raise ConfigError(f"[apps.{name!r}] must be a table")
        apps[name.lower()] = AppOverride(
            restore_delay_ms=_int(table, "restore_delay_ms", None),
            pre_paste_delay_ms=_int(table, "pre_paste_delay_ms", None),
            paste_keys=parse_combo(table["keys"]) if "keys" in table else None,
            store_mode=_store_mode(table.get("store_mode")) if "store_mode" in table else None,
            copy_keys=parse_combo(table["copy_keys"]) if "copy_keys" in table else None,
        )

    return Config(
        store_mods=store_mods,
        paste_mods=paste_mods,
        hotkeys_enabled=_bool(hk, "enabled", True),
        restore_delay_ms=_int(paste, "restore_delay_ms", defaults["paste"]["restore_delay_ms"]),
        pre_paste_delay_ms=_int(paste, "pre_paste_delay_ms", 0),
        paste_keys=parse_combo(paste.get("keys", defaults["paste"]["keys"])),
        store_mode=_store_mode(store.get("mode", "copy_selection")),
        copy_keys=parse_combo(store.get("copy_keys", defaults["store"]["copy_keys"])),
        copy_timeout_ms=_int(store, "copy_timeout_ms", 300, lo=50, hi=5000),
        block_secure_input=_bool(paste, "block_secure_input", True),
        persist_slots=_bool(slots, "persist", True),
        show_previews=_bool(privacy, "show_previews", False),
        log_to_file=_bool(logging, "file", True),
        log_max_bytes=_int(logging, "max_bytes", 5_000_000, lo=10_000, hi=1_000_000_000),
        linux_backend=linux_backend,
        busy_behavior=busy_behavior,
        lock_wait_timeout_ms=_int(locking, "wait_timeout_ms", 3000, lo=100, hi=60_000),
        history_enabled=_bool(history, "enabled", True),
        history_per_slot=_int(history, "per_slot", 25, lo=1, hi=1000),
        history_persist=_bool(history, "persist", True),
        ui_enabled=_bool(ui, "enabled", True),
        ui_open_on_launch=_bool(ui, "open_on_launch", True),
        ui_notify=_bool(ui, "notify", True),
        apps=apps,
    )


def load_config(path: Path | None = None, create: bool = True) -> Config:
    path = path or paths.config_file()
    if not path.exists():
        if create:
            paths.ensure_private_dir(path.parent)
            paths.write_private_file(path, default_config_text().encode("utf-8"))
        else:
            return parse_config(default_config_text())
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as e:
        raise ConfigError(f"config file is not UTF-8 text: {e}") from e
    return parse_config(text)
