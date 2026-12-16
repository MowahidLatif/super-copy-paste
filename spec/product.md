# Product

SuperCopyPaste gives you ten numbered clipboard slots (0–9). Select something and press
the store hotkey with a number to save it there; press the paste hotkey with the same
number to paste it anywhere. Your normal copy/paste never changes.

## Editions

| Edition | Folder | Language | Distributed through | Auto-paste | Payment |
|---|---|---|---|---|---|
| macOS Direct | `macos/` (Direct target) | Swift | Download from the website (notarized) | Yes (Accessibility) | Website checkout + license |
| macOS App Store | `macos/` (AppStore target) | Swift | Mac App Store | Yes if Apple approves the System Events route; else two-step (see platforms/macos.md) | Apple in-app purchase |
| Windows | `windows/` | C# (.NET), interim: Python from `linux/` | Website download; Microsoft Store optional | Yes | Website checkout + license (or Microsoft Store) |
| Linux | `linux/` | Python | Website download (AppImage/Flatpak), Flathub free listing later | Yes on X11; Wayland via desktop shortcuts | Website checkout + license |

Both macOS editions are built from one Swift codebase (`macos/Shared/`) with small
edition-specific parts (`macos/Direct/`, `macos/AppStore/`).

## Pricing

| Plan | Price | Includes |
|---|---|---|
| Lifetime | $20 one-time (App Store: $19.99) | All direct editions; up to 5 devices; all future updates included |
| Yearly | $10/year (App Store: $9.99) | All direct editions; up to 2 devices; updates while subscribed. Later: phone sync (see sync.md) |

- One website license covers all direct editions (macOS Direct, Windows, Linux) up to the
  device limit in licensing.md.
- App Store purchases unlock only the App Store edition (Apple's rules).

## Trial

7 days, full features, no account, no email, no card. See licensing.md.

## Principles (apply to every decision)

1. **Never lose the user's clipboard.** Storing and slot-pasting must leave ⌘V/Ctrl+V
   pasting exactly what it did before.
2. **No pop-ups during normal use.** Permissions happen once, during onboarding.
3. **Feels native.** Fast hotkeys (< 50 ms perceived paste), native windows, native
   menus, platform conventions.
4. **Private by default.** Contents never leave the device (except end-to-end encrypted
   sync, later). Logs never contain contents unless the user turns previews on.
5. **Low-friction buying.** Buy inside the app; it unlocks itself; the key is a backup.
