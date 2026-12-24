DRAFT. Sections 1, 2 and 5 were written on 2026-12-23 while the learning runs were still going, before any mix, regret or payoff was read. Sections 3, 4, 6 and 7 wait for the attempt.

# Phase 4c walkthrough: the regret-matching learner

Branch `phase-4c-analysis`, pushed to `phase-4c`, on top of `master` at 6fd9e51. Decisions with dates and seeds are in `.10x/decisions.md`; the advisor's eight reviews are in `phase-4c-advisor-reviews.md`; the Codex codebase review is in `phase-4c-codex-codebase-review.md`.

## 1. What was built

| Part | Where | What it does | Commit |
|---|---|---|---|
| ADR-011 | `.10x/adrs/` | Grid, learner, counterfactual episodes, estimator rule, pilot, checks 1 to 6, seeds | f775bfb, amended until 95b1d35 |
| Learner core | `core/.../learn/` | `RegretLearner` (unconditional regret matching), `LearningSession` (1 + 12N runs per episode on common random numbers), frozen profiles | 7e0a2ac |
| Edge in the summary | `run_summary.hpp` | PnL split into edge and inventory term, without a trade log | 7e0a2ac |
| Seed manifest | `configs/seeds.json` | One list of seed blocks for the runner, `dealer_tools` and Python | 7b32730 |
| Runner modes | `apps/runner/modes.cpp` | learn, pilot, evaluate, deviations; config and learn hashes checked before any run | 9510fc3 |
| Divergence rule | core and runner | A run whose price leaves V by more than 1,000 ticks stops learning and voids an attempt | 7a4a20f |
| Populations | `configs/phase4c/` | FF (one learner against 4a's field), N = 4, 2, 1 | d2e6ec9, 16a6ca6 |
| Analysis | `phase4c_eval.py` and its modules | Checks 1 to 6, integrity, LOOK, too-good triggers, rehearsal mode | 689fc9c, 07d3c55, d79cb89 |

## 2. How the experiment was set up

1. **One question per population.** FF: does regret matching find a best response to a fixed field? N = 4 and N = 2: is the joint play an approximate coarse correlated equilibrium? N = 1: the monopoly end of the competition trend.
2. **Counterfactual payoffs are simulated, not estimated.** Each episode runs the played profile and every one-seat deviation on the same seed, so a learner sees the payoff of all 12 strategies.
3. **What learners train on was chosen by a rule fixed first.** The pilots gave a pooled median log sd ratio of +0.0717, and below 0 would have selected edge, so they train on `pnl_fund`. It was close, and it is not revisited.
4. **The scale S** is twice the largest payoff seen in each pilot.
5. **E = 40,000 episodes** (user). The worst-case regret bound is then below delta in all four populations, FF closest at 4,890 of 5,000.
6. **delta = 5,000 tick-shares per run** (user), before any 4c payoff was seen.
7. **Frozen file** `phase-4c-thresholds.md` committed alone (b20c0ce), predictions after it (8a7e053), then learning.
8. **Learning ran on a second laptop** with the same binary. 50 plumbing episodes per population gave identical output on both, except for the wall time.

**Two changes made before learning that a reader should weigh:**
- **The dealer is not 4b's.** The rehearsal showed that the volatility estimate feeds on the dealers' own quotes: without fixed-spread makers the price could run to 1e7-1e9 ticks (99 of 120 runs at N = 1, s = 4). The user approved a half-life of 1e6 steps, which all but freezes the estimate. The skew no longer reacts to volatility, and 4b's comparisons do not carry over. A stability test with limits set in advance then passed (0 failures in 3,840 runs).
- **Check 3b was loosened for concentrated play.** A learner that settles on one strategy would have been read "inconclusive" because all 200 sampled profiles agree. The possible gain is now bounded from the exact play shares. This can only turn "inconclusive" into "supports"; the reading without the rule is reported beside it.

## 3. The result (attempt 1, seeds 51,200-51,399, n = 200)

Pending.

## 4. Predicted against observed

Pending. The predictions are in decisions.md, 2026-12-23.

## 5. Limitations known before the result

- **Unconditional regret matching gives at most a coarse correlated equilibrium,** a weaker claim than Nash. The gap to delta is measured on 12 strategies, one deviating seat at a time; a deviation outside the grid is not tested.
- **One learning seed per population.** The result says nothing about how the mixes vary between learning runs.
- **Strategies are fixed for a whole episode.** Tacit collusion that reacts within an episode cannot appear, so check 6 is not evidence for or against it.
- **The skew uses a frozen volatility** (above).
- **The stability test covers 80 seeds,** which bounds a cell's divergence rate at about 3.7% (95%). The check in every run is the real protection.
- **Known limit of 3b:** with one or two draws of another strategy, the t bound can under-cover a rare gain close to B.

## 6. What was surprising

Pending.

## 7. Seeds, open questions, and what it means for Phase 5

Pending. Seed use so far is in decisions.md.
