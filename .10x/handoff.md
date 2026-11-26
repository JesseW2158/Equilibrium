# Current Handoff

> Each session overwrites "Current Handoff". Earlier handoffs are kept in the History section.

## From: Orchestrator (Opus), Phase 3 session → To: the Phase 4a session
**Date:** 2026-11-26
**Phase:** 3 work is done on branch `phase-3-traders`, final review done; pending: CI on the final HEAD after the final-review fixes, then the user's approval and merge. **Gate: FAIL on ST3-F (pooled 0.9812 < 0.99), declared in advance; every check of the spec's Phase 3 sanity text passes (P1, P2).** The user exited Phase 3 with the failed item reported as found. Walkthrough: `.10x/reviews/phase-3-walkthrough.md`. Do not start Phase 4a until Phase 3 is merged.

### What Phase 4a inherits (advisor review 8; decisions.md 2026-11-26; ADR-008; `config.hpp` header note)
1. **Population:** `configs/phase3_f.json` (path-B point b01: three informed seats at lags 0/5/20, entry 3.0, exit 1.0, order_qty 10, inventory_cap 10,000, max_participation 0.5; one institutional TWAP trader, parent 500, duration 100, 10 slices, gap 400, limit offset 10). It fails ST3-F and has the limitations listed below. The `config.hpp` defaults for the informed and institutional traders are not a tested population.
2. **Horizon:** anchoring was verified to 10,000 steps only, and only with three informed seats (one seat, P-on, is not anchored: d 0.581). A longer run must re-check ANCHOR and CAPSHARE before relying on F.
3. **Baseline:** the half-spread-2 fixed-spread maker loses 4.4 ticks per share in F (MK2-F -4.42 [-5.81, -3.13]). A 4b win over an untuned maker is therefore too good by construction. In 4a, tune the widths on training seeds first.
4. **One-sided book:** about 2% of steps (1.9% in the attempt), the last taker is always noise or institutional flow (by construction under ADR-008; DX-2 does not establish the cause of the one-sided steps), so 4b's no-rival fallback is exercised.
5. **Seeds:** reserved 50,000-50,299 used (Phase 2 50,000-50,099; Phase 3 attempt 1 50,100-50,299); next block 50,300. Exploration seeds used: 1-500 and 601-700 (501-600 and 701-900 unused; 901-999 plumbing only, per the thresholds revision note).
6. **Limitations of F:**
   - ST3-F fails (pooled 0.9812; per-seed minimum 0.9633, seed 50176).
   - b01's only out-of-sample test is attempt 1 (its 701-900 confirmation never ran).
   - P1 and P2 hold for max_participation 0.5 only.
   - Informed seats lag V in stressed steps: mean abs(ref - V) 33.75 ticks stressed, 6.71 quiet.
   - The ST3-F threshold was carried over from Phase 2 without a rationale for a taker-heavy market (the advisor's miss).
   - ANCHOR-F is underpowered near d of 0.05; b01's 0.054 could fail on another block.
   - The `OrderId` gap side channel; open parents at run end are censored.
7. **Still open from Phase 2:** the cause of the positive corr(q_{t-1}, dref_t) in config M (0.0042 [0.0029, 0.0055] on the Phase 3 attempt seeds).
8. **Carried from Phase 2, unchanged:** Phase 4a `--seats` and the paired seat swap (CRN tested in `tests/core/test_engine_crn.cpp`); Phase 4b header review: ADR-007's `ref(t)` is not observable through `BookView`, and the same holds for the maker's sigma estimate; Phase 4c: `--mode learn`, fix `lambda` and the pilot for `S` before any learning run, learning runs skip seeds 50,000-50,999; Phase 6: test-seed count n from a power calculation on training seeds; Phase 7: verify Hart & Mas-Colell (2000) section 4(c), Hannan (1957), Moulin & Vial (1978) before citing. MK1 stays reported only.

### Not done in Phase 3
- CI: run 45779090154 is green on all 7 jobs at ec05bb6, the last code commit before the final-review fixes. The walkthrough is committed (86d70d7). Pending: CI on the final HEAD after the final-review fixes (they change code).
- The user's approval and the merge into `master`.
- The walkthrough's disclosures cannot name the test cases that caught the 7 T1 mutants (the driver's report gives only counts).

### Facts learned
- The advisor agent has no shell: it cannot run anything, so every number it quotes must come from files the orchestrator gives it or from reports.
- Drivers' parsing of markdown tables with escaped pipes (the gate report has `\|` inside cells) is unreliable. Verify numbers against the reports, not against a driver's table summary.
- Scratch directory `C:\eqb` was left on disk for the user to delete.
- `phase3_sanity explore` and the DX module cannot compute any maker number; a test enforces it. Keep that separation.
- Build the sanity runner from a clean committed tree (`gcc-release`); `run_meta.json` records `-dirty` otherwise.
- The advisor still states its model on its first line (Opus since 2026-11-24).

### Confirm with the user before doing
- Merging to `master`. Making the repo public (Phase 7). Any change to `RevisedPortfolioWebsite`, and deploying (Phase 8).

---

## Handoff History

### Orchestrator, Phase 3 session, paused after exploration step 3 (2026-11-26)
Exploration on F failed three rounds; the user chose path B (participation limit) and paused; resumed later the same day on three conditions. Superseded by the handoff above.

### Orchestrator (Opus), Phase 2 session → Phase 3 session (full text, 2026-11-25)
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
