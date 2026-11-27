# Current Handoff

> Each session overwrites "Current Handoff". Earlier handoffs are kept in the History section.

## From: Orchestrator (Opus), Phase 4a session → To: the Phase 4b session
**Date:** 2026-11-26
**Phase:** 4a exit. **Gate: FAIL on TUNE-CONF (predicted before any reserved run) and WC-MARKOUT (opposite direction; possible per ADR-009 s6, not predicted).** Of the spec's own sanity text, "the tightest maker gets the most fills" passes and "and the worst post-trade markout" fails; seat independence passes. Walkthrough: `.10x/reviews/phase-4a-walkthrough.md`.

### Where things stand
- Branch `phase-4a` (off `master` at 3120adb), exit documents committed in 527e42b; final-review fixes and this update in the commit after it. All Phase 4a work is committed and pushed; the branch awaits the user's merge approval.
- **Awaiting the user's merge approval.** The final-reviewer pass on the branch has not been run. CI on the final HEAD is not recorded in the sources the exit documents were written from; check it before merge.
- Gate attempt 1 ran once on 50,300-50,499 (n = 200) at b3a5d95: integrity PASS (not void), WC-FILLS PASS, SEAT PASS, POP-T PASS, LOOK PASS (no flag); WC-MARKOUT FAIL (all three: +6.26 [5.93, 6.59], +13.30 [12.19, 14.39], +9.27 [7.90, 10.59]); TUNE-CONF FAIL (w' = 8, 10, 12: +20,477 [17,835, 23,027], +28,038 [25,625, 30,207], +27,817 [25,524, 29,982]). No attempt 2. Thresholds, w*, H and F are unchanged.
- The tuned field: w* = 16 by the ADR-009 s4 rule. There is no symmetric pure equilibrium on the grid (not-rejected set empty); the best-response map is an Edgeworth cycle (20 against every field at 12 or below, 16 against 20, 10 against 16). g(16) = 27,914 in-sample; out of sample g(w*) = 28,038 at argmax 10. ebar(16, 16) = -1,398 [-3,781, 842].

### What Phase 4b inherits
1. **Field:** T = four fixed-spread makers at 16 (`configs/phase4a/T.json`), quote_qty 10, on population F (`configs/phase3_f.json`, traders first, then makers). The 17 gate configs are in `configs/phase4a/`, written by `phase4a_configs --w-star 16`.
2. **Focal baseline:** a fixed-spread maker at 10 (the best response to the field), with three makers at 16: this is the config TC(10). 12 is a near-tie (out of sample 28,038 at 10 against 27,817 at 12). Both are lower bounds, because the best response to every w <= 12 is the censored grid edge 20.
3. **The field is not an equilibrium.** It is exploitable by about 28k per run in edge against ebar(16, 16) = -1.4k. The 4b ADR must say so and compare against the focal baseline, never against the w* field alone (advisor review 4, item 5).
4. **Population limits:** F still fails ST3-F; anchoring verified to 10,000 steps; informed inventory drifts (INF-DRIFT +0.545 to +0.737 in T, about the +0.63 that sqrt(t) diffusion gives); T's |ref - V| is 7.14 quiet and 25.55 stressed ticks; four makers at 16 keep the price closer to V under stress than one maker at 2 (REF-V stressed against F1 -0.294 [-0.319, -0.271]).
5. **Markout:** the gate's m_0 is against V at h = 0. In T it is -0.3 to -0.46 per share; the h = 10 markout against the reference price in T is +4.83 to +4.89. Per-share adverse selection rises with depth in H (adverse part -4.83, -12.10, -21.26, -21.19 at w = 1, 2, 4, 8), so the narrowest quote is not the most picked off per share, while in totals it loses most.
6. **Seat independence holds:** SEAT per-seat volume share 0.2497-0.2502, CI half-width about 0.0012.

### Seeds
- **Reserved block 50,000-50,999:** used 50,000-50,499 (Phase 2 50,000-50,099; Phase 3 50,100-50,299; Phase 4a attempt 1 50,300-50,499). **Remaining 50,500-50,999 (500 seeds).** 50,500-50,699 was the 4a void-rerun block and was released to later phases by thresholds line 194 (the attempt was not void); it is still inside the reserved range, no longer tied to 4a.
- **The user must decide the reserved-seed budget before the 4b thresholds are written.** 4b needs an attempt plus a void rerun (400 seeds at n = 200), which leaves 100 for 4c. Options for the user: shrink 4b or 4c, or extend the range, which needs an ADR-006 note. I did not decide this.
- **Exploration and tuning pool:** seeds 1-999 are used up except 901-999 (plumbing, timing and debugging; 901-905 were used for plumbing, no value used). Used by 4a: tuning 701-900, exploration 501-600, plumbing 901-905 and timing on 901-999, REPRO on 1-10. Later tuning and exploration use 1,000-49,999 (ADR-009 s7, ADR-006 note).
- **TC(10) on 50,300-50,499 is exactly 4b's baseline arm** (one maker at 10 against three at 16, same seeds). 4b therefore needs a fresh reserved block for its attempt; reusing 50,300-50,499 would score the baseline on data already read, and the post-hoc breakdown already read the H data of that block.
- Learning runs (4c) skip 50,000-50,999 (carried from Phase 2).

### 4b carry-forward (advisor review 6, item 6 "4b ADR carry-forward"; items (i)-(vii) as briefed to the exit-document writer)
The advisor-reviews file lists this only as item 6; the seven points below are the ones the exit-document brief spelled out. Confirm them against advisor review 6's text when the 4b ADR is drafted.
- **(i)** The field is not an equilibrium, so compare the adaptive maker against the focal baseline 10, with 12 pre-registered as a sensitivity row.
- **(ii)** Re-tune the focal baseline on u once lambda is fixed (4c): by recomputation from the 4a column data (seeds 701-900, using `mean_sq_inventory`), no new seeds (ADR-009 s11, ADR-006 note). The fixed field is tuned at eta = 0 while the learned field learns at eta(lambda); state that asymmetry with every result.
- **(iii)** Per-share adverse selection rises with depth (section above); do not assume the tightest quote is the most picked off per share.
- **(iv)** The observable markout is biased against m_0: in T, ref10 is +4.83 to +4.89 against m_0 of -0.3 to -0.46; in H seat 0 (width 1) ref10 is -0.677 [-0.705, -0.651] against m_0 -3.70. Add the ADR-007 cross-reference at the 4b header review (ADR-009 s6: the decomposition's adverse part is the definition ADR-007's `2a` benchmark uses, 4c checks 5 and 6).
- **(v)** Keep 10,000 steps. If the horizon changes, re-check ANCHOR and CAPSHARE (informed inventory drifts; cap share is 0 at 10,000).
- **(vi)** The collusive benchmark, the best single width and the best responses to w <= 12 are censored at 20, so 4c check 6 needs the extended grid on 1,000-49,999, pre-registered.
- **(vii)** The best rival is often a noise order (in T the makers sit behind the noise orders: mean offset 4 against a width of 16, decisions.md POP-T predictions), and the one-sided book occurs in about 2% of steps, so the 4b no-rival fallback is exercised.

### How to rerun everything
Commands come from the code's argument parsers and from `data/sim_results/phase4a_attempt1/run_all.sh`; `--help` was run on the four Python modules, but the pipelines were not rerun when this handoff was written. Run from the repo root. Build the runner from a clean committed tree, or `run_meta.json` records `-dirty`.

```sh
# Build and test
cmake --preset gcc-release && cmake --build --preset gcc-release     # runner: build/gcc-release/apps/runner/runner
cmake --preset gcc && cmake --build --preset gcc && ctest --preset gcc
cd python && uv sync && uv run ruff check . && uv run ruff format --check . && uv run pytest && cd ..

PY="uv run --project python python -m equilibrium_analysis"
RUNNER=build/gcc-release/apps/runner/runner

# Gate configs (w* = 16), canonical form
$PY.phase4a_configs --w-star 16 --out configs/phase4a

# Tuning on 701-900 (runner at 7d3175b), then the reports; 16 processes
$PY.phase4a_tune timing --runner $RUNNER --processes 16
$PY.phase4a_tune run matrix --runner $RUNNER --processes 16 --seeds 701..900
$PY.phase4a_tune run n1     --runner $RUNNER --processes 16 --seeds 701..900
$PY.phase4a_tune analyze matrix --dir data/sim_results/phase4a_tune/matrix --report data/sim_results/phase4a_tune/report_matrix
$PY.phase4a_tune analyze n1     --dir data/sim_results/phase4a_tune/n1     --report data/sim_results/phase4a_tune/report_n1
# the 14 x 14 extension (only if the edge rule fires): "run extension" and "analyze extension", same flags

# Exploration on 501-600 (integrity and POP-T only)
for c in T H H-r1 H-r2 H-r3; do $RUNNER --config configs/phase4a/$c.json --out data/sim_results/phase4a_explore/$c --seeds 501..600 --steps 10000 --log full; done
$PY.phase4a_sanity explore --manifest data/sim_results/phase4a_explore/manifest.json --out data/sim_results/phase4a_explore/report/explore

# Gate attempt 1 on 50,300-50,499: T H H-r1 H-r2 H-r3 F1 F1_star with --log full, every TC_* with --log summary
bash data/sim_results/phase4a_attempt1/run_all.sh
$PY.phase4a_sanity gate --manifest data/sim_results/phase4a_attempt1/manifest.json --attempt 1 --out data/sim_results/phase4a_attempt1/report/gate
# exit code 0 = PASS, 1 = FAIL / void / incomplete, 2 = input error or refused seed range, 3 = defect in the analysis

# Post-hoc WC breakdown (report only; reads the attempt-1 H data)
$PY.phase4a_posthoc --seeds 50300-50499

# REPRO (seeds 1-10, --log full): build 3120adb in a git worktree and run configs/phase3_f.json with both runners; diff market.csv, agents.csv, trades.csv, parents.csv (run_meta.json differs in git_commit)
```

Manifests (`manifest.json` in the run directories, gitignored) list each config's directory, committed hash and config path; the committed hashes are in `.10x/sanity/phase-4a-attempt1-report.md`. The reports under `data/sim_results/` are gitignored; their result tables are copied into `.10x/sanity/phase-4a-tuning-report.md` and `.10x/sanity/phase-4a-attempt1-report.md`.

### Process rules learned in 4a (apply in 4b)
- Run REPRO before the attempt, as the thresholds file says; 4a ran it afterwards and disclosed it.
- A dry run on plumbing seeds goes through input checks and integrity items only; gated statistics are exercised on synthetic worlds (thresholds give plumbing no statistic).
- Write predictions (POP-T, gate items) before the run that tests them; record the user's decision to proceed with a predicted failure before the reserved run.
- Mechanism claims are hypotheses until measured; label post-hoc work as post hoc and commit its expectations before computing.
- The advisor agent has no shell: every number it quotes must come from files the orchestrator gives it. It states its model (Opus) on its first line.
- Drivers' parsing of markdown tables with escaped pipes is unreliable; verify numbers against the reports.
- Keep exploration modes unable to compute maker or markout statistics; a test enforces it in `phase4a_sanity explore`.

### Carried to later phases (from earlier handoffs, still open)
- **Still open from Phase 2:** the cause of the positive corr(q_{t-1}, dref_t) in config M (0.0042 [0.0029, 0.0055]; F -0.0015 [-0.0034, 0.0005]).
- **Phase 4b header review:** ADR-007's `ref(t)` at the start of the arrival phase is not observable through `BookView`; the same holds for the maker's sigma estimate. Settle the ADR-007 open items; check that `a` is about 0 with informed traders off. Spec 4.11 `--seats` was dropped in 4a (user, ADR-009 s2); the paired seat swap is two configs that differ in one seat, from the Python generator.
- **Phase 4c:** `--mode learn`. Fix lambda (for eta) and the pilot for S before any learning run; learning runs skip seeds 50,000-50,999; the N = 2 matrix is 4c's check 5; the informed-light regime population is undefined (P-on is not anchored) and is to be settled before Phase 6's first test run.
- **Phase 6:** test-seed count n from a power calculation on training seeds, recorded before the first test run.
- **Phase 7:** verify Hart & Mas-Colell (2000) section 4(c), Hannan (1957), Moulin & Vial (1978) before citing.
- MK1 (total maker pnl) stays reported only. Phase 3 limitations on F stand (ST3-F fails; the OrderId gap side channel; open parents censored at run end).

### Confirm with the user before doing
- Merging to `master`. The reserved-seed budget for 4b and 4c (and any ADR-006 note extending the range). Making the repo public (Phase 7). Any change to `RevisedPortfolioWebsite`, and deploying (Phase 8).

---

## Handoff History

### Orchestrator (Opus), Phase 3 session → Phase 4a session (full text, 2026-11-26)
**Date:** 2026-11-26
**Phase:** 3 approved by the user and merged into `master` (2026-11-26). **Gate: FAIL on ST3-F (pooled 0.9812 < 0.99), declared in advance; every check of the spec's Phase 3 sanity text passes (P1, P2).** The user exited Phase 3 with the failed item reported as found. Phase 4a starts from a new branch off `master`. Walkthrough: `.10x/reviews/phase-3-walkthrough.md`.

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
- CI: run 45783465936 green on all 7 jobs at 6d26ec6 (final Phase 3 HEAD). User approved and merged 2026-11-26.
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
