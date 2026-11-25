# Phase 2 walkthrough: generator, ledger, engine, one maker, logger

Branch `phase-2-engine`, 27 commits on top of `master`. Advisor reviews:
- header review: `phase-2-advisor-reviews.md` (Fable);
- exit review: `phase-2-exit-review.md` (Opus, approved by the user because Fable is no longer available).

## 1. What was built

The core library is still standard-library only. That is enforced by the guard and confirmed by the WebAssembly build.

| Piece | Where | What it does |
|---|---|---|
| `MarketGenerator` | `core/src/market.cpp:16` | One step of the fundamental V: GBM in log space with a two-state regime (quiet/stressed). Three draws per step from the Fundamental stream, whatever happens in the book. V_0 = the opening price. |
| `FundamentalOracle` | `core/include/equilibrium/fundamental_oracle.hpp` | The only read access to V. Built by the engine; `makeSeats` takes it but ignores it in Phase 2 (`core/src/engine.cpp:41`), so no Phase 2 agent can see V. |
| `NoiseFlow` | `core/src/noise_flow.cpp:16` | Each step: a Poisson number of intents, each with side, market/limit, an exponential offset from the reference price, a log-normal size and an exponential lifetime. Every variate is drawn before any price is computed (:16-31), so the draw count never depends on the book. Limit buys floor and sells ceil (:37). Lifetime is at least 1 (:65). |
| `Ledger` | `core/src/ledger.cpp:144` | Inventory and cash per account. Checked int64 arithmetic; a trade is applied all or nothing. `invariantViolation` (:177) checks that inventories and cash each sum to 0. The pure helpers are in the private header `core/src/ledger_detail.hpp`, so tests can reach overflow states that the public API cannot. |
| `BookView` | `core/src/agent.cpp:17` | What an agent sees: a non-copyable view with best prices, best prices excluding itself (:28), depth, its own orders in ascending id, and the tape from the start of the previous step. Nothing else is forwarded. |
| `FixedSpreadMaker` | `core/src/agents/fixed_spread_maker.cpp:40` | Cancels everything, then quotes `half_spread` ticks either side of a centre. The centre is the first that applies of: rival mid, last trade, previous centre, reference price. Bids floor, asks ceil (:67-68), then an integer post-only clamp against the rivals (:71-76). It draws no randomness. |
| `SimulationEngine` | `core/src/engine.cpp:99-152` | The step: tape trim, market step (:111), noise expiry (:114), makers in a reshuffled order (:118-124), then one shuffled list of noise slots and trader seats (:129-141). Trades go to the ledger, then the tape, then `onFill`; then the sink snapshot (:149). Only the engine submits or cancels, and cancels are checked for ownership. A ledger overflow halts the run (`EngineStatus::LedgerOverflow`). |
| `EngineStats` | `core/include/equilibrium/engine.hpp:50` | Run counters. `maker_marketable`, `rejected_orders` and `rejected_cancels` are expected to be 0 and are checked by tests and by MK4. |
| `SummaryAccumulator` | `core/src/run_summary.cpp:9` | Per-account summary statistics over a run, from the step snapshots (for `--log summary`). |
| Dependency guard | `cmake/check_core_deps.cmake` | An allowlist of standard headers for the core. Files under `agents/` may include only `types`, `order_book`, `agent`, `config`, `rng` and `agents/*`. `fundamental_oracle` is allowed only from `informed_trader.*`. The tokens `forStream`, `deriveSeed`, `Stream::`, `RunConfig` and `run.seed` are banned under `agents/`. |
| Runner | `apps/runner/main.cpp`, `cli.cpp`, `output.cpp` | `--config`, `--seed` / `--seeds a..b`, `--steps`, `--out`, `--log full\|summary`. Writes `run_meta.json` with the config hash (FNV-1a-64 with the seed zeroed) and the build's git commit (`-dirty` if the tree was modified), plus `market.csv`, `agents.csv` and `trades.csv`, or `summary.csv`. Exit codes: 0, 2 (usage or I/O), 3 (a seed halted). |
| Builds and CI | `CMakePresets.json`, `.github/workflows/ci.yml` | New `gcc-release` and `wasm` presets. `EQUILIBRIUM_CORE_ONLY` builds the core with no third-party code. `apps/core_smoke` runs 2,000 steps under Node in CI. |
| Python | `python/src/equilibrium_analysis/` | `metrics.py` (T7). `phase2_sanity.py`: the gate, committed before any reserved-seed run. `phase2_diagnostics.py`: the exit-review diagnostics. |

Tests: 255 Catch2 cases (302 CTest tests) and 127 pytest tests.
- Locally at 9ef584f: 302/302 on gcc and MSVC.
- CI run 45551234546 on 9ef584f is green on all 7 jobs: GCC, GCC Release, Clang ASan+UBSan, MSVC, WebAssembly under Node, Python 3.12 and 3.14.
- The WebAssembly smoke run gives 2,068 trades, the same as native g++ for the same seed.

## 2. Design choices and why

- **Seats are a vector of `SeatConfig` variants, and seat index i is agent i + 1.** Swapping a seat's type or parameters keeps every id, the maker count and both shuffles in step. Phase 4's paired comparisons depend on this. ADR-003; decisions.md 2026-11-13.
- **The engine owns every random stream, and agents never receive a seed.** With the master seed, an agent could call `Rng::forStream(seed, Stream::Fundamental)` and replay V, bypassing the oracle. An include rule cannot see that, so the guard bans the tokens as well.
- **The arrival list has a fixed length, then one shuffle.** Its length is set by the noise stream and the seat count only. A noise price outside the valid range keeps its slot and is dropped there (`engine.cpp:246-248`), so a different book cannot change any later draw.
  - The new test `tests/core/test_engine_crn.cpp` runs two makers on one seed with seat 1 at h=2 against h=5. The fundamental path, maker-phase order and arrival-slot order are identical. Adding one extra ArrivalOrder draw on a price condition made the test fail.
- **The maker shuffle is called every step, even with one maker.** The stream's consumption then never depends on anything else.
- **Marketable maker orders are counted, not asserted (28b7987).** The counter works in Release builds, appears in `run_meta.json`, and can be tested. MK4 and every simulation test require 0.
- **Filled noise orders leave the expiry table lazily.** Their ids stay in `expiry_schedule` and are skipped at expiry when `owners` no longer has them (`engine.cpp:168-172`, 284-288).
  - This is the chosen form of the header-review item "filled noise orders leave the expiry table". It is bounded by the lifetimes and checked by `tableViolation`.
- **The engine's tables sit behind a pimpl.** Drivers could change engine internals without a public-header change.
- **A private header for ledger internals.** About 10^14 trades would be needed to approach an overflow through the API, and the API cannot build a non-conserving ledger. The engine-level halt is still tested through the public API (`tests/core/test_engine_state.cpp:270`).
- **The runner validates twice.** `parseConfig` validates the file as written. `--steps` and `--seed` are applied, and the result is validated again before any run. A config file must therefore be valid on its own.
- **The config hash zeroes the seed.** The seed is an input, not part of the configuration, so every seed of one config shares one hash. That hash is what decisions.md records before each attempt.
- **MK1 (total maker PnL > 0) is reported, not gated.** With no inventory control, terminal PnL can fail on the variance of inventory alone. The spread component `S` (MK1b) and the inventory drift ratio (MK3) gate instead. This was decided before any run (a58238d).

## 3. Results

### Thresholds and seeds

- The thresholds were committed in a58238d, before any run, and the gate code in 2fc5b09, before the reserved seeds were used.
- Seeds 50,000-50,999 are reserved for sanity attempts. Exploration used seeds 1-300 only.

### Exploration (seeds 1-300; the `explore` mode cannot compute any maker number)

At the original defaults (noise lifetime 20), config N (noise only) failed ST3:

| Seeds | ST3 pooled (worst seed) | Threshold |
|---|---|---|
| 1-100 | 0.9823 (0.9737) | ≥ 0.99 pooled, ≥ 0.95 every seed |
| 101-200 | 0.9828 (0.9740) | ≥ 0.99 pooled, ≥ 0.95 every seed |

ST1, ST2, trades per step and every config M check passed.

One-at-a-time grid on seeds 101-200, config N:

| Change | ST3 pooled (worst seed) | Trades per step |
|---|---|---|
| lifetime 30 | 0.9957 (0.9921) | 1.10 |
| lifetime 40 | 0.9989 (0.9953) | 1.12 |
| arrival rate 3 | 0.9956 (0.9919) | 1.65 |
| p_market 0.2 | 0.9991 (0.9973) | 0.73 |

- Choice: lifetime 30, the smallest single change that passed with margin. The rule was chosen after seeing the grid.
- Confirmed on fresh seeds 201-300: N ST3 0.9954 (worst 0.9917), and every check in both configs passed.
- Recorded in decisions.md before attempt 1 (9c43bb6), with expected config hashes N `c4951cdfdc47231f` and M `6f0202a184f839bc`.
- Consequence: the noise book is deeper (about 139 shares per side in N, against 94). The Phase 2 maker numbers hold for lifetime 30 only.

### Attempt 1, seeds 50,000-50,099: GATE PASS

- Runner built clean at 9c43bb6; both config hashes matched the recorded ones.
- Report: `.10x/sanity/phase-2-attempt-1-report.md`.

| Check | Config | Estimate [95% CI] | Threshold | Result |
|---|---|---|---|---|
| CONS | N, M | 0 violations | 0 in every seed and step | PASS |
| MK4 | N, M | status Running, counters 0 | in every seed | PASS |
| ST1 | N | 0.0141 [0.0049, 0.0238] | CI inside ±0.05 | PASS |
| ST1 | M | 0.0050 [0.0003, 0.0097] | CI inside ±0.05 | PASS |
| ST2 | N | -0.0078 [-0.0188, 0.0034] | CI inside ±0.05 | PASS |
| ST2 | M | -0.0028 [-0.0108, 0.0053] | CI inside ±0.05 | PASS |
| ST3 | N | 0.9952 (worst seed 0.9894) | ≥ 0.99 pooled, ≥ 0.95 per seed | PASS |
| ST3 | M | 0.9999 (worst 0.9994) | same | PASS |
| ACT | M | 1,736 fills per seed | ≥ 500, every seed active | PASS |
| MK1 (not gated) | M | 18,927 [17,470, 20,342] | CI > 0 | PASS |
| MK1b | M | S = 19,185 [19,005, 19,362] | CI > 0 | PASS |
| MK2 | M | 1.658 [1.532, 1.780] ticks per share | upper ≤ 2.5 | PASS |
| MK3 | M | I/S = -0.013 [-0.089, 0.059] | CI inside ±0.25 | PASS |

Reported only, for config M:
- I = -258 [-1,701, 1,135];
- mean terminal inventory -14;
- maker volume 11,417;
- noise book: spread 4.16 (N) and 3.43 (M); trades per step 1.10 and 1.09.

### What to say about four of these results

- **ST1: the CI excludes 0 in both configs.** The gate passes because it is a pre-registered equivalence test (±0.05). But a 1.4% rise in mean spread between steps 1,001-4,000 and 7,001-10,000 is statistically detectable in N (z ≈ 2.9), and it is not explained.
  - N and M share seeds and noise streams, so they do not confirm each other independently.
  - No time dependence was found in the code. Whether it is chance or a slow trend is open; see section 6.
- **MK2: 1.66 ticks per share, below the 2-tick half-spread.** This is expected.
  - The quotes sit 2 ticks from a whole-tick rival mid and 2.5 from a half-tick one.
  - The shortfall is the move of the mid within a step.
  - With no informed traders there is no adverse selection, so positive spread income is what the model predicts, not a result that is too good.
- **pnl_fund (37,930 [19,899, 57,675]) is about twice pnl_mid.** This was checked for a leak, with expectations committed before the computation (3bcdca8; report `.10x/sanity/phase-2-exit-diagnostics-report.md`). Per seed, exactly:
  `pnl_fund_T - pnl_mid_T = q_T (V_T - V_0) - q_T (ref_T - ref_0)`, with `V_0 = ref_0` = the opening price.

  | Diagnostic | Estimate [95% CI] | Expectation | Result |
  |---|---|---|---|
  | D1: the identity | holds in 100/100 seeds, worst error 7e-14 | all seeds | as expected |
  | D2: q_T (V_T - V_0) | 15,251 [-2,341, 34,517] | covers 0 (no leak) | as expected |
  | D4: corr(Δq_t, ΔV_t) per step | 0.0004 [-0.0013, 0.0022] | covers 0 (no leak) | as expected |
  | D3: -q_T (ref_T - ref_0) | 3,752 [2,010, 5,661] | positive and close to the gap of 19,003 | positive, **not** close |

  - There is no leak. D4, the more powerful step-level test, is a tight zero.
  - The explanation the orchestrator and the reviewer gave first was wrong: "marking a price-contrarian inventory to V". That systematic term is only 3,752 of the 19,003 gap.
  - Most of the gap is D2, a zero-mean term with a standard deviation of 93,000. V is drawn from its own stream and nobody sees it.
  - Post hoc, labelled as such: five seeds supply 102% of D2's sum. Without them its mean is -338.
  - pnl_fund is not a performance number until Phase 3 ties the price to V.
- **The maker's inventory weakly predicts the next reference move:** D0 = corr(q_{t-1}, Δref_t) = 0.0034 [0.0017, 0.0052].
  - The proposed mechanism was the maker's own quote leaving the end-of-step mid when it is filled and coming back when it is reposted.
  - That mechanism predicted a lag-2 correlation of about 0 and a positive corr(Δq_{t-1}, Δref_t). The data gave D6 = 0.0042 [0.0025, 0.0060] and D7 = -0.0266 [-0.0297, -0.0235], so both predictions failed.
  - The effect persists across lags, which fits a level effect: inventory is contrarian to the price level (across seeds, corr(q_T, ref_T - ref_0) = -0.35).
  - The cause is open. It is economically small: I is not significant and MK3 passes.

## 4. What did not go to plan

- **The first defaults failed ST3.** The book was one-sided in 1.8% of steps. The defaults were re-tuned on exploration seeds as the thresholds file allows (section 3).
- **Two explanations failed the checks written for them:** the pnl_fund gap and the inventory–price correlation. Both are reported above as found.
- **The sanity module was written before its tests.** This broke the project's tests-first rule. To compensate:
  - four planted bugs were each caught (window off by one, inventory lag, MK1 in the gate, ST3 per-seed rule dropped);
  - the module was committed before the reserved seeds were used;
  - it was disclosed in the 2fc5b09 commit message.
- **The advisor changed model.** The exit review ran on Opus because Fable was unavailable. The orchestrator stopped as the brief requires, and the user approved the review. From now on the advisor and the orchestrator are the same model, which makes the review less independent.
- **The seat-swap test's first "positions vary" check could not fail.** It read a cumulative counter as a per-step position. The orchestrator fixed it to check that the trader order changes between steps and that noise slots fall both between and not between trader slots.
- **Smaller fixes:**
  - The guard crashed on relative paths (fixed with `get_filename_component ABSOLUTE`).
  - g++ 13 at -O3 gave a false `-Wstringop-overflow` in a test (the test was restructured).
  - Two Ninja builds sharing one tree corrupted it (parallel drivers now use separate trees).
- **Spec 4.11's `--seats` and `--mode run|learn` are not built.** They are deferred to Phases 4a and 4c.

## 5. Interview questions

1. **"Your maker earns 1.66 ticks per share against a 2-tick half-spread. How do you know that isn't a bug?"**

   The gate bounds it from above: more than the half-spread plus 0.5 per share would mean a matching or accounting bug (MK2, fixed in advance). It is below the quote for a known reason: the mid moves within a step, and the maker quotes 2 or 2.5 ticks depending on whether the rival mid is a whole or half tick. Spread income per share is 19,185 / 11,416 = 1.68. With no informed traders there is no adverse selection, so positive spread income is the expected result. CONS checks in Python, independently of the C++, that cash and inventory sum to zero over all accounts at every step.

2. **"You changed a default after the first check failed. Isn't that tuning until it passes?"**

   The thresholds and the reserved seeds were committed before any run. The thresholds file allows re-tuning the noise defaults on seeds 1-999 against a stated target: book stationarity and noise activity, never maker numbers. The analysis code's `explore` mode cannot compute a maker number, and a test enforces that. I ran a one-at-a-time grid on 101-200, confirmed the choice on fresh seeds 201-300, and recorded the change and the expected config hashes before touching the reserved block. The thresholds never moved. The choice changes the maker's environment, so I state that the maker results hold for lifetime 30.

3. **"How do you guarantee that a maker never sees the fundamental?"**

   There are three layers:
   - Construction: the engine builds every agent through `makeSeats`, which gets the oracle but does not pass it to a Phase 2 agent.
   - What an agent sees: `BookView` forwards only listed book queries.
   - Source: the CMake guard runs as a test. It allows `agents/` files only a short list of includes, permits `fundamental_oracle.hpp` only from informed-trader files, and bans seed tokens such as `forStream` and `Stream::`, because a seed alone would let an agent regenerate V.

   And there is a statistical check: inventory changes are uncorrelated with fundamental changes, 0.0004 [-0.0013, 0.0022].

4. **"Why are the makers reshuffled every step, and why does the arrival list have a fixed length?"**

   Fairness and paired comparisons. A fixed maker order would give one maker queue priority at every step. The comparisons in later phases swap one seat on the same seed and need everything else equal. So each component has its own stream, every shuffle is always called, and the arrival list's length depends only on the noise draw and the seat count. A dropped noise order keeps its slot. The CRN test shows two runs differing in one maker's spread share the fundamental, the maker order and the arrival order exactly, while their books and trades differ.

5. **"Profit marked to the fundamental is twice profit marked to mid. What does that tell you?"**

   Nothing about skill yet. The gap is exactly `q_T(V_T - V_0) - q_T(ref_T - ref_0)`. With no informed traders the price does not follow V, so the first term is terminal inventory times an independent random walk: zero on average, with a standard deviation of 93,000. In this block of seeds it happened to be large, and five seeds account for all of it. A leak would show in the step-by-step correlation of inventory with V, and that correlation is zero. My first explanation, that the gap was a systematic marking effect, turned out to be wrong: that term is only a fifth of the gap. I report it as such. pnl_fund only measures something once informed traders tie the price to V in Phase 3.

## 6. Carried to later phases

- **Before Phase 3 starts:** a long-horizon ST1 diagnostic on exploration seeds, with its threshold committed first. Proposed design: 100 seeds, 50,000 steps, 3,000-step windows, and the CI of the slope of ln(mean spread) on window index. A real 1.4% drift per 6,000 steps would be about 25% over 100k steps, and the Phase 8 demo runs unbounded.
- **Open:**
  - the cause of the level correlation between inventory and later price moves;
  - re-check whether it persists once informed traders exist.
- **Phase 3 header review:**
  - per-seat streams keyed by seat index;
  - one lagged oracle per informed trader;
  - the `OrderId` gap side channel listed as a limitation.
- **Phase 4a:** `--seats`.
- **Phase 4b:** ADR-007's `ref(t)` is not observable through `BookView`.
- **Phase 4c:** `--mode learn`, and fix `lambda` and the pilot for `S` before any learning run.
- **Decision for the user:** whether MK1 (total maker PnL) should gate in later phases. It was reported only here, by advance decision.
