# SuperCopyPaste for macOS (Swift)

Two editions from one codebase:

| Folder | What goes in it |
|---|---|
| `Shared/` | Everything both editions use (≈95% of the code) |
| `Direct/` | Website-download edition only: CGEvent key sending, license keys, Sparkle updates |
| `AppStore/` | Mac App Store edition only: System Events key sending, StoreKit purchases |
| `Tests/` | XCTest, including the runner for `../spec/test-cases` |
| `project.yml` | XcodeGen project definition (generates the .xcodeproj) |

Status: **project set up, Swift code not written yet.** Build it from `../spec/` with
Claude Code on a Mac, following the plan below. `../linux/` is a working reference
for every rule.

## Setup (on your Mac)

```bash
brew install xcodegen
cd macos
xcodegen generate            # creates SuperCopyPaste.xcodeproj
open SuperCopyPaste.xcodeproj
# or from the terminal:
xcodebuild -scheme SuperCopyPaste-Direct -configuration Debug build
xcodebuild -scheme SuperCopyPaste-Direct test
```

Before the first build, set `DEVELOPMENT_TEAM` and the bundle ids in `project.yml`.

## File plan

```
Shared/
  Core/                       pure logic, no AppKit; fully unit-tested
    Slot.swift                Slot, Origin (SLOT-1…4)
    SlotStore.swift           slots.json (data-formats.md)
    HistoryStore.swift        history.json (HIST-1…4)
    PresetStore.swift         presets.json (PRESET-1…4)
    Settings.swift            settings table in data-formats.md (UserDefaults-backed)
    Events.swift              Event, EventBus, JSONL logger, privacy (EVENT-1…4)
    Engine.swift              store/paste/assign/clear (STORE-*, PASTE-*, ASSIGN-*)
    SlotCoordinator.swift     the central lock (LOCK-1…7)
    PlatformProtocols.swift   Clipboard, KeySender, FrontApp, SecureInput (fakeable)
  Platform/
    Pasteboard.swift          NSPasteboard snapshot/restore/transient (MAC-4)
    Hotkeys.swift             Carbon RegisterEventHotKey (MAC-3, KEY-*)
    FrontApp.swift            NSWorkspace (MAC-6)
    SecureInput.swift         IsSecureEventInputEnabled (MAC-5)
    PasteboardPrivacy.swift   accessBehavior checks (MAC-8)
    LoginItem.swift           SMAppService (MAC-7)
  UI/
    AppMain.swift             @main, NSApplicationDelegate, wires everything
    MenuBar.swift             NSStatusItem menu (MENU-1…3)
    ControlWindow.swift       SwiftUI slot cards, history, edit, lock display (UI-1…13)
    Toasts.swift              pop-ups (UI-8)
    Onboarding.swift          permission → try it → done (ONB-1…3)
    SettingsView.swift        hotkeys, store mode, history, login item, license
Direct/
  CGEventKeySender.swift      ⌘C/⌘V via CGEvent with explicit flags (DIR-2)
  AccessibilityPermission.swift  AX checks + settings deep link + polling (DIR-1)
  LicenseManager.swift        trial, Lemon Squeezy activation, device id (LIC-1…12)
  Updater.swift               Sparkle
AppStore/
  SystemEventsKeySender.swift ⌘C/⌘V via NSAppleScript (AS-2), manual-paste fallback (AS-4)
  AutomationPermission.swift  Automation prompt for System Events (AS-3)
  StoreKitPurchases.swift     StoreKit 2 lifetime + yearly, restore (LIC-13)
Tests/
  SpecCaseTests.swift         runs ../spec/test-cases/*.json against fakes
  FakePlatform.swift          fake clipboard / keys / front app (mirror of linux fake.py)
```

## Build order (milestones)

1. **Core + spec tests.** `Shared/Core/` and `Tests/`: all of `../spec/test-cases` pass. No UI yet.
2. **Direct, working end to end.** Platform layer, CGEvent key sender, Accessibility
   onboarding, menu bar. Real hotkeys store and paste in TextEdit, Safari, VS Code.
3. **Control window** in SwiftUI (match `../spec/images/`).
4. **App Store target.** System Events key sender. **Submit a minimal build to App Review
   early** (spec/platforms/macos.md "Known risks") before polishing.
5. **Licensing.** Direct: trial + Lemon Squeezy. App Store: StoreKit 2.
6. **Distribution.** Developer ID signing, notarization, DMG, Sparkle appcast (Direct);
   App Store Connect upload (App Store). See `../.github/workflows/macos.yml`.
