# macOS: Direct and App Store editions

One Swift codebase (`macos/`), two app targets. Everything in `macos/Shared/` is used
by both; only the parts in the table below differ.

| | Direct (`macos/Direct/`) | App Store (`macos/AppStore/`) |
|---|---|---|
| Bundle id | `com.supercopypaste.mac` (placeholder) | `com.supercopypaste.mac.appstore` (placeholder) |
| Distribution | DMG from the website; notarized | Mac App Store |
| Sandbox | No (Hardened Runtime) | Yes (required) |
| Send ⌘C/⌘V | `CGEvent` with explicit flags, posted to the session tap | AppleScript via System Events (`keystroke "v" using command down`) |
| Permission at onboarding | Accessibility | Automation → System Events |
| Payment | Website checkout + license (licensing.md LIC-7…12) | StoreKit 2 (LIC-13) |
| Updates | Sparkle 2 | App Store |
| Data folder | `~/Library/Application Support/SuperCopyPaste/` | sandbox container (data-formats.md) |
| Compile flag | `DIRECT` | `APPSTORE` |

## Shared implementation choices

- **MAC-1** Swift 6, SwiftUI for windows, AppKit for the menu bar (`NSStatusItem`), macOS
  13+ (needed for `SMAppService`). Agent app: `LSUIElement = YES` (no Dock icon).
- **MAC-2** One process: the engine, menu bar and window share the main thread's run
  loop. (The Python version needed two processes; Swift doesn't.)
- **MAC-3** Hotkeys: Carbon `RegisterEventHotKey`. It needs no permission, works in the
  sandbox, and consumes the keystroke (KEY-1). Don't use a `CGEventTap` for hotkeys.
- **MAC-4** Clipboard: `NSPasteboard.general`. Snapshot = every `NSPasteboardItem` with
  every type's data; restore with `writeObjects`. Change marker = `changeCount`. Tag our
  writes with `org.nspasteboard.TransientType` (PASTE-4, PASTE-9).
- **MAC-5** Secure Input: `IsSecureEventInputEnabled()` (PASTE-2).
- **MAC-6** Frontmost app: `NSWorkspace.shared.frontmostApplication?.bundleIdentifier`.
- **MAC-7** Launch at login: `SMAppService.mainApp`. On by default after onboarding.
- **MAC-8** Clipboard privacy (macOS 15.4+ `NSPasteboard.accessBehavior`): if it's
  `.ask`/`.default`, onboarding explains it once and opens Privacy & Security →
  "Paste from Other Apps" so the user can choose Allow. Use the `detect…` APIs whenever
  only the type of content matters, since they don't trigger the alert.
- **MAC-9** Key sending is a protocol (`KeySender`) with one implementation per edition,
  chosen at compile time.

## Direct edition

- **DIR-1** Accessibility: check `AXIsProcessTrusted()`; prompt with
  `AXIsProcessTrustedWithOptions`; onboarding button opens
  `x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility` and
  polls every 0.5 s until granted, then continues (no restart).
- **DIR-2** Send keys with `CGEventCreateKeyboardEvent` + `CGEventSetFlags` (flags
  replace, so the held ⌃ from the hotkey doesn't leak in) + post to
  `kCGSessionEventTap`. Proven approach from the Python version (`linux/src/supercopypaste/platform/macos.py`).
- **DIR-3** Sign with Developer ID Application, Hardened Runtime, notarize with
  `notarytool`, staple, ship a DMG. A stable signature keeps the Accessibility grant
  across updates.

## App Store edition

- **AS-1** Sandbox on. Entitlements: `com.apple.security.app-sandbox`,
  `com.apple.security.automation.apple-events`; Info.plist
  `NSAppleEventsUsageDescription`. If the sandbox blocks the event to System Events,
  add `com.apple.security.temporary-exception.apple-events = [com.apple.systemevents]`
  (App Review may ask about it). No Accessibility APIs anywhere in this target: one
  approved app was first rejected for including them as a fallback.
- **AS-2** Send ⌘C/⌘V with `NSAppleScript` (`tell application "System Events" to
  keystroke "v" using command down`). Compile the scripts once at launch. Expect ~100 ms
  more latency than Direct; adjust `restore_delay_ms` default for this edition if
  testing shows the paste is slower.
- **AS-3** Onboarding asks for Automation once (macOS shows "SuperCopyPaste wants access
  to control System Events").
- **AS-4** *Fallback if Apple rejects AS-1/AS-2* (`pasteMode = manual`): the paste
  hotkey puts the slot on the clipboard and shows a small "Slot 3 ready, press ⌘V" HUD;
  the user's clipboard is restored on the next slot action, or after 15 s, unless it
  changed (PASTE-7). Copy-and-store falls back to STORE-4 (clipboard mode). Ship this
  mode behind a flag so it can be switched on without code changes.
- **AS-5** App Review notes must explain why the app sends keystrokes (it pastes the
  slot the user chose with a hotkey) and include a demo video of onboarding and paste.

## Known risks to verify early

1. AS-1/AS-2 get approved (submit a minimal build early, before building everything).
2. Hotkeys registered with `RegisterEventHotKey` for ⌃⌘digits aren't taken by the system.
3. Paste timing with System Events in slow apps (Word, Google Docs in Chrome).
