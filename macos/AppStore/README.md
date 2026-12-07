# App Store edition only

Sandboxed Mac App Store build. Holds: System Events key sending (AS-2) with the
manual-paste fallback (AS-4), Automation onboarding (AS-3), StoreKit 2 purchases (LIC-13).
No Accessibility APIs may appear in this target.
XcodeGen writes `Info.plist` and `AppStore.entitlements` here from `../project.yml`.
