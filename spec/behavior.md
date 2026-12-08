# Behavior

Rules every edition implements. IDs are stable, so cite them in commits, FEATURES.md and
prompts. Numbers in `code` are defaults, configurable where data-formats.md says so.

## Slots

- **SLOT-1** There are exactly ten slots, numbered 0–9. Each is empty or holds text
  (v1 is text-only).
- **SLOT-2** A slot keeps its value until it is overwritten by a store, an assign, a
  restore from history, a launch value, or a clear. Nothing else changes it.
- **SLOT-3** Slots persist across app restarts and reboots (unless persistence is turned
  off), in the files described in data-formats.md.
- **SLOT-4** Each slot records: text, when it was stored, the app it came from (if
  known), and its **origin**: `selection`, `clipboard`, `assigned`, `preset`, or `restored`.

## Store (saving into a slot)

- **STORE-1** *Copy-and-store* (default, `store_mode = copy_selection`). When the store
  hotkey for slot N is pressed:
  1. Snapshot the user clipboard (every format).
  2. Remember the clipboard's change marker.
  3. Send the platform copy keystroke (⌘C / Ctrl+C, or the per-app override) to the focused app.
  4. Wait up to `copy_timeout_ms = 300`, checking every ~20 ms, for the clipboard to change.
  5. If it changed: wait 30 ms more (some apps write in steps), read the text, then
     **restore the snapshot**, and save the text to slot N with origin `selection`.
- **STORE-2** If the clipboard did not change within the timeout (nothing selected, or
  the app ignored the copy), save what is already on the clipboard instead, with origin
  `clipboard`. So "copy first, then press store" keeps working.
- **STORE-3** If the copy produced no text (an image, an empty web-view selection,
  app-private data), restore the snapshot and behave as STORE-2.
- **STORE-4** *Clipboard mode* (`store_mode = clipboard`, globally or per app): never send
  a copy keystroke; save the current clipboard text (origin `clipboard`).
- **STORE-5** A store triggered from the CLI never sends a copy keystroke (the focused
  window is the terminal; Ctrl+C there would interrupt the shell). It uses STORE-4.
- **STORE-6** Nothing to save: an empty clipboard gives ERROR `clipboard_empty`; a
  clipboard with only non-text content gives ERROR `clipboard_not_text`. The slot is unchanged.
- **STORE-7** If the snapshot or the copy keystroke fails, fall back to STORE-4. Never
  send a copy you can't undo.
- **STORE-8** Per-app overrides can set `copy_keys` (e.g. Ctrl+Shift+C for terminals)
  and `store_mode`. Defaults ship for common terminals (see hotkeys.md).
- **STORE-9** Storing never changes what a normal paste (⌘V/Ctrl+V) produces afterwards.

## Paste (pasting a slot)

- **PASTE-1** Empty slot: ERROR `slot_empty`, the clipboard is not touched, nothing is typed.
- **PASTE-2** (macOS) While Secure Input is on (a password field is focused), refuse
  with ERROR `secure_input_blocked`, unless `block_secure_input = false`.
- **PASTE-3** Snapshot the user clipboard (every format the OS allows). If the snapshot
  fails, abort with ERROR `clipboard_unavailable` **before** writing anything.
- **PASTE-4** Write the slot text to the clipboard, tagged so clipboard managers and OS
  clipboard history ignore it (macOS `org.nspasteboard.TransientType`; Windows
  `ExcludeClipboardContentFromMonitorProcessing`, `CanIncludeInClipboardHistory=0`,
  `CanUploadToCloudClipboard=0`). Remember the change marker.
- **PASTE-5** Wait `max(pre_paste_delay_ms, platform minimum)` (0 by default; 200 ms on
  Wayland), then send the platform paste keystroke (⌘V / Ctrl+V, or the per-app
  override). The modifiers of the hotkey that triggered us must not leak into it
  (explicit flags on macOS; release held modifiers on Windows; `--clearmodifiers` on X11).
- **PASTE-6** If sending the keystroke fails, restore the snapshot immediately and report
  ERROR `paste_injection_failed` (or `permission_missing`).
- **PASTE-7** Wait `restore_delay_ms` (macOS 250, Windows/Linux 300; per-app overrides),
  then restore the snapshot. **Exception:** if the clipboard changed since PASTE-4
  (the user copied something new), keep it and emit ERROR
  `restore_skipped_clipboard_changed`.
- **PASTE-8** Report `durationMs` = time from trigger to keystroke sent. Target < 50 ms.
- **PASTE-9** Restore tags the restored content as in PASTE-4 (the original is already in
  the user's clipboard history; don't duplicate it).

## The central lock (one slot at a time)

- **LOCK-1** Every slot operation (store, paste, assign, restore, clear), from any trigger
  (hotkey, CLI, window, later the phone), goes through one coordinator. Exactly one
  runs at a time; while it runs, every other slot is locked.
- **LOCK-2** `busy_behavior = wait` (default): a request made while busy is queued, runs
  in order once the current one finishes, and emits INFO "slot N <action> paused: slot M
  is busy (…)". If it waited longer than `wait_timeout_ms = 3000` it is dropped with
  ERROR `slot_locked` ("waited too long…").
- **LOCK-3** `busy_behavior = reject`: a request made while busy is refused at once with
  ERROR `slot_locked`, detail naming the busy slot and action.
- **LOCK-4** At most 5 requests wait; more are refused with `slot_locked`.
- **LOCK-5** The coordinator exposes its state (active operation: action, slot, start
  time; pending list) for the window's lock display.
- **LOCK-6** Hotkey callbacks only enqueue; they never block (macOS disables slow event taps).
- **LOCK-7** The window's "Copy to clipboard" button is serialized with slot operations,
  so it can't land in the middle of a paste's swap/restore.

## Assign, restore, clear (from the window)

- **ASSIGN-1** The user can type a value for any slot. It overwrites the slot (origin
  `assigned`), goes through the lock, and is added to history.
- **ASSIGN-2** "Use" on a history entry puts that value back in the slot (origin `restored`).
- **CLEAR-1** Clearing empties one slot (or all). History is kept unless cleared separately.

## Launch values (presets)

- **PRESET-1** A slot can have a launch value. Every time the engine starts, each launch
  value is written into its slot (origin `preset`), replacing whatever was stored.
- **PRESET-2** Storing into a slot with a launch value overwrites it as usual until the
  next launch.
- **PRESET-3** Turning "At launch" on uses the slot's current value. Saving an assigned
  value with "Set at every launch" ticked updates the launch value too.
- **PRESET-4** Turning it off removes the launch value; the slot's current value stays.

## History

- **HIST-1** Every successful store, assign, restore and launch value adds an entry at the
  top of that slot's history: text, time, origin, source app.
- **HIST-2** If the same text is already in that slot's history, it moves to the top
  instead of appearing twice.
- **HIST-3** Each slot keeps the newest `per_slot = 25` entries.
- **HIST-4** History persists (unless turned off) and can be cleared per slot or entirely.

## Events and privacy

- **EVENT-1** Types: `STORE`, `PASTE`, `ERROR`, `INFO`. Fields in data-formats.md.
- **EVENT-2** Events never contain slot content, only length and a 10-hex-digit SHA-256
  prefix, unless `show_previews = true` (then a 60-character preview).
- **EVENT-3** Error codes (stable strings): `slot_empty`, `clipboard_empty`,
  `clipboard_not_text`, `clipboard_unavailable`, `secure_input_blocked`,
  `paste_injection_failed`, `permission_missing`, `restore_skipped_clipboard_changed`,
  `restore_failed`, `hotkey_conflict`, `slot_locked`, `internal_error`,
  `hotkeys_unavailable`, `license_required`.
- **EVENT-4** Events go to a local log (rotated at 5 MB, one backup) and to the window
  (live), and are never sent anywhere else.

## Engine

- **ENGINE-1** One engine per user account. A second start detects the first and exits
  with "already running".
- **ENGINE-2** Closing the window never stops the engine; quitting from the menu bar/tray does.
- **ENGINE-3** Hotkeys keep working when the window is closed.

## Menu bar (macOS) / system tray (Windows, Linux)

- **MENU-1** A tray icon is present whenever the engine is running. Clicking it shows a
  list of slots 0–9 with short previews (or "empty"); clicking a slot pastes it into the
  previously focused app.
- **MENU-2** The menu contains: **Open SuperCopyPaste**, **Pause Hotkeys** / **Resume
  Hotkeys**, **Buy / License…**, **Quit**. Pausing suspends only the SuperCopyPaste slot
  hotkeys (store/paste for slots 0–9); normal OS clipboard shortcuts (⌘C/V, Ctrl+C/V) are
  not registered by this app and are unaffected in all cases.
- **MENU-3** macOS: the app has no Dock icon (LSUIElement agent app); the window appears
  in the app switcher only while open.

## Trial and licensing

- **LIC-1** 7 days of full use from the first launch on a computer. No account, email, or
  card required. Trial state is stored locally (platform data dir) and survives a restart.
- **LIC-2** After the trial, **paste is locked**: paste operations return ERROR
  `license_required`. Store, the window, history, and slots keep working so no data is
  lost. The error message reads "Trial ended — upgrade to continue pasting".
