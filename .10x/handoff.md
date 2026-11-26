# Current Handoff

> Each session overwrites "Current Handoff". Earlier handoffs are kept in the History section.

## From: Orchestrator (Opus), Phase 3 session → To: the next Phase 3 session
**Date:** 2026-11-26
**State: PAUSED by the user** after exploration step 3 (decisions.md 2026-11-26). Branch `phase-3-traders`, last commit holds this handoff.

### Where Phase 3 stands
- Done: ST1-LH (no drift); Phase 3 headers and traders (dccf2b8, advisor header review); thresholds fixed (03fd2dd); gate and explore analysis `phase3_sanity` (a3e8653); configs A, P-on, P-off, F; REPRO passed; diagnostics D1/D3 (548004f).
- Exploration on config F, seeds 401-500, three rounds (defaults; step-2 grid; step-3 grid): no point meets every target. ST3-F (two-sided >= 0.99) fails wherever ANCHOR-F passes; D1: informed takes empty the book in 81-96% of one-sided steps. Advisor reviews 4 and 5.
- User chose path B (a per-step participation limit for the informed trader) and then **paused** on the ANCHOR-F power figures. Resume only on the user's word; the sketch and the open questions are in decisions.md 2026-11-26.
- No reserved seed block used in Phase 3. Next free: 50,100-50,199. Exploration seeds 401-500 used three times (four if B runs); 501-999 unused.
- Not done: attempt 1, walkthrough, exit review, final review, inventory-price correlation re-check (reported in M and F by the gate).
- Doubt to disclose in the walkthrough: T1's trader unit tests were written with the code, not seen failing first; 7 mutation checks were used as the substitute.

---

## From: Orchestrator (Opus), Phase 2 session → To: the Phase 3 session
**Date:** 2026-11-25
**Phase:** 2 approved by the user and merged into `master` (2026-11-25). Phase 3 starts from a new branch off `master`. Walkthrough: `.10x/reviews/phase-2-walkthrough.md`.

### State
- Sanity attempt 1 (seeds 50,000-50,099) passed the gate. The next free sanity block is 50,100-50,199.
- Exit review done on Opus. The user no longer has Fable; `.claude/agents/advisor.md` says `model: opus` (decisions.md 2026-11-24). Still ask the advisor to state its model on its first line.
- Noise default `lifetime_mean_steps` is 30 (was 20). The Phase 2 maker numbers hold for 30 only.
- `EQUILIBRIUM_EXPECTED_TEST_CASES` = 255 (302 CTest tests). Python: 127 tests.

### First tasks for the Phase 3 session
1. **Long-horizon ST1 diagnostic: DONE 2026-11-25** on branch `phase-3-traders`: no material drift (decisions.md; report `.10x/sanity/phase-2-st1-long-horizon-report.md`). Exploration seeds 1-400 now used; next free exploration seeds start at 401 (401-500 were the pre-declared extension, now unused).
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
- MK1 (total maker PnL) stays reported only in every later phase (user, 2026-11-25).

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
