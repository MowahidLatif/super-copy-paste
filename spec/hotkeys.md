# Hotkeys

A hotkey is a modifier combination plus a digit 0–9. The digit is the slot.

## Defaults

| Platform | Store (copy selection → slot N) | Paste slot N | Copy keys | Paste keys |
|---|---|---|---|---|
| macOS | ⌃⌥N (Control+Option) | ⌃⌘N (Control+Command) | ⌘C | ⌘V |
| Windows | Ctrl+Alt+N | Ctrl+Alt+Shift+N | Ctrl+C | Ctrl+V |
| Linux | Ctrl+Alt+N | Ctrl+Alt+Shift+N | Ctrl+C | Ctrl+V |

Why not Ctrl+Win+N on Windows: Windows uses it to switch to taskbar apps.

- **KEY-1** Hotkeys are global (work in any app) and are **consumed**: the focused app
  never sees the keystroke (no stray digits typed).
- **KEY-2** Holding a hotkey down triggers once (auto-repeat ignored).
- **KEY-3** Store and paste must use different modifier sets; the app refuses a config
  where they're equal.
- **KEY-4** If another program already owns some hotkeys, register the rest and show a
  warning naming the ones that failed (`hotkey_conflict`).
- **KEY-5** Users can remap store and paste modifiers (settings UI on macOS/Windows;
  config file everywhere). Modifier names: `ctrl`, `alt`/`option`, `shift`,
  `cmd`/`win`/`super` (one "meta" key per platform).
- **KEY-6** CapsLock/NumLock state never affects matching.

## Per-app key overrides (shipped defaults)

| App (id) | Platform | copy_keys | paste keys | store_mode |
|---|---|---|---|---|
| `windowsterminal.exe` | Windows | ctrl+shift+c | — | — |
| `conhost.exe`, `openconsole.exe` | Windows | — | — | clipboard |
| `gnome-terminal-server`, `konsole`, `xfce4-terminal`, `tilix`, `terminator`, `kitty`, `alacritty`, `org.wezfurlong.wezterm` | Linux | ctrl+shift+c | ctrl+shift+v | — |
| `xterm`, `urxvt` | Linux | — | — | clipboard |
| `com.microsoft.word` | macOS | — | — | — (restore_delay_ms 600) |
| `winword.exe` | Windows | — | — | — (restore_delay_ms 600) |

App ids: macOS bundle id, Windows executable name, Linux X11 WM_CLASS; all lowercase.
macOS Terminal uses ⌘C/⌘V, so it needs no override.
