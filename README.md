# SuperCopyPaste

Ten numbered clipboard slots. Select something, press **⌃⌥3** (Ctrl+Alt+3 on
Windows/Linux) and it's saved in slot 3. Press **⌃⌘3** (Ctrl+Alt+Shift+3) to paste it
anywhere. Your normal copy/paste never changes.

## Editions

| Edition | Folder | Language | Ships through | Status |
|---|---|---|---|---|
| macOS Direct | [`macos/`](macos/) (Direct target) | Swift | Website download | Project set up; code to be written |
| macOS App Store | [`macos/`](macos/) (AppStore target) | Swift | Mac App Store | Project set up; code to be written |
| Windows | [`windows/`](windows/) | C#; interim: Python from `linux/` | Website, Microsoft Store | Interim build written, not yet run on Windows |
| Linux | [`linux/`](linux/) | Python | Website download | Working, tested on X11 |

## Repo layout

```
spec/        how the app must behave: the source of truth for every edition
  test-cases/  scenarios every edition must pass
macos/       Swift: Shared/ (both editions), Direct/, AppStore/, Tests/
windows/     C# (planned); ships from linux/ for now
linux/       Python app (Linux + interim Windows), also the reference implementation
web/         website, checkout, license server (planned)
FEATURES.md  feature × edition checklist
CLAUDE.md    how to work in this repo with Claude Code
.github/     build and release pipelines, one per platform
```

## Working on it

Start with [`spec/README.md`](spec/README.md) and [`CLAUDE.md`](CLAUDE.md). Typical
requests to Claude Code:

- "Implement STORE-9 from spec/behavior.md in `linux/` and tick FEATURES.md."
- "Port the central lock (LOCK-1…7) to `macos/`, make the spec test cases pass."
- "Build milestone 1 from `macos/README.md`."

## Releases

Tag a platform to build and release it on its own:
`linux-v0.5.0`, `windows-v0.5.0`, `macos-v0.1.0` (see `.github/workflows/`).
# super-copy-paste
