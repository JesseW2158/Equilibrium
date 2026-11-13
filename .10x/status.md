# Project Status

## Project: Equilibrium
**Current Phase:** Phase 0 — Skeleton and workflow (in progress, branch `phase-0-setup`)
**Last Updated:** 2026-11-11 by orchestrator (Opus)
**Health:** On Track

## Progress

### Done
- [x] Project state initialized (commit 51a6428)
- [x] Design spec revision 2 approved by the user 2026-11-11
- [x] `Equilibrium.md` deleted by the user (never committed)
- [x] ADR-001..007 drafted (status Proposed), Phase 0 public headers, `CLAUDE.md`, `.claude/agents/{driver,advisor}.md` (commit a88aed2)

### In Progress (Phase 0 tasks)
- [ ] Advisor review of ADRs and headers (also tests the `fable` model setting)
- [ ] T1 CMake skeleton, presets, dependency guard, `runner --help` (driver)
- [ ] T4 Python `uv` project, ruff, pytest (driver)
- [ ] T2 `Rng` implementation, moment and determinism tests (after T1)
- [ ] T3 `Config` validation, JSON parsing, `runner --config` (after T1)
- [ ] T5 GitHub Actions CI (after T1-T3)
- [ ] Create private repo and push (user approved: after local MSVC + g++ green)
- [ ] CI green on GCC, Clang+ASan/UBSan, MSVC, Python
- [ ] Advisor exit review; `.10x/reviews/phase-0-walkthrough.md`; user approval

### Pending
- [ ] Phase 1 — Order book
- [ ] Phase 2 — Generator, ledger, engine, one fixed-spread maker, logger
- [ ] Phase 3 — Informed and institutional traders
- [ ] Phase 4a — Competing fixed-spread makers
- [ ] Phase 4b — Competitive dealer model
- [ ] Phase 4c — Learner and equilibrium checks
- [ ] Phase 5 — Stylized facts
- [ ] Phase 6 — Analysis
- [ ] Phase 7 — Packaging
- [ ] Phase 8 — Watch-only demo (8a bindings in this repo, 8b page in `RevisedPortfolioWebsite`)

### Not applicable (lean process)
- DBA: no database
- Security: no network input, no users, no secrets
- SRE: no running service

### Blocked
(none)

## Risks
- Adaptive maker may not beat a tuned fixed-spread maker. Accepted: report the result either way.
- A result that looks too good is treated as a bug or leak until the advisor clears it.
- Many interacting agents make failures hard to localize: one idea per phase, each gated by its sanity check.
- User must be able to defend agent-written code: walkthrough gate at the end of every phase.
- No local Clang or Linux GCC: those compilers are checked only in CI.
- Full list: spec section 8.
