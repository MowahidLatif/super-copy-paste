# Phone app and cross-device slots (future)

Status: **planned**, not started. Designed now so the desktop apps don't need reworking later.

## Goal

The same ten slots on every device: copy on the computer, paste on the phone, and the
other way around. Apple's Universal Clipboard only moves the last copied item between
Apple devices; this covers ten slots across macOS, Windows, Linux, iPhone and Android.

## Rules

- **SYNC-1** Pairing without an account: the desktop window shows a QR code; the phone
  app scans it. The QR contains a pairing id and the shared encryption key.
- **SYNC-2** End-to-end encrypted: slot values are encrypted on the device; the sync
  server only stores ciphertext and can't read slots.
- **SYNC-3** What syncs: slot values, launch values, and the latest history entries.
  Last write wins per slot (by timestamp); the losing value goes into history.
- **SYNC-4** Every change from sync goes through the central lock (LOCK-1) like any
  other trigger (`trigger: "sync"`).
- **SYNC-5** Phone app: the ten slots; tap to copy; a custom keyboard showing the slots
  so pasting is one tap inside any app; share sheet "Save to slot N".
- **SYNC-6** Desktop window: "Send to phone" per slot when sync is on; a "Devices"
  section to pair/unpair.
- **SYNC-7** Sync is part of the Yearly plan (it has running server costs). Lifetime
  stays desktop-only.
- **SYNC-8** Phone platform limits: iOS apps can write the clipboard only on a user
  action; reading the clipboard shows iOS's paste permission unless set to Allow.
