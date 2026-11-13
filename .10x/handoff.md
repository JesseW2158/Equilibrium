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

### Update 2026-11-13
- Advisor review done; all changes applied; ADRs Accepted; spec rev 2.1 (d92bbc5, d28dfb5).
- T2 and T3 dispatched in parallel, each in its own git worktree (`isolation: worktree`, `driver` agent type). On return: verify each in its worktree, commit there, merge both branches into `phase-0-setup` (their `tests/CMakeLists.txt` edits are in separate hunks), rebuild and test on gcc and msvc.
- Then T5 CI, repo creation and push, CI green, advisor exit review (use the `advisor` agent type), walkthrough.

### Carried forward from the advisor's Phase 0 review (for later phases)
- Phase 1: `submit()` must report STP-cancelled resting ids and the resting remainder (ADR-001). Consider a book-enforced post-only flag; `FixedSpreadMaker` falling back to last trade could otherwise cross a one-sided book.
- Phase 2: ledger uses checked arithmetic (ADR-001). Engine drops orders priced outside `[1, 10^9]`. Fixed arrival slot list and `ArrivalOrder` stream (ADR-003, ADR-004). `--log summary` needs online max drawdown and mean squared inventory in the core. Extend the dependency guard so only `informed_trader` may include the oracle header (ADR-003).
- Phase 2 (from the exit review): one table driving both JSON parse and `toJson`, plus a compile-time trip-wire, as the first task before adding config sections. A Release/RelWithDebInfo preset and CI job; decide which preconditions stay checked when `assert` is off. CMake options to build the core alone, with tests off, for the Emscripten job. A non-throwing error path in the core for ledger overflow (Emscripten aborts on `throw`). Replace the guard's blocklist with an allowlist when adding the oracle-header rule. A compile definition for the fixture directory instead of `__FILE__`.
- Phase 4b: settle the ADR-007 open items (does the reservation quote override placement; minimum rival size) before any 4b result; check that `a` is about 0 with informed traders off.
- Phase 4c: fix `lambda` (for `eta`) and the pilot for `S` before any learning run (ADR-005).
- Phase 6: the test-seed count `n` comes from a power calculation on training seeds, recorded before the first test run (ADR-006).
- Phase 7: verify Hart & Mas-Colell (2000) sec. 4(c), Hannan (1957) and Moulin & Vial (1978) before citing.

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
