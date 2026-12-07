# Control window, menu bar and onboarding

Reference design: the working Linux window (`linux/src/supercopypaste/ui/index.html`).
Screenshots: [window](images/window-linux.png), [while locked](images/window-locked.png),
[dark](images/window-dark.png), [engine not running](images/window-not-running.png).
Native editions rebuild it with native UI (SwiftUI on macOS, WinUI/WPF on Windows): same
content and behavior, platform look.

## The window

- **UI-1** It's a normal desktop window titled "SuperCopyPaste". Never a browser tab.
  It opens no network port.
- **UI-2** Header: app name and version, a status pill (`Ready`, `Slot N: pasting…
  other slots locked`, `Not running`), and two toggles: **Pop-ups** and **Hide contents**.
- **UI-3** A hint line with the real hotkeys: "Select text and press ⌃⌥N to save it in
  slot N · ⌃⌘N pastes slot N".
- **UI-4** Ten slot cards (0–9). Each shows:
  - the slot number, its store/paste hotkeys, and an origin chip ("from selection",
    "from clipboard", "assigned", "launch value", "from history")
  - the value (monospace; long values fade with a "more" link)
  - source app, time ago, character count
  - actions: **Assign/Edit**, **Copy** (to the clipboard), **History (n)**, **Clear**
    (click twice to confirm), **At launch** checkbox
  - if it has a launch value different from the current value: "At launch this slot
    resets to: …"
- **UI-5** Edit mode: a text box, "Set at every launch" checkbox, Cancel, "Save to slot N".
  ⌘/Ctrl+Enter saves, Esc cancels.
- **UI-6** History panel inside the card: newest first, time, origin, source app, and a
  **Use** button (ASSIGN-2). "Clear" clears that slot's history.
- **UI-7** Lock display (LOCK-5): the busy slot's card is highlighted and pulses; every
  other card is dimmed with a "Locked" badge; queued ones show "Paused · waiting".
- **UI-8** Pop-ups (when enabled): "Saved to slot 3", "Saved to slot 3 (from clipboard)",
  "Pasted slot 3", "Slot 7 is empty", "Slot 4 locked: …". Bottom-center, ~2 s, max 3 visible.
- **UI-9** Hide contents blurs every value and history entry (for screen sharing).
- **UI-10** If the engine isn't running: a banner "SuperCopyPaste isn't running, so
  hotkeys are off. Your saved slots are safe on disk." with a **Start SuperCopyPaste** button.
- **UI-11** Updates live (the Linux window polls every 400 ms; native apps can observe directly).
- **UI-12** Light and dark mode follow the system. Respects reduced motion.
- **UI-13** Footer notes explaining locking, launch values and storage, in plain language.

## Menu bar (macOS) / tray (Windows, Linux)

- **MENU-1** Icon always present while the engine runs. Click: list of slots 0–9 with a
  short preview (or "empty"), clicking one pastes it into the previously focused app.
- **MENU-2** Items: Open SuperCopyPaste…, Pause hotkeys, Settings…, Buy / License…, Quit.
- **MENU-3** macOS: no Dock icon (agent app); the window appears in the app switcher only while open.

## Onboarding (first launch)

- **ONB-1** One window, three short steps, under a minute:
  1. **Permission** (macOS Direct: Accessibility; macOS App Store: Automation of System
     Events; Windows/Linux: none). One button opens the right settings page. The app
     detects the grant and moves on by itself, with no restart.
  2. **Try it**: a sample sentence; "Select it and press ⌃⌥1", then "Click here and press
     ⌃⌘1". Show success.
  3. **Done**: shows the menu bar icon, mentions the 7-day trial, "Start at login" (on by default).
- **ONB-2** If the clipboard-privacy setting exists on this macOS version, check it and,
  if it's "Ask", guide the user once to set SuperCopyPaste to Allow (see platforms/macos.md).
- **ONB-3** Never show onboarding again after it completes; reachable later from Settings.

## Settings window (native editions)

Hotkeys (record a new combination), store mode, pop-ups, history size, start at login,
per-app overrides (advanced), license. Mirrors the settings table in data-formats.md.
