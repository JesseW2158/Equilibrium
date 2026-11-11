# Current Handoff

> This file tracks the context passed from one role to the next. Each role overwrites the "Current Handoff" section when passing work forward. Previous handoffs are preserved in the History section below.

## From: Advisor (Fable) → To: Orchestrator (Opus)
**Date:** 2026-11-11
**Phase:** Brainstorming → Phase 0 (spec approved by the user 2026-11-11)

### Context
The design spec and delivery plan are at `.10x/specs/2026-11-11-equilibrium-design.md` (revision 2). It supersedes `Equilibrium.md` wherever they differ; section 2 of the spec lists all 14 differences and why.

The biggest departures from the brief: several market makers compete in one book; the adaptive maker uses a competitive dealer model, not Avellaneda-Stoikov, which is not built at all; the project ends with a watch-only browser demo.

The spec is approved and committed on branch `phase-0-setup`. Work one branch per phase; merge to `master` only after the user approves that phase's gate.

### What to do first
1. Read the spec in full, then `.10x/decisions.md`.
2. Write ADR-001 to ADR-007 (titles in spec section 7, Phase 0). Send each to the advisor before accepting it.
3. Create `.claude/agents/driver.md` (`model: sonnet`) and `.claude/agents/advisor.md` (`model: fable`, read-only tools), and a `CLAUDE.md` with build commands and the hard rules.
4. Run one advisor dispatch end to end to confirm the model setting works.
5. Then the rest of Phase 0.

### Machine facts
- Windows 11. cmake 4.4.4, ninja, VS Build Tools 2026 (`cl` is not on PATH; use the Visual Studio generator or a developer shell), Strawberry g++, Python 3.14, uv, gh, wsl.
- Local git repo on `master`, no remote.

### Browser demo: what it means for Phases 0-7
The project ends with a watch-only demo on the portfolio site (spec section 4.12, Phase 8). It is built last, but three rules apply from the first line of code:
- `equilibrium_core` depends only on the standard library: no file I/O, no `<iostream>`, no `<filesystem>`, no threads, no JSON library.
- `step()` is the engine's public unit; the engine never owns the loop.
- A WebAssembly build job joins CI in Phase 2.

### Confirm with the user before doing
- Creating the private GitHub repo and the first push (Phase 0).
- Making the repo public (Phase 7).
- Any change to `C:\Users\jesse\GitHub\RevisedPortfolioWebsite`, and deploying the demo (Phase 8).

### Open Questions
- `Equilibrium.md` (the original brief) is untracked. The repo becomes public in Phase 7, so ask the user whether to commit it, move it under `docs/`, or keep it out of the repo.

---

## Handoff History

### init-project → First active role (2026-11-11)
Project state initialized. Ready for the first role to begin work.
