# CLAUDE.md: Python edition (linux/)

Part of the monorepo: read `../CLAUDE.md` and `../spec/README.md` first. This folder is the
Linux app, the interim Windows build, and the reference implementation for the Swift (macOS)
and C# (Windows) apps. Behavior rules live in `../spec/behavior.md`; cite their IDs.

Cross-platform clipboard-slot utility (see README.md for the user view). Python 3.11+,
no runtime deps on Windows, PyObjC on macOS, python-xlib (+ xclip/xdotool) on Linux.

## Layout

```
src/supercopypaste/
  cli.py          argparse entry point; `run` = daemon (hotkeys on main thread + IPC server thread)
  engine.py       Engine.store: copy_selection mode = snapshot → send copy keys → wait for
                  clipboard change (copy_timeout_ms) → read → restore; no change = use clipboard
                  Engine.paste: snapshot → write slot → inject paste → wait → restore
                  HotkeyDispatcher: hotkey callbacks only enqueue; one worker thread executes
                  SlotCoordinator: THE central save/paste mechanism. One operation at a time;
                  others are paused (busy_behavior=wait) or refused (reject). Hotkeys call
                  it async, CLI/window call run(). state() feeds the window's lock display.
  slots.py        SlotStore: 10 text slots (+ origin), atomic 0600 JSON persistence
  history.py      HistoryStore: last N values per slot (with text), newest first, deduped
  presets.py      PresetStore: "At launch" values, applied by Engine.apply_presets() at start
  panel_api.py    control-window API, served by the daemon over IPC (`{"cmd": "panel", "method": ...}`)
  panel.py        the control window: its own process, pywebview window + JS bridge
                  (window.pywebview.api.call → ipc.request). Separate process because on
                  macOS the event tap and any window both need the main thread.
  ui/index.html   the window's UI (single file, no build step, polls "state" every 400 ms)
  events.py       Event schema (camelCase fields, as in the build report), EventBus,
                  JSONL file logger with rotation, console formatter
  config.py       TOML config, per-OS defaults, modifier/combo parsing, per-app overrides
  ipc.py          multiprocessing.connection (Unix socket / named pipe), authkey, JSON messages
  paths.py        per-OS dirs; SUPERCOPYPASTE_HOME overrides everything (tests use it)
  autostart.py    LaunchAgent / HKCU Run / XDG autostart
  platform/
    base.py       Protocols: Clipboard, Injector, AppInfo, HotkeyListener; Backend dataclass
    macos.py      Quartz event tap, NSPasteboard (lossless multi-item snapshot), CGEvent ⌘V
    windows.py    RegisterHotKey, Win32 clipboard (all HGLOBAL formats), SendInput
    linux_x11.py  XGrabKey via python-xlib, xclip, xdotool
    linux_wayland.py  no hotkeys (CLI via desktop shortcuts), wl-clipboard, ydotool/wtype
    fake.py       in-memory backend for tests / trying the CLI (SUPERCOPYPASTE_BACKEND=fake)
```

## Commands

```bash
pip install -e ".[dev]"
python -m pytest -q                         # 82 tests incl. ../spec/test-cases (fake backend)
supercopypaste doctor                       # real backend self-check
supercopypaste run --console                # daemon with live log
SUPERCOPYPASTE_HOME=/tmp/scp-test supercopypaste run --console   # throwaway instance
SUPERCOPYPASTE_BACKEND=fake supercopypaste run --console          # no OS access at all
bash tests/e2e_x11/run_e2e.sh               # Linux only: real end-to-end on Xvfb
```

## Verification status — read this first

- **Linux X11: verified** end to end under Xvfb + openbox: grabs consume the keys,
  copy-selection-and-store (no Ctrl+C, clipboard left untouched), store-from-clipboard
  fallback, paste into a Tk app, original clipboard restored (text and image/png),
  persistence across restart, app detection via WM_CLASS, ~45 ms latency.
- **macOS and Windows: written but never executed.** Treat them as a first draft and
  verify in this order:
  1. `supercopypaste doctor` (imports, permissions, clipboard read)
  2. `supercopypaste run --console`, select text, ⌃⌥1 / Ctrl+Alt+1 → STORE "from selection",
     and ⌘V/Ctrl+V still pastes what you had copied before; with nothing selected → "from clipboard"
  3. paste hotkey into TextEdit/Notepad → PASTE event, text appears, no stray digit typed
  4. ⌘V / Ctrl+V afterwards still pastes the original clipboard (test with an image too)
  5. the full QA matrix in TESTING.md

- **Control window:** verified on Linux/WebKitGTK only. On macOS/Windows check
  `supercopypaste panel` opens, the status pill turns "Ready", and Assign/History work.
  Set SUPERCOPYPASTE_PANEL_DEBUG=1 for web-inspector access. On macOS, a dev run shows a
  "Python" Dock icon for the window; the packaged .app is LSUIElement.

### Most likely things to need fixing

macOS (`platform/macos.py`):
- The event tap needs Accessibility for the *hosting* app (Terminal/iTerm/VS Code).
  `CGEventTapCreate` returning None means no permission. Restart after granting.
- If the synthesized ⌘V arrives as ⌃⌘V (held Control leaking in), try posting to
  `kCGHIDEventTap` or using `kCGEventSourceStatePrivate` in `MacInjector.send`.
- `frontmost()` uses CGWindowList (layer 0) because NSWorkspace can be stale without
  an NSApplication run loop. Verify bundle ids look like `com.apple.textedit`.
- PyObjC autorelease pools are used in every clipboard call from the worker thread.

Windows (`platform/windows.py`):
- ctypes signatures are declared for 64-bit. Check `ctypes.sizeof(INPUT) == 40`.
- `WinInjector.send` releases still-held modifiers (taps VK 0xE8 first so Alt/Win
  release doesn't open the menu bar or Start). If pastes come out wrong, try instead
  polling `GetAsyncKeyState` until the user lets go.
- Clipboard snapshot skips GDI-handle formats; check copy-an-image-in-Paint →
  slot paste → Ctrl+V still pastes the image.
- SendInput into elevated windows silently fails (UIPI).

## Spec test cases

`tests/test_spec_cases.py` runs every scenario in `../spec/test-cases/`. When you add a rule
to the spec, add a scenario there and make it pass here first; other editions port from it.

## Invariants (don't break)

- Never lose the user's clipboard: if `snapshot()` fails, abort before writing; if
  injection fails, restore immediately; if something else wrote to the clipboard during
  the paste window (`changed_since`), do NOT restore over it.
- Hotkey callbacks must never block (macOS disables slow taps). Only enqueue.
- Content never reaches logs or the console unless `privacy.show_previews = true`.
- Every slot operation (hotkey, CLI, panel) goes through `SlotCoordinator`. Don't call
  `engine.store/paste/assign` directly from new entry points, or the lock is bypassed.
  (`Engine._lock` is a second safety net.)
- The window must stay a local window talking over IPC. No HTTP server or open port:
  it serves clipboard contents.
- Copy-and-store restores the user's clipboard too; storing must never change what a
  normal paste produces. CLI-triggered store never sends a copy keystroke (focus is the
  terminal, and Ctrl+C there would interrupt the shell).

## Roadmap (from the build report)

- M3: signing + notarization, first-run permission onboarding window, menu bar/tray icon
- v1.1: RTF/HTML/image slots (extend `Slot` + each backend's `write_*`), Store Next /
  Paste Next, native OS notification "Pasted slot 3" when the window isn't open (the
  window already has pop-ups), menu bar / tray icon that opens the window
