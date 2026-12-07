# Feature checklist

One row per feature, one column per edition. Update this in the same commit as the code.
Rule IDs link to the spec.

✅ done and verified · 🟡 written, not yet verified on that OS · ⬜ not started · — not applicable

| Feature | Spec | Linux (Python) | Windows interim (Python) | Windows native (C#) | macOS Direct (Swift) | macOS App Store (Swift) |
|---|---|---|---|---|---|---|
| 10 slots, saved on disk | SLOT-1…4 | ✅ | 🟡 | ⬜ | ⬜ | ⬜ |
| Copy-and-store (select + hotkey) | STORE-1…3, 9 | ✅ X11 | 🟡 | ⬜ | ⬜ | ⬜ |
| Store from clipboard / CLI | STORE-4…7 | ✅ | 🟡 | ⬜ | ⬜ | ⬜ |
| Terminal-safe copy keys | STORE-8, hotkeys.md | ✅ | 🟡 | ⬜ | — (⌘C is safe) | — |
| Paste with clipboard restore | PASTE-1, 3…9 | ✅ (one format restored, LNX-2) | 🟡 | ⬜ | ⬜ | ⬜ |
| Block paste in password fields | PASTE-2 | — | — | — | ⬜ | ⬜ |
| Global hotkeys, remappable | KEY-1…6 | ✅ X11 · Wayland via shortcuts | 🟡 | ⬜ | ⬜ | ⬜ |
| Central lock (one slot at a time) | LOCK-1…7 | ✅ | 🟡 | ⬜ | ⬜ | ⬜ |
| History per slot | HIST-1…4 | ✅ | 🟡 | ⬜ | ⬜ | ⬜ |
| Launch values | PRESET-1…4 | ✅ | 🟡 | ⬜ | ⬜ | ⬜ |
| Assign / restore / clear | ASSIGN-1…2, CLEAR-1 | ✅ | 🟡 | ⬜ | ⬜ | ⬜ |
| Event log + console, privacy | EVENT-1…4 | ✅ | 🟡 | ⬜ | ⬜ | ⬜ |
| Control window | UI-1…13 | ✅ WebKitGTK | 🟡 WebView2 | ⬜ | ⬜ | ⬜ |
| Menu bar / tray icon | MENU-1…3 | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ |
| Onboarding | ONB-1…3 | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ |
| Settings window | control-window.md | config file ✅ | config file 🟡 | ⬜ | ⬜ | ⬜ |
| Start at login | MAC-7, WIN-NAT-8, LNX-7 | 🟡 | 🟡 | ⬜ | ⬜ | ⬜ |
| Single instance | ENGINE-1 | ✅ | 🟡 | ⬜ | ⬜ | ⬜ |
| 7-day trial, one per computer | LIC-1…6 | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ (Apple) |
| Buy in app, auto-unlock, license key | LIC-7…12 | ⬜ | ⬜ | ⬜ | ⬜ | — |
| StoreKit purchases | LIC-13 | — | — | — | — | ⬜ |
| Auto-updates | platforms/* | ⬜ | ⬜ | ⬜ | ⬜ Sparkle | Apple |
| Signed, packaged build | platforms/* | binary ✅ · AppImage/Flatpak ⬜ | 🟡 exe, unsigned | ⬜ MSIX | ⬜ notarized DMG | ⬜ |
| Spec test cases pass | test-cases/ | ✅ 25/25 | ✅ (same code) | ⬜ | ⬜ | ⬜ |
| Phone sync (future) | SYNC-1…8 | ⬜ | ⬜ | ⬜ | ⬜ | ⬜ |
