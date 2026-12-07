# SuperCopyPaste: Python edition (Linux + interim Windows)

> Part of the SuperCopyPaste monorepo. Behavior is defined in [`../spec/`](../spec/);
> this folder is the Linux app, the interim Windows build, and the reference
> implementation the Swift and C# apps port from. On macOS this code is for development
> only: the shipping Mac apps live in [`../macos/`](../macos/).

Ten numbered clipboard slots (0–9) driven by global hotkeys. Select something, press
the store hotkey with a number, and it's saved in that slot until you store something
else there. Press the paste hotkey with the same number to paste it anywhere.

Your normal copy/paste (⌘C/⌘V, Ctrl+C/Ctrl+V) keeps working exactly as before: storing
and slot-pasting both put your regular clipboard back the way it was.

| | Copy selection → slot N | Paste slot N |
|---|---|---|
| macOS | ⌃⌥N (Control+Option+N) | ⌃⌘N (Control+Command+N) |
| Windows | Ctrl+Alt+N | Ctrl+Alt+Shift+N |
| Linux (X11) | Ctrl+Alt+N | Ctrl+Alt+Shift+N |
| Linux (Wayland) | desktop shortcut → `supercopypaste store N` | desktop shortcut → `supercopypaste paste N` |

All hotkeys can be changed in the config file.

**Control window:** `supercopypaste run` opens the SuperCopyPaste window (or run
`supercopypaste panel` any time). It's a normal desktop window, not a browser, and it uses
no network. For every slot it shows the current value, where it came from, and its full
history. You can:
- **Assign** or edit a slot's value by typing it, then **Use** an older value from history.
- Tick **At launch** so a slot gets that value every time the app starts (your email,
  address, a signature...). Storing into that slot still overwrites it until the next launch.
- Turn on **Pop-ups** for "Saved to slot 3" / "Pasted slot 3", or **Hide contents** when
  you share your screen.

Everything you save is written to files on this computer (see "Where data lives"), so it's
still there after you close the window, quit the app or restart. Closing the window
doesn't stop the hotkeys. If the engine isn't running, the window says so and has a
**Start** button.

**One slot at a time:** saving and pasting go through one central lock. While slot 3 is
being saved or pasted, every other slot is locked; anything you press in the meantime is
paused and runs right after, in order (or is refused, with `busy_behavior = "reject"`).
The window shows which slot is busy and which are locked or waiting.

**How storing works:** the store hotkey copies whatever is selected in the focused app
and saves it to the slot, then restores your clipboard. If nothing is selected, it saves
what's already on your clipboard instead, so "⌘C, then ⌃⌥3" works too. A slot keeps its
content (across restarts) until you store into that same slot again.

## Status

| Platform | State |
|---|---|
| Linux X11 | **Tested end-to-end** (virtual display): real hotkeys, copy-selection-and-store, store from clipboard, paste into a GUI app, the slot lock with back-to-back hotkeys, clipboard restore (text + image), persistence. Paste latency ~45 ms. |
| Control window | **Tested** as a real window on Linux (WebKitGTK): assign, launch values after restart, pop-ups, hotkeys while it's focused, reconnect, Start button. Lock display, history restore and dark mode tested in a headless web view. macOS (WebKit) and Windows (WebView2) not run yet. |
| macOS | Written against PyObjC (NSPasteboard, Quartz event tap, CGEvent). **Not run yet**: test first. |
| Windows | Written against Win32 via ctypes (RegisterHotKey, clipboard API, SendInput). **Not run yet**: test first. |
| Linux Wayland | Experimental: CLI + desktop shortcuts, wl-clipboard, ydotool/wtype. Not run yet. |

The core engine (slots, swap/restore, events, privacy, IPC, CLI) has 82 automated tests (including the 25 shared spec cases in `../spec/test-cases/`)
that pass on every OS because they use an in-memory fake backend.

## Install (development)

Python 3.11+.

```bash
cd supercopypaste
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
supercopypaste doctor        # checks dependencies, permissions, config
supercopypaste run --console # start it; events print live in this terminal
```

The control window uses the system's built-in web view through `pywebview` (installed
automatically): WebKit on macOS, Edge WebView2 on Windows (already on Windows 10/11). On
Linux it also needs one of:
```bash
sudo apt install python3-gi gir1.2-webkit2-4.1   # then use a venv made with --system-site-packages
pip install "pywebview[qt]"                       # or this, inside any venv
```

### macOS
Grant **Accessibility** permission to whatever runs the process: Terminal / iTerm /
VS Code while developing, or `SuperCopyPaste.app` once built
(System Settings → Privacy & Security → Accessibility). Restart the process after granting.
macOS shows the prompt the first time you run `supercopypaste run`.

### Windows
Nothing extra to install. If you paste into an app running as Administrator, run
SuperCopyPaste as Administrator too (Windows blocks synthetic keystrokes otherwise).

### Linux
```bash
sudo apt install xclip xdotool                   # X11
sudo apt install wl-clipboard ydotool            # Wayland (or wtype on wlroots/KDE)
```
On Wayland apps can't register global hotkeys, so add custom shortcuts in your desktop
settings that run `supercopypaste store 1`, `supercopypaste paste 1`, and so on.
Running the daemon (`supercopypaste run`) is optional there.

## Commands

```
supercopypaste run [--console] [--no-hotkeys] [--background]
                                                start the engine (opens the control window
                                                unless --background)
supercopypaste panel                            open the control window
supercopypaste console [--slot N] [--type store|paste|error|info] [--app NAME] [--redact]
                                                live, filterable event console
supercopypaste store N / paste N                same as the hotkeys (talks to the daemon if running)
supercopypaste list [--show]                    slot metadata (--show adds previews)
supercopypaste clear [N]                        clear one slot or all
supercopypaste status | stop | doctor
supercopypaste config [--path] [--reset]
supercopypaste autostart enable|disable|status  start at login
```

## Config

`supercopypaste config --path` shows where it lives:
- macOS: `~/Library/Application Support/SuperCopyPaste/config.toml`
- Windows: `%APPDATA%\SuperCopyPaste\config.toml`
- Linux: `~/.config/supercopypaste/config.toml`

```toml
[hotkeys]
store = "ctrl+alt"        # digit is appended automatically
paste = "ctrl+cmd"        # modifiers: ctrl, alt/option, shift, cmd/win/super

[paste]
keys = "cmd+v"
restore_delay_ms = 250    # raise for slow apps
block_secure_input = true

[store]
mode = "copy_selection"   # or "clipboard": only save what you already copied
copy_keys = "cmd+c"
copy_timeout_ms = 300

[locking]
busy_behavior = "wait"    # or "reject": refuse presses while another slot is busy
wait_timeout_ms = 3000

[history]
enabled = true
per_slot = 25

[ui]
open_on_launch = true     # open the window when the app starts
notify = true             # pop-ups in the window

[privacy]
show_previews = false

[apps."com.microsoft.word"]   # bundle id (mac) / exe name (win) / WM_CLASS (X11)
restore_delay_ms = 600
keys = "cmd+v"            # per-app: keys, copy_keys, store_mode, restore_delay_ms
```

Restart the daemon after you edit the config.

## Privacy

- Slots and logs never leave your machine. Files are user-only (`0600` on macOS/Linux).
- By default the console and log show only **length + a short hash**, never content.
  Set `show_previews = true` to see the first 60 characters.
- The temporary slot write is hidden from clipboard managers (macOS `TransientType`)
  and from Windows clipboard history and cloud clipboard.
- On macOS, pasting is refused while Secure Input is on (password fields).
- Slots, slot history and launch values are stored as plain text on disk (user-only
  files). Set `[slots] persist = false` or `[history] persist = false` to keep them in
  memory only, and clear history from the window.
- The window opens no network port. It talks to the engine over the same private local
  channel as the command line (a user-only socket / named pipe with a secret key).

## Where data lives

| | macOS | Windows | Linux |
|---|---|---|---|
| Slots, history, launch values | `~/Library/Application Support/SuperCopyPaste/` | `%APPDATA%\SuperCopyPaste\` | `~/.local/share/supercopypaste/` |
| Files | `slots.json`, `history.json`, `presets.json` | same | same |

## Known limits (v1)

- Slots hold **text only**. Your *original* clipboard is restored fully on macOS and
  Windows (rich text, images, files). On Linux only one format can be restored, so
  rich content comes back as plain text, or as the image if it held only an image.
- If you copy something new during the ~250 ms paste window, your new copy is kept
  and the restore is skipped (logged as `restore_skipped_clipboard_changed`).
- Per-app overrides don't work on Wayland, which hides the focused app.
- When nothing is selected, storing takes about 300 ms longer, while it waits to see
  whether the app copies anything.
- **Terminals:** in a terminal, a plain Ctrl+C with nothing selected interrupts the running
  program. The default config already uses Ctrl+Shift+C or clipboard-only storing for
  common terminals (Windows Terminal, conhost, GNOME Terminal, Konsole, kitty, xterm...).
  For an embedded terminal such as VS Code's, add an `[apps."code"]` override with
  `store_mode = "clipboard"` if you store from there.
- `supercopypaste store N` from the command line always saves the current clipboard;
  it never sends a copy keystroke.

## Build standalone apps

```
scripts/build_macos.sh      → dist/SuperCopyPaste.app (background agent, no Dock icon) + CLI
scripts/build_windows.ps1   → dist\SuperCopyPaste.exe (no console) + supercopypaste.exe
scripts/build_linux.sh      → dist/supercopypaste
```
The Linux build has been verified. Signing and notarization (macOS) and code signing
(Windows) are still to do (milestone M3).

## How it differs from the build report

- **One Python codebase instead of Swift + C#.** It uses native APIs through PyObjC
  and ctypes, with the same engine on every OS. This makes it quick to iterate with
  Claude Code. The `platform/` interfaces make a later native port straightforward.
- **The Windows paste hotkey is Ctrl+Alt+Shift+N, not Ctrl+Win+N**, because Windows
  already uses Ctrl+Win+N to switch to taskbar apps.
- **The console runs in a terminal** (`supercopypaste console`), not a separate GUI
  window. It keeps the macOS main thread free for the event tap.
