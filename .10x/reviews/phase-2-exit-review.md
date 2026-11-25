# Phase 2 exit review (advisor call point 2)

**Date:** 2026-11-24.

**Model:** `claude-opus-5-5`, not Fable. The `advisor` agent type fell back to Opus. The user no longer has Fable access and approved using this review as the exit review (decisions.md, 2026-11-24).

**Scope:** `phase-2-engine` at d73d69d, against spec sections 4 and 7 and ADR-001, 002, 003, 004 and 006. The reviewer had no shell. It read the working tree and the commit facts in status.md and decisions.md.

**Verdict: CHANGES REQUIRED.** There are 3 blocking items. Each needs a CI run or a computation on existing data. No core code changes, and no gate or threshold changes.

## Change list

### Blocking

1. **CI has not run on the commits being approved** (status.md:53).
   - The last green run was on 99829aa.
   - 2fc5b09 (the Python gate module) and 9c43bb6 (default lifetime 20 to 30, `config.hpp:49`, a core change) came after it.
   - Fix: push HEAD, get all 7 jobs green, and record the run id and the new WASM trade count.

2. **pnl_fund ≈ 2 × pnl_mid has not been checked for a leak** (call point 4; attempt-1 report line 26).
   - In config M, V_0 = ref_0 = the opening price. V depends on nothing in the run and is a martingale (mu = 0).
   - Per seed, `pnl_fund_T - pnl_mid_T = q_T (V_T - V_0) - q_T (ref_T - ref_0)`, so `E[pnl_fund - pnl_mid] = -E[q_T (ref_T - ref_0)]`.
   - The first term is the leak test.
   - Compute these on the attempt-1 data, as a diagnostic with no gate role:
     - (a) Per seed, `pnl_fund_T - pnl_mid_T == q_T (V_T - ref_T)` to float tolerance.
     - (b) Mean and bootstrap CI of `q_T (V_T - V_0)`. Expected to cover 0.
     - (c) Mean and CI of `-q_T (ref_T - ref_0)`. Expected about +19,000.
     - (d) Per seed, the correlation of Δq_t with ΔV_t over all steps; mean and CI across seeds. Expected to cover 0.
     - (e) A CI on mean pnl_fund.
   - If (b) or (d) excludes 0, stop and escalate.

3. **The walkthrough must report four results as found.**
   - **ST1.** The CI excludes 0 in both configs: N 0.0141 [0.0049, 0.0238], z ≈ 2.9; M 0.0050 [0.0003, 0.0097].
     - The thresholds file predicted a true ratio of 1.
     - The gate passes because it was pre-registered as a ±0.05 equivalence test.
     - But a 1.4% rise in mean spread between the windows is detectable in N and is not explained.
     - N and M share seeds and noise streams, so they are not independent confirmations.
     - The reviewer found no code-level time dependence. Chance is plausible; a slow trend is not ruled out (item 4).
   - **The q_{t-1}–Δref correlation.** Do not call it generic bid-ask bounce. The specific mechanism:
     - ref_t is the end-of-step mid, and it includes the maker's own quotes.
     - A fill that consumes the maker's quote at the touch removes it from the end-of-step mid.
     - The repost in the next maker phase restores it.
     - This moves the same amount from S to I and leaves pnl_mid unchanged. It is a measurement artefact of marking against a mid the maker helps set, which is spec 4.5's reason for marking to fundamental.
     - Checkable predictions: `q_{t-2}` against Δref_t ≈ 0, and `Δq_{t-1}` against Δref_t > 0. Compute both, or call the mechanism a hypothesis.
   - **MK2.** 1.66 ticks per share is below what the maker quotes, as expected.
     - The maker quotes 2 ticks from a whole-tick rival mid and 2.5 from a half-tick one.
     - S per share is 19,185 / 11,416 = 1.68.
     - The haircut is the within-step move of the mid, partly the artefact above.
     - With no informed flow there is no adverse selection, so a positive spread income is not too good.
   - **pnl_fund.** Use the identity from item 2, not "q ≈ -(ref - ref_0)". pnl_fund is not a performance number until Phase 3 ties ref to V.

### Non-blocking

4. **ST1 long-horizon diagnostic before Phase 3.** Exploration seeds only, with the threshold fixed before the run.
   - Design: 100 seeds from 1-999, 50,000 steps, consecutive 3,000-step windows after burn-in, and the across-seed CI of the slope of ln(mean spread) against window index.
   - Why: a real 1.4% drift per 6,000 steps would be about 25% over 100k steps, and the Phase 8 demo runs unbounded.
5. **`apps/runner/cli.cpp:158`.** "Overwrite run.steps before validation" is half true: `parseConfig` already validated the file's own `run.steps`. Reword it.
6. **`tests/core/test_engine.cpp:172`.** Common random numbers are tested only across different maker counts.
   - Add a same-count seat-swap test (seat 1 at h=2 against h=5) asserting an identical maker-shuffle order, arrival order and fundamental path.
   - Phase 4a at the latest.
7. **Header-review item "filled noise orders leave the expiry table".** It is implemented lazily.
   - Filled ids stay in `expiry_schedule` and are skipped through `owners` at expiry (`engine.cpp:168-172`, 284-288).
   - This is correct, bounded, and checked by `tableViolation`.
   - Record it as the chosen form in the walkthrough.
8. **Spec 4.11 `--seats` and `--mode run|learn`** do not exist yet. Record them as deferred (4a, 4c) in status.md.

## Answers

1. **Counter instead of assert for marketable maker orders (28b7987): acceptable, and better.**
   - It is visible in release builds and in `run_meta.json`.
   - It is testable (`test_engine_scripted.cpp:235`, 282).
   - It is gated by MK4 and the simulation tests (`test_engine.cpp:91`, 293).
   - The maker property test (`test_fixed_spread_maker.cpp:370`) covers the failure directly.

2. **`core/src/ledger_detail.hpp` plus a PRIVATE include of `core/src`: acceptable.**
   - The public API cannot reach the states the tests need: about 10^14 trades to near overflow, and a non-conserving ledger.
   - The engine halt is tested through the public API (`test_engine_state.cpp:270`).
   - Keep `core/src` limited to this one header.

3. **Lifetime 20 to 30: within the rules, and honest as recorded.**
   - It was allowed on seeds 1-999 against ST1-ST3 and trades per step, with the maker parameters fixed beforehand.
   - `explore` cannot reach maker functions (`test_phase2_sanity.py:622`).
   - The grid ran on 101-200 and was confirmed on 201-300. The change was recorded before attempt 1 with matching hashes.
   - The selection rule was chosen after seeing the grid. That is fine because of the confirmation on fresh seeds.
   - Also state that it changes the maker's environment (139 against 94 shares per side). Phase 2 maker numbers hold for lifetime 30 only.

4. **Sanity module written before its tests: enough.**
   - 2fc5b09 came before 9c43bb6.
   - The planted bugs cover the ways the result could be quietly wrong.
   - There is a hand-computed decomposition test (`test_phase2_sanity.py:319`) and an identity test on random paths (:332).
   - CONS is computed independently of the C++.
   - Disclose it in the walkthrough.

5. **Attempt 1: nothing wrong in the code.**
   - The explanations are sound in substance. Sharpen pnl_fund (item 2), and the correlation and ST1 (items 3 and 4).
   - MK1 passing is plausible: there is no adverse selection, and I is not significant (-258 [-1,701, 1,135]).
   - MK3 is consistent with a martingale price.
   - The noise account loses what the maker earns.

6. **Runner: acceptable.**
   - Validating the file's steps at parse time can only reject, because the final config is validated again (`main.cpp:184-188`).
   - Exit 3 cannot be reached with the shipped seat types. Testing the engine halt plus the `overflow ||` aggregation (`main.cpp:254`, 263) is proportionate.

7. **Spec 7 exit conditions:**
   - **Components: met.**
     - market.cpp
     - fundamental_oracle.hpp
     - noise_flow.cpp
     - ledger.cpp
     - engine.hpp:26-46 (seats)
     - agent.hpp
     - fixed_spread_maker.cpp
     - engine.cpp
     - step_sink.hpp
     - runner, with `--seats` and `--mode` deferred
   - **Any number of seats: met** (`test_engine.cpp:68`).
   - **metrics.py with hand-computed tests: met.**
   - **GBM moments: met** (`test_market.cpp:249-264`).
   - **Regime switches: met** (:268, 299).
   - **Conservation and invariants every step: met** (`test_engine.cpp:65`; CONS on 200 runs).
   - **Same seed gives identical output: met** (`test_engine.cpp:105`).
   - **Fundamental unchanged across seats: met** (`test_engine.cpp:172`; see item 6).
   - **Sanity over 100 or more seeds: met** (3305ed1), subject to items 2 and 3.
   - **WASM CI job: met** (`ci.yml:42-67`).
   - **CI green on HEAD: not met** (item 1).
   - **Walkthrough and user approval:** pending.

8. **Engine against the ADRs: no violation.**
   - **ADR-003, step order** (`engine.cpp`):
     - :111 market step.
     - :114 expiry.
     - :118-124 maker phase, shuffled every step.
     - :129-141 one slot list whose length depends only on the Noise stream and the seats. An out-of-range noise price keeps its slot (:246-248).
     - :275-281 ledger, tape, then onFill.
     - :149-151 sink.
   - **ADR-003, other checks:**
     - Only the engine submits or cancels, and cancels are checked for ownership (:205-210).
     - `BookView` is scoped so it dies before `applyAction` (:195-199).
   - **ADR-004:**
     - Four streams, one consumer each.
     - Noise draws every variate before pricing (`noise_flow.cpp:16-31`).
     - Shuffle draws depend only on n.
     - The maker draws nothing.
   - **ADR-001:**
     - Noise buys floor and sells ceil (`noise_flow.cpp:41-42`).
     - The maker does the same (`fixed_spread_maker.cpp:67-68`), with an integer post-only clamp (:71-76).
     - Ledger arithmetic is checked and atomic.
   - **Information boundary:**
     - `makeSeats` ignores the oracle (`engine.cpp:41`).
     - Guard rules: `check_core_deps.cmake:62-71`, 194-231.
     - `BookView` forwards only its listed methods.
     - The OrderId side channel is on the Phase 3 limitations list.

## Orchestrator's response

- **Item 1: done.**
  - CI run 45548611359 on d73d69d: all 7 jobs green.
  - WASM smoke: `status: Running`, `trades: 2068`. This matches native g++ for the same seed; it was 2,011 before the lifetime change.
- **Items 2 and 3:** the expectations were committed in decisions.md before the diagnostics were computed. The results are recorded under that entry and in the walkthrough.
- **Item 4:** carried to the Phase 3 session, to run before Phase 3 starts. Its threshold is fixed before the run.
- **Items 5, 6 and 8:** done in Phase 2.
- **Item 7:** recorded in the walkthrough.
