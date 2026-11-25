# Current Handoff

> Each session overwrites "Current Handoff". Earlier handoffs are kept in the History section.

## From: Orchestrator (Opus), Phase 2 session → To: the user (gate), then the Phase 3 session
**Date:** 2026-11-25
**Phase:** 2 complete on `phase-2-engine`, awaiting the user's approval. Do NOT merge to `master` without it. Walkthrough: `.10x/reviews/phase-2-walkthrough.md`.

### State
- Sanity attempt 1 (seeds 50,000-50,099) passed the gate. The next free sanity block is 50,100-50,199.
- Exit review done on Opus. The user no longer has Fable; `.claude/agents/advisor.md` says `model: opus` (decisions.md 2026-11-24). Still ask the advisor to state its model on its first line.
- Noise default `lifetime_mean_steps` is 30 (was 20). The Phase 2 maker numbers hold for 30 only.
- `EQUILIBRIUM_EXPECTED_TEST_CASES` = 255 (302 CTest tests). Python: 127 tests.

### First tasks for the Phase 3 session (after the user approves Phase 2 and it is merged)
1. **Long-horizon ST1 diagnostic** (exit-review item 4), before any Phase 3 work.
   - Exploration seeds only, from 1-999 (300 used so far).
   - Commit the threshold first.
   - Proposed design: 100 seeds, 50,000 steps, consecutive 3,000-step windows after burn-in, and the across-seed CI of the slope of ln(mean spread) against window index.
   - Why: attempt 1's ST1 CI excluded 0 (N +0.014, M +0.005).
2. **Phase 3 header review** with the advisor:
   - per-seat streams keyed by seat index (advisor item 11);
   - one lagged oracle per informed trader, with its lag fixed;
   - the `OrderId` gap side channel listed as a limitation.
3. **Re-check the inventory-price level correlation** once informed traders exist. It is open: D6/D7 refuted the quote-removal explanation.

### Facts learned
- The `advisor` agent fell back silently from Fable to Opus once. Its model line was the only sign.
- `phase2_sanity explore` cannot compute a maker number, and a test enforces this. Keep that separation for later phases' exploration.
- `EngineStats` counters are cumulative over the run, not per step.
- Git Bash heredocs that contain backticks and apostrophes have failed to parse. Write files with the Write tool, or run a script file.
- Build the sanity runner from a clean committed tree (`gcc-release`); `run_meta.json` records `-dirty` otherwise.
- Parallel drivers need separate build trees (`cmake --preset X -B build/<name>` works).
- No WSL. MSVC through `scripts\msvc.cmd` from PowerShell; MinGW g++ 13.2; no local Emscripten (the WASM job is CI-only).
- Python edit scripts must use `encoding="utf-8"`.

### Carried to later phases
- Phase 4a: `--seats`, and the paired seat swap (the CRN property is tested in `tests/core/test_engine_crn.cpp`).
- Phase 4b header review: ADR-007's `ref(t)` at the start of the arrival phase is not observable through `BookView` (advisor item 12); the same holds for the maker's sigma estimate. Settle the ADR-007 open items; check that `a` is about 0 with informed traders off.
- Phase 4c: `--mode learn`. Fix `lambda` (for `eta`) and the pilot for `S` before any learning run; learning runs skip seeds 50,000-50,999.
- Phase 6: test-seed count `n` from a power calculation on training seeds, recorded before the first test run.
- Phase 7: verify Hart & Mas-Colell (2000) section 4(c), Hannan (1957), Moulin & Vial (1978) before citing.
- Limitations list:
  - a maker that cancels and reposts every step queues behind older noise orders at its price;
  - an order with lifetime 1 is never seen by a maker;
  - pnl_fund means nothing without informed traders.
- Open user decision: whether MK1 (total maker PnL) should gate in later phases.

### Confirm with the user before doing
- Merging to `master`. Making the repo public (Phase 7). Any change to `RevisedPortfolioWebsite`, and deploying (Phase 8).

---

## Handoff History

### Orchestrator, Phase 2 session (2026-11-13 to 2026-11-25)
T1-T10 done; attempt 1 passed the gate; exit review on Opus with all blocking items done; walkthrough written; awaiting user approval.

### Orchestrator, Phase 1 session → Phase 2 session (2026-11-13)
Phase 1 approved and merged; Phase 2 to start with headers and the config table refactor.

### Orchestrator, Phase 0 session → Phase 1 session (2026-11-13)
Phase 0 approved and merged. Phase 1 to start with headers, advisor review, then drivers; differential fuzz test the key test.

### Orchestrator, Phase 0 mid-session (2026-11-12/13)
Advisor pre-phase review applied (5 blocking), ADRs accepted, spec 2.1. T1-T7 done; CI green.

### Advisor (Fable) → Orchestrator (Opus), 2026-11-11
Spec revision 2 approved; Phase 0 to start with ADRs, agent definitions, `CLAUDE.md`, then the build skeleton.

### init-project → First active role (2026-11-11)
Project state initialized.
