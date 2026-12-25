Sections 1, 2 and 5 were written on 2026-12-23, while the learning runs were going and before any mix, regret or payoff was read. Sections 3, 4, 6 and 7 were written on 2026-12-24 after the attempt.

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

## 3. The result (attempt 1, seeds 51,200-51,399, n = 200): PASS

**What each learner settled on.** Every learner played one strategy in at least 99.77% of its 40,000 episodes. A strategy is a placement (improve, join or behind the best rival price), an inventory-skew strength s (1 or 4) and a profit floor f (0 or 1).

| Population | Seat | Strategy | Mean pnl_fund per run (95%) |
|---|---|---|---|
| Fixed field (three makers at 16) | 4 | join, s = 1, f = 1 | 102,926 ± 1,839 |
| N = 1 | 4 | behind, s = 1, f = 1 | 79,556 ± 1,273 |
| N = 2 | 4 | behind, s = 4, f = 1 | 36,003 ± 1,005 |
| N = 2 | 5 | join, s = 1, f = 1 | 43,679 ± 893 |
| N = 4 | 4 | behind, s = 1, f = 1 | -4,802 ± 861 |
| N = 4 | 5 | behind, s = 4, f = 1 | 2,520 ± 381 |
| N = 4 | 6 | behind, s = 4, f = 0 | 5,649 ± 452 |
| N = 4 | 7 | behind, s = 4, f = 1 | 2,375 ± 336 |

**Gated items**

| Item | What it asks | Result | Limit |
|---|---|---|---|
| FF-BR | Could the fixed-field learner gain by switching to one of the 12 strategies? | at most 77 tick-shares | 5,000 |
| CCE-4 | The same for each of four learners, against how they actually played together | at most 277 | 5,000 |
| CCE-2 | The same for two learners | at most 40 | 5,000 |
| HS-4 | Does a dealer with more inventory post lower prices than its rivals? | gamma -0.645, bound -0.642 | below 0 |

Every integrity item passes, LOOK contains 0 in all four populations, and no too-good trigger fired.

**What may be claimed:** an approximate coarse correlated equilibrium of the 12-strategy game at tolerance 5,000, conditional on one learning run. It is not a Nash equilibrium and says nothing about strategies outside the grid.

**What the two CCE passes rest on.** They pass only through the concentrated-play rule (section 2). All 200 sampled profiles showed each seat on its one strategy, so the sample alone reads "inconclusive", which is a fail. The rule bounds the gain from the exact share of other play instead. It was fixed before any learning, but it was the orchestrator's change to a gated rule, so it is stated with the result.

**The tolerance against the payoffs.** At N = 4 the seats earn between -4,802 and 5,649, so 5,000 is as large as the payoffs themselves. The pass does not lean on it: the bounds are at most 277. Uniform play by any one seat would cost it 7,895 or more, so the check does discriminate.

**Competition (reported, not gated; one learning run per population)**

| Dealers | Mean quoted spread, ticks | Profit per share m_0, ticks |
|---|---|---|
| 1 | 12.82 | 2.28 |
| 2 | 10.09 | 1.12 |
| 4 | 8.07 | 0.055 [0.038, 0.073] |

With four learning dealers the profit per share is almost gone, and it is below the half-tick benchmark. There is no sign of supra-competitive profit. Strategies are fixed for an episode, so this is no test of collusion that reacts to rivals.

**Also reported.** ST3 fails at N = 1, not gated: both sides are quoted on 98.1% of steps, against 99%. Scored with 4b's inventory penalty instead of none, the N = 1 mix is no longer near-optimal (gain up to 13,834) and N = 4 is inconclusive (6,192): the learners were trained without that penalty.

## 4. Predicted against observed

| Prediction (2026-12-23) | Observed | |
|---|---|---|
| Raw epsilon below 500 in all runs | at most 1.9 | right |
| Average mix stable at FF and N = 1, still moving at N = 4 and N = 2 | stable everywhere (L1 at most 0.0044) | half right |
| At least 90% on s = 1 for every learner | four of eight learners settled on s = 4 | **wrong** |
| Behind below 5% at FF and N = 4 | FF 0.2%; N = 4 about 100% | **wrong at N = 4** |
| FF settles on one strategy | 99.8% on join, s = 1, f = 1 | right |
| FF-BR, CCE-4, CCE-2 and HS-4 pass | all pass | right |
| Both CCE items discriminate | yes | right |
| Spread and m_0 fall from 1 to 2 to 4 dealers | both fall in both steps | right |
| m_0 at N = 4 above 0.5 tick (65%) | 0.055 | **wrong** |
| No divergence, LOOK and trigger quiet, inventory_fund around 0 | yes; largest price gap 250 ticks | right |
| ANCHOR likeliest to fail at N = 1 | passes everywhere | did not happen |

Premises P2 and P3 failed where dealers face each other: giving up edge to shed inventory (s = 4) and quoting behind the best rival both paid there, against my expectation that volume would matter more.

## 5. Limitations known before the result

- **Unconditional regret matching gives at most a coarse correlated equilibrium,** a weaker claim than Nash. The gap to delta is measured on 12 strategies, one deviating seat at a time; a deviation outside the grid is not tested.
- **One learning seed per population.** The result says nothing about how the mixes vary between learning runs.
- **Strategies are fixed for a whole episode.** Tacit collusion that reacts within an episode cannot appear, so check 6 is not evidence for or against it.
- **The skew uses a frozen volatility** (above).
- **The stability test covers 80 seeds,** which bounds a cell's divergence rate at about 3.7% (95%). The check in every run is the real protection.
- **Known limit of 3b:** with one or two draws of another strategy, the t bound can under-cover a rare gain close to B.

## 6. What was surprising

- **Every learner stopped switching early:** the last play of any other strategy was at episode 125 in the fixed field, 82 at N = 1, 58 at N = 4 and 5 at N = 2, out of 40,000. Once one regret is positive and the others are negative, play stops moving. The remaining episodes still test the choice: a strategy that was better on average would have seen its regret climb back above 0, and none did.
- **Identical dealers settled on different strategies** at N = 4 and N = 2. The first few noisy episodes decide who ends up where, so another learning seed could settle on another profile. This run cannot say.
- **At N = 4 one seat loses money on average** and still has no better strategy among the 12. Not quoting is not in the grid.
- **Five of the six learners that face other dealers quote behind the best rival.**
- **A defect in the dealer, not in the learner, was the largest risk of the phase:** the volatility feedback (section 2) would have fed the learners nonsense payoffs.

## 7. Seeds, open questions, and what it means for Phase 5

- **Seeds spent:** 1,400-1,499, 1,500-1,599, 1,600-1,699, 1,950-1,999, 60,000-99,999, and 51,200-51,399. The void block 51,400-51,599 was not used.
- **Open:** how the mixes vary between learning seeds. It needs its own plan, because this one is closed.
- **Phase 5** describes prices and volumes in these populations. "Learned dealers" there means the mixes above, conditional on one learning run.
- **Phase 6** uses the FF mix in the fixed field and the N = 4 mixes as the learned field. Seat 4, fixed in advance as the compared seat, is the one that loses money at N = 4. It stays seat 4.
