---
description: Plan and implement tray/menu-bar controls, trial/license gating, and edge-case hardening (rapid paste, non-text clipboard preservation, stuck modifiers) for SuperCopyPaste.
---

You are working on **SuperCopyPaste**, a 10-slot desktop clipboard manager (slots `0–9`) where normal `Ctrl+C` / `Ctrl+V` / `⌘C` / `⌘V` stay untouched and slot operations restore the user's normal clipboard.

### Mode & Guardrails
- **Default mode is PLAN ONLY:** Do NOT edit files, install packages, or run destructive/mutating commands until the user explicitly approves the plan.
- **Scope:** Focus on the Python codebase and active/interim OS targets (**Linux**, **Windows**, and **macOS**). Do **not** start native Swift (macOS) or C# (Windows) apps unless explicitly requested.
- **Inspect first:** Read the relevant codebase files, tests, packaging/build scripts, and `CLAUDE.md` before proposing the plan.

### Required Workstreams to Cover
1. **Menu-Bar / System-Tray Controls**
   - Run UI/tray event loops safely without starving hotkey listeners or clipboard workers.
   - Provide quick actions: status/active slot summary, `Open Control Window`, `Pause/Resume Hotkeys`, `Inspect/Clear Slots`, `License Status`, and `Quit`.
   - Keep tray/menu actions thin wrappers over shared controller/daemon logic.

2. **Trial & License Gating**
   - Support a 7-day trial window and `$20 lifetime` / `$10/year` license validation cleanly without locking out legitimate users on clock jitter or temporary offline states.
   - Enforce gating at the command/action layer (not inside low-level OS event hooks) so hook stability is never compromised.
   - Store trial/license state cleanly per OS config/data conventions.

3. **Edge-Case Hardening & Tests**
   - **Rapid pasting:** Serialize/queue paste operations so back-to-back pastes don't race on clipboard snapshots, interleave keystrokes, or overwrite newer clipboard states with stale restore timers.
   - **Non-text / rich content:** Preserve non-text clipboard formats (images, files/URIs, rich formats) on the normal clipboard when storing/pasting text slots, and handle empty selections/clipboards gracefully.
   - **Modifier keys stuck down:** Ensure synthetic paste releases/avoids leaking `Ctrl`, `Alt`, `Shift`, `Cmd`, or `Option` after hotkeys trigger.

### Output Format Before Approval
Present a concise, actionable plan containing:
1. **Codebase Findings:** Key modules, entry points, OS adapters, and existing tests you inspected.
2. **Proposed Architecture & Changes:** File-by-file plan for tray/menu-bar, trial/license gating, and the three edge cases.
3. **Verification & Manual OS Test Checklist:** Automated unit/integration tests plus step-by-step checks for Linux, Windows, and macOS.
4. **Open Questions / Assumptions:** Any ambiguities or OS-specific constraints before writing code.

End by asking for approval to implement the plan. Once approved in a follow-up message, implement the changes, update/add tests, and report what was changed and what still requires manual testing on physical macOS/Windows hardware.