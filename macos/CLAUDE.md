# CLAUDE.md: macOS editions

Read first: `../spec/README.md`, `../spec/behavior.md`, `../spec/platforms/macos.md`,
then `README.md` here (file plan and milestones).

## Rules

- One codebase, two targets. Put code in `Shared/` unless it is genuinely edition-specific
  (`Direct/` or `AppStore/`). Gate the few differences with protocols chosen at compile
  time (`#if DIRECT` / `#if APPSTORE`), never runtime checks of the bundle id.
- **No Accessibility APIs in the App Store target** (`AXIsProcessTrusted`, `CGEventPost`,
  event taps). App Review rejects apps that include them, even as a fallback.
- `Shared/Core/` must not import AppKit. It is the part the spec tests cover.
- Every slot operation goes through `SlotCoordinator` (LOCK-1).
- Never lose the user's clipboard (PASTE-3, PASTE-7, STORE-9).
- Swift 6 strict concurrency: platform calls on the main actor; the coordinator owns a
  serial queue; hotkey handlers only enqueue (LOCK-6).
- Match the shared data formats exactly (`../spec/data-formats.md`) so files are
  interchangeable with other editions.

## Commands

```bash
xcodegen generate
xcodebuild -scheme SuperCopyPaste-Direct build
xcodebuild -scheme SuperCopyPaste-Direct test        # includes the spec cases
xcodebuild -scheme SuperCopyPaste-AppStore build
```

## When you finish a feature

1. Spec tests pass (`xcodebuild … test`).
2. Tick the macOS columns in `../FEATURES.md`.
3. If you changed behavior, the spec changed first, in the same commit.

## Reference implementation

`../linux/src/supercopypaste/` implements every rule (engine.py, panel_api.py,
platform/macos.py for the proven CGEvent/NSPasteboard details). Port the logic and the
edge cases, not the Python structure.
