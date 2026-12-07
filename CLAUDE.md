# CLAUDE.md: SuperCopyPaste monorepo

## Map

| Path | What | Read before touching |
|---|---|---|
| `spec/` | Source of truth for behavior, formats, editions, licensing | always |
| `spec/test-cases/` | JSON scenarios every edition must pass | when changing behavior |
| `macos/` | Swift, two targets (Direct, AppStore) sharing `Shared/` | `macos/CLAUDE.md` |
| `windows/` | C# (planned); interim build comes from `linux/` | `windows/CLAUDE.md` |
| `linux/` | Python app, reference implementation, interim Windows | `linux/CLAUDE.md` |
| `web/` | Website / checkout / license server (planned) | `spec/licensing.md` |
| `FEATURES.md` | Feature × edition status | update with every feature |

## Golden rules

1. **Spec first.** Behavior changes go into `spec/` (with a rule ID) in the same commit
   as the code. If code and spec disagree, ask which one is right before changing either.
2. **Same behavior everywhere.** A feature is done on an edition when its spec test
   cases pass there and `FEATURES.md` is ticked.
3. **Never lose the user's clipboard** (PASTE-3, PASTE-7, STORE-9).
4. **Every slot operation goes through the coordinator** (LOCK-1).
5. **No content in logs or servers** (EVENT-2, licensing.md, sync.md).
6. **Native per platform.** Port logic and edge cases from the reference; write idiomatic
   Swift / C#, not translated Python.
7. **App Store target: no Accessibility APIs** (spec/platforms/macos.md AS-1).

## Workflows

**New feature**
1. Add the rule(s) to the right spec file with new IDs.
2. Add scenarios to `spec/test-cases/` where testable.
3. Implement on one edition (usually `linux/` first, since it runs here and has fakes).
4. Run that edition's tests (including the spec cases). Add a FEATURES.md row.

**Port a feature** to another edition: read the rule IDs, read the reference code, implement
natively, make the spec cases pass, tick FEATURES.md.

**Fix a bug**: if the spec was wrong or silent, fix the spec first; add a test case that
fails before the fix.

## Commands

```bash
# Python (Linux + interim Windows)
cd linux && pip install -e ".[dev]" && python -m pytest -q      # unit + spec cases
cd linux && bash tests/e2e_x11/run_e2e.sh                         # real X11 end-to-end (Xvfb)

# macOS (on a Mac)
cd macos && xcodegen generate && xcodebuild -scheme SuperCopyPaste-Direct test

# Windows native (later)
cd windows && dotnet test
```

## Releases

Tags `linux-v*`, `windows-v*`, `macos-v*` trigger the matching workflow in
`.github/workflows/`. Signing secrets live in GitHub Actions secrets; never commit
certificates, keys, `.env` files or App Store Connect API keys.
