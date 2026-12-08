# Spec test cases

Language-neutral scenarios. Every edition runs them against an in-memory fake platform
(fake clipboard, fake focused app, fake keystrokes). A feature isn't done on a platform
until these pass there.

| Runner | Where |
|---|---|
| Python (Linux, interim Windows) | `linux/tests/test_spec_cases.py` (`cd linux && python -m pytest`) |
| Swift (macOS) | `macos/Tests/SpecCaseTests.swift` (to be written; loads this folder) |
| C# (Windows) | `windows/Tests/SpecCaseTests.cs` (to be written) |

## File format

```json
{
  "cases": [
    {
      "id": "STORE-1.selection-captured",
      "rules": ["STORE-1", "STORE-9"],
      "config": {"store_mode": "copy_selection"},
      "steps": [
        {"do": "copy", "text": "MY CLIPBOARD"},
        {"do": "select", "text": "picked"},
        {"do": "store", "slot": 3, "expect": {"type": "STORE", "captured": "selection"}}
      ],
      "expect": {"slots": {"3": "picked"}, "clipboard": "MY CLIPBOARD", "copy_keystrokes": 1}
    }
  ]
}
```

### `config` (all optional)

`store_mode`, `copy_timeout_ms`, `busy_behavior`, `wait_timeout_ms`, `history_per_slot`,
`show_previews`, `store_mods`, `paste_mods` (required for `press_hotkey` steps, e.g.
`"ctrl+alt"` and `"ctrl+shift+alt"`), and
`apps: {"<app id>": {"copy_keys", "store_mode", "keys"}}`.
Restore and pre-paste delays are 0 in tests.

### Steps

| Step | Meaning |
|---|---|
| `{"do": "copy", "text": "x"}` | The user copies text (replaces the whole clipboard). |
| `{"do": "copy_rich", "text": "x", "extra": ["text/html", "image/png"]}` | Clipboard holds text plus other formats. |
| `{"do": "copy_image"}` | Clipboard holds only an image. |
| `{"do": "clear_clipboard"}` | Clipboard is empty. |
| `{"do": "select", "text": "x"}` / `{"do": "select", "image": true}` / `{"do": "select", "none": true}` | What the focused app has selected (what a copy keystroke would put on the clipboard). |
| `{"do": "focus", "app": "id"}` | The frontmost app. |
| `{"do": "secure_input", "on": true}` | A password field has Secure Input. |
| `{"do": "keys_fail", "on": true}` | Sending keystrokes fails. |
| `{"do": "copy_during_paste", "text": "x"}` | During the next paste, right after the keystroke, the user copies `x`. |
| `{"do": "store", "slot": 3, "trigger": "hotkey"}` | Store (`trigger` defaults to `hotkey`; `cli` too). |
| `{"do": "paste", "slot": 3}` | Paste slot 3. |
| `{"do": "assign", "slot": 3, "text": "x"}` | Assign from the window. |
| `{"do": "restore", "slot": 3, "index": 1}` | "Use" history entry `index` (0 = newest). |
| `{"do": "clear", "slot": 3}` | Clear (slot `null` = all). |
| `{"do": "launch", "presets": {"0": "x"}}` | Simulate an app start with these launch values. |
| `{"do": "hold_next_paste"}` | The next paste blocks right after its keystroke until `release`. |
| `{"do": "press", "action": "paste", "slot": 2}` | Hotkey press through the lock (doesn't wait). |
| `{"do": "wait_busy"}` / `{"do": "wait_idle"}` | Wait until an operation is running / everything finished. |
| `{"do": "expect_lock", "active": {"action": "paste", "slot": 1}, "pending": [2]}` | Check the lock state. |
| `{"do": "release"}` | Let a held paste finish. |
| `{"do": "sleep", "ms": 300}` | Real time passes. |
| `{"do": "clear_history", "slot": 3}` | Clear history for one slot (`slot` omitted = all slots). |
| `{"do": "press_hotkey", "action": "store", "slot": 3}` | Fire a hotkey through the full FakeHotkeys → coordinator → engine chain. **Async** — always follow with `wait_idle`. Requires `store_mods` and `paste_mods` in `config`. |

Any step that produces a result may carry `"expect"`: `type`, `captured`, `errorCode`,
`status` (subset match on the returned event).

### Final `expect` (all optional)

| Key | Meaning |
|---|---|
| `slots` | `{"3": "text"}`, `null` = empty |
| `origins` | `{"3": "selection"}` |
| `clipboard` | text on the clipboard now |
| `clipboard_formats` | formats on the clipboard now (checks rich restore) |
| `pasted` | texts the fake app received from paste keystrokes, in order |
| `copy_keystrokes` | number of copy keystrokes sent |
| `copy_combos` | the copy combos sent, e.g. `["ctrl+shift+c"]` |
| `history` | `{"3": ["newest", "older"]}` |
| `events` | ordered subset match over STORE/PASTE/ERROR events (INFO ignored) |
| `events_never_contain` | strings that must not appear in any event |
| `events_must_contain` | strings that must appear in at least one event |
