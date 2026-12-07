# SuperCopyPaste for Windows

| Stage | What ships | Where the code is |
|---|---|---|
| **Now (interim)** | The Python app, built as `SuperCopyPaste.exe` | `../linux/` (it has a full Windows backend) |
| **Target** | Native C# (.NET 10, WinUI 3) app | this folder |

Status: **native app not started.** The plan and every technical choice is in
`../spec/platforms/windows.md`.

## Ship the interim build

On a Windows machine:
```powershell
cd ..\linux
.\scripts\build_windows.ps1        # dist\SuperCopyPaste.exe (no console) + supercopypaste.exe
```
It hasn't been run on real Windows yet. Verify with `supercopypaste doctor` and the
QA list in `../linux/TESTING.md` first.

## Planned layout (native)

```
windows/
  SuperCopyPaste.sln
  src/SuperCopyPaste.Core/       pure logic (slots, history, presets, engine, coordinator), spec-tested
  src/SuperCopyPaste.Platform/   RegisterHotKey, clipboard, SendInput, foreground app
  src/SuperCopyPaste.App/        WinUI 3 window, tray icon, onboarding, settings, licensing
  tests/SuperCopyPaste.Tests/    SpecCaseTests.cs runs ../spec/test-cases
  packaging/                     MSIX manifest (Microsoft Store + sideload), installer
```
