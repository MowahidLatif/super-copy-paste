# CLAUDE.md: Windows edition

Read first: `../spec/README.md`, `../spec/behavior.md`, `../spec/platforms/windows.md`.

- Until the native app exists, Windows ships from `../linux/` (Python). Fix Windows bugs
  there (`../linux/src/supercopypaste/platform/windows.py`).
- When building the native app: follow the planned layout in `README.md`; port logic from
  `../linux/` (engine.py, platform/windows.py has every Win32 detail), not its structure.
- `SuperCopyPaste.Core` must have no Windows UI dependencies and must pass every case in
  `../spec/test-cases/` (format: `../spec/test-cases/README.md`).
- Every slot operation goes through the coordinator (LOCK-1). Never lose the user's
  clipboard (PASTE-3, PASTE-7, STORE-9).
- When a feature is done, tick the Windows column in `../FEATURES.md`.
