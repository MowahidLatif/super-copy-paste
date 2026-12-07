# SuperCopyPaste spec

The single source of truth for how SuperCopyPaste behaves on every platform. Code in
`macos/`, `windows/` and `linux/` implements this spec; when the code and the spec
disagree, the spec wins (or gets updated first, on purpose).

| File | What it covers |
|---|---|
| [product.md](product.md) | Editions, what each one is, pricing, trial |
| [behavior.md](behavior.md) | Slots, store, paste, the central lock, history, launch values, events: the rules with IDs |
| [hotkeys.md](hotkeys.md) | Default hotkeys per platform, remapping, conflicts |
| [data-formats.md](data-formats.md) | Files on disk (slots, history, launch values, config, event log) and where they live |
| [control-window.md](control-window.md) | The SuperCopyPaste window, menu bar/tray, onboarding, pop-ups |
| [licensing.md](licensing.md) | 7-day trial, payment, license keys, device limits |
| [sync.md](sync.md) | Phone app + cross-device slots (future) |
| [platforms/](platforms/) | What's different per platform: macOS Direct vs App Store, Windows, Linux |
| [test-cases/](test-cases/) | Language-neutral scenarios every edition must pass |

## How to use this with Claude Code

**Adding a feature**
1. Write or update the rule in the right spec file, with a new ID (e.g. `STORE-9`).
2. Add a scenario for it in `test-cases/` if it's testable without real hardware.
3. Add a row to `/FEATURES.md`.
4. Ask Claude Code to implement it on one platform first, e.g.
   > Implement STORE-9 from spec/behavior.md in `linux/`. Add the test case, run the spec tests, and tick FEATURES.md.

**Porting a feature**
> Port STORE-9 to `macos/` (both Direct and AppStore). Follow spec/behavior.md and
> spec/platforms/macos.md; `linux/` is a working reference, but write idiomatic Swift.
> Make the spec test cases pass and update FEATURES.md.

**Changing behavior**
Change the spec first, in the same commit as the code. A rule's ID never changes
meaning; retire it (`~~STORE-4~~ replaced by STORE-12`) instead of reusing it.

## Words used in the spec

- **Slot**: one of ten numbered stores, 0–9, holding text.
- **Store**: saving into a slot (by hotkey, CLI, or the window).
- **Paste**: pasting a slot's value into the focused app.
- **User clipboard**: what the OS clipboard held before we touched it. We always give it back.
- **Engine**: the background part that owns hotkeys, slots and the lock.
- **Window**: the SuperCopyPaste control window.
- **Edition**: one shippable app: macOS Direct, macOS App Store, Windows, Linux.
