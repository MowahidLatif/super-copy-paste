# Manual QA matrix

Run `supercopypaste run --console` in one terminal, and optionally
`supercopypaste console` in another. Tick each cell per OS.

## Scenarios

| # | Scenario | Expected | macOS | Win | X11 |
|---|---|---|---|---|---|
| 0 | Select text (don't copy), press store hotkey + 3 | STORE "from selection"; ⌘V/Ctrl+V still pastes your old clipboard | | | ✓* |
| 0b | Nothing selected, store hotkey | STORE "from clipboard" (what you copied earlier) | | | ✓* |
| 0c | Store into slot 3 again with new text | slot 3 now holds the new text; other slots unchanged | | | ✓ (unit test) |
| 0d | Store hotkey in a terminal with nothing selected | no interrupt (Ctrl+Shift+C / clipboard mode used) | | | |
| L1 | Press paste 1 then paste 2 immediately | slot 2 "paused", then pastes after slot 1, in order | | | ✓* |
| L2 | `busy_behavior="reject"`, same as L1 | slot 2 refused (slot_locked), pop-up shown | | | ✓ (unit test) |
| L3 | Window open while pasting | status "Slot N: pasting… other slots locked", other cards show 🔒 | | | ✓ (web view test) |
| W0 | `supercopypaste run` | the SuperCopyPaste window opens by itself (not a browser) | | | |
| W1 | Window: Assign a value to slot 3, quit and restart the app | slot 3 still has it (saved to disk) | | | ✓* |
| P1 | Assign a value, tick "Set at every launch", restart | slot gets the value again | | | ✓* |
| P2 | Store into a launch slot | overwritten now; the card notes what it resets to at launch | | | ✓ (web view test) |
| P3 | History → Use on an older value | slot gets it back ("from history") | | | ✓ (web view test) |
| W2 | Press the store hotkey while the window is focused | saves the clipboard (window has no text selection) | | | ✓* |
| W3 | Quit the engine with the window open | "isn't running" banner; Start brings it back | | | ✓* |
| 1 | Copy 6 items from different apps, storing each in slots 1–6 | 6 STORE events with the right sourceApp | | | ✓* |
| 2 | Paste slots 1–6 in order into another app | correct text each time; no stray digits typed | | | ✓* |
| 3 | After slot pastes, normal ⌘V/Ctrl+V | pastes what you had copied before | | | ✓* |
| 4 | Same as 3, but the original clipboard is an image / rich text | image / formatting comes back (Linux: image or plain text) | | | ✓* image |
| 5 | Paste an empty slot | ERROR slot_empty, nothing typed, clipboard untouched | | | ✓* |
| 6 | Store while the clipboard holds an image only | ERROR clipboard_not_text | | | ✓* |
| 7 | Slot paste into a password field | macOS: ERROR secure_input_blocked. Others: pastes (no OS signal) | | | |
| 8 | Quit and restart, then `supercopypaste list` | slots still there | | | ✓* |
| 9 | Copy something during a slot paste (spam keys) | the new copy wins; restore_skipped logged | | | |
| 10 | Hold the paste hotkey down | one paste only (autorepeat ignored) | | | |
| 11 | Another app already owns a hotkey | startup WARNING, other hotkeys still work | | | |
| 12 | `privacy.show_previews=false` (default) | no content in console or events.jsonl | | | ✓ (unit test) |
| 13 | Clipboard manager / Win+V history | slot text doesn't show up as a new entry | | | n/a |

\* verified automatically under Xvfb with a Tk text box (`tests/e2e_x11/run_e2e.sh`).

## Apps

Safari/Chrome · Notes · Google Docs · MS Word / Pages · VS Code · Slack/Discord · Terminal

Terminals: macOS Terminal and Windows Terminal paste with ⌘V/Ctrl+V. Linux terminals
need Ctrl+Shift+V, which the default config's `[apps.*]` overrides already set for common
terminals. Google Docs and Word can be slow to read the clipboard; if they paste the
*original* clipboard instead of the slot, raise `restore_delay_ms` for that app.
