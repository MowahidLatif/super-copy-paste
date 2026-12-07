# Windows

## Plan

- **Now (interim):** ship the Python app from `linux/` (it has a complete Windows backend:
  `linux/src/supercopypaste/platform/windows.py`), built with
  `linux/scripts/build_windows.ps1`. Not yet run on real Windows. Verify first.
- **Target:** a native C# app in `windows/` once there are paying users.

## Native app choices (target)

- **WIN-NAT-1** C# on .NET 10 (LTS). UI: WinUI 3 (Windows App SDK) for the Windows 11
  look; tray icon via `H.NotifyIcon`. Single process.
- **WIN-NAT-2** Hotkeys: `RegisterHotKey` with `MOD_NOREPEAT` (KEY-1, KEY-2).
- **WIN-NAT-3** Clipboard: Win32 clipboard API. Snapshot every HGLOBAL format; skip GDI
  formats (CF_BITMAP, metafiles, CF_PALETTE, owner-display, private 0x200–0x3FF).
  Change marker = `GetClipboardSequenceNumber`. Mark our writes as in PASTE-4. Open the
  clipboard with a temporary owner window, retry up to 25× / 10 ms when busy.
- **WIN-NAT-4** Send keys: `SendInput`. Release held modifiers first, tapping VK 0xE8
  so releasing Alt/Win doesn't open menus or Start (PASTE-5).
- **WIN-NAT-5** Frontmost app: foreground window → process → executable name, lowercase.
- **WIN-NAT-6** Apps running as Administrator ignore synthetic input from a
  non-elevated app (UIPI). Detect a failed `SendInput` and explain it in the error.
- **WIN-NAT-7** Packaging: MSIX (Microsoft Store and direct sideload), signed. Direct
  download can also use an installer with auto-update (e.g. Velopack).
- **WIN-NAT-8** Start at login: MSIX startup task, or HKCU Run key for the direct build.

The Python Windows backend is the reference for every detail above; port its logic, not
its structure.
