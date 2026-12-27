# Project Status

## Project: Equilibrium
**Current Phase:** Phase 8a (demo bindings) is approved and merged to master (2026-12-26). 8b (the page) is live at https://jesse-h-wang.vercel.app/play/equilibrium/ (2026-12-26; `.10x/reviews/phase-8b-walkthrough.md`). Branch `phase-8b`, with these notes, is approved and merged to master. Phase 7 (packaging) is approved and merged to master (2026-12-26), and the repo is public. Phases 5 and 6 are approved and merged to master (2026-12-26). The headline test, the sensitivity grid and the charts are done (2026-12-26; `.10x/reviews/phase-6-walkthrough.md`). Phase 4c is merged to master.
**Last Updated:** 2026-12-26 by orchestrator (Opus)
**Health:** On Track.

## Progress

### Done
- [x] Project state initialized (commit 51a6428)
- [x] Design spec revision 2 approved by the user 2026-11-11
- [x] `Equilibrium.md` deleted by the user (never committed)
- [x] ADR-001..007, Phase 0 public headers, `CLAUDE.md`, `.claude/agents/{driver,advisor}.md` (a88aed2)
- [x] Advisor review of ADRs and headers: CHANGES REQUIRED (5 blocking), all applied; ADR-001..007 Accepted (d92bbc5)
- [x] Spec revision 2.1: 4.3 (two regime-switch probabilities) and 4.9 (equilibrium claim) amended with user approval
- [x] T4 Python `uv` project, verified (d2fa8a4)
- [x] T1 CMake skeleton, presets, dependency guard, `runner --help`; verified 12/12 on gcc and msvc (29ba897)
- [x] T2 `Rng` + tests + guard for hard rule 5; T3 `Config`, JSON, `runner --config` (parallel worktrees, merged 65338db, 5077f33)
- [x] T5 CI workflow (orchestrator, 1c07000); private repo `JesseW2158/Equilibrium` created, `master` and `phase-0-setup` pushed
- [x] First CI run failed: guard script used `IN_LIST` without `cmake_minimum_required` under CMake 3.31; two WILL_FAIL self-tests passed vacuously. T6 fixed it; every expected-failure test now checks exit code and message (dfbe251). CI green on all jobs.
- [x] Advisor exit review (`advisor` agent type, ran on claude-fable-5-2): CHANGES REQUIRED, 3 blocking. Items 1, 2, 4, 8 fixed by orchestrator (f574e76).
- [x] T7: tests no longer pin defaults; golden vectors for portable samplers; guard and harness hardening; `-Wsign-conversion`; CI timeouts (d45cce6). 96/96 locally (g++, MSVC, CMake 3.29); CI green on all 5 jobs (run 43375151859)
- [x] Walkthrough `.10x/reviews/phase-0-walkthrough.md`

### Phase 1 (approved 2026-11-13)
- [x] Headers `types.hpp`, `order_book.hpp` drafted (3f46211)
- [x] Advisor header review: CHANGES REQUIRED (2 blocking, documentation only), all applied; ADR-001 amended for the id index (21f87a6)
- [x] Guard self-tests for the `nlohmann/` prefix and `random_device` (e0d74bd)
- [x] T1 driver: `OrderBook` + 34 unit tests (7f6ee62). Verified by orchestrator: 132/132 gcc and MSVC
- [x] T2 driver: blind reference book, fuzz harness, 13 mutation self-tests, coverage minimums (2b43af2)
- [x] Differential test wired; first run against the real book: no mismatch, default tier 3x10^5 ops (8.9 s gcc, ~30 s MSVC) and hidden long tier 10^7 ops (5 min 52 s gcc). 141/141 ctest gcc and MSVC. `[slow]` cases get a 600 s timeout
- [x] CI run 43528021696 green on all 5 jobs (GCC, Clang ASan+UBSan, MSVC, Python 3.12, 3.14)
- [x] Advisor exit review: APPROVE, no blocking items; non-blocking notes applied (record: `.10x/reviews/phase-1-advisor-reviews.md`)
- [x] Five mutants of the real book run locally and reverted: four caught at seed 1 within 15 ops; one (empty level left behind) hangs and is caught only by the timeout
- [x] Walkthrough `.10x/reviews/phase-1-walkthrough.md`
- [x] User named the brief's four cases; spec 7 amended, three named unit tests added (144/144 gcc and MSVC)
- [x] User approved Phase 1 (2026-11-13); merged into `master`

### Phase 2 (approved 2026-11-25)
- [x] Headers drafted (2d9944d); advisor header review (Fable): CHANGES REQUIRED, 4 blocking; header items applied (4dca242); record `.10x/reviews/phase-2-advisor-reviews.md`
- [x] ADR-002 wording amendment, spec revision 2.2 (4.3 wording); ADR-006 note reserving sanity seeds 50,000-50,999 (6d7cccd)
- [x] Sanity thresholds fixed and committed alone before any run (a58238d): `.10x/sanity/phase-2-thresholds.md`
- [x] T7 Python `metrics.py`, 55 tests (b3182de); verified 56 passed, ruff clean
- [x] T1 config table refactor + `seats` (94d9d59); gcc 168/168, MSVC fast green; CI green on all 5 jobs
- [x] T2 MarketGenerator, FundamentalOracle, NoiseFlow (f1bf6d2); bit-exact draw replay; gcc and MSVC 190/190 fast
- [x] T3 Ledger, checked arithmetic, exact invariant sum (c151f2e); private header `core/src/ledger_detail.hpp` for tests; 207/207 fast
- [x] T4 BookView, FixedSpreadMaker, 20,000-book property test (c043ef2); 227/227
- [x] T5 SimulationEngine, makeSeats, 14 engine test cases incl. ledger-overflow halt (42878ad). gcc and MSVC 243/243. SummaryAccumulator moved to T8
- [x] T6 Dependency guard allowlist + agents/ oracle and seed-token rules (advisor item 4). gcc and MSVC 258/258
- [x] T8a SummaryAccumulator (101dfe8); 264/264. CI green on all 5 jobs incl. ASan+UBSan (run 45544463690, covers T5-T8a)
- [x] T8b Runner run mode: --seed/--seeds/--steps/--out/--log; market/agents/trades CSV, summary.csv, run_meta.json with config hash and build-time git commit (67a2843); gcc, gcc-release, MSVC 301/301. Spec 4.11 `--seats` (Phase 4a) and `--mode run|learn` (Phase 4c) deferred
- [x] T9 gcc-release preset + CI job; EQUILIBRIUM_CORE_ONLY; core_smoke under Node in the WebAssembly CI job, emsdk 3.1.74 (99829aa). CI run 45546249078 green on all 7 jobs; under Node the smoke run gave 2,011 trades, as native g++ does for the same seed
- [x] T10a Python gate analysis `phase2_sanity.py`, 57 tests, checked with four planted bugs (2fc5b09)
- [x] T10 Exploration seeds 1-300: config N failed ST3 (0.982) at lifetime 20; default -> 30 (9c43bb6, decisions.md). Attempt 1 on 50,000-50,099: GATE PASS (3305ed1, `.10x/sanity/phase-2-attempt-1-report.md`)
- [x] Advisor exit review on Opus (Fable unavailable; user approved): CHANGES REQUIRED, 3 blocking, all done (3bcdca8, 683056b, 9ef584f). Record `.10x/reviews/phase-2-exit-review.md`
- [x] Exit diagnostics D0-D7 (683056b): no leak; two explanations refuted and reported as such
- [x] Same-count seat-swap CRN test (9ef584f); gcc and MSVC 302/302
- [x] Walkthrough `.10x/reviews/phase-2-walkthrough.md`
- [x] User approved Phase 2 (2026-11-25); merged into `master`. MK1 stays reported only

### Phase 3 (branch `phase-3-traders`; approved 2026-11-26, merged into `master` at 3120adb)
- [x] Long-horizon ST1 diagnostic (exit-review item 4): pre-registered (c2428d5, advisor review on Opus applied), analysis code fixed before the run (548f5cf, 31 tests). Seeds 301-400, 50,000 steps: NO MATERIAL DRIFT in all four cells (spread N 0.0003 [-0.0011, 0.0017] per 10,000 steps). Report `.10x/sanity/phase-2-st1-long-horizon-report.md`
- [x] Phase 3 headers and advisor header review (dccf2b8); thresholds fixed (03fd2dd); analysis and configs (a3e8653); REPRO passed
- [x] Exploration on F, seeds 401-500: defaults, step-2 grid, step-3 grid, D1/D3 (548004f): no point meets every target (decisions.md 2026-11-25/26)
- [x] Path B resumed by the user with three conditions (2026-11-26): ADR-008 informed participation limit (default 1.0, p = 1 byte-identical, REPRO 160/160 files, 1629eca); path-B grid on 601-700 (8 points + 4 p = 1 baselines): no point meets every item; config F fails the population items
- [x] Attempt 1 on 50,100-50,299 (n = 200, 78bf195), b01 chosen by rule, ST3-F failure declared in advance: **GATE FAIL on ST3-F alone** (pooled 0.9812 < 0.99; worst seed 0.9633). P1 (-170,694 [-208,180, -135,827]) and P2 (d -1.837 [-1.906, -1.769]) pass; ANCHOR-F 0.054 [-0.007, 0.116] passes; config M regression passes. No attempt 2 (decisions.md 2026-11-26)
- [x] Advisor exit review (review 8, Opus): CHANGES REQUIRED, 5 blocking, 5 non-blocking; no leak or accounting bug. User exit decisions: exit with the failed item reported as found; config F at b01 is the Phase 4a population; ADR-008 Accepted
- [x] DX-1..DX-3 (ec05bb6): one informed seat does not anchor the price (P-on d 0.581; DX-1 expectation not met); informed seats took from the emptied side in 67.8% of one-sided steps, and the last taker was never informed, which holds by construction under ADR-008, so ST3-F's cause is not established (DX-2); mispricing level 6.71 quiet / 33.75 stressed ticks (DX-3). Outputs `data/sim_results/phase3_dx/`
- [x] Walkthrough `.10x/reviews/phase-3-walkthrough.md` (committed, 86d70d7)
- [x] Seed blocks used: reserved 50,000-50,299 (next 50,300); exploration 1-500 and 601-700 (501-600 and 701-900 unused; 901-999 plumbing only)
- [x] CI run 45779090154 green on all 7 jobs at ec05bb6 (the last code commit before the final-review fixes). CI run 45783465936 green on all 7 jobs at 6d26ec6, the final HEAD after the final-review fixes. WASM smoke (both runs) under Node: 2,068 trades, core_smoke OK (exit-review item 1)
- [x] final-reviewer pass on the branch, then fixes (recorded in decisions.md before the Phase 3 merge)
- [x] User approved Phase 3 (2026-11-26); merged into `master`
- [ ] Still open from Phase 2: the cause of the positive inventory-price level correlation (corr(q, dref) 0.0042 in M on attempt 1; -0.0015 in F)

### Phase 4a (branch `phase-4a`)
- [x] Branch `phase-4a` off master 3120adb
- [x] ADR-009 (competing makers, tuned field as minimum-epsilon symmetric width equilibrium at eta = 0, markout at h = 0 against V, runner edge accounting). Advisor pre-phase review CHANGES REQUIRED (6 blocking), re-review APPROVE; Accepted (975f062, b5d893a)
- [x] User approved: spec 4.11 drops `--seats`; ADR-006 note on field tuning and later seeds (975f062)
- [x] Thresholds fixed and committed alone before any run (e503dc0), after advisor review 3 (5 blocking) and confirmation
- [x] T1 runner EdgeAccumulator, summary.csv in both log modes; T2 many-seats and queue-front engine tests (27005b7)
- [x] T3 Python config generator, markout/edge metrics, role-based Phase 3 definitions, tuning harness (38db762)
- [x] T4 gate analysis `phase4a_sanity` (explore and gate modes), the 17 gate configs for w* = 16 in `configs/phase4a/`, advisor review 5 changes (0331644); review 5 confirmed (874e772)
- [x] Timing on 901-999 (4e2da08); tuning matrix on 701-900: **w* = 16**, no symmetric pure equilibrium on the grid (Edgeworth-cycle pattern); recorded (30b0194); advisor review 4: TUNE-CONF failure predicted before any reserved run (b4f7d8d); user decision to run attempt 1 with it declared (57d1258)
- [x] Exploration on 501-600 (e7fa5a8): integrity passes; POP-T passes except **ST1-T FAIL at n = 100** (-0.031 [-0.053, -0.010]), declared at risk by the user (b3a5d95)
- [x] Attempt 1 on 50,300-50,499 (n = 200, runner b3a5d95): **GATE FAIL on TUNE-CONF (predicted) and WC-MARKOUT (not predicted)**; integrity, WC-FILLS, SEAT, LOOK, POP-T pass; out-of-sample g(w*) = 28,038 at argmax 10; no attempt 2; 50,500-50,699 released to later phases (6d765d4, `.10x/sanity/phase-4a-attempt1-report.md`)
- [x] Advisor exit review 6 (Opus): CHANGES REQUIRED; WC-MARKOUT mechanism qualified; REPRO missed before the attempt, disclosed (9750859)
- [x] REPRO run after the attempt (disclosed): 30 of 30 byte-identical at 3120adb and b3a5d95 (f9f9647)
- [x] Post-hoc WC breakdown, report only, expectations committed first (code ec29a83; results f9f9647)
- [x] Walkthrough `.10x/reviews/phase-4a-walkthrough.md`, handoff and status rewritten (committed in 527e42b)
- [x] Seed blocks used: reserved 50,000-50,499 (remaining 50,500-50,999, 500 seeds; the user must decide the reserved-seed budget for 4b and 4c before the 4b thresholds); exploration 1-999 used up except 901-999 (plumbing); later tuning and exploration use 1,000-49,999
- [x] final-reviewer pass on the branch (no blocking; 6 non-blocking fixed; gcc, gcc-release, MSVC 392/392, pytest 525)
- [x] User merge approval (approved 2026-11-26)

### Phase 4b (branch `phase-4b` off master at faba345, started 2026-11-26; see git log for the commits)
- [x] Reserved-seed budget: ADR-006 note, 51,000-59,999 (user approved 2026-11-26)
- [x] ADR-010 drafted; advisor reviews 1-3 (CHANGES REQUIRED, CHANGES REQUIRED, APPROVE); accepted; ADR-006 second-reserved-block note; ADR-007 open items settled (7c041b2). Record `.10x/reviews/phase-4b-advisor-reviews.md`
- [x] Task 1: public pre-arrival reference series (engine, `BookView::preArrivalReferences()`, `StepSnapshot::pre_arrival_ref`, last column of `market.csv`); REPRO against faba345 byte-identical on phase3_f, T, TC_10, seeds 1-10 (b3505ac)
- [x] Task 2: estimators (OFI, volatility EWMA, adverse selection) (ea1c225). Task 3: pure `QuoteBuilder`, with a never-crosses property test (c2e241d). Task 4: `QuotePolicy`, `CompetitiveDealer` with diagnostics, `CompetitiveDealerConfig` and JSON; existing config hashes unchanged (ef07af7)
- [x] Task 5: `dealers` export in `run_meta.json` via a SeatFactory collector; `dealer_tools measure` (4416907). Shadow tool, a decorated focal seat byte-identical to a plain run (04f37a0). Shared `seeds.py`, configs B10/B12/B10-off, measurement, power and distinctness analysis (4e55268). CI passed on every commit pushed during the tasks (decisions.md 2026-12-01)
- [x] Measurement on 1,000-1,199 (plan 6cc7143; parameters and configs D/D0/D-off 2f36d34): beta_ticks 6.514402596117337, gamma 0.009962831558985233, sigma_prior_ticks 3.1681709401025966, a_prior_ticks 3.659115666175702; B10-off A-NULL sd 0.140574 (mean not read)
- [x] Distinctness on 1,200-1,299: **f_high = 2**, grid fully distinct; A-NULL bound 0.5 / 2 = 0.25 ticks; power n = max(200, 6) = 200, no user confirmation needed (2f36d34)
- [x] Thresholds fixed and committed alone (0c1ab93) after advisor reviews 4-6 (CHANGES REQUIRED, CHANGES REQUIRED, APPROVE; records 7aa2674); `dealer_tools` gate path and dealer-run refusal outside `--plumbing` (6311d72)
- [x] Predictions recorded before REPRO and the attempt (232370e): INV-SKEW PASS, INV-BASE PASS, A-NULL lean FAIL (about 60%, low confidence)
- [x] Gate analysis `phase4b_gate` (da77e26); REPRO PASS against faba345 at da77e26 (cc06ab0)
- [x] Gate reviews 7 (2 blocking, 13 non-blocking; 4ccbfd4) and 8 (3 blocking crash paths that refused instead of voiding, 2 hardening items; 183fd6f), all applied in `python/` only; pytest 736 passed after review 8, 764 after the post-hoc module
- [x] Attempt 1 on 51,000-51,199 (n = 200, build and analysis 183fd6f, once): **GATE FAIL on A-NULL, not void.** Integrity passes in every arm and LOOK is not flagged. INV-SKEW PASS (D minus D0 -198,208 shares^2, bound -173,890). INV-BASE PASS (D minus B10 -271,428, bound -215,600; D volume share 0.868 against B10's 0.783, D limit_binding_share 0). **A-NULL FAIL: D-off 2.240 ticks, bound 2.273, against 0.25** (floor_binding_share 0.467 in D-off, 0.303 in D). No attempt 2; 51,200-51,399 released to later phases (report `.10x/sanity/phase-4b-attempt1-report.md`, 11919ba)
- [x] Too-good trigger (a) fired (D minus B10 +71,340 in E [67,137, 75,549], +78,212 in pnl_fund, against 28,038); trigger (b) did not (adverse part -1.89 per share). Advisor review 9: CLEARED (no path from V or current arrivals into the dealer; ACCT, LOOK, inventory_fund consistent). Welch E row (+4,464 [73, 8,855]) read as a single chance exclusion
- [x] Post-hoc, reported only, expectations committed first (11919ba), results in 7adc1e8: the false premise behind the predictions recorded; (A) paired D minus B10 in E by account (gain from the lagged informed seats; most expectations wrong); (B) public-data replay of the shift PASS (200 of 200 reserved seeds, max relative error 8.5e-15); (C) B10-off A-NULL mean +1.434 [1.415, 1.453]
- [x] Core dependency guard applies the information-boundary include rule to `dealer/` (603624a; advisor review 9 item 3)
- [x] Seed blocks used: measurement 1,000-1,199; distinctness 1,200-1,299; LOOK replication 1,300-1,399 unused; plumbing 1,900 and 1,900-1,909; REPRO 1-10; reserved 51,000-51,199 (51,200-51,399 released; next reserved seeds 50,500-50,999 and 51,200-59,999)
- [x] Walkthrough `.10x/reviews/phase-4b-walkthrough.md`, handoff and status written and committed (2355606); CI run 46823434274 green on it
- [x] Final review (Opus final-reviewer, 2026-12-02): no blocking findings; 7 non-blocking items, fixed in the commit after 2355606 (see git log). It recorded gcc 504/504 and pytest 764 (after the post-hoc module).
- [x] CI run 46823434274 green on 2355606. After the final-review fixes, check CI on the phase-4b HEAD (see git log)
- [x] User merge approval; merged to master at 6fd9e51

### Phase 4c
- [x] ADR-011 accepted (draft 9); Codex codebase review triaged and fixed
- [x] Learner core, runner modes, 4c configs, evaluation analysis, tests first; advisor reviews 1-8
- [x] Volatility feedback found and fixed (sigma half-life 1,000,000; user, 2026-12-23); stability test passed
- [x] Distinctness, four pilots, estimator pnl_fund, S, E = 40,000 (user)
- [x] Thresholds frozen (b20c0ce) and predictions (8a7e053) before learning
- [x] Four learning runs clean; **attempt 1 on 51,200-51,399: PASS, not void**
- [x] Advisor review of the result (PASS stands) and final review (records completed)
- [x] User merge approval (2026-12-24)

### Phase 5 (approved 2026-12-24; on branch `phase-5`)
- [x] Stylized facts on 4c's four evaluate populations; definitions committed first. Walkthrough `.10x/reviews/phase-5-walkthrough.md`

### Phase 6 (branch `phase-5`)
- [x] ADR-012: the selective market (entry 12), its refitted field (20), rival (19) and dealer parameters
- [x] Selective learning runs FF and N4 clean (N4 rerun whole after a Windows crash)
- [x] Step 8: FF passes; N4 fails ST1 on 200 seeds and passes the one approved repeat on 1,000
- [x] Rivals from 24 widths: 14, 19, 64 and 64. Selective equilibrium check supports at 5,000
- [x] **Headline test, once, on 1,000,000-1,039,699:** adaptive minus fixed +72,222 (A), +46,651 (B), -9,080 (C), -1,646 (D). Test seeds closed
- [x] **Sensitivity grid, once, on 3,900-4,099:** adaptive earned more in E in all 12 cells; no cell labelled
- [x] Twelve charts in `data/sim_results/phase6_charts`; walkthrough `.10x/reviews/phase-6-walkthrough.md`
- [x] Advisor review of the grid and walkthrough (8 blocking text items, all applied; the volatility 2 gap cleared); final review of the branch (no blocking finding, 5 small ones: 4 fixed, the missing CI run is open)
- [x] Local suites, 2026-12-26: GCC release and MSVC 648 of 648 each; Python 1,995 passed, 3 skipped, plus one chart test added afterwards
- [x] Owed after the merge: one green CI run (done in Phase 7, run 51993766149)
- [x] User approval of Phase 6 and of the merge without a CI run (2026-12-26)

### Phase 7 (branch `phase-7-docs`)
- [x] MIT license, README and `docs/writeup.md` with the Phase 6 results; advisor fact-check (no wrong figure, 7 blocking wording items, all applied)
- [x] Five charts committed in `docs/figures/` (user, 2026-12-26)
- [x] Local Python suite on the merged branch, 2026-12-26: 1,992 passed, 7 skipped (no built runner or old data in this worktree)
- [x] CI run 51993766149 green on all 7 jobs (2026-12-26); its code equals master's, so the owed run is done
- [x] User approved the merge and made the repo public (2026-12-26)

### Phase 8a (branch `phase-8a-wasm`)
- [x] ADR-013, interfaces and demo seed range; advisor review 1 (8 blocking, all applied); demo seeds 100,000-999,999 approved by the user
- [x] Frozen data file, `equilibrium_web` library, WebAssembly module, worker host and client, batch, `npm run dist`
- [x] Fixed-seed golden test under Node, exact; passes on Windows and on CI's Linux
- [x] Release check, once: 0 halted and 0 diverged of 200 in all 12 combinations (decisions.md)
- [x] Advisor exit review: APPROVE; final review: 1 medium and small items, fixed
- [x] Local: GCC release and MSVC 664 of 664; wrapper 39 of 39; module 6 of 6
- [x] CI run 52004980107 green on all 7 jobs at e53dbd2, before the review fixes
- [x] CI run 52010935083 green on all 7 jobs at 0d3ab8f, the final code
- [x] User approval of 8a and of the merge (2026-12-26)

### Awaiting (Phase 0)
- [x] Advisor re-review of the exit fixes: APPROVE (non-blocking wording notes applied)
- [x] User approved Phase 0 (2026-11-13); `phase-0-setup` merged into `master`

### Pending
- [x] Phase 0 — Skeleton and workflow (approved 2026-11-13)
- [x] Phase 1 — Order book (approved 2026-11-13)
- [x] Phase 2 — Generator, ledger, engine, one fixed-spread maker, logger (approved 2026-11-25)
- [x] Phase 3 — Informed and institutional traders (approved 2026-11-26; merged at 3120adb; gate FAIL on ST3-F alone, declared in advance)
- [x] Phase 4a — Competing fixed-spread makers (gate FAIL on TUNE-CONF and WC-MARKOUT; approved and merged 2026-11-26)
- [x] Phase 4b — Competitive dealer model (gate FAIL on A-NULL; merged to master at 6fd9e51)
- [x] Phase 4c — Learner and equilibrium checks (attempt 1 PASS; approved and merged 2026-12-24)
- [x] Phase 5 — Stylized facts (approved 2026-12-24, without the SPY comparison; merged with Phase 6 on 2026-12-26)
- [x] Phase 6 — Analysis (approved and merged 2026-12-26)
- [x] Phase 7 — Packaging (approved and merged 2026-12-26; repo public)
- [x] Phase 8 — Watch-only demo (8a bindings in this repo, 8b page in `RevisedPortfolioWebsite`)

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
