# Current Handoff

> Each session overwrites "Current Handoff". Earlier handoffs are kept in the History section.

## From: Orchestrator (Opus), Phase 0 session → To: Orchestrator (next session or resume)
**Date:** 2026-11-12
**Phase:** 0 — Skeleton and workflow, in progress on branch `phase-0-setup`

### Where Phase 0 stands
- Done and committed: ADR-001..007 (status *Proposed*, awaiting advisor), public headers `core/include/equilibrium/{rng,config}.hpp` and `io/include/equilibrium_io/config_json.hpp`, `CLAUDE.md`, `.claude/agents/{driver,advisor}.md` (a88aed2); Python `uv` skeleton, verified by the orchestrator (d2fa8a4).
- Running or partly done: advisor review of ADRs and headers; driver T1 (CMake skeleton, presets, dependency guard, `runner --help`); its files are on disk, uncommitted. Both were interrupted once by the 5-hour usage limit and resumed.
- Next: apply the advisor's change list to the ADRs and headers, then mark the ADRs Accepted. Verify T1 yourself (gcc and msvc presets), then commit. Then T2 (`Rng` implementation and tests) and T3 (`Config` validation, JSON parsing, `runner --config`) in parallel, each with its own build directory. Then T5 (GitHub Actions CI).
- After local MSVC and g++ builds are green: create the private repo `JesseW2158/Equilibrium` and push `master` and `phase-0-setup` (the user approved this on 2026-11-11, conditional on a green local build). Then make CI green.
- Exit: advisor diff review, using the `advisor` agent type, which confirms the frontmatter `model: fable` loads. Then `.10x/reviews/phase-0-walkthrough.md`, then stop for user approval.

### Facts learned
- The `fable` model is accepted by the Agent tool (the request reached the API as `claude-fable-5-2`).
- `driver` and `advisor` agent types load from `.claude/agents/` in sessions started after they were created.
- No WSL. Local compilers: MSVC (VS Build Tools 2026, through `scripts\msvc.cmd`) and MinGW g++ 13.2. Clang and Linux GCC run only in CI.
- Usage limits can kill agents mid-task. Commit verified work promptly.

### Confirm with the user before doing
- Making the repo public (Phase 7). Any change to `RevisedPortfolioWebsite`, and deploying (Phase 8).

---

## Handoff History

### Advisor (Fable) → Orchestrator (Opus), 2026-11-11
Spec revision 2 approved; Phase 0 to start with ADRs, agent definitions, `CLAUDE.md`, then the build skeleton. Open question then: what to do with `Equilibrium.md`; resolved (the user deleted it).

### init-project → First active role (2026-11-11)
Project state initialized.
