# Data formats and storage

All editions use the same file formats, so behavior, tests and support stay identical.
All files are UTF-8 JSON, written atomically (write temp file, then rename), readable
only by the user (`0600` on macOS/Linux; per-user AppData on Windows).

## Where files live

| | Folder |
|---|---|
| macOS Direct | `~/Library/Application Support/SuperCopyPaste/` |
| macOS App Store | the app's sandbox container: `~/Library/Containers/<bundle id>/Data/Library/Application Support/SuperCopyPaste/` |
| Windows | `%APPDATA%\SuperCopyPaste\` |
| Linux | data: `$XDG_DATA_HOME/supercopypaste/` (default `~/.local/share/supercopypaste/`), config: `$XDG_CONFIG_HOME/supercopypaste/` |

`SUPERCOPYPASTE_HOME` (environment variable) overrides all of these (tests, second instance).

## slots.json

```json
{
  "version": 1,
  "slots": {
    "3": {"text": "picked from selection", "stored_at": 1764464279.12,
          "source_app": "com.apple.safari", "origin": "selection"}
  }
}
```
- Keys are slot numbers as strings; empty slots are omitted.
- `stored_at`: Unix seconds (float). `source_app`: app id or null. `origin`: see SLOT-4.
- Unknown keys are ignored. Entries with a non-string `text` or slot outside 0–9 are
  skipped. A file that isn't valid JSON is renamed to `slots.corrupt.json` and the app
  starts empty (never crashes).

## history.json

```json
{"version": 1, "slots": {"3": [
  {"text": "newest", "at": 1764464279.1, "origin": "selection", "source_app": "com.apple.safari"},
  {"text": "older",  "at": 1764460000.0, "origin": "assigned",  "source_app": null}
]}}
```
Newest first, at most `per_slot` entries, no duplicate texts per slot (HIST-2).

## presets.json (launch values)

```json
{"version": 1, "presets": {"0": "moe@example.com", "9": "Kind regards,\nMoe"}}
```

## Settings

Linux and the interim Windows build read `config.toml` (written with commented defaults
on first run; see `linux/src/supercopypaste/config.py` for the exact template). The
Swift and C# apps may store settings natively (UserDefaults / app settings), but must
expose the same settings:

| Key | Default | Meaning |
|---|---|---|
| hotkeys.store / hotkeys.paste | see hotkeys.md | modifier sets |
| hotkeys.enabled | true | |
| store.mode | copy_selection | or `clipboard` (STORE-4) |
| store.copy_keys | ⌘C / Ctrl+C | |
| store.copy_timeout_ms | 300 | 50–5000 |
| paste.keys | ⌘V / Ctrl+V | |
| paste.restore_delay_ms | 250 mac, 300 others | 0–10000 |
| paste.pre_paste_delay_ms | 0 | |
| paste.block_secure_input | true | macOS |
| locking.busy_behavior | wait | or `reject` |
| locking.wait_timeout_ms | 3000 | 100–60000 |
| history.enabled / per_slot / persist | true / 25 / true | |
| ui.enabled / open_on_launch / notify | true / true / true | window, open at start (not at login), pop-ups |
| slots.persist | true | |
| privacy.show_previews | false | EVENT-2 |
| logging.file / max_bytes | true / 5000000 | |
| apps."<id>" | | per-app `keys`, `copy_keys`, `store_mode`, `restore_delay_ms`, `pre_paste_delay_ms` |

## events.jsonl (local log)

One JSON object per line, camelCase, fields omitted when empty:

```json
{"eventType":"PASTE","status":"success","slotIndex":3,"targetApp":"com.apple.textedit",
 "contentType":"text","contentLength":22,"contentHash":"b41953b828","durationMs":41.3,
 "trigger":"hotkey","timestamp":"2026-11-29T19:18:05.334-05:00"}
```

| Field | Notes |
|---|---|
| eventType | STORE, PASTE, ERROR, INFO |
| status | success / fail |
| slotIndex | 0–9 |
| sourceApp / targetApp | STORE / PASTE |
| captured | STORE: selection, clipboard, assigned, preset, restored |
| contentType, contentLength, contentHash | never the content itself |
| contentPreview | only with show_previews |
| errorCode, errorDetail | ERROR (codes in behavior.md EVENT-3) |
| durationMs | PASTE latency |
| trigger | hotkey, cli, panel, launch |
| message | INFO |
| timestamp | ISO 8601 with offset, milliseconds |

Rotate at `max_bytes` to `events.jsonl.1` (one backup).

## License and trial state

See licensing.md. Stored separately (`license.json` plus a copy in the OS keychain/registry).
