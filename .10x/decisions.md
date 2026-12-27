# Project Decisions

> This file is the shared brain of the 10x-Team. Every role reads it before acting and writes to it after deciding. Append only — never delete or overwrite another role's decisions.

## Project: Equilibrium
Started: 2026-11-11

---

<!-- Decisions are appended below by each role. Format:
### [Date] — [Role]: [Decision Title]
- **Decision:** What was decided
- **Why:** Business/technical justification
- **Alternatives considered:** What else was evaluated
- **Trade-offs accepted:** What we're giving up
- **Impacts:** Which roles/components this affects
-->

### 2026-11-11 — User + Advisor: Noise flow rests and hits
- **Decision:** Noise posts limit orders near the book's reference price (with a lifetime) and also sends market orders. Fundamental value reaches the book only through the informed trader.
- **Why:** The brief left the price unanchored: with only market makers resting, mid is the maker's own quotes.
- **Alternatives considered:** Market orders only (L2 book wasted); noise priced off the fundamental (leaks the secret, weakens adverse selection).
- **Trade-offs accepted:** More parameters to keep the book stationary.
- **Impacts:** Generator, order book, naive maker's reference price, Phase 2 sanity checks.

### 2026-11-11 — User + Advisor: Learning informed trader is a stretch goal
- **Decision:** Phases 4a and 4b as in the brief, described as an "adaptive / no-regret market maker". Phase 4c (informed trader also learns) only after 4b is approved.
- **Why:** Regret matching against fixed opponents is a bandit, not a game. The claim has to match what is built.
- **Alternatives considered:** 4c as must-have; no 4c; keep the "game-theoretic" label as is.
- **Trade-offs accepted:** The project name is only literally true if 4c ships.
- **Impacts:** Writeup wording, citations, Phase 4 scope.

### 2026-11-11 — User: No deadline
- **Decision:** Plan by quality, not date.
- **Why:** User's call.
- **Alternatives considered:** 2 weeks, 1 month, 2-3 months.
- **Trade-offs accepted:** No forcing function; phase gates are the only pacing.
- **Impacts:** Nothing is cut up front. 4c stays a stretch on merit, not on time.

### 2026-11-11 — User: Agents write the code, user gates every phase
- **Decision:** Sonnet writes all code. Each phase ends with a written walkthrough and stops until the user approves.
- **Why:** The project must be defended line by line in interviews.
- **Alternatives considered:** User hand-writes the core; agents run with no gates.
- **Trade-offs accepted:** Slower than ungated; weaker story than hand-written core.
- **Impacts:** Orchestrator must produce `.10x/reviews/phase-N-walkthrough.md` every phase.

### 2026-11-11 — User: Lean 10x process
- **Decision:** Keep the spec, ADRs, this file, status, handoff and phase walkthroughs. DBA, Security and SRE are recorded as not applicable. This flat file is used instead of one folder per role.
- **Why:** Local C++ simulator: no database, no network input, no service.
- **Alternatives considered:** All 12 roles every phase; no 10x state at all.
- **Trade-offs accepted:** Departs from the 10x-Team skill's per-role folder layout.
- **Impacts:** Orchestrator should not create `.10x/decisions/<role>/` folders.

### 2026-11-11 — User: GitHub private now, public at the end
- **Decision:** Private repo created in Phase 0 so CI runs from the first commit; made public in Phase 7. Each step needs the user's confirmation at the time.
- **Why:** CI from day one without exposing half-built work.
- **Alternatives considered:** Public from the start; local only.
- **Trade-offs accepted:** No public commit history until the end.
- **Impacts:** Phase 0 and Phase 7 each have a confirmation step.

### 2026-11-11 — User + Advisor: Playable browser demo, visitor plays the market maker
- **Decision:** The project ends with a demo at `/play/equilibrium/` on the portfolio site. The visitor quotes as the market maker and is scored against the naive and adaptive bots on the same seed. The C++ core is compiled to WebAssembly and runs in the browser.
- **Why:** User wants visitors to play against the agents. The portfolio site is static with no backend, so the simulator must run client-side; compiling the real core keeps the claim "you are playing my agents" true.
- **Alternatives considered:** Visitor as trader; both modes; a TypeScript port of the simulator; a hosted server.
- **Trade-offs accepted:** A second toolchain (Emscripten) and a second repo to change. The hidden fundamental is readable in developer tools, acceptable only while there is no leaderboard.
- **Impacts:** Core must stay dependency-free and steppable; portfolio repo needs a route-scoped CSP change and a lazy route.

### 2026-11-11 — User + Advisor: Demo is built after the research, prepared from the start
- **Decision:** Demo is Phase 8. Browser-readiness rules apply from Phase 0 and a WebAssembly CI job runs from Phase 2.
- **Why:** Whether the adaptive maker wins is the uncertain part and goes first. The demo is known effort.
- **Alternatives considered:** A playable slice right after Phase 3; reordering the plan around the demo.
- **Trade-offs accepted:** Nothing playable on the portfolio until late.
- **Impacts:** Phase 0 build rules, Phase 2 CI, Phase 8 split across two repos.

### 2026-11-11 — User + Advisor: Several competing makers in one book (supersedes "one maker per run")
- **Decision:** A run holds a small population: about four maker seats, two or three informed traders, one institutional trader, plus noise. Naive against adaptive is measured by seat swap with the other makers held fixed, paired by seed.
- **Why:** User wants a more realistic market. Competing makers are also what turns the learning problem into an actual game.
- **Alternatives considered:** One maker per run with paired runs (the earlier plan); makers competing only in the demo.
- **Trade-offs accepted:** Results depend on the population chosen; failures are harder to localize. Handled by one idea per phase and reporting two fields.
- **Impacts:** Engine seats and per-step maker shuffle, evaluation protocol, Phases 4a-4c.

### 2026-11-11 — User + Advisor: Competitive dealer model replaces Avellaneda-Stoikov
- **Decision:** The adaptive maker quotes from a value estimate with order-flow skew, an inventory skew (Ho & Stoll 1983), a spread floor set by measured adverse selection (Glosten & Milgrom 1985), and placement relative to the best rival quote. The regret learner chooses placement, skew strength and floor multiplier. Avellaneda-Stoikov is cited, not built.
- **Why:** User asked for the single-dealer model to be changed. A-S prices as if no rival exists, which is wrong once makers compete.
- **Alternatives considered:** Learning only with no pricing theory; competitive model with A-S kept as a comparison seat.
- **Trade-offs accepted:** No closed-form optimal spread to point to; the model is assembled from parts rather than taken from one paper.
- **Impacts:** Phase 4b, the learner's strategy grid, ADR-007, citations.

### 2026-11-11 — User + Advisor: Makers learn against each other; learning informed trader dropped (supersedes "learning foe as stretch")
- **Decision:** Phase 4c is required and has all maker seats learning at once, with six equilibrium checks. A learning informed trader is future work.
- **Why:** Competing learners among makers give the equilibrium claim real content and the demo depends on the multi-maker market.
- **Alternatives considered:** Learning informed trader as the second learner.
- **Trade-offs accepted:** Several no-regret learners may cycle rather than settle; the claim is limited to coarse correlated equilibrium of average play.
- **Impacts:** Phase 4c scope, writeup claims.

### 2026-11-11 — User + Advisor: Demo is watch-only (supersedes "visitor plays the market maker")
- **Decision:** The visitor picks an agent to follow in a live multi-agent market, with the fundamental visible, plus a "run 200 markets" batch view. No visitor input into the market.
- **Why:** User's call. It also explains the project faster to a non-specialist and removes the input, fairness and "is it winnable" problems.
- **Alternatives considered:** Visitor quotes as a maker; visitor takes over one seat among competitors.
- **Trade-offs accepted:** Less of a hook than playing. A seat takeover remains possible later.
- **Impacts:** Phase 8 scope; `ExternalQuotePolicy` is no longer planned; the portfolio site's "Play it" link text.

### 2026-11-11 — Advisor: Technical corrections to the brief
- **Decision:** Integer tick prices; `std::list` levels with an id index; engine-owned ledger with exact conservation checks; one market maker per run with paired seeds; own RNG samplers on `mt19937_64`; counterfactual replay for regret; tuned baseline; train/test seed split with confidence intervals; PnL marked to fundamental for headline numbers.
- **Why:** Each fixes a defect in the brief. Full list with reasons in spec section 2.
- **Alternatives considered:** Given per item in the spec; ADR-001 to ADR-006 will record them formally.
- **Trade-offs accepted:** Cross-platform bit-identical output is not promised.
- **Impacts:** Every component.

### 2026-11-11 — User: Original brief removed from the repo
- **Decision:** `Equilibrium.md` (the original brief) was deleted by the user before any commit. It is not in git history.
- **Why:** The repo goes public in Phase 7; anything committed now stays in history.
- **Alternatives considered:** Gitignore it locally; commit it under `docs/`.
- **Trade-offs accepted:** Spec section 2 must stand on its own: each correction quotes what the brief said.
- **Impacts:** The spec's references to `Equilibrium.md` now point to a file that no longer exists; section 2 is the record.

### 2026-11-11 — User: Private GitHub repo approved, after local build is green
- **Decision:** Create the private repo `JesseW2158/Equilibrium` and push `master` and `phase-0-setup` once the skeleton builds and tests pass locally on MSVC and g++.
- **Why:** Clang and Linux GCC can only be checked in CI (no WSL locally); the first CI run should be meaningful.
- **Alternatives considered:** Create it immediately; stay local this phase.
- **Trade-offs accepted:** None significant.
- **Impacts:** Phase 0 exit (CI green on three compilers).

### 2026-11-11 — Orchestrator: Phase 0 build decisions
- **Decision:** (1) Code split by target into `core/`, `io/`, `apps/runner/`, each with its own include dir, so the core's dependency boundary is physical. (2) A CTest test (`core_dependency_guard`) scans the core for forbidden includes, with a self-test proving it can fail. (3) MSVC builds use Ninja inside `VsDevCmd` (`scripts/msvc.cmd`) locally and in CI, so there is one MSVC path regardless of the installed Visual Studio version. (4) Config errors are returned as values, never thrown, because Emscripten disables exception catching by default. (5) `-Wconversion -Wshadow` added to the spec's warning set, to catch silent double-to-integer conversions near prices.
- **Why:** Each enforces a spec rule mechanically instead of by review.
- **Alternatives considered:** Single `include/` tree (boundary by convention only); Visual Studio generator presets (would differ between local VS 2026 and CI images).
- **Trade-offs accepted:** Slightly more CMake.
- **Impacts:** All later phases build on this layout.

### 2026-11-12 — User + Advisor: Spec 4.3 amended, two regime-switch probabilities
- **Decision:** The volatility regime has one switch probability per direction (quiet to stressed, stressed to quiet) instead of one symmetric probability. Runs start quiet.
- **Why:** With one symmetric probability the market is stressed half the time. Two probabilities let stress be rare and short; equal values recover the old form.
- **Alternatives considered:** Keep the spec's single probability.
- **Trade-offs accepted:** One more parameter.
- **Impacts:** ADR-002, `MarketConfig`, spec 4.3 (revision 2.1).

### 2026-11-12 — User + Advisor: Spec 4.9 equilibrium claim reworded
- **Decision:** Check 1 (average regret falls) is the evidence for an approximate coarse correlated equilibrium of empirical joint play. Check 3 (exploitability of frozen average strategies) is an approximate-Nash diagnostic with no theorem behind it.
- **Why:** The advisor checked Hart & Mas-Colell (2000): the guarantee concerns the joint distribution of play. Freezing each seat's own average gives a product of marginals, which is not in general a coarse correlated equilibrium. The old wording overclaimed.
- **Alternatives considered:** Keep the spec wording.
- **Trade-offs accepted:** A weaker-sounding but defensible claim.
- **Impacts:** ADR-005, spec 4.9 (revision 2.1), Phase 4c report, writeup.

### 2026-11-12 — Advisor: Phase 0 ADR and header review applied; ADR-001..007 accepted
- **Decision:** All five blocking items fixed. (1) Two shuffle streams, `MakerOrder` and `ArrivalOrder`, with a fixed arrival slot list per step, so book-dependent arrivals cannot desynchronise paired runs. (2) `deriveSeed` formula pinned (chained SplitMix64). (3) Tighter config ranges, `max_order_qty`, a bounded-path rule on `V`, a valid price range `[1, 10^9]`, and checked ledger arithmetic; the ADR-001 overflow budget was recomputed. (4) ADR-005: citation scope corrected, our own one-line coarse-correlated-equilibrium argument, `eta` in ticks per share. (5) ADR-006: `n` fixed before the first test run, four-cell multiplicity, bootstrap for across-seed statistics, learned field defined, unclipped `u` for tuning, one-learning-run limitation. Non-blocking items applied: clipping as a guard only (`S = 2 x` pilot max); an `eta` rule fixed in advance; episode reset and learner seeding; ADR-007 edge cases (zero-volume OFI, priors, sampling point, half-width of at least 0.5 tick, post-only formulas, inventory room); `Rng` move-only with `categorical` and a range-based `shuffle`; JSON number-type rules; dependency guard to cover hard rule 5.
- **Why:** The ADRs are accepted only after review (spec 5).
- **Alternatives considered:** Per item, in the ADRs.
- **Trade-offs accepted:** ADR-007 placement composition and the minimum rival size are left open for the Phase 4b header review.
- **Impacts:** All seven ADRs, `rng.hpp`, `config.hpp`, `config_json.hpp`.

### 2026-11-13 — Advisor: Phase 0 exit review approved
- **Decision:** Phase 0 diff approved by the advisor after one round of changes (3 blocking items: tracked bytecode, a false seed comment, tests pinning provisional defaults; all fixed). Non-blocking forward items are recorded in `handoff.md`.
- **Why:** Spec section 5, call point 2.
- **Alternatives considered:** None.
- **Trade-offs accepted:** The guard stays a blocklist until Phase 2; its comment stripper ignores string literals.
- **Impacts:** Phase 0 gate; Phase 1 and 2 briefs.

### 2026-11-13 — User: Phase 0 approved
- **Decision:** Phase 0 approved and merged into `master`. Phase 1 starts in a new session, per the one-phase-per-session rule.
- **Why:** Gate passed: advisor approval, CI green on all jobs, walkthrough reviewed.
- **Alternatives considered:** Starting Phase 1 in the same session (declined: context size).
- **Trade-offs accepted:** None.
- **Impacts:** Phase 1 begins from `phase-1-order-book`.

### 2026-11-13 — Orchestrator + Advisor: Phase 1 order book interface
- **Decision:** `types.hpp` and `order_book.hpp` as reviewed. `submit()` returns status, trades (each with the resting order's remaining quantity), the ids cancelled by self-trade prevention, and the quantity left resting. Invalid orders are rejected with a status, checked in a fixed order (quantity, price, duplicate id). Market orders ignore their price. No post-only flag in the book. The id index holds only the list iterator (ADR-001 amended).
- **Why:** The engine must keep ledger, ownership and lifetime tables exact from the result alone. A fixed check order lets the reference matcher be written blind from the header. Post-only in the book would be a fourth path to fuzz and would turn a maker pricing bug into a silently missing quote; passivity is enforced in the maker (ADR-007) and, from Phase 2, asserted by the engine.
- **Alternatives considered:** Preconditions instead of reject statuses; rejecting Market orders with a nonzero price; storing the map iterator (variant or one comparator type).
- **Trade-offs accepted:** Cancel is O(log L) instead of O(1) for the level erase.
- **Impacts:** Phase 2 engine and `BookView` (wraps the book, never forwards `orders()`, `find()` or a free-argument `bestExcluding`).

### 2026-11-13 — Advisor: Phase 1 exit review approved
- **Decision:** Phase 1 diff approved with no blocking items. Non-blocking notes applied: five mutants of the real book run locally and recorded (four caught at seed 1; an empty level left behind hangs and is caught only by the timeout); STP test titles corrected; harness comments; `slow` CTest label; review texts stored in `.10x/reviews/`.
- **Why:** Spec section 5, call point 2.
- **Alternatives considered:** Shrinking the fuzz tier to fit the 120 s CTest timeout (rejected: weakens the test; the two slow cases get 600 s instead).
- **Trade-offs accepted:** The slow cases take 30 to 64 s on MSVC Debug locally. "The four cases in the brief" (spec 7) cannot be traced; raised with the user.
- **Impacts:** Phase 1 gate; Phase 2 engine asserts (in `handoff.md`).

### 2026-11-13 — User: the four order-book cases from the brief
- **Decision:** Spec section 7 (Phase 1) now names the brief's four cases: a buy below the best ask rests without matching; a buy at or above the best ask matches and decrements the resting order; an order larger than the best level walks to the next level; cancel removes the right order without disturbing others at the same price. Each has a named unit test.
- **Why:** The brief was deleted, so the spec line could not be traced (Phase 1 exit review, note 6).
- **Alternatives considered:** Dropping the line from the spec.
- **Trade-offs accepted:** Three of the tests were written after the code; mutants (a) and (b) show they can fail.
- **Impacts:** Spec section 7, `tests/core/test_order_book.cpp`.

### 2026-11-13 — User: Phase 1 approved
- **Decision:** Phase 1 approved ("Looks good") and merged into `master`. Phase 2 starts in a new session, per the one-phase-per-session rule.
- **Why:** Gate passed: advisor approval, CI green on all jobs, walkthrough reviewed; the four brief cases named and tested.
- **Alternatives considered:** None.
- **Trade-offs accepted:** None.
- **Impacts:** Phase 2 begins from `phase-2-engine`.

### 2026-11-13 — Orchestrator + Advisor: Phase 2 interfaces
- **Decision:** Phase 2 headers as reviewed (record: `.10x/reviews/phase-2-advisor-reviews.md`). `Config::seats` is a vector of `SeatConfig = std::variant<...>`; the vector index is the seat's identity (AgentId = index + 1), so a seat swap keeps ids, maker count and both shuffles in step. The engine builds its seats itself from `makeSeats(config, oracle)`, or from a test factory given the oracle, so Phase 3's informed traders need no constructor change. Agents see a non-copyable `BookView` (own orders in ascending id; tape since the start of the previous step, with `seq`); `Fill` carries the tape `seq`. Sinks get `TradeRecord`s with both agent ids. The engine's tables sit behind a pimpl. After a ledger overflow only status, step count, stats and the ledger are meaningful.
- **Why:** Advisor items 5-10, 13. The pimpl lets drivers change engine tables without a header change.
- **Alternatives considered:** One list per agent type in the config (seat identity shifts on a swap); seats passed in already built (the oracle would not exist yet).
- **Trade-offs accepted:** `std::function` factory; one indirection for engine state.
- **Impacts:** Phase 3 (oracle construction; per-seat streams keyed by seat index), Phase 4 (seat swap, markouts).

### 2026-11-13 — Orchestrator + Advisor: no agent ever receives a seed
- **Decision:** An agent is built from its own `*Config` and, if it draws randomness, an `Rng` moved in. Only `makeSeats` (outside `agents/`) turns a seed into a stream. The dependency guard fails on `forStream`, `deriveSeed`, `Stream::`, `RunConfig` and `run.seed` in any file under `agents/`.
- **Why:** Advisor blocking item 4: with the master seed, `Rng::forStream(seed, Stream::Fundamental)` replays the whole fundamental path, bypassing `FundamentalOracle`. An include-only guard would not see it.
- **Alternatives considered:** Review only.
- **Trade-offs accepted:** A token blocklist inside an include allowlist.
- **Impacts:** Dependency guard, every agent constructor.

### 2026-11-13 — Orchestrator + Advisor: sanity seeds reserved; Phase 2 thresholds fixed
- **Decision:** Seeds 50,000-50,999 reserved for sanity confirmations, one fresh block of 100 per attempt (ADR-006 note). Phase 2 thresholds fixed in `.10x/sanity/phase-2-thresholds.md` before any run: stationarity of spread and depth (CI of the log ratio inside ±0.05) in a noise-only and a one-maker config; the maker's PnL split into spread and inventory components; MK1 (total PnL > 0) reported but not gating, MK1b (spread component > 0), MK2 and MK3 (inventory drift at most a quarter of spread income) gating, decided in advance.
- **Why:** Advisor blocking items 1-3. A re-tune after a failure must not turn the confirmation seeds into tuning seeds; MK1 can fail on the variance of an uncontrolled inventory alone, and pointing at the spread component afterwards would be a post-hoc rescue.
- **Alternatives considered:** Correlation of inventory with the next price change as MK3 (kept as a reported statistic: no PnL meaning, undefined for constant inventory); ±0.10 bands.
- **Trade-offs accepted:** The spec's "mean PnL positive" is reported, not gated.
- **Impacts:** Phase 2 gate; later phases' sanity checks take the next free block.

### 2026-11-24 — Orchestrator: noise lifetime default 20 -> 30 steps (Phase 2 exploration)
- **Decision:** `NoiseConfig::lifetime_mean_steps` default changed from 20 to 30. All other market and noise defaults unchanged.
- **Why:** Exploration before the first sanity attempt (target fixed in `.10x/sanity/phase-2-thresholds.md`: ST1-ST3 and trades per step >= 0.2 in config N). At the old defaults, seeds 1-100, config N failed ST3: both sides present in 0.9823 of steps 1,001-10,000 (pooled), threshold 0.99; seeds 101-200 gave 0.9828. ST1, ST2, trades per step and config M passed. One-at-a-time grid on seeds 101-200, config N, ST3 pooled (worst seed): lifetime 30 0.9957 (0.9921); lifetime 40 0.9989 (0.9953); arrival rate 3 0.9956 (0.9919); p_market 0.2 0.9991 (0.9973). All passed ST1, ST2 and trades per step. Lifetime 30 is the smallest single change that passes with a margin several times the block-to-block variation seen at the old default (0.0005). Confirmed on seeds 201-300, both configs: every exploration check passes (N: ST3 0.9954, worst 0.9917; ST1 CI [-0.004, 0.017]; ST2 [-0.016, 0.005]; trades per step 1.10).
- **Alternatives considered:** Lifetime 40, arrival rate 3, p_market 0.2 (all pass; larger changes to the flow or, for p_market, fewer trades).
- **Trade-offs accepted:** Deeper noise book (about 139 shares per side in config N instead of 94). No maker number was computed or looked at in exploration (the `explore` mode cannot compute one).
- **Impacts:** `config.hpp` default; the Phase 2 configs. Tests set the lifetime explicitly and do not depend on the default.

### 2026-11-24 — Orchestrator: Phase 2 sanity attempt 1 recorded before the run
- **Decision:** Attempt 1 runs `configs/phase2_noise_only.json` (N) and `configs/phase2_one_maker.json` (M) on seeds 50,000-50,099, 10,000 steps, `--log full`, with the `gcc-release` runner built from the commit that adds this entry and the configs, and is evaluated with `phase2_sanity gate` (2fc5b09) against `.10x/sanity/phase-2-thresholds.md` (a58238d). Expected config hashes (seed zeroed): N `c4951cdfdc47231f`, M `6f0202a184f839bc` (from the confirmation run; the gate run must report the same).
- **Why:** Thresholds rule: every attempt recorded with its config hashes and commit; a failure is reported as it is.
- **Alternatives considered:** None.
- **Trade-offs accepted:** None.
- **Impacts:** The result is appended below this entry and reported in the Phase 2 walkthrough. A failed gate check sends the next attempt to seeds 50,100-50,199 after re-tuning on 1-999.
- **Result (2026-11-24):** GATE PASS. Runner at 9c43bb6, clean; config hashes N `c4951cdfdc47231f`, M `6f0202a184f839bc`, as recorded above. CONS and MK4 pass in every seed of both configs. ST1 d: N 0.0141 [0.0049, 0.0238], M 0.0050 [0.0003, 0.0097]. ST2 d: N -0.0078 [-0.0188, 0.0034], M -0.0028 [-0.0108, 0.0053]. ST3: N 0.9952 (worst seed 0.9894), M 0.9999. ACT: mean maker fills 1,736. MK1 (not gated): 18,927 [17,470, 20,342]. MK1b S: 19,185 [19,005, 19,362]. MK2: 1.658 [1.532, 1.780] ticks per share, bound 2.5. MK3 I/S: -0.013 [-0.089, 0.059]. Full report: `.10x/sanity/phase-2-attempt-1-report.md`.

### 2026-11-24 — User: advisor runs on Opus (Fable no longer available)
- **Decision:** The Phase 2 exit review ran on `claude-opus-5-5`; the `advisor` agent type had fallen back from Fable. The user no longer has Fable access and approved using this review as the exit review. `.claude/agents/advisor.md` now says `model: opus`, so the advisor's model is stated and no longer falls back silently.
- **Why:** The brief requires either the advisor on Fable or a stop. The orchestrator stopped, and the user decided.
- **Alternatives considered:** Waiting for Fable, which is no longer possible.
- **Trade-offs accepted:** The advisor and the orchestrator are now the same model, so the review is less independent. The advisor stays read-only and is briefed separately.
- **Impacts:** All later advisor call points. Record: `.10x/reviews/phase-2-exit-review.md`.

### 2026-11-24 — Orchestrator: Phase 2 exit diagnostics, expectations stated before computing
- **Decision:** Compute diagnostics on the attempt-1 data (seeds 50,000-50,099, config M), for exit-review items 2 and 3. They have no gate role. Bootstrap as in `phase2_sanity.py`: percentile, 10,000 resamples, seed 20261113. Expectations, fixed before the computation:
  - **D1, identity:** in all 100 seeds, |pnl_fund_T - pnl_mid_T - q_T (V_T - ref_T)| <= 1e-6 x max(1, |pnl_fund_T|).
  - **D2, leak (terminal):** the 95% CI of mean q_T (V_T - V_0) covers 0.
  - **D3, mark gap:** mean -q_T (ref_T - ref_0) is positive and close to pnl_fund - pnl_mid (about 19,000).
  - **D4, leak (path):** per seed, the Pearson correlation of Δq_t with ΔV_t over steps 2-10,000. The 95% CI of the mean covers 0.
  - **D5:** mean terminal pnl_fund, with its 95% CI (reported only).
  - **D6, lag 2:** per seed, the correlation of q_{t-2} with Δref_t. The 95% CI of the mean covers 0.
  - **D7:** per seed, the correlation of Δq_{t-1} with Δref_t. The 95% CI of the mean is above 0.
- **Why:**
  - pnl_fund ≈ 2 x pnl_mid looks too good (call point 4).
  - The identity separates a leak (D2, D4) from the marking gap (D3).
  - D6 and D7 test the proposed mechanism for the positive q_{t-1}-Δref correlation: the maker's own quote leaving and re-entering the end-of-step mid.
- **Alternatives considered:** Explaining in prose only.
- **Trade-offs accepted:** None.
- **Impacts:**
  - If D2 or D4 excludes 0: stop, and escalate to the advisor and the user.
  - If D6 or D7 fails, the walkthrough calls the mechanism a hypothesis the data did not support.
- **Result (2026-11-24):** No leak was found, but two of the stated explanations failed. Module `phase2_diagnostics.py`; report `.10x/sanity/phase-2-exit-diagnostics-report.md`.
  - **D1:** all 100 seeds pass. Worst relative error 7e-14.
  - **D2:** 15,251 [-2,341, 34,517]. Covers 0, as expected.
  - **D4:** 0.0004 [-0.0013, 0.0022]. Covers 0, as expected.
  - **D3:** 3,752 [2,010, 5,661]. It is positive, but NOT close to the gap of 19,003. The gap is D2 + D3, and most of it is D2.
  - **D5:** pnl_fund 37,930 [19,899, 57,675].
  - **D6:** 0.0042 [0.0025, 0.0060]. Does NOT cover 0.
  - **D7:** -0.0266 [-0.0297, -0.0235]. NOT above 0; it is negative.
  - **D0 (lag 1, for comparison):** 0.0034 [0.0017, 0.0052].
- **Reading:**
  - Neither leak test excludes 0, so the stop rule does not trigger.
  - "pnl_fund ≈ 2 x pnl_mid" is mainly the zero-mean term q_T (V_T - V_0) being large in this block, not a systematic marking gap.
    - The term is zero-mean because V is drawn from its own stream and no agent can see it.
    - Post hoc, exploratory only, not pre-registered: five seeds account for 102% of the sum of D2, and the mean without them is -338. Its sd is 93,347.
    - Across seeds: sd of q_T 254, sd of V_T - V_0 356, sd of ref_T - ref_0 42. corr(q_T, V_T - V_0) = 0.17 (n = 100, about 1.7 standard errors); corr(q_T, ref_T - ref_0) = -0.35.
  - The quote-removal mechanism for the q-Δref correlation is not supported by the data, which contradict both of its predictions.
    - The correlation is as large at lag 2 as at lag 1, which fits a level effect (inventory contrarian to the reference level) rather than a one-step artefact.
    - Δq_{t-1} against Δref_t is negative.
    - The cause is open. It is economically small: MK3 passes and the inventory component I is not significant.
  - pnl_fund is not a performance number until Phase 3 ties ref to V.

### 2026-11-25 — User: Phase 2 approved; MK1 stays reported only
- **Decision:** Phase 2 is approved and `phase-2-engine` is merged into `master`. MK1 (total maker PnL > 0) stays reported only and does not gate in later phases. MK1b and MK3 keep gating.
- **Why:** The walkthrough (`.10x/reviews/phase-2-walkthrough.md`) was accepted. A maker without inventory control can fail MK1 on inventory variance alone.
- **Alternatives considered:** Gating MK1 from Phase 3 on.
- **Trade-offs accepted:** A maker whose total PnL is not significantly positive can still pass a gate. Its MK1 number is always reported beside the gate.
- **Impacts:** Thresholds files for Phase 3 and later phases.


### 2026-11-25 — Orchestrator + Advisor: long-horizon spread drift diagnostic (ST1-LH) fixed before any run
- **Decision:** Before Phase 3, run the diagnostic defined in `.10x/sanity/phase-2-st1-long-horizon.md`: configs N and M from Phase 2, seeds 301-400, 50,000 steps, burn-in 2,000, 16 windows of 3,000 steps. Per seed, the OLS slope of ln(window-mean spread) and of ln(window-mean depth) on window index, as a rate per 10,000 steps; across-seed bootstrap CI. Band ±0.01 per 10,000 steps; the reading is the worst of four cells (spread and depth, N and M): no material drift (Phase 3 starts), material drift (Phase 3 waits; advisor and user), or inconclusive (user decides; at most one extension, seeds 401-500, final).
- **Why:** Phase 2 exit-review item 4. Attempt 1's ST1 CI excluded 0 (N +0.014, M +0.005) although the gate passed.
- **Alternatives considered:** Re-running ST1 at 10,000 steps on fresh seeds only (kept as LH4, reported); a gate on the full horizon of the Phase 8 demo (not testable).
- **Trade-offs accepted:** The result covers 50,000 steps only.
- **Impacts:** Phase 3 start. The analysis code and its commit are recorded in a second entry before the run.

### 2026-11-25 — Orchestrator: ST1-LH run recorded before the run
- **Decision:** The ST1-LH diagnostic runs with the analysis module `python/src/equilibrium_analysis/phase2_long_horizon.py` (31 tests) and the `gcc-release` runner, both at the commit that adds this entry. Spec: `.10x/sanity/phase-2-st1-long-horizon.md` (c2428d5, plus one wording clarification in this commit, made before any run: an ST3-LH failure stops a cell from reading "no material drift" but never turns "material drift" into "inconclusive"). Effective configs: `configs/phase2_noise_only.json` and `configs/phase2_one_maker.json` with `run.steps` = 50,000 (`--steps 50000`), seeds 301-400, `--log full`. `git diff 9c43bb6 -- core/ io/ apps/`: non-empty: apps/runner/cli.cpp | 3 ++-;  1 file changed, 2 insertions(+), 1 deletion(-). Prefix check: seed 301, config N, also run at 10,000 steps.
- **Why:** Advisor change 4: the windowing and the fit are fixed in tested code before the data exist.
- **Alternatives considered:** None.
- **Trade-offs accepted:** min_seeds = 100 reused from `phase2_sanity`; a window with zero mean depth makes that seed unevaluable for LH2.
- **Impacts:** The result is appended below this entry.
- **Result (2026-11-25):** NO MATERIAL DRIFT in all four cells; Phase 3 starts. Runner and analysis at 548f5cf, clean; config hashes N `ddae5bb8ce16831b`, M `276d14279d85d9b8`. The `apps/runner/cli.cpp` change since 9c43bb6 is the `--steps` help text only (9ef584f), no behaviour change. Prefix check: seed 301 N, the 10,000-step `market.csv` is byte-identical to the first 10,000 rows of the 50,000-step run. INT (CONS, MK4) pass in every seed; ST3-LH N 0.9956 (worst 0.9935), M 0.9999. Rates per 10,000 steps:
  - LH1 spread: N 0.00029 [-0.00112, 0.00168]; M -0.00003 [-0.00072, 0.00066]. Both CIs also cover 0.
  - LH2 depth: N -0.00039 [-0.00170, 0.00096]; M -0.00017 [-0.00113, 0.00079].
  - LH3 halves (spread): N 0.0020 [-0.0019, 0.0061] / 0.0019 [-0.0022, 0.0059]; M 0.0006 [-0.0012, 0.0024] / 0.0004 [-0.0016, 0.0024]. No transient shows.
  - LH4 (attempt-1 windows, fresh seeds): N 0.0093 [-0.0023, 0.0205]; M 0.0035 [-0.0017, 0.0086]. The attempt-1 shift does not replicate at the 5% level.
  - Observed CI half-width of LH1 in N: 0.0014, as planned (0.0012-0.0015).
  - Post hoc, exploratory only (not pre-registered): ST1's point estimate in N has been positive in three blocks (201-300, 50,000-50,099, 301-400), and LH5's first window (2,001-5,000) has the lowest pooled N spread (4.125 against about 4.15 for the rest). A small start-up effect before step 5,000 is consistent with this but not established; it is at most about 1% of the spread. Not acted on here.
  - Report: `.10x/sanity/phase-2-st1-long-horizon-report.md`.

### 2026-11-25 — User + Advisor: Phase 3 thresholds fixed; MK1b/MK3 gate in config M only; ANCHOR-F gated
- **Decision:** Phase 3 sanity thresholds fixed in `.10x/sanity/phase-3-thresholds.md` before any exploration or reserved run. Configs A (maker + informed, no noise), P-on/P-off (paired by seed; off arm = same informed seat with entry 10,000), F (maker, informed lags 0/5/20, institutional), M (Phase 2 regression). Gate: CONS, MK4, CAP, INF-PX; ACT-A, ACT-A0, P1; ACT-OFF, P2; MK2 in A, P-on, F; ST1-F, ST2-F, ST3-F, ANCHOR-F; config M regression. Attempt 1 on 50,100-50,199; exploration on 401-999 by a written procedure. The user approved (a) narrowing the 2026-11-25 "MK1b and MK3 keep gating" to config M, with MK1b, MK3, S and I reported only in the informed configs, and MK2 gating everywhere; (b) ANCHOR-F as a gate.
- **Why:** With informed traders the maker's inventory component is negative by design (adverse selection), so MK3 would fail for the intended reason; MK2 still bounds per-share income and catches accounting bugs in the "too good" direction. ANCHOR-F covers the spec 8 risk "price detaches from fundamental"; P2 alone can pass while the price drifts away from V.
- **Alternatives considered:** Keeping MK1b/MK3 gating in every config; ANCHOR-F reported only.
- **Trade-offs accepted:** No gated maker profitability property in the informed configs.
- **Impacts:** Phase 3 gate and analysis module; later phases' thresholds files.

### 2026-11-25 — Orchestrator: Phase 3 REPRO, plumbing smoke, exploration step 1 started
- **Decision:** (1) REPRO passed: config M on seeds 1-10, `market.csv`, `agents.csv` and `trades.csv` byte-identical between 4f01469 and dccf2b8 (30/30 files). (2) Plumbing smoke of `phase3_sanity` on unused training seeds 90,001-90,002, all five configs: every gate check evaluable, integrity checks pass, explore path computes no maker number; no values were read. (3) Exploration step 1 of the procedure in `.10x/sanity/phase-3-thresholds.md`: config F (`configs/phase3_f.json`) at the current `config.hpp` defaults (informed entry 3.0, exit 1.0, cap 200, order_qty 20; institutional defaults) on seeds 401-500, evaluated with `phase3_sanity explore` at the commit that adds this entry.
- **Why:** Thresholds file: REPRO before attempt 1; written exploration procedure.
- **Alternatives considered:** None.
- **Trade-offs accepted:** Seeds 90,001-90,002 used for plumbing only.
- **Impacts:** Note for the reading of reported rows: in config A the maker's spread component S is 0 by construction (the informed order of 20 sweeps the maker's 10-share quote, leaving that side empty, so the end-of-step reference falls back to the fill price), so MK3 is unevaluable there. Both are reported only in A.

### 2026-11-25 — Orchestrator: Phase 3 exploration step 1 result; grid for step 2 written before it runs
- **Step 1 result (seeds 401-500, config F at the defaults, a3e8653, hash 2260c3a96c5f4f91): TARGET NOT MET.** Integrity passes (CONS, MK4, CAP, INF-PX, PAR). ST1-F -0.064 [-0.092, -0.034] FAIL; ST2-F 0.049 [0.026, 0.071] FAIL; ST3-F 0.9893 (worst 0.9498) FAIL; ANCHOR-F 0.751 [0.523, 0.971] FAIL; informed fills 1,073 / 699 / 830 (lags 0/5/20) pass; share of steps at the cap 0.889 / 0.884 / 0.893 FAIL; institutional quantity shortfall 0.660 over 2,000 parents FAIL. Report: `data/sim_results/phase3_explore_1/explore_report.md`.
- **Reading:** the caps bind. Holding the price near V means absorbing the noise flow's cumulative order imbalance, a random walk of the order of 10^3 shares over 10,000 steps; three caps of 200 cannot, so the price detaches (ANCHOR-F at the unanchored value). The institutional children are IOC at reference ± 2 ticks in a book whose mean spread is about 4 ticks, so most of each child finds no liquidity. Not acted on beyond the grid below.
- **Decision (step 2 grid, written before it runs):** All informed seats share one set; lags 0/5/20 unchanged; entry 3.0 and exit 1.0 unchanged; market, noise and maker unchanged; institutional parent_qty 500, duration 100, slices 10, gap 400 unchanged. Grid order (first point meeting every target item is taken):
  for inventory_cap in [1000, 2000, 5000]: for order_qty in [20, 50]: for institutional limit_offset_ticks in [5, 10]. 12 points, each config F on seeds 401-500 with `phase3_sanity explore`.
  The chosen point is confirmed on seeds 501-600. If no point meets every item, or the confirmation fails, stop: advisor and user before any new grid.
- **Why:** Thresholds procedure step 2; the levers are the two the step-1 reading points at.
- **Alternatives considered:** Varying entry/exit (not indicated by the reading); larger grids.
- **Trade-offs accepted:** The informed traders become much larger relative to the noise book.
- **Impacts:** `config.hpp` defaults for the informed and institutional traders (a reviewed header change) once confirmed.

### 2026-11-25 — Orchestrator + Advisor + User: exploration step 2 failed; diagnostics D1, D3 and step-3 grid written before either runs
- **Step 2 result (seeds 401-500, config F, 66eb6d1): NO POINT MEETS EVERY ITEM.** Per point (cap, order_qty, institutional offset): ST1-F / ST2-F pass only at cap 5000 (g9-g12); ANCHOR-F passes only at g11 (5000, 50, 5) 0.061 [-0.026, 0.149] and g12 (5000, 50, 10) 0.065 [-0.018, 0.149]; ST3-F fails at every point, pooled 0.946 (g1) falling to 0.859 (g12); cap share < 0.5 at every point; shortfall < 0.20 only at g2 (0.161). Integrity passes everywhere. Config hashes g1-g12: d2e34369c70a48e7, 1a9e2b80c297304b, e4e921ad0bbdfa24, 39a380f2d4853946, 8e4c2c361feaf366, f050849633615e84, 101e1a9aff89a5f9, ab6af5c5274db429, 3b040d6836647a43, 7a0f517ca14cc4c7, 37af5a7eae4fd430, 636fbae562008e82. Reports: `data/sim_results/phase3_grid/g<NN>/explore_report.md`. The stop rule fired; advisor review 4 in `.10x/reviews/phase-3-advisor-reviews.md`.
- **Reading (advisor):** price impact is permanent (noise limit orders are priced off the reference price, not V), so anchoring needs aggregate informed inventory of about (V_t - V_0)/lambda plus the noise imbalance; that grows like sqrt(t), so a cap is a time horizon. ST1-F/ST2-F at caps <= 2000 are the caps binding more in window B. ST3-F falls because sustained same-side informed demand (up to 3 x order_qty per step) exceeds net passive replenishment per side (about 15 shares per step); the grid's smallest order_qty (20) was above it. A priori from `config.hpp`: stressed steps (about 9%, V sd about 10 ticks per step) can be tracked only by emptying a side, so ST3-F >= 0.99 requires the informed to lag V under stress. The ST3 threshold was carried over from Phase 2 without a rationale for a taker-heavy market (advisor's own miss at the thresholds review).
- **User decisions (2026-11-25):** (1) step 3 = grid plus diagnostics D1 and D3 only (not D2, D4, D5); (2) ST3-F unchanged; the quiet-regime-only argument above is on record and may be used only if step 3 fails on ST3-F alone, then only by the user's decision with D1 disclosed; (3) spec C10 note added (this commit); (4) attempt 1 on one reserved block, n = 100, accepting ANCHOR-F's estimated ~13% false-fail rate for a truly anchored price (from exploration CI widths; the bar is not changed).
- **Diagnostics, on the existing step-1 and g01-g12 outputs only (no new seeds).** Code and tests committed before it runs, in a module that computes no maker inventory, cash, PnL or fill count, reads trades only where an informed or institutional seat is the incoming agent, and is guarded by a test as the explore mode is. Expectations stated now:
  - **D1:** end-of-step one-sided snapshots over steps 1,001-10,000, split by regime (quiet / stressed) and by whether an informed seat bought (for a missing ask side) or sold (for a missing bid side) in that step; plus the distribution of one-sided run lengths. Expected: >= 70% of one-sided steps have an informed take of the emptied side; the one-sided rate in stressed steps exceeds that in quiet steps.
  - **D3:** per point, over seeds, the sum of informed inventories at T regressed on V_T - V_0 (OLS). Reported: slope, R^2, and the implied 95th percentile of required aggregate |inventory| = |slope| x 1.96 x sd(V_T - V_0) at t = 10,000 and, scaled by sqrt(5), at t = 50,000. Expected: R^2 >= 0.5.
  - **Stop rule:** if D1's informed-take share is < 50% at a majority of the 13 points, the grid does not run; advisor.
- **Step-3 grid (written now; runs after D1 and D3 unless the stop rule fires).** Entry 3.0, exit 1.0, lags 0/5/20 unchanged; market, noise and maker unchanged; institutional parent_qty 500, duration 100, slices 10, gap 400 unchanged. Order (first point meeting every target item is taken): for order_qty in [10, 5, 2]: for inventory_cap in [5000, 10000]: for limit_offset_ticks in [10, 20]. 12 points, config F, seeds 401-500, `phase3_sanity explore`. The chosen point is confirmed on seeds 501-600. If no point meets every item, or the confirmation fails: stop, advisor and user; no further order_qty/cap grid without a design decision (a per-step participation limit, or an ST3-F revision by the user with D1 disclosed).
- **Recorded now:** the chosen cap is a horizon. Its cap share at 10,000 steps and D3's 50,000-step figure go into the `config.hpp` comment; any later phase running longer re-checks it.
- **Alternatives considered:** revising ST3-F now (rejected: decided right after seeing the failure); passive informed orders (rejected: breaks INF-PX and the picking-off mechanism of spec 4.6); varying market/noise (forbidden; reopens Phase 2); dropping the population items and gating on P1/P2 only (rejected: a bigger threshold change, and F is the population later phases use).
- **Trade-offs accepted:** seeds 401-500 are used for a third selection round; the 501-600 confirmation guards against a lucky pick.

### 2026-11-26 — Orchestrator: Phase 3 step-3 grid result; D1 and D3 results; stop rule fires
- **D1, D3 (548004f, on step-1 and step-2 outputs):** D1 (step-1 point and step-2 points g01-g12): informed-take share of one-sided steps 0.876-0.926 at every point (stop rule did not fire: 0 of 13 below 0.50); stressed one-sided rate exceeds quiet at every point (e.g. S1 quiet 0.0043 vs stressed 0.0774; g12 quiet 0.0878 vs stressed 0.6948); stressed steps are 79,156 of 900,000. Median one-sided run length 1-2 steps, p90 6-7. D3: slope (aggregate informed inventory per tick of V_T - V_0) 1.17 (S1, qty 20 cap 200) to 11.6 (cap 5000); R^2 0.47-0.62 (below 0.5 at g02, g04); q95 aggregate inventory needed at 10k steps up to 8,527, at 50k up to 19,067. Full output: data/sim_results/phase3_diagnostics.md.
- **Step-3 grid (seeds 401-500, config F, 548004f): NO POINT MEETS EVERY ITEM.**
| g | qty | cap | off | ST1-F | ST2-F | ST3-F pooled (worst) | ANCHOR-F | capshare 0/5/20 | shortfall |
|01|10|5000|10|-0.0020 P|0.0062 P|0.9441 (0.9069) F|0.0871 [0.010,0.164] F|0.011/0.006/0.003|0.181 P|
|02|10|5000|20|-0.0002 P|0.0051 P|0.9376 (0.9044) F|0.0792 [0.005,0.154] F|0.010/0.006/0.002|0.104 P|
|03|10|10000|10|0.0054 P|0.0005 P|0.9435 (0.9069) F|0.0485 [-0.024,0.122] P|0/0/0|0.182 P|
|04|10|10000|20|0.0060 P|-0.0000 P|0.9370 (0.9030) F|0.0510 [-0.022,0.124] P|0/0/0|0.105 P|
|05|5|5000|10|-0.0122 P|0.0148 P|0.9755 (0.9600) F|0.1491 [0.032,0.270] F|0.014/0.013/0.010|0.104 P|
|06|5|5000|20|-0.0111 P|0.0167 P|0.9723 (0.9574) F|0.1433 [0.027,0.266] F|0.014/0.014/0.011|0.052 P|
|07|5|10000|10|0.0001 P|0.0046 P|0.9752 (0.9600) F|0.0593 [-0.032,0.149] P|0/0/0|0.106 P|
|08|5|10000|20|0.0014 P|0.0062 P|0.9719 (0.9574) F|0.0572 [-0.034,0.147] P|0/0/0|0.053 P|
|09|2|5000|10|-0.0282 P|0.0321 P|0.9927 (0.9874) P|0.1974 [0.014,0.377] F|0.067/0.066/0.065|0.054 P|
|10|2|5000|20|-0.0234 P|0.0292 P|0.9909 (0.9850) P|0.1689 [-0.007,0.341] F|0.058/0.057/0.056|0.034 P|
|11|2|10000|10|-0.0042 P|0.0058 P|0.9923 (0.9874) P|-0.0199 [-0.196,0.158] F|0.001/0.001/0.001|0.056 P|
|12|2|10000|20|-0.0025 P|0.0058 P|0.9905 (0.9850) P|-0.0223 [-0.196,0.151] F|0/0/0|0.035 P|
Fills >= 3,800 per seat everywhere; integrity (CONS, MK4, CAP, INF-PX, PAR) passes at every point. Runs at 548004f. Config hashes g01-g12: 32badec5da177f46, 1ad5ae6e3c45e955, b74a7593282259fe, 2d01626f50c1dc4d, 5a689d1d36e7874e, 5e0328a499dd651d, 87e963d85ab14576, c29e0962771b6505, 99288c9c3c9788f7, 9fb5e49596159924, 22d4dcfc07d4053d, 671aa2bca4268c6e.
- **Reading, no action:** g03, g04, g07 and g08 (cap 10,000; order_qty 10 or 5) fail on ST3-F alone (pooled 0.944, 0.937, 0.975, 0.972), which is the condition under which the quiet-regime-only ST3-F argument recorded on 2026-11-25 may be put to the user. g11 and g12 (order_qty 2, cap 10,000) fail on ANCHOR-F alone, by upper CI ends 0.158 and 0.151 against 0.15, with CIs about 0.35 wide. Per the stop rule: no further order_qty/cap grid; advisor and user.

### 2026-11-26 — Advisor + User: path B chosen, then paused
- **Advisor review 5** (`.10x/reviews/phase-3-advisor-reviews.md`): two paths, as alternatives on principle. A = quiet-regime-only ST3-F (premise covers only the stressed part of the failure: D1 shows quiet one-sided rates 0.030-0.088 at the step-2 points, with 0.81-0.89 informed takes). B = a per-step participation limit (recommended). ANCHOR-F power: at order_qty 2 a truly anchored price fails about 60% of the time at n = 100 (not the 13% accepted on 2026-11-25); the cap-10,000 points sit at d about 0.05-0.06 and clear the bar by 0.001-0.003, so a later block could fail them up to about 50% of the time if that d is real.
- **User decisions (2026-11-26):** (1) path B, the participation limit, over A and over reporting the failure; (2) on the ANCHOR-F power figures: **pause** — rethink the Phase 3 plan before spending more seeds. Nothing is implemented and nothing runs until the user resumes.
- **Path B as sketched by the advisor (not yet approved for implementation):** `InformedTraderConfig::max_participation` p in (0, 1], default 1.0 (inert; p = 1 byte-identical to 548004f, tested). IOC size = min(order_qty, cap room, floor(p x D)), D = opposite-side resting quantity at prices the IOC would accept (`BookView::depth`); 0 means no order. New ADR and spec 4.6 amendment; tests first. Grid written before it runs: cap 10,000; p in [0.5, 0.25]; order_qty in [10, 5]; offset in [10, 20]; 8 points; seeds 401-500 (a fourth selection look), confirmation 501-600; 601-999 in reserve. ST3-F unchanged.
- **Open for the rethink:** ANCHOR-F power at n = 100 for points with d near 0.05; whether a fourth look at 401-500 is acceptable; whether the participation limit changes P1's mechanism in config A (p x 10 shares against the lone maker).

### 2026-11-26 — User: resume Phase 3 on path B with three conditions (written before any path-B code or run)
- **Decision (user, 2026-11-26, on the orchestrator's recommendation):**
  1. **Attempt 1 uses two reserved blocks, n = 200: seeds 50,100-50,299.** Reason: ANCHOR-F power. From the step-3 exploration CI widths (SE about 0.046 at n = 100), a point with true d = 0.055 passes about half the time at n = 100 and about 80% at n = 200. Decided before any path-B number exists; the bar (0.15) and every other threshold are unchanged. It leaves 7 reserved blocks for later phases.
  2. **Path B exploration uses fresh seeds:** grid on 601-700, the chosen point confirmed on 701-900 (n = 200, matching the attempt). 901-999 stay in reserve. 401-500 are not used again.
  3. **Path B is the last design attempt.** If no grid point meets every target item, or the confirmation fails, Phase 3 reports config F as failing the population items, with the mechanism (D1, D3, ADR-008 context), and the user decides how later phases use F. No further grid, design change or threshold change for Phase 3.
- **Design:** ADR-008 (`max_participation`, default 1.0 = unchanged behaviour, byte-identical, tested). Spec 4.6 amended. Advisor review of the header change before code.
- **Path-B grid (written now; runs after the code is committed and the p = 1 REPRO passes).** Config F; entry 3.0, exit 1.0, lags 0/5/20; market, noise and maker unchanged; institutional parent_qty 500, duration 100, slices 10, gap 400; inventory_cap 10,000 on all informed seats. Order, least intervention first (first point meeting every item is taken): for max_participation in [0.5, 0.25]: for order_qty in [10, 5]: for limit_offset_ticks in [10, 20]. 8 points on seeds 601-700, `phase3_sanity explore`. The chosen point runs on 701-900 and must meet every item again.
- **Expected, stated now:** ST3-F improves against the matching step-3 points (g03, g04, g07, g08); ANCHOR-F may get worse, because the informed absorb mispricing more slowly. A failure on ANCHOR-F is a predicted outcome, reported as such.
- **After confirmation:** the chosen cap, order_qty, max_participation and limit_offset_ticks become the `config.hpp` defaults (a reviewed header change), the configs A, P-on, P-off and F are regenerated at those defaults and committed with their hashes, then attempt 1 runs on 50,100-50,299.
- **Alternatives considered:** path A (quiet-only ST3-F), reporting the failure now, attempt at n = 100.
- **Trade-offs accepted:** one more reserved block; 300 more exploration seeds.

### 2026-11-26 — Advisor review 6 (ADR-008) applied; forks closed; baselines added
- **Advisor review 6** (`.10x/reviews/phase-3-advisor-reviews.md`): CHANGES REQUIRED, 5 blocking, applied: ADR-008's compounding claim replaced by the per-seat bound; spec 4.6 wording; p = 1 byte-identity defined exactly (REPRO below); n = 200 and the exact seed blocks enforced in `phase3_sanity` (code, tests first); forks closed in the thresholds revision note.
- **Forks closed (consequences of the user's condition 3, "path B is the last design attempt"):** only the first qualifying grid point is confirmed; a failed confirmation ends Phase 3 tuning; an attempt-1 failure on a non-integrity item is reported as found, with no attempt 2; a void attempt reruns on 50,300-50,499; seeds 901-999 for plumbing and debugging only.
- **p = 1 REPRO, before the grid:** baseline 548004f against the ADR-008 build; configs F (`configs/phase3_f.json` content at 548004f), A, P-on and P-off at p = 1; seeds 1-10; `market.csv`, `agents.csv`, `trades.csv`, `parents.csv` byte-identical; `run_meta.json` identical after removing `config`, `config_hash`, `git_commit`, `version`. Any difference stops the grid.
- **Paired baselines (report-only, never selectable):** the four step-3 points g03, g04, g07, g08 (cap 10,000; order_qty 10, 5; offset 10, 20; p = 1) also run on 601-700, so the ST3-F and ANCHOR-F comparison with each path-B point at the same order_qty and offset is paired by seed. The expectation "ST3-F improves, ANCHOR-F may get worse" refers to that paired comparison.

### 2026-11-26 — ADR-008 implemented; p = 1 REPRO passed
- **Code (this commit):** `InformedTraderConfig::max_participation` (default 1.0, validated (0, 1]); depth read only when p < 1; io key; gate requires exactly 50,100-50,299 (`--attempt 1`; `1r` = void rerun 50,300-50,499); explore requires `--seeds LO-HI` matched exactly, and F's informed seats to share every key but lag_steps. Tests seen failing first (compile errors, then 6 failing p < 1 cases); 378/378 CTest on gcc, gcc-release, MSVC; pytest 283 passed.
- **p = 1 REPRO:** 548004f against this build, configs F, A, P-on, P-off (548004f files, key omitted), seeds 1-10: `market.csv`, `agents.csv`, `trades.csv`, `parents.csv` and `run_meta.json` (minus config, config_hash, git_commit, version) identical, 160/160 files.

### 2026-11-26 — Path-B grid result: NO POINT MEETS EVERY ITEM; config F fails the population items (condition 3)
- **Runs (seeds 601-700, config F, 1629eca; reports `data/sim_results/phase3_gridB/<dir>/explore_report.md`, verified by the orchestrator against the reports):**

| dir | p | qty | off | ST3-F pooled (worst) | ANCHOR-F est [CI] | other items | hash |
|---|---|---|---|---|---|---|---|
| base_10_10 | 1.0 | 10 | 10 | 0.9446 (0.913) F | -0.008 [-0.082, 0.066] P | pass | c825ce76142b779d |
| base_10_20 | 1.0 | 10 | 20 | 0.9383 (0.905) F | -0.007 [-0.083, 0.068] P | pass | c48b42eeb13599ce |
| base_5_10 | 1.0 | 5 | 10 | 0.9759 (0.961) F | 0.034 [-0.053, 0.122] P | pass | 72aacbd6b9880b07 |
| base_5_20 | 1.0 | 5 | 20 | 0.9729 (0.958) F | 0.031 [-0.057, 0.120] P | pass | 630225636f1c02f4 |
| b01 | 0.5 | 10 | 10 | 0.9815 (0.973) F | 0.017 [-0.064, 0.098] P | pass | 9211aa76f603bd2d |
| b02 | 0.5 | 10 | 20 | 0.9779 (0.969) F | 0.013 [-0.067, 0.094] P | pass | 4529845bd157115e |
| b03 | 0.5 | 5 | 10 | 0.9875 (0.980) F | 0.056 [-0.040, 0.153] F | pass | 6ef34f0343dc5b37 |
| b04 | 0.5 | 5 | 20 | 0.9849 (0.977) F | 0.049 [-0.048, 0.147] P | pass | cc04a6f7b55a0d64 |
| b05 | 0.25 | 10 | 10 | 0.9874 (0.981) F | 0.049 [-0.044, 0.141] P | pass | 21ed8c912e07660b |
| b06 | 0.25 | 10 | 20 | 0.9845 (0.976) F | 0.043 [-0.050, 0.137] P | pass | e498870aab6a6998 |
| b07 | 0.25 | 5 | 10 | 0.9894 (0.982) F | 0.065 [-0.040, 0.171] F | pass | 68e48bb1a49488ad |
| b08 | 0.25 | 5 | 20 | 0.9870 (0.980) F | 0.061 [-0.044, 0.166] F | pass | 1bfc65967fe7dcde |

  "Other items": ST1-F, ST2-F, every seat's fills >= 100 and cap share < 0.5 (cap share 0 everywhere), shortfall < 0.20; integrity CONS, MK4, CAP, INF-PX, PAR passes in every run.
- **Expectations stated in advance:** ST3-F improves against the paired p = 1 baselines: yes (0.938-0.945 to 0.978-0.981 at qty 10; 0.973-0.976 to 0.985-0.989 at qty 5), but no point reaches 0.99 pooled; the per-seed minimum (>= 0.95) holds at every path-B point. ANCHOR-F worsens as participation falls at qty 5: yes (b03, b07, b08 fail).
- **Also seen:** the p = 1 baselines on 601-700 have ANCHOR-F d of -0.008 to 0.034, against 0.049-0.059 for the same configs on 401-500 (step-3 g03, g04, g07, g08); the near-miss values there were not stable across seed blocks.
- **Reading, per condition 3 (user, 2026-11-26):** path B was the last design attempt. Config F fails the Phase 3 population items: ST3-F at every point tried; no point meets ST3-F and ANCHOR-F together. No confirmation ran; seeds 701-999 unused. No further grid, design change or threshold change for Phase 3. How Phase 3 closes and how later phases use F is the user's decision.

### 2026-11-26 — User: Phase 3 attempt 1 runs anyway; parameters fixed by rule; ST3-F failure declared in advance
- **Decision (user, 2026-11-26):** run attempt 1 on seeds 50,100-50,299 (n = 200) although config F failed the exploration target, so that P1, P2, MK2, the config M regression and the other F items get their confirmatory test on reserved seeds.
- **Parameters, chosen by rule, not by value:** the first path-B grid point in the written order that meets every target item except ST3-F: b01 (max_participation 0.5, order_qty 10, inventory_cap 10,000, institutional limit_offset_ticks 10). Every informed seat in A, P-on, P-off and F uses it (entry 3.0, exit 1.0; P-off entry 10,000); lags 0 (A, P-on, P-off) and 0/5/20 (F). Maker, market, noise unchanged. Config M = `configs/phase2_one_maker.json` unchanged.
- **Declared before the run:** ST3-F is expected to FAIL (b01 on 601-700: pooled 0.9815). The gate will therefore read FAIL; the reading reports every item as found and states that the ST3-F failure was known in advance. No item's threshold, statistic or band is changed.
- **Deviation from the thresholds file:** the parameters are set in the committed configs, not as the `config.hpp` defaults (the defaults stay as they are; making p = 0.5 the default would end ADR-008's "default = unchanged behaviour"). Recorded in the thresholds revision note.
- **Expected hashes:** F = 9211aa76f603bd2d (file identical to `data/sim_results/phase3_gridB/b01/config.json`); A, P-on, P-off and M are recorded from the attempt's run_meta.json. Build: gcc-release from the clean commit that adds this entry.
- **Reading if attempt 1 is void** (CONS, MK4, CAP, INF-PX, PAR, ACT-OFF or ACT-A0): fix, record, rerun on 50,300-50,499 (`--attempt 1r`). Any other failure: reported as found; no attempt 2.

### 2026-11-26 — Phase 3 attempt 1 result (seeds 50,100-50,299, n = 200, 78bf195): GATE FAIL on ST3-F alone, as declared in advance
- **Hashes:** A 7b3e8165fe5d8e30, P-on 60c08d16e6a40092, P-off 5f58017f9d84e758, F 9211aa76f603bd2d (as expected), M 6f0202a184f839bc; every run at 78bf195, not dirty. Report: `data/sim_results/phase3_attempt1/gate_report.md`.
- **Integrity:** CONS, MK4 (every config), CAP, INF-PX (A, P-on, P-off, F), PAR, ACT-A0, ACT-OFF pass. Not void.
- **Gated items:** P1 maker pnl_fund in A -170,694 [-208,180, -135,827] PASS (ACT-A 2,544 informed fills per seed). P2 mean d -1.837 [-1.906, -1.769] PASS (mean |ref - V| 42.2 ticks on, 210.1 off). MK2-A -13.44, MK2-P -9.14, MK2-F -4.42 (upper ends far below 2.5) PASS. ST1-F 0.0075 [-0.0027, 0.0178] PASS; ST2-F 0.0021 [-0.0071, 0.0111] PASS; **ST3-F pooled 0.9812 (worst seed 50176: 0.9633) FAIL** (pooled bar); ANCHOR-F 0.054 [-0.007, 0.116] PASS. Config M regression: ST1-M, ST2-M, ST3-M (0.9999), ACT-M, MK1b-M, MK2-M (1.61), MK3-M (-0.039 [-0.108, 0.028]) PASS.
- **Reported, against expectations stated in advance:** E + H = pnl_fund_T in every seed; largest per-seed E / maker volume -4.81 <= -3 (entry) as expected; H mean -17,524 [-53,046, 15,197], about 0 as expected; informed fills inside entry: 0 as expected. I < 0 in A, P-on, F as expected (adverse selection). Lag ordering: lag 0 minus lag 5 = 1.99 [1.37, 2.60] > 0 and lag 0 minus lag 20 = 15.6 [13.3, 18.0] > 0, as expected; the lag-20 seat's pnl_fund is about 0 (-41,437 [-95,440, 16,803]). P-off ANCHOR d 0.650 [0.531, 0.762], near the +0.63 the sqrt(t) rationale predicts; P-on 0.581. corr(q_{t-1}, dref) in M 0.0042 [0.0029, 0.0055] (replicates Phase 2's positive value) and in F -0.0015 [-0.0034, 0.0005] (lower, as expected). Institutional shortfall 0.158 over 20 parents per seed.
- **Reading (pre-registered):** the gate fails, on ST3-F only, which was declared in advance. Every check of the spec's Phase 3 sanity text passes: the maker loses to an informed trader with no noise (P1), and |mid - V| is smaller with informed traders on (P2). P1 and P2 are for an informed trader at max_participation 0.5. No attempt 2.

### 2026-11-26 — Phase 3 exit review (advisor review 8); user exit decisions; DX-1..DX-3 written before they run
- **Exit review (advisor, Opus): CHANGES REQUIRED, 5 blocking**; no leak, accounting bug or UB found. The attempt numbers are internally consistent: A's informed fills are exactly floor(0.5 x 10) = 5 shares; S per share in A = 2.000 = half-spread; P-off |ref - V| 210 against a closed-form 205; P-off ANCHOR 0.650 against the sqrt(t) prediction 0.627. Record: `.10x/reviews/phase-3-advisor-reviews.md` section 8.
- **Gate outcome, stated plainly:** GATE FAIL on ST3-F (pooled 0.9812 < 0.99). Every check of the spec's Phase 3 sanity text passes (P1, P2). Declaring the ST3-F failure in advance does not convert it.
- **Not anchored with one informed seat:** P-on's ANCHOR d is 0.581 [0.441, 0.723], close to P-off's 0.650 and the unanchored 0.63. P2 is a fivefold cut in the level of |ref - V| (42 against 210 ticks), not anchoring. In P-on the informed seat is at its 10,000 cap in 15.1% of steps. The spec 8 risk "price detaches" is answered only in F (three seats), only to 10,000 steps, and by aggregate cap capacity, not by the exit rule (C10). Spec 8 row updated. The cap mechanism is a hypothesis until DX-1 reports.
- **User decisions (2026-11-26):** (1) Phase 3 exits with the failed gate item, reported as found; the walkthrough leads with the FAIL. (2) Config F at b01 (`configs/phase3_f.json`) is the informed and institutional population Phase 4a builds on, with its limitations listed; longer runs re-check anchoring. ADR-008 Accepted.
- **Statements the record lacked:** (a) the attempt-1 rule "first path-B point meeting every item except ST3-F" was written after the path-B grid was seen; it selects the first grid point, so it adds no selection beyond knowing b01 passed the other items. (b) b01's 701-900 confirmation never ran, so attempt 1 is b01's only out-of-sample test; ANCHOR-F moved from 0.017 (601-700, selected) to 0.054, consistent with selection plus block-to-block variation (the p = 1 baselines moved 0.05 to 0.00 between blocks). (c) P1 and P2 were blind: explore mode cannot read A, P-on or P-off; ANCHOR-F, ST1-F and ST2-F at b01 were seen once on 601-700, so their attempt values are confirmations. (d) The move from n = 100 to n = 200 was motivated after seeing ANCHOR-F near-misses on exploration seeds; the bar is unchanged.
- **Diagnostics, report-only, no gate role, none feeds a Phase 4a parameter (Phase 3 is frozen). Expectations stated now:**
  - **DX-1 (attempt P-on data, 50,100-50,299):** per seed, whether the informed seat reached its cap in steps 1,001-10,000, and its cap share in window A (1,001-4,000) and window B (7,001-10,000). ANCHOR d mean and CI for never-capped and capped seeds separately; mean |ref - V| on steps at the cap against steps not at it. Expected: never-capped seeds have a CI upper end <= 0.15; capped seeds carry the 0.58. If never-capped seeds also show d near 0.5: escalate to the advisor (p = 0.5 / qty 10 cannot track V even below the cap).
  - **DX-2 (exploration data, b01 on 601-700, `data/sim_results/phase3_gridB/b01/F`):** D1 as before, plus, for each one-sided step, which flow last took the emptied side in that step (noise market order, institutional child, informed seat; from trades.csv's incoming agent; the noise account is agent 0). Expected: informed-take share lower than the 0.81-0.96 before ADR-008; stressed one-sided rate above quiet.
  - **DX-3 (attempt F data):** mean |ref - V| over steps 1,001-10,000 with CI, split by regime (quiet / stressed). Descriptive.

### 2026-11-26 — DX-1..DX-3 results (code in this commit; outputs `data/sim_results/phase3_dx/`)
- **DX-1 (P-on, attempt seeds):** 102 of 200 seeds reach the informed cap in steps 1,001-10,000; their ANCHOR d is 0.955 [0.729, 1.190], cap share 0.09 in window A and 0.52 in window B. The 98 never-capped seeds have d = 0.192 [0.062, 0.325]. **Expectation (CI upper end <= 0.15) NOT met;** the escalation condition (d near 0.5) did not fire. Mean |ref - V| is 168.7 ticks on steps at the cap and 19.6 off it. Reading: the cap carries most of P-on's detachment, but one seat at p = 0.5 / order_qty 10 does not fully anchor the price even below its cap. Caveat: "never capped" is selected on the path (seeds whose V wandered less), so the split is descriptive, not causal.
- **DX-2 (b01, seeds 601-700):** one-sided rate 0.0140 quiet, 0.0633 stressed (stressed above quiet, as expected). An informed seat took the emptied side in 67.8% of one-sided steps (down from 81-96% before ADR-008, as expected), but **the last taker was never informed** (0 of 16,679): noise market orders 88.2%, institutional children 11.8%. ADR-008's per-seat bound holds in the data; the informed seats thin a side, and noise or institutional flow empties it. This confirms ADR-008's "ST3-F then mostly tests noise and institutional flow". Correction (final review, 2026-11-26): the zero (0 of 16,679) is true by construction under ADR-008 (an informed IOC at p < 1 takes floor(p x D) < D, makers act before arrivals, informed and institutional traders never cancel), so it is ADR-008's per-seat guarantee checked in the data, not a finding about cause and not support for "ST3-F then mostly tests noise and institutional flow". Informed seats took from the emptied side in 67.8% of one-sided steps, so they thin the side and noise (88%) or institutional (12%) flow takes the last share; DX-2 does not apportion the one-sided steps by cause. The two-sided share falls with informed seats (M 0.9999 with none, P-on 0.9961 with one, F 0.9812 with three), which suggests most of the gap comes with informed flow. ST3-F's cause is not established.
- **DX-3 (F, attempt seeds):** mean |ref - V| 6.71 [6.59, 6.84] ticks in quiet steps, 33.75 [32.67, 34.86] in stressed steps, 9.37 [9.11, 9.65] overall. With entry 3, the mispricing a lag-5 seat sees (V moves about 4.5 ticks in 5 quiet steps) is small next to the level, which explains why lag 5 earns 86% of lag 0's per-share profit, and the maker's -4.4 ticks per share in F. Correction (final review): "is consistent with", not "explains"; the arithmetic is not computed.
- **Also (exit-review item 4):** `config.hpp` comment now says the informed and institutional defaults are not a tested population and points to `configs/phase3_f.json`.

### 2026-11-26 — Phase 4a start (branch `phase-4a` off master 3120adb)
- **ADR-009 drafted** (competing fixed-spread makers, tuned field, markout). Advisor pre-phase review (Opus 5.5): CHANGES REQUIRED, 6 blocking, 10 non-blocking, all applied in revision 2; record `.10x/reviews/phase-4a-advisor-reviews.md`. Main changes: the markout gate is at h = 0 (V is a martingale with drift 0, so the post-fill move against V has mean 0 and h > 0 adds only variance; h > 0 becomes a look-ahead check); the field is tuned on the edge E (pnl_fund_T = E + H, E[H] = 0), computed by a runner-side EdgeAccumulator; the N = 2 matrix is dropped from 4a.
- **User decisions:** (1) spec 4.11 `--seats` dropped; configs come from one tested Python generator. (2) ADR-006 note approved: field tuned at eta = 0 (minimum-epsilon symmetric width, N = 4, population F); focal baseline re-tuned on u once 4c fixes lambda, from the 4a data; later exploration on 1,000-49,999.
- **Seeds allocated** (ADR-009 s7): tuning 701-900; exploration 501-600; plumbing 901-999; gate attempt 1 reserved 50,300-50,499 (void rerun 50,500-50,699).

### 2026-11-26 — Phase 4a T1-T3 (drivers), before any run
- **T1/T2 (C++):** runner `EdgeAccumulator` + `FanOutSink`; `summary.csv` in both log modes with `edge_fund,inventory_fund` last; many-seats and queue-front engine tests (bands and minimum counts written before first run: priority n_min 1,500, 0.5 +/- 0.0516; fills n_min 1,000, 0.5 +/- 0.0632). Queue tests identify owners through `RestingOrder::agent`. Fill test qualifies a step with exactly one trade at a level still holding both makers' orders (driver's reading of ADR-009 s9). Mutants: maker shuffle disabled -> both queue tests fail; edge at V_{t-1}, H with q_t, resting sign flipped, fan-out dropping a sink -> caught.
- **T3 (Python):** `phase4a_configs` (canonical text = runner `dump(2)` + newline, reproduces `configs/phase3_f.json` byte for byte), `phase4a_metrics`, `phase4a_roles`, `phase4a_tune`. Role-based code reproduces the Phase 3 attempt F values (ANCHOR 0.0538, ST3 0.9812, INF-PX 0, MK2-F -4.42). 10 mutants: 9 caught; the survivor (reserved-range refusal masked by the per-use range) now has its own test.
- **Implementation readings, recorded:** (a) in summary mode the ACCT tolerance term `|q_T V_T|` is `final_pnl_fund - final_cash`, exact since `pnl_fund = cash + inventory * fundamental`; (b) "any best response to w*" includes every exact maximiser; (c) a deviation whose CI is unevaluable does not count as rejecting in the not-rejected set (reported with a count); (d) the 14 x 14 extension is a full rerun of 196 cells.

### 2026-11-26 — Phase 4a timing (plumbing seeds 901-999), before the tuning matrix
- Release runner built from the clean tree at 7d3175b (run_meta git_commit without -dirty). Machine: 16 logical CPUs.
- 0.0455 s per seed-run single-process (99 seeds x 1 cell). Projection of the whole tuning workload at n = 200 (11 x 11 matrix 24,200 seed-runs; possible full 14 x 14 extension 39,200; N = 1 2,200; total 65,600): 0.83 h at 1 process, 0.13 h at 8, about 0.1 h at 16 (14 concurrent cells). Below 6 h at every count: **the ADR-009 s7 fallback does not fire; tuning uses seeds 701-900, n = 200, at 16 processes.**
- Plumbing: the harness's run and analyze path ran end to end against the real runner on a 2 x 2 sub-grid, seeds 901-905 (Python API; the CLI refuses 901-999 for the matrix by design). Numbers meaningless (n = 5), not used.

### 2026-11-26 — Phase 4a tuning result (seeds 701-900, n = 200), recorded before any exploration or reserved run
- Runs: 11 x 11 matrix (24,200 seed-runs, 2m41s at 16 processes) and N = 1 (2,200). Runner at 7d3175b, no -dirty. 0 refused or failed runs; MK4 and summary ACCT passed on every run. Edge rule did not fire (w* = 16, best response to w* = 10); no extension. Report: `.10x/sanity/phase-4a-tuning-report.md`.
- **w* = 16** (ADR-009 s4 rule: argmin g). g(16) = 27,914 (best response 10); next g(12) = 28,474 (best response 20); g(20) = 43,038 (best response 16).
- **No symmetric pure equilibrium on the grid:** the not-rejected set is empty (Bonferroni, k = 10). Best responses: 20 against every field w <= 12; 10 against 16; 16 against 20. This is the undercut-then-retreat pattern of an Edgeworth cycle; w* is the minimum-epsilon profile, as ADR-009 s4 allowed for ("g(w*) > 0 is a possible, honest outcome").
- ebar(16, 16) = -1,398 [-3,781, 842]; mean pnl_fund at (16, 16) = -8,989 [-23,389, 5,126]: the equilibrium field roughly breaks even, CI covering 0.
- **Collusive benchmark = 20 and the best single width (N = 1) = 20 are both at the grid's top edge**, so both are censored by the grid (the diagonal and the N = 1 profile still rise at 20). The edge rule concerns only w* and its best responses, so it correctly did not fire; these two report-only numbers are stated as lower bounds.
- N = 1: edge per run rises monotonically with width, from -414,158 (w = 1) to +93,649 (w = 20); pnl_fund crosses 0 between w = 8 and 10.
- **Observation, sent to the advisor for review (advisor review 4, tuning result):** four makers at w = 1 lose about 1.2M each in edge (field total about 4.8M), against 414k for one maker at w = 1, about 12 times the total. Candidate mechanism (advisor review 1, N2): the three informed seats take at most 10 + 10 + 10 = 30 shares of a 40-share wall per step (`order_qty` = 10 caps each IOC), never clear it, and each maker centres on its rivals' best quotes, which at w = 1 are the other makers, so the centre is self-referential and the price decouples from V. Advisor review 4 confirmed it from the data: volume is about the same (99.5k vs 111k shares, seed 701) but the loss per share is about 9 times larger (-75 vs -8.4 ticks); in (1,1) all three informed seats end at the 10,000 cap. Corrected 2026-11-26 (the first wording said 20 + 10 + 5). Nothing here changes w*, which is fixed by the rule.
- Consequences, by the rules already fixed: field T = four makers at 16; TC rows w' in {1, 2, 3, 4, 5, 6, 8, 10, 12, 20} (k = 10); F1* = one maker at 16; 4b's focal eta = 0 baseline is 10 (the best response to the field).

### 2026-11-26 — Advisor review 4 (tuning result): no bug; TUNE-CONF failure predicted before any reserved run
- No bug. Seat mapping, edge sign and harness columns were checked against code and raw runs; the edge identity was checked by hand on m_1_1 seed 701. The rule was applied correctly: w* = 16, edge rule scope {16, 10}, empty not-rejected set at level 0.995.
- **Predicted, before exploration and before 50,300-50,499: TUNE-CONF will FAIL.** In-sample paired CIs for three deviations from 16 lie far above 0: (8,16) [18.0k, 23.1k], (10,16) [25.6k, 30.1k], (12,16) [25.4k, 29.9k], about 30 SE. The gate passes only if TUNE-CONF passes, so **the Phase 4a gate is predicted to FAIL on TUNE-CONF**. Expected out-of-sample g(w*) about 28k, best response in {10, 12}. Per the reading rules, 4b still uses w*, with the out-of-sample g(w*) beside it. Thresholds unchanged.
- **Near-ties within noise (report only):** g(16) = 27,914 [25.6k, 30.1k] against g(12) = 28,474 [23.2k, 34.6k]; best response to 16: 10 at 26,516 against 12 at 26,281. The fixed rule's choices (w* = 16, focal baseline 10) stand and are labelled as within noise.
- **Censoring:** the best response to every w <= 12 is 20, the grid edge, so those g values are lower bounds. The extension is not run: the rule did not fire, and running it after seeing the results would be a data-dependent fork.
- Columns w <= 4 sit in a regime where the informed seats are at the inventory cap, so those payoffs depend on `inventory_cap` = 10,000. This does not affect (16,16), where informed RMS inventory is about 1.7k.
- SEAT at w = 16 is powered: per-seed share SD about 0.005, Bonferroni-4 half-width about 0.001 at n = 200.
- For the 4b ADR: the fixed field is not an equilibrium (exploitable by about 28k per run against ebar(16,16) = -1.4k). 4b compares the adaptive maker with the focal best response (10), never with the w* field alone.
- Before exploration on 501-600: POP-T predictions are written down first, and any POP-T failure there goes to the user before the attempt.

### 2026-11-26 — User decision: attempt 1 runs with the TUNE-CONF failure declared in advance
- Asked after advisor review 4. The user chose: run exploration on 501-600, then attempt 1 on 50,300-50,499, as fixed in the thresholds. The gate is reported as FAIL on TUNE-CONF, predicted and declared before any reserved run (same handling as Phase 3's ST3-F). 4b uses w* = 16 and compares against the focal best response, 10.

### 2026-11-26 — POP-T predictions, written before exploration on 501-600 (advisor review 4, item 4)
Evidence used: tuning runs only, cell (16,16) on seeds 701-702 (advisor review 4). No exploration data exists yet.
- **ANCHOR-T: pass, medium confidence.** At +/-16 the makers sit behind the noise orders (mean offset 4) and do not set the centre. Price formation should look like F's (Phase 3 ANCHOR-F 0.054, bound +0.15). The (1,1)-type decoupling should not occur.
- **ST3-T: pass, medium confidence.** The thresholds file already states this expectation: the makers repost 40 shares a side every step. At 16 ticks an institutional child at offset 10 does not reach them.
- **ST1-T, ST2-T: pass, low confidence.** Four makers at 16 are not known to change stationarity; there is no direct evidence.
- **CAPSHARE-T: pass, high confidence.** Informed RMS inventory in (16,16) is about 1.7k against the 10,000 cap.
- Any POP-T failure in exploration goes to the user before attempt 1. It is declared in advance, and nothing is changed.

### 2026-11-26 — Advisor review 5 (gate module against thresholds): CHANGES REQUIRED, applied before any exploration
- Blocking: (1) replication must use exactly 501-600 (n = 100); (2) a test seed override must never let gate mode run on 1-999, or explore mode on 50,000-50,999. Both fixed with tests.
- **Dry run correction (orchestrator):** the first brief asked for a gate-mode dry run on plumbing seeds 901-905, reporting structure only. Thresholds line 17 gives plumbing no statistic, so it was narrowed: real output from 901-905 goes only through the input checks and integrity items. The gated statistics are exercised on synthetic worlds whose CSV headers and run_meta keys are tested equal to a real runner output.
- **Implementation readings, recorded before the run:**
  - (a) the WC-MARKOUT numerator is the runner's `edge_fund` (thresholds line 50: every E in a gate statistic is the runner's). Line 81's "Python E" wording is read as the same quantity; ACCT ties them within 1e-6 relative.
  - (b) ACCT also requires the runner's `inventory_fund` to equal the Python H. This follows from the listed ties, so it fires only on a logging bug.
  - (c) explore mode does not compute LOOK, because the 501-600 LOOK values are the replication sample (line 82 forbids markouts in exploration).
  - (d) an unevaluable replication CI keeps the item flagged and the verdict INCOMPLETE, which goes to the user.
  - (e) w* = 16 and the base grid are pinned as module constants before the run.
- **Disclosure:** before the narrowed brief reached it, the driver had already run `run_gate` and `run_explore` in memory on plumbing seeds 901-905 (10,000-step runs of every gate config). It printed only each item's status word and whether each estimate was a number, None or NaN. No value was read, reported or written to a file. The narrowed dry run that followed (input and integrity checks only) completed with 17 of 17 configs passing every integrity item and no input problems.
- Gate configs: 17 files in `configs/phase4a/` (T, H, H-r1..r3, F1, F1*, TC(w') for w' in {1,2,3,4,5,6,8,10,12,20}), written by `phase4a_configs` with w* = 16.
- OOS-G reports max(0, max over w' of the mean paired gain) together with its argmax; the argmax was added as a reporting item.

### 2026-11-26 — Exploration on 501-600 (T, H, three rotations), before attempt 1
- Runner at 874e772, no -dirty; 500 runs, 0 refused or failed. Every integrity item passes in all 5 configs (ACCT 100/100 each).
- POP-T on T:
  - ANCHOR-T PASS: -0.078 [-0.129, -0.024].
  - ST2-T PASS: 0.014 [0.001, 0.027].
  - ST3-T PASS: pooled 0.9993, worst seed 0.9981.
  - CAPSHARE-T PASS: 0 for every seat.
  - **ST1-T FAIL: d = ln(mean spread B / A) = -0.031 [-0.053, -0.010] against the band [-0.05, +0.05].** The estimate sits inside the band; the CI's lower end is 0.003 beyond it at n = 100.
- The prediction (ST1-T pass, low confidence) was wrong at n = 100. At n = 200 the half-width should shrink by about 1/sqrt(2), so the attempt-1 outcome of ST1-T is uncertain, not determined. Nothing is changed.
- Per the rule written before exploration, this POP-T failure goes to the user before attempt 1.
- **User decision:** run attempt 1 on 50,300-50,499 now. ST1-T is declared as at risk, next to the predicted TUNE-CONF failure. Nothing is changed.

### 2026-11-26 — Phase 4a attempt 1 (50,300-50,499): GATE FAIL on TUNE-CONF (predicted) and WC-MARKOUT; not void
- Runner at b3a5d95, no -dirty; 3,400 runs (17 configs x 200 seeds), all status running, 0 refused or halted. Gate CLI exit 1. Report: `data/sim_results/phase4a_attempt1/report/gate.md` and `.json` (gitignored); the result tables are copied into `.10x/sanity/phase-4a-attempt1-report.md`.
- **Integrity: all PASS** (CONS, BOOK, MK4, CAP, INF-PX, PAR, ACCT, CONS-T, LOOK on 8 seats; no flag, so no replication). Not void.
- **WC-FILLS PASS:** the width-1 maker gets about 8.9k-13.9k more fills and 75k-106k more shares per seed than widths 2, 4 and 8.
- **WC-MARKOUT FAIL (all three):** m_0(1) - m_0(w) = +6.26 [5.93, 6.59] (w = 2), +13.30 [12.19, 14.39] (w = 4), +9.27 [7.90, 10.59] (w = 8). Pooled m_0 per share by width is -3.70 / -9.95 / -17.00 / -12.96, so the narrowest maker has the *least* adverse per-share markout, the opposite of the winner's-curse hypothesis. The pre-stated explanation (ADR-009 s6), offered and not a pass, is the decomposition s(c_t - p) + s(V_t - c_t) by width:

  | Width | Spread part | Adverse part |
  |---|---|---|
  | 1 | +1.13 | -4.83 |
  | 2 | +2.15 | -12.10 |
  | 4 | +4.27 | -21.26 |
  | 8 | +8.23 | -21.19 |

  The spread part grows with the width, as built. The adverse part grows faster up to w = 4, then plateaus (w = 8: -21.19).
  - **Pre-stated mechanism (ADR-009 s6):** a lag-0 seat reaches a quote at c + w only if V - c >= w + 3, so wider fills are selected on larger mispricing.
  - The data bound it: |E[s(V - c)]| <= E|V - c|, so the mispricing at w = 4 and w = 8 fills averages at least 21 ticks, three times T's quiet level of 7.1.
  - "Fills at wider widths need earlier same-step arrivals to clear the inner levels (sweeps)" is a **hypothesis, unmeasured**. A single informed IOC of 10 shares cannot pass 30 inner maker shares.
  - The w = 8 plateau is unexplained. One hypothesis: the institutional share of fills rises with width, and its direction does not depend on V.
  - *Withdrawn (advisor review 6):* an earlier sentence said the width-1 maker's uninformed flow dilutes its adverse selection. Seed 50,300's counts point the other way: informed fills are 72% at w = 1, 61% at 2, 50% at 4 and 33% at 8. The small per-share adverse part at w = 1 is because an informed fill at the touch needs only about 4 ticks of mispricing.
  - Depth-dependent adverse selection: per share, the narrow quote is not the most picked-off. This is an explanation offered, not a pass. The per-share result is the pre-registered one. Post hoc, labelled as such: in totals the width-1 maker loses most (edge per seed about -395k at w = 1 against -8.3k at w = 8).
- **SEAT PASS:** every seat CI is inside [0.24, 0.26], within about +/-0.0012 of 0.25.
- **TUNE-CONF FAIL, as predicted:** w' = 8: +20,477 [17,835, 23,027]; 10: +28,038 [25,625, 30,207]; 12: +27,817 [25,524, 29,982]. Every other w' is negative, or about 0 at w' = 20. **Out-of-sample g(w*) = 28,038 at argmax 10**, against in-sample 27,914 at best response 10: it replicates.
- **POP-T: all PASS.**
  - ANCHOR-T: -0.010 [-0.043, 0.024].
  - **ST1-T: -0.006 [-0.020, 0.008].** The exploration failure at n = 100 did not recur.
  - ST2-T, ST3-T and CAPSHARE-T pass.
- **Reported:**
  - REF-V T against F1*: quiet -0.006 [-0.009, -0.003], stressed +0.050 [0.042, 0.059]. The prediction "d >= 0" holds stressed and is slightly wrong in quiet.
  - REF-V T against F1: quiet +0.070, stressed -0.294.
  - Levels:

    | Config | Quiet | Stressed |
    |---|---|---|
    | T | 7.14 | 25.55 |
    | F1 | 6.68 | 35.21 |
    | F1* | 7.18 | 24.24 |

    Phase 3's F was 6.71 / 33.75.
  - MK2 in T: about -0.8 to +0.9 ticks per share; T breaks even.
  - SEAT-EDGE in T: about -0.3 to -0.46 ticks per share, similar across seats.
- **Not-rejected set beside g (ADR-009 s10):** empty (tuning, in-sample, k = 10). Out of sample, the best response to 16 is 10 at 28,038 against 12 at 27,817: still a near-tie.
- **INF-DRIFT (reported):** informed inventory drift in T, ln(mean |q| in B / A), is +0.55 to +0.74 by seat. Post hoc, labelled: about the +0.63 that sqrt(t) diffusion gives for windows A and B, so informed inventory keeps growing through the run, and ANCHOR-T passes with it.
- **ADR-009 s8 expectations, evaluated:**
  - "T at least as large as F1* in |ref - V|" fails in quiet steps (-0.006 [-0.009, -0.003]) and holds in stressed (+0.050).
  - Against F1: quiet +0.070 holds; **stressed -0.294 fails**. Four makers at 16 keep the price closer to V under stress than one maker at 2.
- Spec sentence: "the tightest maker gets the most fills" passes; "and the worst post-trade markout" fails. This is a failure of a check in the spec's own sanity text. ADR-009 s6 said it might fail; it did not predict a failure, so it is not described as "predicted".
- Per the reading rules: no attempt 2. The attempt is not void, so **50,500-50,699 is released to later phases** (thresholds line 194): still inside the reserved range, no longer tied to 4a. TUNE-CONF fails, so 4b uses w* = 16 with the out-of-sample g(w*) beside it. Thresholds are unchanged.

### 2026-11-26 — Advisor exit review 6: CHANGES REQUIRED; REPRO was not run before the attempt
- **Process failure (orchestrator):** the REPRO check of thresholds line 87 (`configs/phase3_f.json`, seeds 1-10, byte-identical `market.csv`, `agents.csv` and `trades.csv` at 3120adb and at the attempt build) was required **before** attempt 1 and was not run. It is run now, **after** the attempt, and is disclosed as such. Any difference is explained here. Builds involved: tuning 7d3175b, exploration 874e772, attempt b3a5d95. No C++ changed between them, which the check confirms or refutes.
- **Post-hoc WC breakdown (report only, no gate role, no new seeds; attempt-1 H data). Expectations, written before computing:**
  - (a) By incoming counterparty: for every width, the informed per-share adverse part is larger in magnitude than the noise one. The informed share of fills falls with width and the institutional share rises.
  - (b) By regime at step t: wide-width fills concentrate in stressed steps. Within each regime the adverse part still grows with width from 1 to 4, so there is no Simpson reversal (medium confidence).
  - (c) Sweep indicator (the share of a width's fills that come after a same-step, same-side trade at a better price): it rises with width, is low at w = 1, and is above 0.5 at w = 4 and 8 (low confidence).
  - (d) The median |V_t - c_t| at fills rises with width.
  - (e) The informed cap share in H is about 0.

- **REPRO result (run after the attempt, disclosed):** `configs/phase3_f.json` (byte-identical at both commits), seeds 1-10, 10,000 steps, `--log full`. The runner built from a worktree at 3120adb and the runner at b3a5d95 (the attempt build) give **30 of 30 byte-identical** `market.csv`, `agents.csv` and `trades.csv`. `parents.csv` is also identical (10 of 10). `run_meta.json` differs only in `git_commit`. The 3120adb runner writes no `summary.csv` in full-log mode, as expected, since T1 added that. The engine at the attempt build matches Phase 3. No C++ under core/ changed between 7d3175b, 874e772 and b3a5d95, so the tuning, exploration and attempt builds share the engine.
- **Post-hoc WC breakdown, results** (`phase4a_posthoc`; report: `data/sim_results/phase4a_attempt1/posthoc/posthoc.md`, gitignored; report only), checked against the expectations above:
  - **(a) Mostly held.**
    - Informed share of fills by width: 0.72 (w = 1), 0.60 (2), 0.50 (4), 0.35 (8).
    - Institutional share: 0.011, 0.036, 0.15, 0.28.
    - The informed adverse part per share is larger in magnitude than the noise one at every width, **except lag-20 at w = 1**: +1.19 [1.00, 1.37]. At the touch the lag-20 seat trades on a stale signal and loses.
    - Institutional fills have an adverse part of about 0 or positive at every width. That supports the hypothesis that the w = 8 plateau comes from the institutional share rising.
    - Noise fills at deep widths also carry a large adverse part (-26 at w = 8). A deep fill is selected on mispricing whoever the counterparty is.
  - **(b) Held; no Simpson reversal.**
    - Share of fills in stressed steps: 0.10, 0.18, 0.32, 0.41.
    - Within each regime the adverse part grows from w = 1 to w = 4: quiet -3.5, -7.3, -10.4; stressed -14.3, -31.5, -43.3.
    - The regime mix explains part of the reversal: in quiet steps the total per share is -2.42 at w = 1 against -2.35 at w = 8, about equal. At w = 2 and 4 it is reversed within each regime too.
  - **(c) Held, with the same-account reading.** Same-step, same-account fills at a strictly better price come before a fill in 0.9% of w = 1 fills, 38% at w = 2, 67% at w = 4 and 81% at w = 8. **Sweeps are now measured, not only a hypothesis.** The same-side reading without the account condition is about 1 at w >= 2 by construction, because noise is one account.
  - **(d) Held.** Median |V_t - c_t| at fills: 6.3, 9.1, 13.6, 18.9 ticks. q90: 18.7, 36.5, 70.4, 83.2.
  - **(e) Held.** Informed cap share in H is 0.0008 or less for every seat.
  - **Reading (post hoc):** a deep quote fills mostly as the tail of a same-step sweep, in steps where the reference sits far from V (often stressed). So per share it is selected on mispricing, from noise and informed flow alike. The narrowest maker trades with everyone, including stale lag-20 flow, at small mispricings. That is why the winner's-curse prediction fails per share, while in totals the narrowest maker loses most.

### 2026-11-26 — Final review (Opus final-reviewer) of phase-4a against 3120adb: no blocking findings
- Reran: ctest 390/390 and pytest 517/517. The 17 configs regenerate byte-identical. No core/ or io/ change. Every walkthrough and handoff number matches the source reports.
- Six non-blocking findings, fixed after the attempt as guard and test fixes only:
  1. The tuning analysis now checks seeds (701-900), steps_requested 10,000, and each cell's config against the generator. Re-running the analysis gives byte-identical report_matrix and report_n1.
  2. The posthoc `run()` enforces its seed range.
  3. EdgeAccumulator's account-id and account-count asserts are now checks active in release builds, and `writeSummaryRows` refuses an inconsistent accumulator. A rerun of the REPRO seeds 1-3 is still byte-identical to b3a5d95.
  4. The queue-front fills test bands maker 2's share independently.
  5. A run_meta without a `log` key is an input problem.
  6. A stale handoff line is fixed.
- After the fixes: gcc, gcc-release and MSVC ctest 392/392; pytest 525; ruff clean. No recorded result changed.
- **CI fix after the final-review fixes:** clang-asan caught a heap-use-after-free in the new test #335. The test stored a `StepSnapshot` whose `trade_records` span pointed into a temporary vector. That is a test bug: `onStep` holds no reference across calls, and the span lifetime is documented in step_sink.hpp. The test is fixed; production code is unchanged.

### 2026-11-26 — User approved the Phase 4a merge
- After CI passed on 0b8bf78, the user approved merging phase-4a into master, with the gate failure (TUNE-CONF predicted; WC-MARKOUT opposite direction) recorded as found.
- Still open before 4b: the reserved-seed budget. 50,500-50,999 is left (500 seeds), while 4b needs 400 and 4c needs more. Extending it needs an ADR-006 note.

## Phase 4b

### 2026-11-26 — Reserved-seed budget and ADR-010 accepted
- **Budget:** the user approved the recommendation to add a second reserved block before any 4b design. ADR-006 note: 51,000-59,999, taken in order from 51,000. 50,500-50,999 stays reserved and unassigned.
- **ADR-010** (the competitive dealer in 4b) was accepted after three advisor reviews (record `.10x/reviews/phase-4b-advisor-reviews.md`). Its main decisions:
  - a public pre-arrival reference series in `BookView` and `market.csv`;
  - the placement shifted by the reservation offset, with ADR-001 rounding kept strictly;
  - no minimum rival size;
  - every parameter set by rule or measured in dealer-free arms;
  - the 4c floor grid chosen from shadow quotes;
  - arms D, D0, B10, B12 and D-off (inert informed seats);
  - the gated family INV-SKEW, INV-BASE and A-NULL (m = 3, one-sided at 0.05/3, A-NULL bound 0.5/f_max fixed in advance);
  - POP-D reported.
- **ADR-007:** a note settles its open items.
- **Public header changes approved by the orchestrator with ADR-010:**
  - `BookView::preArrivalReferences()` and a constructor overload;
  - `StepSnapshot::pre_arrival_ref`;
  - the `dealer/` headers and `agents/competitive_dealer.hpp`;
  - `CompetitiveDealerConfig`.
- **Next:** driver tasks, tests first. Then measurement on 1,000-1,199, distinctness on 1,200-1,299, power, the user's confirmation if n > 200, the thresholds file, predictions, REPRO, and the attempt.

### 2026-12-01 — Phase 4b implementation, tasks 1-5
- Commits:
  - b3505ac: the pre-arrival series. REPRO against faba345 was byte-identical on phase3_f, T and TC_10, seeds 1-10.
  - ea1c225: the estimators.
  - c2e241d: the QuoteBuilder.
  - ef07af7: the dealer, its config and JSON. The T hash is unchanged at 65acb9acbc16a694, and F at 9211aa76f603bd2d, matching decisions.md.
  - Task 5: the run_meta `dealers` export and `dealer_tools measure`.
- CI passed on every pushed commit.
- **ADR-010 s6 clarification:** the A-NULL statistic uses t + h <= T, and DL-ANULL-TIE compares on the dealer's own window, t + h <= T - 1. The tie test passes at 1e-9 relative on seeds 1-3.
- **Core dependency guard:** `agents/` may now include the `dealer/` headers. This is a guard change, not a public-header change, and the orchestrator accepted it.
- **Known test-name hazard:** a `;` in a Catch2 test name breaks MSVC test discovery.

### 2026-12-01 — Phase 4b tools complete; measurement starts
- Commits:
  - 04f37a0: the shadow tool, and the ADR-010 f_high rule clarified, with the plumbing disclosure.
  - 4e55268: the shared seeds.py, which makes the 4a guards also refuse 51,000-59,999; configs B10, B12 and B10-off; the measure, power and distinct modules.
- **Plumbing, disclosed:** a check on seed 1,900 at 300 steps, with fake parameters, ran the whole chain: configs, then shadow, then distinct, then runner D and D-off, then measure. It gave f_high = 2, and placement was not distinct at f = 8. This was a 300-step plumbing check with fake parameters and nothing was set from it.
  - **Added 2026-12-02 (final review, seed disclosure):** I checked this entry and every later text in decisions.md, the ADR-010 disclosure, the thresholds file, the walkthrough and the handoff. None of them quotes an a-statistic (A-NULL) value from this check; the only outputs recorded from it are f_high = 2 and placement not distinct at f = 8. So no a value from that check was recorded or used in the record; 300 steps with fake parameters; the A-NULL bound rule (0.5 / f_max) was fixed in ADR-010 before it, and the bound's value of 0.25 comes from f_high measured on 1,200-1,299. The record cannot show what was displayed on screen during the check, only what was written down.
- **Measurement, next:** `phase4b_measure run` on B10 and B10-off, seeds 1,000-1,199, 10,000 steps, `--log full`, at the gcc-release build of 4e55268. Then `analyze`. Only beta, sigma_prior, a_prior, gamma, the EWMA memory and the across-seed sd of the A-NULL statistic on B10-off are read.

### 2026-12-01 — Phase 4b measurement (ADR-010 s4), seeds 1,000-1,199
- Built at 6cc7143, with a clean tree. The runner was run on B10 and B10-off, then `dealer_tools measure` on each seed, 200 seeds per arm. No PnL file was read. No mean of the A-NULL statistic was computed.
- Measured parameters (params.json, verbatim):
  - beta_ticks: 6.514402596117337
  - gamma: 0.009962831558985233
  - sigma_prior_ticks: 3.1681709401025966
  - a_prior_ticks: 3.659115666175702
- Implied EWMA memory on B10 volume: 71.2 steps. Every estimator-consistency flag is ok on both arms.
- Across-seed sd of the A-NULL statistic on B10-off: 0.140574. This is the power input; the mean was not read.
- These parameters are now frozen for D, D0, D-off and the shadow tool. They are not changed after any result.

### 2026-12-01 — Phase 4b distinctness (ADR-010 s4), seeds 1,200-1,299; power (s6)
- Configs D, D0, D-off and dealer_params_template.json were generated from the measured parameters. B10, B12 and B10-off are byte-unchanged.
- Shadow run: B10 with focal seat 4, 100 seeds, 10,000 steps, 1,000,000 acts pooled. The estimator flags are ok.
- **f_high = 2**, and grid_not_fully_distinct is false. The rule was fixed before the run.
  - f = 4 failed on placement only: improve against join, at 0.088-0.091 (s = 1 and s = 4).
  - f = 8 failed on all three placement pairs, at 1.1-1.5%.
- The 4c grid is placement {improve, join, behind} x s {1, 4} x f {1, 2}. f_max = 2.
- **A-NULL bound: 0.5 / 2 = 0.25 ticks.**
- **Power:**
  - sd = 0.140574 (B10-off, 1,000-1,199); z_{1-0.05/3} = 2.128.
  - n_power = ceil((2.128 x 0.140574 / 0.125)^2) = 6, so n = max(200, 6) = **200**. No user confirmation is needed.
  - Expected half-width at n = 200: about 0.021 ticks, against a target of 0.125 or less.
- **Seed blocks:** attempt 1 is 51,000-51,199. The void rerun, only after a recorded fix, is 51,200-51,399.

### 2026-12-01 — Predictions (phase 4b)
These were written after the thresholds file (0c1ab93) and before REPRO and any run on 51,000. They are the orchestrator's predictions; none of them is a threshold.
- **INV-SKEW: PASS, large.**
  - With s = 1, kappa = gamma * sigma^2 * h is about 1 tick per lot (10 shares) when sigma is near its prior, since gamma = 1 / (sigma_prior^2 h).
  - So a 5-lot position moves both quotes by about 5 ticks.
  - Expected: D's mean_sq_inventory at most half of D0's.
- **INV-BASE: PASS, read as "confounded by lower volume".**
  - With join placement, D quotes at the best rival price. The rivals are the three makers at 16, so D is at the touch with them most of the time, while B10 at 10 sits alone inside the touch.
  - Expected: D's volume share well below B10's (point estimate) and limit_binding_share below 0.01.
- **A-NULL: low confidence. I lean towards FAIL (about 60%).**
  - ref(t) is the pre-arrival reference, so an aggressor's own book impact at step t is inside ref(t+h) - ref(t).
  - The fixed makers re-centre on the book reference, so that impact may persist with no information behind it. This is the mechanical inflation ADR-007 warned about.
  - The bound is 0.25 ticks. Expected raw D-off mean: somewhere in 0.1-1 tick.
  - The mean on B10-off was not read; only its sd (0.14) was.
- **Integrity:** all PASS, and LOOK not flagged.
- **Reported, not gated:**
  - D minus B10 in E: negative. D behaves much like a 16-wide seat with skew, and in 4a TC(10) beat the 16-wide T seat by about 28,000 in E.
  - D minus B12: also negative, but smaller.
  - Neither too-good trigger fires.
  - POP-D ANCHOR passes: D does not quote inside B10.

### 2026-12-01 — REPRO (phase 4b)
- PASS. Old build: faba345 (C:\eqb\repro-faba345). New build: da77e26, gcc-release, clean, not dirty.
- Configs phase3_f, T and TC_10, seeds 1-10, `--log full`.
- Byte-identical, 10 of 10 seeds per config: summary.csv, agents.csv, trades.csv and parents.csv.
- market.csv: every old column is byte-identical, plus the new last column `pre_arrival_ref`.
- run_meta.json: identical key by key, excluding git_commit; no `dealers` key.
- **Still open before the attempt:** the advisor review of phase4b_gate.py (da77e26).

### 2026-12-02 — Gate analysis review (advisor review 7) and the deviations it accepted
- **Review 7** (Opus 5.5) of phase4b_gate.py at cc06ab0: CHANGES REQUIRED, 2 blocking and 13 non-blocking items, all applied in python/ only. The core and apps are untouched, so REPRO at da77e26 still covers the simulation build.
  - B1: a missing or unreadable seed now fails MK4 and voids the attempt. Before, the analysis refused it, which could have hidden a crash as a rerunnable input error.
  - B2: the config bytes are pinned by SHA-256, which realises the B10-off hash check by transitivity. The bytes are as committed at 2f36d34:
    - D: 6fbb77e49f73a3cdd3e9fb267976e13e830c17ee6a7d75d9c32588c2f4941326
    - D0: efb16dc4667fe95a940702a6061b3d9b424f4674b4578faa45a199ceb30a42dc
    - D-off: 3a4dbb72e184c73255c44f5ad09f545528223287da05a5f2f464c575dc556136
    - B10 = TC_10: 431b781880e4966f97305f9d5030a7e46ac384e2727209825be0e2e4bcb8b249
    - B12 = TC_12: 6fb0cdc59bd5d25dc34e83d94c2cd11365206593d8b6ba0cf9f061d0855908fa
    - B10-off: 5f3bfae752a7b4c6e0ae134058d8c4f71bf0b30df93d4b60daed523e41b5bb99
- **Accepted deviations from the frozen thresholds file,** recorded before the attempt:
  - (a) **A-BIAS:** the dealer's final EWMA of `a` is not exported. Exporting it would change the `dealers` simulation output after REPRO. The row reports the raw mean after burn-in, weighted by `burnin_shares`, against the V-based adverse part. It is a reported row only.
  - (b) **Replicate mode** skips the cross-arm config checks, because only the flagged arms are run. Each arm's hash is still checked against the table, against the trigger report's hash, and its config against the committed bytes.
- **A void caused by missing seeds** reports the integrity items for the seeds present. The paired rows cannot be computed and are not reported.

### 2026-12-02 — Advisor review 8 (gate fixes) applied
- Review 8 (Opus 5.5) of 4ccbfd4 found B2 resolved. It found three more crash paths that refused instead of voiding: a halted dealer seat, a failed measure call, and an arm with no readable seed. It also asked for two hardening items: settings must equal REAL on a real block, and a malformed run_meta counts as damage. All five are fixed in python/ only, with tests that failed first; pytest 736 passed.
- The attempt build is gcc-release at the commit below. The core, apps and io are unchanged since da77e26, so REPRO covers it.

### 2026-12-02 — Phase 4b attempt 1 (51,000-51,199): result
- Build and analysis at 183fd6f. The REAL settings were used, and the run was made once. The first `run` call failed on a relative path before any seed ran; nothing was written. The report is `.10x/sanity/phase-4b-attempt1-report.md`.
- **Verdict: GATE FAIL, on A-NULL. Not void.**
  - Every integrity item passes in every arm. LOOK is not flagged (look_flags is empty).
  - **INV-SKEW: PASS.** D minus D0 = -198,208 shares^2; the one-sided upper bound is -173,890.
  - **INV-BASE: PASS, and it reads cleanly as consistent with Ho-Stoll.** D minus B10 = -271,428; the bound is -215,600. Neither confound applies: D's volume share (0.868) is above B10's (0.783), and D's limit_binding_share is 0.
  - **A-NULL: FAIL.** The D-off estimate is 2.240 ticks, with a one-sided upper bound of 2.273, against the 0.25 bound. Supporting figures:
    - floor_binding_share: 0.467 in D-off and 0.303 in D; f_high = 2;
    - achieved half-width 0.032 (0.021 expected; below 0.125, so adequately powered);
    - raw sign positive in 100% of seeds;
    - D's own raw statistic is 3.478, a ratio of 0.644.
- **Too-good trigger (a) fired.** D minus B10 = +71,340 in E [67,137, 75,549] and +78,212 in pnl_fund. Trigger (b) did not fire: the adverse part is -1.89 per share.
  - Advisor review 9: **CLEARED.** By code inspection there is no path from V or from the current step's arrivals into the dealer. ACCT ties out, and inventory_fund is about 0.
  - The mechanism, as read at the time, is a thin touch (small_rival_share 0.74; small_rival_share counts steps where either side's best rival level holds under 10 shares; that is weaker evidence than "the touch is set by noise orders", because it does not show who owns the level), plus the public order-flow shift (beta 6.51). Qualified in the 2026-12-02 final review: this is a reading consistent with the data, not a tested cause. Advisor review 9 cleared the trigger on code inspection, ACCT, LOOK and inventory_fund; the later replay is supporting evidence. D0 earns 113k in E at the same volume share, so the skew costs about 10.8k in E for the INV-SKEW reduction.
- **The Welch E row** (B10 against TC(10) in 4a: +4,464 [73, 8,855]) is read as a single chance exclusion, one of two 95% tests. The configs are SHA-identical and REPRO passed. The pnl_fund row is -88 [-38k, 38k].
- **No attempt 2.** 51,200-51,399 is released to later phases.

### 2026-12-02 — Post-hoc: why the predictions missed (written after the result)
- The predictions rested on a false premise: "D behaves like a 16-wide seat at the touch with the fixed makers".
- In fact the touch is often thin (small_rival_share 0.74; small_rival_share counts steps where either side's best rival level holds under 10 shares; that is weaker evidence than "the touch is set by noise orders", because it does not show who owns the level; the mean spread in 4a's T was about 11 ticks). So "join" puts D about 5.5 ticks from the mid, inside B10's 10.
- That explains both the higher volume share and the sign of D minus B10.
- The A-NULL size (2.24, against 0.1-1 predicted) is discussed under the B10-off check below.

### 2026-12-02 — Post-hoc analyses, expectations written before computing (advisor review 9, items 1-3)
These are labelled post hoc and reported only. Nothing frozen in 4b changes. They are input to the 4c header review.
- **(A) Where the +71k comes from.** Re-read of the reserved outputs only, with no rerun.
  - Paired D minus B10 difference in E, for every account, with 95% CIs, and the zero sum shown.
  - Expected:
    - the noise trader loses more in D than in B10, and is the main source;
    - the three 16-wide makers each earn less in D;
    - the informed seats' E changes little;
    - the focal seat's gain is mostly a per-share effect (E per share higher in D), and less a volume effect.
  - Also: the focal seat's E per share and shares per seed in D and B10, the volume and per-share split, and D's V-based markout per share by counterparty type. Expected: D is least adversely selected against noise and most against informed.
- **(B) Replay of the shift from public data:**
  - inputs: OFI over t-10..t-1 from trades.csv, sigma from the pre_arrival_ref EWMA (frozen prior and half-life), q at the end of t-1;
  - the replayed per-seed kappa and |shift| quantiles and sigma_mean must equal the dealers export within 1e-9 relative;
  - pass/fail, on plumbing seeds 1,900-1,999 and on the reserved D outputs (re-read only).
  - Expected: PASS.
- **(C) The B10-off A-NULL mean,** from the existing measurement outputs on 1,000-1,199 (only its sd was read before).
  - Expected: positive, about 1-2 ticks, below D-off's 2.24. That would mean most of the mechanical `a` is the field's persistent impact, and part is the dealer's own feedback.

### 2026-12-02 — Post-hoc results (phase4b_posthoc.py; reported only, nothing gated)
Read on 51,000-51,199 (D and B10, re-read only) and 1,000-1,199 (B10-off measurement); new runs on plumbing 1,900-1,909. 95% bootstrap CIs, seed 20261113.

**(A) Where the +71k comes from.** Most of my expectations were wrong.
- Paired D minus B10 in E, by account:

  | Account | D minus B10 in E | 95% CI |
  |---|---|---|
  | noise | +6.7k | [4.96k, 8.44k] |
  | informed lag0 | -7.3k | [-9.2k, -5.4k] |
  | informed lag5 | -32.3k | [-34.5k, -30.2k] |
  | informed lag20 | -46.2k | [-48.1k, -44.4k] |
  | institutional | -1.1k | [-1.6k, -0.7k] |
  | focal | +71.3k | [67.1k, 75.5k] |
  | 16-wide makers, each | +2.6k to +3.2k | |

  The sum over accounts is 6e-11.
- The prediction (noise as the source, informed little changed, makers worse) was wrong on all three:
  - the gain comes from the lagged informed seats, lag20 and lag5;
  - noise loses less in D;
  - the other makers gain.
- **The focal seat:**
  - shares per seed: 40,838 in D against 19,911 in B10;
  - E per share: 2.50 in D against 1.55 in B10;
  - split of the gain: volume part +32.4k [28.6k, 36.4k], per-share part +38.9k [30.8k, 46.9k]. Per-share is the larger, as expected, but the CIs overlap.
- **D's V-based m0 per share, by counterparty:**

  | Counterparty | D's m0 per share | B10's m0 per share |
  |---|---|---|
  | noise | +6.14 | +10.09 |
  | lag0 | -9.70 | -17.99 |
  | lag5 | -5.48 | -14.13 |
  | lag20 | +7.97 | +12.32 |
  | institutional | +6.33 | +10.81 |

  - D's spread part is 4.4 per share pooled (2.502 total minus -1.893 adverse; about 4.6 for every class except lag20, which is 3.57), against B10's 10.0.
  - As expected, D is most adversely selected by informed flow (lag0 and lag5).
  - D trades about 3x more with lag20, whose information is stale, and earns +8 per share on it.
  - Reading: lag20 trades on a V from 20 steps ago, which the order flow of lag0 and lag5 has already moved through. The OFI shift leans D's quote with that flow, so D takes the other side of stale informed orders at a profit. This is consistent with the data, not a proven cause.

**(B) Replay of the shift from public data: PASS** (on per-seed summaries only; supporting evidence that ran after review 9 had cleared the trigger on code inspection, ACCT, LOOK and inventory_fund).
- 200 of 200 reserved D seeds; max relative error 8.5e-15.
- 10 of 10 plumbing seeds (1,900-1,909); max 3.7e-15.
- Tolerance 1e-9; the comparison is on per-seed summaries (steps_acted, sigma_mean, kappa and |shift| q05/q50/q95), not on each step's shift; steps_acted matched exactly. Kappa, the |shift| quantiles and sigma_mean are reproduced from the logs: OFI from trades.csv, sigma from pre_arrival_ref, q from agents.csv.

**(C) B10-off A-NULL mean: +1.434 [1.415, 1.453] ticks** (sd 0.141, range 1.11-1.81). As expected: positive, in 1-2, and below D-off's 2.240.
- So about 64% of D-off's mechanical `a` is already in a dealer-free field.
- The remaining 0.81 ticks are the difference between D-off (seeds 51,000-51,199) and B10-off (seeds 1,000-1,199): an unpaired difference across seed blocks, with no interval, so indicative only. Reading it as the dealer's own presence or feedback is an interpretation, not isolated.

### 2026-12-02 — Final review (Opus final-reviewer) of phase-4b: no blocking findings
- Reviewed at 2355606 (the commit with the exit documents). CI run 46823434274 is green on it. The final review recorded gcc 504/504 and pytest 764 (after the post-hoc module; the earlier 736 in the docs was the count after review 8). No exact commit count or later HEAD is recorded in the exit documents; see git log.
- **Findings and dispositions (7 non-blocking):**
  1. Stale branch state in status, handoff and walkthrough (commit count and HEAD, "exit documents not yet committed", "CI on final HEAD not recorded"). Docs fixed.
  2. The replay was overstated. It compared per-seed summaries (steps_acted, sigma_mean, kappa and |shift| q05/q50/q95), not each step's shift; and the trigger was cleared by advisor review 9 on code inspection, ACCT, LOOK and inventory_fund, with the replay running afterwards as supporting evidence. "Not a leak" became "consistent with the data, not a proven cause". Docs fixed.
  3. "0.81 ticks attributable to the dealer" is an unpaired difference across seed blocks (D-off on 51,000-51,199 against B10-off on 1,000-1,199) with no interval, so indicative only; small_rival_share is weaker evidence than "the touch is set by noise orders". Docs fixed.
  4. The `dealer/` core dependency guard is being tightened to the `agents/` allowlist and token rules. Being done by another agent now (code, not part of this docs edit).
  5. The seed guards no longer accept 51,200-51,399 (released, not reserved for any attempt). Being done by another agent now.
  6. Seed disclosure for the 300-step plumbing check on seed 1,900: a dated line added to the 2026-12-01 "tools complete" entry. No a value from that check appears in the record.
  7. An engine test that a competitive_dealer seat is a maker and is reshuffled every step (CLAUDE.md rule 4). Being done by another agent now.
- Items 4, 5 and 7 change code and tests only; none changes a frozen parameter, threshold, statistic or result of the attempt.

## Phase 4c

### 2026-12-17 — User: the 4c floor axis is f in {0, 1} (option E), decided before any 4c design or run
- **Basis: A-NULL alone,** the check ADR-007 made for this case (4b attempt 1: D-off a = 2.240 ticks, upper bound 2.273, against 0.25; post-hoc C: B10-off 1.434 [1.415, 1.453]). ADR-007's premise that a is near 0 with no information is false in this market. D's payoff in 4b (E +71k against B10) is not part of the basis; this decision comes after it was seen and is recorded as such.
- **Why the floor axis had to change:** in D, a was 3.48 ticks, while D's V-based adverse part was about 1.89 per share. So the check-6 benchmark (2a against V, plus one tick) is about 4.8 ticks, and a binding floor forces a quoted spread of about 7 ticks at f = 1 and about 14 at f = 2. With f in {1, 2}, checks 5 (spread falls toward 2a) and 6 (collusion) are biased by construction toward "no competitive limit" and "collusion". These are 4b single-dealer figures; 4c sizes will differ, the direction should not.
- **Options laid out by the orchestrator:**
  - A: keep f in {1, 2} and relabel the floor as an h-step price-impact floor (checks 5 and 6 stay biased, stated in advance);
  - B: floor on max(0, a - a0) with a0 from B10-off (leaves the 0.81-tick residual, a0 is from a different population, and it moves toward passing check 6);
  - C: a longer markout horizon (re-measures beta, the a prior and f_high; helps only if impact decays, which the B10-off measurement does not suggest);
  - D: fix f = 1 and drop the axis (6 strategies; checks 5 and 6 biased as in A);
  - **E (recommended, chosen): f in {0, 1}.**
- **What changes:**
  - The 4c grid is placement {improve, join, behind} x s {1, 4} x f {0, 1} = 12 strategies.
  - f = 0 gives w = max(0 * a, 0.5) = 0.5 ticks, the no-cross half-width only. f = 1 is ADR-007's model as frozen in 4b.
  - The learner, not the orchestrator, finds whether the floor pays. Nothing numeric is set from 4b's payoff.
  - f_high = 2 stays recorded as 4b's measured value; it is not in the 4c grid.
  - The shadow tool gains the candidate f = 0 (`CompetitiveDealerConfig::floor_multiplier` already accepts [0, 100]; no core or public-header change is needed for f = 0).
- **What does not change:** the frozen parameters (beta_ticks, gamma, sigma_prior_ticks, a_prior_ticks), h, W, the a estimator and its memory, default markup, the inventory limit, the floor formula w = max(f * a, 0.5), the skew values s in {1, 4}, and the V-based 2a benchmark of checks 5 and 6.
- **Distinctness of the new grid, rule stated before the run:** ADR-010 s4's rule (two strategies are distinct if their bid or ask differs in at least 10% of the focal seat's acts at some q in {-5, 0, +5} lots), on all 12 strategies: every pair differing only in f (0 against 1), and every pair differing only in placement or only in s at f = 0 and at f = 1, must be distinct. Shadow run on B10, focal seat 4, 100 fresh pool seeds 1,400-1,499 (1,300-1,399 stays held for 4b's LOOK replication), 10,000 steps, the frozen parameters. If a pair fails, the grid is flagged "not fully distinct" and the user decides; nothing is changed to make it pass.
- **A-NULL is not re-run.** Its question is answered. With f in {0, 1} the floor's mechanical content is a choice available to the learner, not a hidden constant.
- **Next:** ADR-011 (Phase 4c) records this, amends the grid in ADR-007 and ADR-010 s4, and goes to the advisor with the 4c headers.

### 2026-12-17 — User: ADR-011 decisions U1-U3 (before any 4c run)
- **U1: lambda = 0, so eta = 0.** The learner maximises PnL; the baseline's tuning objective and Phase 6's headline are the same quantity. Frozen mixes are also scored at eta(lambda = gamma / quote_qty) = 63.4 on the evaluation seeds, reported only. Carry-forward (ii) is therefore a no-op: the focal baseline stays 4b's eta = 0 best response. This recommendation was framed after 4b's numbers were seen (D0 minus D: 10,771 in E against 180,480 shares^2, an s = 0 to s = 1 margin that is off the 4c grid), and is recorded as such.
- **U2: four learning runs:** the fixed-field run (4b's D layout, one learner at seat 4), then all-learners N = 4, 2, 1. E is fixed from the plumbing timing before any learning run.
- **U3: the payoff estimator is chosen by the pilot rule of ADR-011 s2:** per learner and pair (k, k'), the across-seed sd of within-seed differences u(k) - u(k') under pnl_fund_T and under the edge, no means computed; the smaller median sd wins, recorded before learning. Both are reported with every result. (The phrase "the smaller median sd wins" is replaced by the 2026-12-22 entry below.)

### 2026-12-22 — User: U3 wording of ADR-011 s2 approved (before any 4c run)
- **U3, final wording.** The user approved ADR-011 s2 (closes advisor review 3, item B3). The rule, verbatim: "The statistic is the median, over every (pilot, learner, pair) of population F's four pilots, of log(sd_Edge / sd_PnlFund). If it is below 0, Edge is used for every learning run of the population; otherwise PnlFund (ADR-005 as written; a tie goes to it)." It replaces "the smaller median sd wins" in the 2026-12-17 entry, which could disagree with it. No pilot, distinctness or learning run had been made when this was decided.
- **Codebase review:** the user chose the 4-part Codex code review, to run after midnight local time (2026-12-23), at the user's request.

### 2026-12-22 — Checks 3 and 3b: asymmetric bounds (ADR-011 s7 amended, advisor review 5; before any 4c run)
- Upper bounds are one-sided at the item's level without Bonferroni; lower bounds keep Bonferroni over the 12 x N pairs. Reason: the largest individual upper bound is already valid for max_k E[d_k], and any one lower bound can trigger "against". Student-t (df = n - 1), with the percentile bootstrap at the same upper level also required for "supports".
- The thresholds were drafted before any distinctness, pilot, timing or learning run (`.10x/sanity/phase-4c-thresholds-DRAFT.md`). delta = 5,000 is proposed in it and is not yet confirmed by the user.

### 2026-12-22 — User: other work proceeds before the Codex review
- The user asked for other work to go ahead instead of waiting for midnight. The learner core, the seed manifest with the shadow grid, and the 4c configs with the pilot aggregator start in worktrees. The Codex review covers the code as of f3dcb3f; its findings are checked against the merged code.

### 2026-12-23 — Codex codebase review: outcome; learner core, seed manifest and runner modes merged
- The review (four parts, 89 findings, 57 to fix) and its triage are in `.10x/reviews/phase-4c-codex-codebase-review.md`. No finding affects a recorded result. The C++ fixes are merged; the stricter `dealer_tools measure` reproduces all 1,000 recorded 4b lines exactly.
- Guard exception (orchestrator): `std::mt19937_64` is allowed in `equilibrium/rng.hpp` only, because `equilibrium::Rng` is built on it (ADR-004).
- Runner conventions: a reproduce failure exits 2, a halted run exits 3, and non-zero integrity counts exit 0 with a warning, so the analysis must refuse them from the files.

### 2026-12-23 — Phase 4c: lambda, L and the expected config hashes (before any 4c run)
- **lambda = 0, eta = 0** in every learning run (U1).
- **Learning seeds, one per run, never repeated with another L:** fixed field L = 1, N = 4 L = 2, N = 2 L = 3, N = 1 L = 4. Counting numbers, chosen without any run.
- **Config hashes for pilot_select** (configs/phase4c, 10,000 steps): FF f3a40d3b36b5422d, N4 418523022f0c6bdc, N2 7af9bc957db16c18, N1 682ac3b1c3faabc9. Learning seats: FF 4; N4 4,5,6,7; N2 4,5; N1 4.
- **Next run:** distinctness by the rule of 2026-12-17 (B10, focal seat 4, seeds 1,400-1,499, 10,000 steps, floors 0,1, dealer parameters of configs/phase4b/D.json seat 4). A failing pair goes to the user.
- The pilot waits for the user's decision on delta.

### 2026-12-23 — Phase 4c distinctness (ADR-011 s1), seeds 1,400-1,499: every required pair distinct
- Run as stated in the entry above, on the build at 9c88ead (gcc-release): 100 seeds, 1,000,000 acts pooled. Config hash 244d9613af5306e2.
- **grid_not_fully_distinct = false.** No required pair fails, no pair among the 12 strategies is a behavioural duplicate, and the estimator flags are ok. The 4c grid stands as decided on 2026-12-17.
- Output: `data/sim_results/phase4c_distinct/` (gitignored).

### 2026-12-23 — Defect found in the 4c rehearsal: the dealer's volatility estimate feeds on its own quotes (open, awaits the user)
- **Found by** the evaluation rehearsal on synthetic mixes (seeds 1,600-1,603), before any pilot, learning or reserved-seed run: DL-FLOOR failed at N = 1 through `builder_violations`.
- **Mechanism:** sigma is an EWMA of squared changes of the public pre-arrival mid, which contains the dealers' quotes, and kappa goes as sigma^2. ADR-010 names this as known feedback. Without fixed-spread makers it has no bound: the price can run from 10,000 to 1e7-1e9 ticks.
- **What was read:** `builder_violations`, `floor_violations`, `sigma_mean`, `fallback_share`, |reference - fundamental|, and the step at which that gap first passed 1,000. No payoff was read.
- **Everything tried:** all dealers playing one strategy, 6 placement x f combinations, 10,000 steps. First s = 1 and 4 on seeds 1,600-1,603, then the table below on 1,600-1,619 (the cells share these 20 seeds, so they are not independent). Levers: s = 2 (off the 4c grid), and `sigma_half_life_steps` = 1e6. No other lever or value was tried.
- Runs with a quote outside [1, 1e9], a lower bound on divergence, half-life 100, of 120 per cell:

| Population | s = 1 | s = 2 | s = 4 |
|---|---|---|---|
| N = 1 | 4 | 32 | 99 |
| N = 2 | 2 | 8 | 68 |
| N = 4 | 0 | 0 | 5 |
| Fixed field (read from sigma_mean > 20) | 0 | 0 | 0 |

- With half-life 1e6: 0 such runs in 1,080 (N = 1, 2, 4), and max |reference - fundamental| 188 ticks over the 360 runs at s = 4 with full logs. This is 20 seeds and same-strategy profiles only.
- **4b is not affected:** over the 200 runs of each arm of attempt 1, max |reference - fundamental| is 181 (D) and 180 (D0). D-off reaches 1,763, as expected with informed trading off: the dealer-free B10-off reaches 1,551.
- **Second gap:** learn, pilot and deviations do not record builder violations, so learners would have trained on such runs unnoticed.
- **Advisor review 6:** set the half-life to 1e6 for every dealer in all four populations, make divergence visible in every mode, and pass a stability test stated in advance before the pilot. This changes the dealer model (spec 4.7, ADR-007, ADR-010 s4, ADR-011 s1), so the user decides. The pilot and the learning runs wait.

### 2026-12-23 — User: the 4c dealer's volatility half-life is 1,000,000 steps; delta = 5,000
- **Question 1:** "Do you approve raising the volatility half-life from 100 to 1,000,000 steps for every dealer in all four Phase 4c populations?" **Question 2:** "Do you approve `delta` = 5,000 tick-shares per run as the 'approximate equilibrium' tolerance for all populations?" **Answer to both:** "go ahead".
- Both were set before any pilot or learning run, and before any payoff of a 4c population was seen.
- **Why this lever and value:** it removes the loop (sigma no longer follows a mid the dealer moves) without a new parameter. 1e6 is the largest value `validate` accepts. It was not chosen because it gave 0 diverged runs in the diagnostics, and it is not revisited after a payoff is seen, whatever the payoffs are. Its effect on payoffs is unknown.
- **What it means:** at step 10,000 the prior still has 99.3% of the weight, so kappa is about s ticks per lot. The 4c dealer is not 4b's dealer: 4b's results, D against B10 included, are not quoted for it. Phase 6 decides its volatility grid separately.
- **Applies to** FF, N = 4, 2 and 1. 4b's configs do not change.
- **Order from here:** divergence made visible in every mode (ADR-011 s3, s8); new configs and hashes; REPRO on the earlier configs; distinctness again; the stability test, whose limits are committed before it runs; the pilot.

### 2026-12-23 — New config hashes for the four 4c populations (supersede the first set)
- The hashes the pilot, the learning runs and the evaluation must match: **FF 7ca7438b112d60dd, N4 61ce61a2c648785c, N2 3bfb012c2e2a64a8, N1 fd18eecf8f931559**. The first set (FF f3a40d3b36b5422d, N4 418523022f0c6bdc, N2 7af9bc957db16c18, N1 682ac3b1c3faabc9) was used for the first distinctness entry and is void.
- The only difference is `sigma_half_life_steps`, 100 to 1,000,000, in every competitive-dealer seat (`phase4c_configs.py`). `configs/phase4b/` is unchanged. The ten synthetic plumbing inputs differ only in the config hash.
- lambda = 0 and the learning seeds L (FF 1, N4 2, N2 3, N1 4) stand.

### 2026-12-23 — REPRO passed; distinctness repeated with the new half-life, every required pair distinct
- **REPRO:** 6fd9e51 (master, end of 4b) against d0446a0 (divergence checks merged), both gcc-release and clean; `phase3_f`, `T`, `TC_10` and `D`, seeds 1-10, 10,000 steps, `--log full`. All 164 CSV files are byte-identical, the file sets are the same, and `run_meta.json` differs only in `git_commit`. If core, io or apps change before the attempt, it is run again.
- **Distinctness** (rule of 2026-12-17; B10, focal seat 4, seeds 1,400-1,499, 10,000 steps, floors 0,1): the dealer file is the first run's with `sigma_half_life_steps` = 1e6 and nothing else changed. 1,000,000 acts, no failing pair, no behavioural duplicate, estimators consistent. The closest pairs differ on 12.5% of acts at their best q, against the 10% rule: behind, f = 0 against f = 1, at s = 1 and at s = 4.
- The q = 0 rows match the first run exactly on all 100 seeds, as they must: the skew is zero there, so sigma does not enter. The rows at q = -5 and +5 differ from the first run.
- The 4c grid stands. Output: `data/sim_results/phase4c_distinct_hl1e6/` (gitignored); the first run's directory is kept.

### 2026-12-23 — Stability test: PASS on every limit
- Limits: `.10x/sanity/phase-4c-stability-thresholds.md`, committed (8a488fc) before the run. Build and analysis d0446a0, gcc-release, clean. All 3,840 runs of part 1 (seeds 1,620-1,699) were read, and the four 50-episode plumbing learning runs (seeds 1,950-1,999) finished. Zero failures on ST-VIOL, ST-EST, ST-GAP, ST-KAPPA, ST-LEARN and ST-RUN.
- Largest abs(reference - fundamental), limit 1,000 ticks: fixed field 157, N = 4 176, N = 2 189, N = 1 269. Runs above 250: 2 of 3,840, both at N = 1 (one at s = 1, one at s = 4).
- Largest kappa_q95 / s: 1.020 (limit 1.10).
- Raw markout after burn-in at f = 1: at most 4.9 ticks, so nothing goes to the advisor (flag at 20).
- It covers 80 seeds shared by all cells. It bounds a cell's divergence rate at about 3.7% (95%), so the check in every mode stays on.
- No payoff was read. Output: `data/sim_results/phase4c_stability/` (gitignored).
- **Next:** the four pilots on seeds 1,500-1,599 at d0446a0, with the hashes recorded above and eta = 0, then `pilot_select` once.

### 2026-12-23 — Pilots and pilot_select: the learners train on pnl_fund; S per run
- Four pilots (FF, N4, N2, N1), seeds 1,500-1,599, 10,000 steps, eta = 0, build d0446a0 (gcc-release, clean), 10,000 engine runs. Halted, diverged, reproduce, integrity and conservation counts are 0 in all four.
- `pilot_select` ran once: pooled median of log(sd_Edge) - log(sd_PnlFund) = **+0.0717** over 528 pairs, no ties. By the U3 rule (ADR-011 s2, below 0 selects Edge) the estimator is **pnl_fund** for every learning run. The margin is small (sd_Edge about 7% larger at the median), and the choice is not revisited.
- **S** (2 x max abs(u) under pnl_fund): FF 282196.4119825292, N4 178777.82355361435, N2 134321.17772765877, N1 218809.7984820021. They go into each learn file without rounding. *(Corrected 2026-12-23, advisor: the four learn files were not written then. They are `configs/phase4c/learn/`, committed with the entry on E below.)*
- As ADR-011 s6 (ii) requires: 4b's fixed-spread baseline was selected on E, and this is stated beside every comparison with it.
- No mean payoff was written or read. The extrema of u in the pilot files are the only payoff figures there. Output: `data/sim_results/phase4c_pilot/` (gitignored).
- **Next:** plumbing timing on a quiet machine (learning 1,950-1,999, evaluation 1,600-1,699), then the user's wall-clock budget, which fixes E.

### 2026-12-23 — Plumbing timing, and the rehearsal repeated after review 7
- **Learning:** 50 plumbing episodes per population at 6 to 16 threads, two repeats, build d0446a0, otherwise idle laptop. Best throughput is at 12 to 16 threads; at 14 to 16 threads 50 episodes take about 30 s (N = 4), 11 s (N = 2), 8 s (FF) and 6 s (N = 1), so about 1.1 s per episode index over the four runs. Repeats differ by up to about 40%, and one N = 2 run stalled (113 s against 15 s; process start-up included).
- So E = 40,000 is about 12 to 16 hours, 20,000 about 6 to 8, 10,000 about 3 to 4. There is no checkpoint: a killed learning run restarts from episode 0 (N = 4 alone is about 7 hours at 40,000).
- **Evaluation workload:** about 6 minutes for 100 seeds over all populations and modes, so about 12 minutes for the attempt's 200, plus about 8 minutes of analysis.
- **For scale** (corrected the same day, advisor; the first version was twice too large, because S is already 2 x max abs(u)): the worst-case regret bound sqrt(12 / E) x S is, in tick-shares against delta = 5,000: at E = 40,000 4,890 (FF), 3,100 (N = 4), 2,330 (N = 2) and 3,790 (N = 1); at 20,000 6,910, 4,380, 3,290 and 5,360; at 10,000 9,780, 6,190, 4,650 and 7,580. It is no guarantee of a pass. The evaluation is well powered if the sds under the learned mixes are like the pilots'.
- **Rehearsal** at 07d3c55 on the timed runs (synthetic mixes, seeds 1,600-1,699): 67 of 67 items completed, every integrity item passes on all 100 seeds, 222 s. DL-FLOOR at N = 1, where the sigma defect first showed, now passes. No statistic was printed.
- Output: `data/sim_results/phase4c_timing/` and `phase4c_timing2/` (gitignored).

### 2026-12-23 — E = 40,000 (user); learning runs on the `home` laptop
- The user approved **E = 40,000** episodes per run, the cap, for all four runs, knowing the times and the corrected regret bounds above, and approved running all four on their second laptop (`home`, i7-10750H), about 33 hours.
- **Same binary, same numbers:** one gcc-release build at `C:\eqb\l4c` (d0446a0) was copied to the same path on `home`. The 50-episode plumbing output of all four populations is identical on both machines except for the wall time. This includes every sampled profile, which depends on all earlier payoffs. The C runtime is the same version. `home` is about 2.4 times slower, with other jobs of the user's running on it.
- **Learn files** `configs/phase4c/learn/{FF,N4,N2,N1}.json`: first_episode_seed 60,000, eta 0, pnl_fund, L and S as recorded. Learn hashes (they do not depend on E): **FF 91e7e3355dfe2ff6, N4 2b3422dffc116836, N2 908a0841db74ed22, N1 aa7676b7eff70a63**.

### 2026-12-23 — Check 3b: a concentrated learner is bounded, not failed by its sampling (before any learning run)
- **Defect found before the freeze:** check 3b samples 200 played profiles. A seat that played k* in a share p of the episodes is drawn with k* on all 200 with probability p^200 (82% at p = 0.999). Its d_k* is then 0 on every seed, the zero-variance rule reads "inconclusive", and CCE-4 or CCE-2 fails. Learning that settles on one strategy would fail for having settled.
- **Rule** (ADR-011 s7, 3b; advisor review 8): in that case the gain is bounded by 2 B (1 - p_k), with p_k the exact episode share and B the larger of S and the largest abs(u) of the run. The bound must be <= delta like any other, and it can never read "against". Trained payoff only.
- **It loosens a gated item:** it can only turn "inconclusive" into "supports". It was made from a design argument, with nothing learned and no payoff read. The report gives the reading without the rule beside it.
- Code d79cb89, tests first; pytest 1,400 passed, 1 skipped. Advisor: approved, no blocking items. **d79cb89 is the evaluation-analysis commit.**
- **HS-4 can be evaluated when all four dealers play the same strategy:** 12 plumbing evaluations at N = 4 (seeds 1,600-1,699, one strategy each) gave 100 of 100 seeds with C + D > 0 on both sides for every strategy; the smallest C + D is 25,854. Only counts were read, not gamma or its sign.
- **Rehearsal** at d79cb89: items completed: 67 of 67, every integrity item passes.
- The thresholds file is frozen after this entry, and the predictions follow it.

### 2026-12-23 — Predictions (phase 4c)
Written after the thresholds file (b20c0ce) and before any learning run. They are the orchestrator's predictions; none is a threshold. 4b's predictions rested on a false premise, so the premises come first.
- **Premises.**
  - (P1) Paired payoff differences have an sd of about 5,000 to 10,000 per run (the pilots), and gaps between good and bad strategies are of that order or larger.
  - (P2) kappa is about 1 tick per lot at s = 1 (4b), and positions reach many lots, so inventory moves quotes by several ticks. s = 4 gives up edge: 4b's skew already cost about 11,000 in E at s = 1.
  - (P3) With other fixed or learning rivals at the touch, volume matters more than edge per share, so improve or join beats behind.
  - (P4) The dealer is not 4b's (half-life 1e6), so 4b's levels carry over only roughly. This is the premise I trust least.
- **Check 1:** raw epsilon below 500 tick-shares in all four runs, far below the worst-case bounds (2,330 to 4,890), and below a tenth of the range of the counterfactual payoffs.
- **Check 2:** L1 between the average mix at E and at E/2 below 0.05 at FF and N = 1. Larger at N = 4 and N = 2, below 0.3, because the learners chase each other.
- **Mixes:** at least 90% on s = 1 for every learner; behind below 5% at FF and N = 4. FF settles on one strategy (above 95%).
- **FF-BR: PASS (90%),** discriminating.
- **CCE-4: PASS (85%). CCE-2: PASS (80%).** Main risks: a mean gain near delta, and a seat with most but not all of its play on one strategy. If a seat has more than 99% on one strategy, the concentrated-play rule will probably decide its pair, and the reading without it would be "inconclusive" (about even odds that this happens in at least one of the two items).
- **Vacuity:** CCE-4 discriminates (75%); CCE-2 discriminates (80%).
- **HS-4: PASS (90%),** gamma well below 0 on both sides. By construction the shift moves quotes against inventory.
- **Check 5:** the mean quoted spread falls from N = 1 to 2 (80%) and from 2 to 4 (75%); m_0 falls in both steps (70%).
- **Check 6:** m_0 at N = 4 entirely above 0.5 tick (65%). Not evidence of collusion: the f grid is coarse and strategies are chosen per episode.
- **Integrity:** all pass, and no run diverges in about 4 million learning runs. The largest gap in the stability test was 269 ticks of 1,000.
- **LOOK** not flagged. **Too-good trigger (a)** may fire (35%): the learner picks the best of 12 strategies, and 4b's D0 was already at 112,967 against 130,000. (b) does not fire.
- **inventory_fund:** every interval contains 0. **ANCHOR** passes at FF and N = 4 (85%); N = 1 is the likeliest to fail (30%), because one dealer faces no other maker.

### 2026-12-24 — The four learning runs finished clean; the `learning` analysis (checks 1 and 2) is done
- All on `home`, build 8a7e053 (gcc-release, clean; core, io and apps are identical to d0446a0, on which REPRO passed): FF 12-23 20:03 to 23:42, N4 to 12-24 10:26, N2 to 16:39, N1 to 19:21. Each exit 0, 40,000 of 40,000 episodes, 0 voided, 0 reproduce failures, 0 diverged, 0 integrity counts, **0 clipped evaluations** (so S was never reset). SHA-256 of every file matches after the copy to this laptop.
- Accepted hashes, as recorded before: config FF 7ca7438b112d60dd, N4 61ce61a2c648785c, N2 3bfb012c2e2a64a8, N1 fd18eecf8f931559; learn FF 91e7e3355dfe2ff6, N4 2b3422dffc116836, N2 908a0841db74ed22, N1 aa7676b7eff70a63.
- **Check 1** (raw epsilon, tick-shares per episode): at most 0.26 FF, 1.88 N4, 0.27 N2, 0.68 N1. **Check 2** (L1, average mix at E against E/2): at most 0.0044. Training diagnostics on one learning seed, not evidence of an equilibrium.
- **Every learner settled on one strategy** (99.77% to 99.998% of its episodes). Epsilon is this small because of that: once one regret is positive and the rest are negative, play stops moving and epsilon falls as 1/E.
- **Predictions:** check 1 right (below 500). Check 2 right at FF and N1; at N4 and N2 the learners did not chase each other, against my expectation. FF settles on one strategy: right.
- **Consequence stated before the attempt:** 3b's concentrated-play rule will probably decide pairs in both CCE items. The reading without it is reported beside each.
- The preconditions of the attempt hold. **Next: the attempt, once, on 51,200-51,399** (`C:/eqb/attempt.sh real`, the same binary), then the `attempt` analysis against d79cb89.
- Output: `data/sim_results/phase4c_learn/` and `phase4c_learning_analysis/` (gitignored).

### 2026-12-24 — Phase 4c attempt 1: PASS (seeds 51,200-51,399, used once)
- **Runs:** ten jobs (evaluate and deviations frozen for FF, N4, N2, N1; deviations joint for N4 and N2), 19:36 to 19:42, build 8a7e053, every exit code 0, no diverged run. Outputs `data/sim_results/phase4c_attempt1/` and `phase4c_attempt1_analysis/` (gitignored). Analysis d79cb89, one run, nothing released. Config and learn hashes as in the entry above.
- **Integrity:** every item passes. **LOOK** contains 0 in all four populations. **Too-good:** not triggered (fixed-field mean edge 102,555 against 130,000).
- **Gated:** FF-BR 76.6, CCE-4 277.1, CCE-2 40.3 (largest upper bound of a deviation's gain, tick-shares, limit 5,000); HS-4 gamma -0.645, bound -0.642. All pass, all discriminate (D from 7,895 to 15,041).
- **Both CCE items pass only through the concentrated-play rule** of 2026-12-23. Without it both read "inconclusive", which is a fail. All six bounds come from the exact share of episodes in which a seat played anything else.
- **Claim, in the frozen wording:** an approximate CCE of the 12-strategy game at tolerance delta, conditional on one learning run. It is not a Nash equilibrium and says nothing about strategies outside the grid.
- **delta is large against the N = 4 payoffs:** the four seats' mean `final_pnl_fund` is -4,802, 2,520, 5,649 and 2,375. The pass does not rest on that, since the measured bounds are at most 277.
- **Not gated, failed:** ST3 at N = 1 (both sides present on 98.1% of steps, limit 99%).
- **Seed use:** 51,200-51,399 are spent. No void was declared, so 51,400-51,599 stay unused and out of `configs/seeds.json`.
- **Learners stopped switching early** (read from `episodes.jsonl` after the attempt): the last play of any other strategy was at episode 125 (FF), 58 (N4), 5 (N2) and 82 (N1) of 40,000. No other regret returned above 0 afterwards.
- **Predictions:** the table is in the walkthrough, section 4. Wrong: s = 1 for every learner (four of eight chose s = 4), little weight on behind at N = 4 (about all of it), and m_0 above 0.5 tick at N = 4 (0.055).
- **Check 6, the spread form, reads above the benchmark:** the N = 4 mean quoted spread is 3.72 [3.68, 3.76] ticks above 2a + 1, while the primary form, profit per share, is 0.055 [0.038, 0.073] against 0.5 tick. Both carry the coarse-f bias; the mixes put about 75% of their weight on f = 1 and all of it on behind.
- **Correction (same day, advisor):** "No other regret returned above 0 afterwards" is wrong when counted from the last play of another strategy. Other regrets were last positive at episodes 130 (FF), 70 (N4), 8 (N2) and 88 (N1), and never after.
- **Advisor review of the result:** the PASS stands, with no void and no rerun; three text corrections, applied. The final regrets on the training seeds agree with the mean deviation gains on 51,200-51,399, two code paths on disjoint seeds.

### 2026-12-24 — Phase 4c final review (Opus final-reviewer, at d25f0b5): ready to merge once the records are complete
- No defect that could have changed the result and no breach of a hard rule. Seven findings, all on records or small follow-ups.
- **Fixed before the merge:** (1) the attempt report is committed as `.10x/sanity/phase-4c-attempt1-report.md` and the four learned mixes, byte for byte, as `configs/phase4c/mixes/{FF,N4,N2,N1}.json`; (2) the handoff is rewritten; (3) the void-block release is recorded below; (5) the leftover draft of the thresholds is deleted and three comments that named it are corrected; (6) status.md has a 4c section.
- **SHA-256 of the learning logs** (`episodes.jsonl`, gitignored): FF 60ae0206c26e79cef7693cc3b558fa917462ab16a3afcee2a146baa5d7540bfa, N4 88b8cae3f945b3eb19e3026f04847efafeb355ed8aee7a84fa50db3459b57eb4, N2 08cf3b42d1e231cfec4d7c80e70a5d6911c168530a22602cee18532220876c84, N1 cb9a594db136d84ee449180e02b63484d844b48070627feb4a67403132802481.
- **Release:** the attempt was not void, so 51,400-51,599 is released to later phases at the 4c merge, as the thresholds file says. It stays out of `configs/seeds.json` until a phase claims it.
- **Left for the `phase-5` branch, after the merge:** (4) `configs/seeds.json` still accepts the spent block 51,200-51,399 for evaluate and deviations; narrow it there. (7) A NaN payoff would exit 2 (reproduce failure) instead of 4 (diverged), because NaN never equals its own replay (`core/src/learn/learning_session.cpp:114`). It stops the run either way and did not occur.

### 2026-12-24 — User approves merging Phase 4c
- "go ahead", to "Do you approve merging Phase 4c into master and pushing it?", after being told of the concentrated-play dependence, the single learning run, seat 4's loss, the mixed competition evidence and the wrong predictions. 51,400-51,599 is released with this merge.

### 2026-12-24 — Phase 5: stylized facts, run once
- `stylized_facts` at 62b638b on 4c's evaluate outputs, seeds 51,200-51,399, output `data/sim_results/phase5_facts/`. All four populations pass ANCHOR, so none is labelled. Write-up: `.10x/reviews/phase-5-walkthrough.md`.
- **Within a regime, price returns have fat tails and volatility clustering at N = 4, where V has neither,** own-seed checks included. At 100 steps the excess kurtosis is not distinguished from V's.
- **Lag-1 autocorrelation of one-step price returns is 0.48 at N = 4.** The advisor read the quoting code and found no sign of a defect: dealers centre on each other's quotes and add shifts that last several steps. Untested.
- After the tables: the largest N = 4 seed (51,244) and fixed-field seed (51,340) were opened to see why each supplies over a third of the fourth moment. N4: all four dealers' asks were filled in one step and buying reached an old noise order; the book was two-sided at the end of the step. Fixed field: two successive jumps while a side was empty.
- Advisor review: result stands, six text corrections to the write-up, all applied.

### 2026-12-24 — Two follow-ups of the 4c final review closed without a change, and a seed block for the selective check
- **Finding 4, not applied:** removing 51,200-51,399 from `configs/seeds.json` makes the committed 4c analysis refuse its own recorded attempt (55 tests failed when tried). The block stays listed so that 4c can be reproduced. It is spent: no new configuration may use it. That is a rule on record only, since the runner would still accept the block. The Phase 6 tools have their own seed blocks and none includes it.
- **Finding 7, not applied:** a NaN payoff would exit 2 instead of 4. Both stop the run with an error and neither writes a usable result, so the core is not changed before the headline test for a case that has not occurred. A payoff can be NaN only if V is, and a non-finite gap already marks the run diverged, so it cannot reach the learner; only the exit code would be wrong.
- **Seeds 3,700-3,899** are listed for `evaluate` and `deviations`: the reported equilibrium check of the selective N = 4 run (ADR-012), which had no block. Fixed before any selective learning output was opened.

### 2026-12-24 — User approves Phase 5
- "Sure", to "Do you approve Phase 5 as complete, without the optional SPY comparison?". The SPY comparison is dropped. Not a merge approval: `phase-5` also holds unfinished Phase 6 work, so its merge to master is asked for separately.

### 2026-12-24 — Phase 6 tools: the selective equilibrium check and the sensitivity grid
- Both built, reviewed and rehearsed on plumbing seeds only (build 19d4d6c). Neither has touched its real seeds.
- **Build of the selective check:** 4c's one-build rule stays, so it runs on the learning build 19d4d6c at `C:/eqb/l6` on the work laptop. That checkout's `configs/seeds.json` predates block 3,700-3,899, so the file is replaced by this branch's version, without a rebuild. The runner reads the manifest at run time; the binary is unchanged (SHA-256 70157e37...6d175). The tool now refuses any other build before a seed is run.
- **What the selective check leaves out, decided before any selective output was opened:** 4c's too-good triggers (the first concerns the fixed-field learner; the headline plan applies the adverse-part trigger to every cell), 4c's payoff variants (the primary payoff only), and ANCHOR, which step 8 checks for this population.
- **Grid tool:** no runner build is pinned and the analysis code need not be committed, since the grid is descriptive. The report records the build. Predictions are committed before the run, and the rehearsal's per-cell values stay unread until then.

### 2026-12-24 — Phase 6 charts
- `python -m equilibrium_analysis.charts`: the seven charts of spec section 7, static PNGs, one subcommand each. matplotlib is a new dependency. Rendered from 4b's and 4c's recorded runs; the seat-swap chart is ready but has only been drawn from a fabricated report. The regret curves equal 4c's learning analysis at every stored point.
- Seen in the charts, not tested: the market spread widens every 500 steps in all four 4c populations, which is the institutional trader's cycle (100 steps active, 400 not).
- **GitHub Actions refused every job from 6a6ab2f on (billing or spending limit).** No CI result exists for f03881c, 215ca7e or later. The full Python suite passed locally at 215ca7e's content (1949 passed, 3 skipped); no C++ file changed since the last green CI run (3724fca).

### 2026-12-25 — Selective N4 learning rerun after a system crash
- The `home` laptop crashed at about 02:17 (Windows bugcheck 0xEF, CRITICAL_PROCESS_DIED) and rebooted at 02:31. N4 had run since 00:08. Its `episodes.jsonl` was 0 bytes on disk, so no output was read or could be.
- By the crash rule the job is rerun whole: same runner (SHA-256 70157e37...6d175, checked after the crash), config, learn file and arguments, from episode 0, started 02:36. The crashed folder is kept as `N4_crash1`. FF had finished and been copied before the crash; it is not affected.

### 2026-12-25 — Step 7, frequent regime: the fixed-spread baseline against the learned field is 64
- By ADR-012's rule on seeds 3,100-3,299: mean E 4,246 [4,021, 4,485] at 64, the edge of the grid, about 86 shares per run. Close to not quoting. Every width up to 19 has a negative mean E; the interval at 19 includes 0.
- Together with 4c's -4,802 for seat 4, the adaptive maker is expected to lose cell C of the headline. Nothing is changed because of that.
- Run at build 19d4d6c while the selective N = 4 run was still learning. The plan listed it after step 8, but it uses nothing selective.

### 2026-12-25 — Selective learning finished clean (ADR-012 step 6)
- FF and N4: exit 0, 40,000 episodes each, nothing clipped, voided or diverged, S never reset. N4 is the whole rerun after the system crash. Files match on both laptops.
- Every learner settled on one strategy (99.69% or more), the last switch at episode 301 or earlier. All five quote behind with f = 1. Table: `.10x/sanity/phase-6-light-tuning.md`.
- One learning run per population, so this does not show that another seed would end on the same strategies.

### 2026-12-25 — ADR-012 step 8: selective FF passes, selective N4 fails ST1; the decision is the user's
- N4: ln(late over early spread) -0.025 [-0.062, 0.013] against [-0.05, 0.05]. Every other condition passes. Numbers and diagnosis: `.10x/sanity/phase-6-light-tuning.md`.
- Advisor: the diagnosis is sound, a precision failure and not evidence of drift. Recommends one repeat of N4 on 1,000 fresh seeds (4,100-5,099) with the same bands, and dropping cell D if it fails again. Accepting the market without a new run is weaker, and dropping D now discards a cell over a check that a drift-free market fails half the time.
- Seen so far in the selective market: the strategies, epsilon, and the pilot's S. Cell C is expected to go against the adaptive maker, so keeping D is not blind to that.

### 2026-12-25 — User approves one repeat of step 8 for selective N4
- "Go ahead", to "Do you approve repeating the check once for the four-dealer selective market, on 1,000 new seeds (4,100-5,099), and dropping that comparison if it fails again?" Rule committed in ADR-012 before the run.
- Build 19d4d6c (`C:/eqb/l6`) again, with its `configs/seeds.json` replaced by this branch's version and no rebuild, as was done for 3,700-3,899.

### 2026-12-25 — The repeat of step 8 passes for selective N4; cell D stays
- ST1 0.010 [-0.007, 0.027] on 4,100-5,099 (n = 1,000), after -0.025 [-0.062, 0.013] on 3,300-3,499. Every other condition and integrity pass. Run once, at cf18ae6 with build 19d4d6c. Table: `.10x/sanity/phase-6-light-tuning.md`.

### 2026-12-25 — Step 7 selective (baseline 64) and the selective equilibrium check
- Baseline for cell D: 64, mean E 2,448 [2,271, 2,630] on 2,900-3,099, about 53 shares per run. Close to not quoting.
- Equilibrium check on 3,700-3,899: frozen and joint both support at 5,000 (largest bounds 20 and 858); the joint one only through the concentrated-play rule. The seats earn between -2,485 and 1,096, so the tolerance is large against them.

### 2026-12-25 — Headline power run: arms fixed before it
- `configs/phase6/headline_arms.json` holds the ten arms with config, learn and mixes hashes. The selective mixes are committed byte for byte as `configs/phase6/mixes/{FF,N4}.json` (SHA-256 1fb98b7a...48b88 and 185e289f...78b1).
- Power run on 3,300-3,499 with build 19d4d6c, one file per cell, sd only. Seat 4 against 14, 19, 64 and 64.
- **Prediction:** the largest sd is in cell A or B, between 120,000 and 260,000, so n is between 15,000 and 50,000 (80%). Cells C and D have smaller sds, because a 64-tick maker barely trades (85%).

### 2026-12-25 — Headline power run: n = 39,700
- sd of the paired `pnl_fund` difference on 3,300-3,499, build 19d4d6c: A 193,720, B 116,475, C 9,316, D 5,915. Target 2,000. `combine`: n = 39,700, test seeds 1,000,000-1,039,699. Below the cap of 50,000. One n for all cells, as planned. Files: `data/sim_results/phase6_power/`.
- **Predictions:** right that A has the largest sd, inside the range, and that C and D are smaller. n is inside the range.
- Predictions for the headline test are in the plan, section "Predictions, before any test seed".
- **No test seed runs before the user says so.**

### 2026-12-25 — Headline test prepared: advisor review, interval, build, REPRO. Nothing run on test seeds
- **Advisor's pre-run review** (Opus): changes required, 3 blocking, all in wording and small tool code, applied in 040b559 (the report says who earned more in "both markets"; C and D name the rival as close to not quoting; D's sentence says its market failed once; a release rule for trigger (b), whose limit of 75,549 stays). Approved after the diff.
- **Test interval** [1000000, 1039699] opened to `evaluate` only (33a8229), pinned in both manifest tests. It is removed after the final reading.
- **Suites on that code:** Python 1,993 passed, 3 skipped; C++ (GCC) 648 of 648. No CI: the minutes are used up.
- **Headline build:** `C:\eqb\h6`, gcc-release from clean 33a8229, SHA-256 bddd2a61bc7843f84316fdf0ea2262e6d8a98212a31bf2842207a88d32728201. Do not rebuild.
- **REPRO:** against 19d4d6c (`C:\eqb\l6`), all ten arms, full logs on 3,300-3,309 and summaries on 3,300-3,349: every CSV byte-identical, the same file sets. Against 4c's saved FF and N4 evaluations (8a7e053, 51,200-51,399): 1,001 of 1,001 CSVs identical in each. In `run_meta.json` only `git_commit` and `seed_manifest_hash` differ. The second is the hash of `seeds.json`, recomputed for both builds; against 19d4d6c's copy the files differ in `test_interval` only.
- **Power rerun with the new build:** all four sds equal to the last digit.
- **Cost:** 6.1 to 10.3 s per 1,000 seeds and arm on 4,100-5,099 (timings only), so about 55 minutes and 16 GB. 515 GB free.
- **Waiting for the user's go-ahead.** Commit nothing under `python/` between the run and the reading.
- **How the REPRO verdict was reached:** the comparison script itself printed FAIL, because its list of keys to ignore (`git_commit`, `wall_time_seconds`) does not include `seed_manifest_hash`. The script was not edited to pass. The advisor confirmed the explanation above and accepted REPRO as passed. No blocker remains except the user's approval.

### 2026-12-25 20:18 — User approves the headline test
- "yes", to "Do you approve running the one-time Phase 6 headline test now, on test seeds 1,000,000 to 1,039,699?", after the points of the advisor's review were put to them (one attempt; expected signs; D's failed and repeated check; trigger (b) may pause the reading; one learning run per population; run time).

### 2026-12-26 — Phase 6 headline test: result
- **Run:** 2026-12-25 20:19 to 23:50, build 33a8229, seeds 1,000,000-1,039,699, all ten arms exit 0, 0 halted, 0 diverged. The laptop slept and throttled during the run (about 3.5 hours instead of 55 minutes); the process was not interrupted and no arm was rerun. Read once, 2026-12-26 01:25.
- **Integrity:** 204 of 204 items pass. No trigger, LOOK statistic or builder hold fired. Trigger (b) in cell A: 73,885 in mean E against its limit of 75,549.
- **Result, adaptive minus fixed in `pnl_fund` [98.75% interval]:**
  - A (fixed field, frequent, rival 14): +72,222 [69,935, 74,623]. Means 103,209 and 30,987.
  - B (fixed field, selective, rival 19): +46,651 [45,183, 48,149]. Means 53,379 and 6,728.
  - C (learned field, frequent, rival 64): -9,080 [-9,202, -8,956]. Means -4,640 and 4,440.
  - D (learned field, selective, rival 64): -1,646 [-1,721, -1,571]. Means 1,104 and 2,750. This market failed its spread check on 200 seeds and passed one approved repeat on 1,000.
- **Reading:** against fixed-spread makers the frozen adaptive maker earned more than the best fixed width on the grid in both markets. Against learned dealers it earned less in both markets. In C and D the rival trades about 0.1% of the makers' volume, so the seat would have done better by hardly quoting.
- **Predictions:** all four signs right and all four estimates inside their 80% ranges (A 72,222 in 68,000-82,000; B 46,651 in 44,000-54,000; C -9,080 in -9,700 to -8,300; D -1,646 in -1,700 to -900, near its edge). Trigger (b) was given 45% and did not fire.
- Report: `.10x/sanity/phase-6-headline-report.md`; raw output `data/sim_results/phase6_headline`, `phase6_headline_analysis`.
- The test interval is removed from `configs/seeds.json` with this entry, as planned. The test seeds are spent.

### 2026-12-26 — The sensitivity grid runs on the home laptop
- The user asked for it, to keep this laptop free overnight. Same code (an archive of this commit), the runner of build 19d4d6c already there (SHA-256 70157e37...6d175), whose output is byte-identical to the headline build's. Predictions are in the grid plan and committed before the run.

### 2026-12-26 — Phase 6 sensitivity grid: result
- **Run:** once, on `home`, 01:50 to 02:03, both exits 0. 24 arms, 4,800 runs, seeds 3,900-4,099. Analysis code fb3d08f (`phase6_grid.py` byte-identical), runner 19d4d6c (SHA-256 70157e37...6d175). 30 files (with `run.json`) copied to `data/sim_results/phase6_grid`, SHA-256 equal on both laptops (`report.json` 615cadf6...5702). Report: `.10x/sanity/phase-6-grid-report.md`.
- Every integrity item passes. No diverged run, and no cell is labelled.
- **Adaptive minus fixed in E: "more" in all 12 cells.** About 11,400 to 13,100 at volatility 0.5, 71,000 to 75,600 at 1, and 320,100 to 322,800 at 2. Within a row the intervals overlap; between rows they do not. Cell (1, 3) gives 75,602 [71,406, 79,707], in line with the headline's 73,885.
- **Predictions:** all 12 readings right and all 12 values inside their ranges, but badly centred (too high at 0.5, too low at 2). Wrong: the gap shrinking with the entry threshold; the fixed maker's E at volatility 0.5 (above its (1, 3) value only at entry 3); a labelled cell at volatility 2.
- **Looked at after the run:** the fixed maker's inventory term is negative in all 12 cells, and its interval excludes 0 in seven, so `pnl_fund` shows larger gaps than E. The cells share seeds, so this is close to one draw. 2.5% of 198 blocks of 200 headline seeds are at least as far from 0 in cell A. No sign of a defect: over the headline's 39,700 seeds the fixed maker's term is +1,639 and trigger (a) did not fire. In cell (1, 3) five seeds account for the whole negative mean.
- **The gap of about 320,000 at volatility 2 was checked as a too-good result** (advisor, 2026-12-26: cleared, no rerun). 70 to 86% of its growth from volatility 1 is the fixed maker's loss, the other makers at 16 lose too, the dealer's inputs hold no V, and its inventory term is near 0. ACCT, not among the grid's integrity items, was run afterwards on the 24 `summary.csv` files kept on `home`: 0 problems in 4,800 runs.

### 2026-12-26 — Phase 6 charts drawn from the final data
- Twelve PNGs in `data/sim_results/phase6_charts` (gitignored). Whether any is committed is left to Phase 7.
- Fixed first, tests first: histogram panels name the headline arm instead of its `summary` directory; the seat-swap chart and cell D's histogram carry D's failed check; the seat-swap chart also says that the rival is close to not quoting in C and D. The plan requires D's caveat with every statement of its result.

### 2026-12-26 — User approves Phase 6 and the merge to master
- "Yes", to "Do you approve Phase 6 as complete, and should I merge `phase-5` into `master` and push it now, without a green CI run?". The merge is marked `[skip ci]`. One CI run on master is owed once GitHub Actions minutes are back; Clang with ASan and the WebAssembly job have not seen the commits after 3724fca.

### 2026-12-26 — Phase 7: charts committed
- "yes", to committing `seat_swap`, `pnl_hist_A`, `pnl_hist_C`, `spread_n` and `regret` to `docs/figures/` and linking them from the README and write-up. The other seven stay in `data/sim_results/phase6_charts`: the B and D histograms repeat the seat-swap chart, the equity and inventory charts are dense, and `spread_time` mostly shows the institutional trader's cycle.

### 2026-12-26 — User makes the repo public and approves the Phase 7 merge
- The user made the GitHub repository public and said "go ahead and merge" for `phase-7-docs` into `master`, with a CI run.
- Scan of the whole history before the merge, by pattern: no key, token, password or credential file. Commit metadata shows the author's two Gmail addresses.

### 2026-12-26 — Phase 8a: interfaces, demo seeds and the release check
- Branch `phase-8a-wasm` off master 97bb301. Interfaces in ADR-013 and `web/`; advisor review 1: changes required, 8 blocking, applied (`.10x/reviews/phase-8a-advisor-reviews.md`). No `core/` or `io/` header changes.
- **Demo seeds 100,000-999,999: approved by the user** ("Approve", to assigning the range to the demo for tests and a 200-seed crash check). Note in ADR-006.
- **Release check, rule fixed before any run:** 4 markets by volatility 0.5, 1 and 2, seeds 100,000-100,199, through `runMarket` in the WebAssembly build under Node; counts of halted and diverged runs only. A combination at 0.5 or 2 with any such run is not offered; one at volatility 1 stops the work and goes to the user.
- **Emscripten 3.1.74 -> 6.0.13** in CI, to match the local install, because the golden file holds for one version. `core_smoke` gives 2,068 trades with both.

### 2026-12-26 — Phase 8a: release check result
- Run once, on the WebAssembly build of e53dbd2 (Emscripten 6.0.13, `equilibrium.wasm` SHA-256 915d2dbd...4d17, Node 24.21), seeds 100,000-100,199. Halted and diverged runs, out of 200 each:

| Market | Volatility 0.5 | 1 | 2 |
|---|---|---|---|
| fixed-frequent | 0 halted, 0 diverged | 0, 0 | 0, 0 |
| fixed-selective | 0, 0 | 0, 0 | 0, 0 |
| learned-frequent | 0, 0 | 0, 0 | 0, 0 |
| learned-selective | 0, 0 | 0, 0 | 0, 0 |

- By the rule fixed before the run, every market offers all three levels. 0 of 200 bounds the rate below about 1.5% (95%), so a visitor can still meet such a run, and it is flagged.
- The check counted those two things only. Nothing was read about who earned more.

### 2026-12-26 — Phase 8a: a `dead` event added after the header review
- The reviewed protocol told the page that the module had died only in answer to a command. If it died while playing, the page would have shown a frozen market with no reason. The worker now also posts one `dead` event, and the client has `onDead`.

### 2026-12-26 — User approves the merge of Phase 8a
- "yes", to "do you approve merging `phase-8a-wasm` into Equilibrium's `master` and pushing it?". The merge runs CI.

### 2026-12-26 — Phase 8b: plan approved by the user, and what differs from spec 4.12
- "ye", to the plan for the page: a local branch in `RevisedPortfolioWebsite`, with nothing pushed or deployed.
- **The policy exception is on `/engines/equilibrium/`, not `/play/equilibrium/`.** A worker follows its own response's policy. The page keeps the site's strict one.
- **Linked from the Equilibrium card,** beside a GitHub link, and not from a `Demo` entry: Equilibrium has no case-study page there.
- **Search engines may index the page.** Playwright's Firefox and WebKit were not downloaded, so those browsers are untested.
- **The file shipped:** `equilibrium.wasm` built from master 775b828, SHA-256 915d2dbd10aee109cfb9f815050743698981396cae3406762aa0da8ba8124d17. It is the file of the 8a release check, so that check was not repeated. The golden test passed on it.

### 2026-12-26 — User approves the push, the merge and the deployment of the demo page
- "yes" to pushing `feature/equilibrium-demo`, then "yes" to merging it into `main` in `RevisedPortfolioWebsite`, which deploys it.
- Checked on the preview and on the live site (portfolio merge 7879962): one policy on every page and file, `wasm-unsafe-eval` only under `/engines/equilibrium/`, `application/wasm`, 404 for missing URLs, and the `.wasm` SHA-256 915d2dbd...4d17. On the live site the learned, selective market and a 200-market batch ran in Chromium at desktop and phone size with no errors.

### 2026-12-26 — User approves the merge of Phase 8b
- "yes", to "Do you want me to merge `phase-8b` into Equilibrium's `master` and push it to GitHub?".
