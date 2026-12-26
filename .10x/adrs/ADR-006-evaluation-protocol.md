# ADR-006: Evaluation protocol

**Status:** Accepted (Phase 0, advisor review 2026-11-12); notes added 2026-11-13 (reserved sanity seeds), 2026-11-26 (field tuning, ADR-009) and 2026-11-26 (second reserved block)
**Date:** 2026-11-11, revised 2026-11-12 after advisor review
**Spec:** sections 1, 2 (C2, C3), 6

## Context

The brief's success test was "same random seed, naive versus your market maker, a measurable gap". One seed is a sample of one, the baseline was untuned, and the same seeds would have been used to learn and to evaluate. A result produced that way could not be defended.

## Decision

**Seed sets, fixed now, before any result exists.**

- Training seeds: 1 to 99,999. Used for baseline tuning, the payoff scale pilot (ADR-005), learning, and every exploratory run.
- Test seeds: from 1,000,000 upward, used only for reported numbers. The count `n` is fixed *before the first test run* and never changed after: `n = max(200, n_power)`. `n_power` is the number of seeds needed for the headline 95% interval half-width to reach a target stated in advance, computed from the standard deviation of paired differences on training seeds. `n`, the target and the training standard deviation are recorded in `decisions.md` first. No extension after looking at test results; no optional stopping.
- `deriveSeed` (ADR-004) makes neighbouring master seeds statistically independent, so consecutive integers are fine as seeds.

**Seat swap.** The field (the other maker seats, the informed and institutional traders, the noise) is held fixed. One focal seat is switched between the tuned fixed-spread maker and the adaptive maker. Each test seed is run once per focal agent, so results are paired by seed. Makers are reshuffled every step (ADR-003), so the focal seat's index carries no advantage.

**Tuned baseline.** The fixed-spread maker's half-spread is chosen by grid search on training seeds, in the same field and regime it will be tested in, maximising the mean of the learner's *unclipped* objective `u` (ADR-005, not `u_hat`). Grid and winner are recorded.

**Two fields, two regimes.**

- *Fixed field:* the other maker seats are fixed-spread makers at tuned widths. The focal adaptive maker is a competitive dealer frozen at the average strategy it learned against that fixed field.
- *Learned field:* the other maker seats are the frozen co-trained competitive makers from the all-learners run (Phase 4c). The focal adaptive maker is the focal seat's own co-trained frozen mix. The fixed-spread baseline is tuned against this frozen field.
- *Regimes:* frequent and selective informed trading. (Amended 2026-12-24 by ADR-012, user approval: this said "informed-heavy and informed-light".)
- All field and regime configs are committed, in canonical form, before the test seeds are first run.

**Metrics per field and regime**, as paired differences (adaptive minus fixed) across test seeds:

- Headline: terminal PnL marked to fundamental. Mean difference with a 95% bootstrap confidence interval.
- Also reported: the learner objective `u`, across-seed Sharpe (mean PnL / standard deviation of PnL over episodes), max drawdown of the per-step PnL path, mean squared inventory, share of volume captured.
- Bootstrap: percentile method, 10,000 resamples of seed indices, fixed bootstrap seed, resampling *pairs* so the pairing is kept.
- Sharpe is a statistic across seeds, not a per-seed value, so it has no per-seed pair. Its difference (adaptive Sharpe minus fixed Sharpe) is recomputed inside each bootstrap resample of seed indices. The same goes for any other across-seed statistic.
- *Multiplicity:* the headline is computed in four cells (2 fields x 2 regimes). All four are always reported, each with its 95% interval and a Bonferroni-adjusted 98.75% interval. No conclusion is drawn from one cell alone. The other metrics are descriptive, and none is claimed as a finding on its own.

**Limitation stated with every result:** the intervals are conditional on one learning run (one learning seed, ADR-005). They capture market randomness, not the variability of learning itself. If time allows, the learning run is repeated on a few learning seeds and the spread is shown separately.

**Rules.**

- Test seeds are run only on a frozen configuration. Every test-set run is recorded in `decisions.md` with its config hash. If a bug fix forces a re-run, both runs are kept and the reason is written down.
- No parameter changes after looking at test results, except to fix a bug, and then as above.
- A null or negative headline is reported as it is.
- Every sanity check in spec section 7 is a statistic over at least 100 seeds with a threshold stated before it is run.

## Consequences

- Reported effects are about a population of markets, not one path.
- Pairing by seed with common random numbers (ADR-004) removes most of the market's own variance from the difference, so 200 seeds is enough to see a moderate effect.
- The protocol cannot rescue an unconvincing result, and is not meant to.

## Alternatives considered

- **Unpaired comparison:** valid but needs many more seeds for the same precision.
- **Tuning the baseline on raw PnL while the learner uses `u`:** compares two agents optimising different things. Both numbers are reported anyway.
- **t-interval instead of bootstrap:** PnL distributions are heavy-tailed; the bootstrap makes fewer assumptions. The t-interval can be shown alongside as a check.

## Note, 2026-11-13 (Phase 2 header review): reserved sanity seeds

Seeds 50,000 to 50,999, inside the training range, are reserved for sanity confirmations
(spec section 7). No exploratory, tuning or learning run uses them, including ADR-005's
"episode e = seed e" learning runs, which must skip this range. Each attempt of a sanity
check uses a fresh block of 100 seeds from this range, recorded in `decisions.md`; a re-run
after re-tuning never reuses a block. Exploration before an attempt uses seeds 1 to 999.
Phase 2's blocks start at 50,000 (`.10x/sanity/phase-2-thresholds.md`); later phases take
the next free block.

## Note, 2026-11-26 (Phase 4a, ADR-009; approved by the user): the tuned fixed field

- **The fixed field** is N = 4 fixed-spread makers at w*, the symmetric half-spread with the smallest
  best-deviation gain on the grid (the minimum-epsilon symmetric equilibrium), tuned at eta = 0, in
  population F only (ADR-009 section 4). Tuned on the edge E, an unbiased estimate of the same mean
  as `pnl_fund_T` with less variance.
- **Phase 4b's focal fixed-spread baseline** is the eta = 0 best response to that field on the grid,
  labelled as such.
- **Once Phase 4c fixes `lambda`**, the focal baseline is re-tuned on `u` at eta(lambda) by
  recomputation from the Phase 4a tuning data (seeds 701-900, using `mean_sq_inventory`), with no
  new seeds, and recorded. The field itself stays as tuned at eta = 0.
- **Stated with every result:** the fixed field is tuned at eta = 0 while the learned field learns at
  eta(lambda).
- **Seeds:** after Phase 4a the 1-999 exploration pool is used up except 901-999 (plumbing only).
  Later phases' tuning and exploration use 1,000-49,999. The reserved range and test seeds are
  unchanged.
- **Open, to settle before Phase 6's first test run:** an informed-light population. P-on (one
  informed seat) is not anchored (Phase 3, DX-1).

## Note, 2026-11-26 (before Phase 4b; budget approved by the user): a second reserved block

- **Seeds 51,000 to 59,999 are reserved for sanity confirmations**, with the same rules as
  50,000-50,999: no exploratory, tuning or learning run uses them, including ADR-005's "episode
  e = seed e" learning runs, which skip both reserved ranges. Each phase's thresholds file names
  its blocks (the attempt and the void-rerun block) before any run on them, and they are recorded in
  `decisions.md`. A block is never reused, and a void-rerun block that goes unused is released only
  by a line in that phase's thresholds file.
- **Why now:** 50,500-50,999 (500 seeds) is all that is left of the first range. One phase with an
  attempt and a void-rerun block at n = 200 needs 400 seeds, and with these sizes 4b and 4c together
  need at least 800. The block is added before any Phase 4b run, so its size depends on no result.
- **Order of use:** Phase 4b and the phases after it take blocks from 51,000 upward, in order. The
  rest of the first range, 50,500-50,999, stays reserved, is unassigned and has never been run on.
  A later note may assign it.
- **Block sizes:** the 2026-11-13 rule ("a fresh block of 100") now reads: an attempt takes the next
  free seeds, in consecutive blocks of 100, as many as its thresholds file states.
- **A released void-rerun block** that was never run on becomes the next phase's first block, in order.
- **Learning episodes (ADR-005):** episode e uses the e-th training seed outside both reserved ranges.
  Learning episodes may overlap the 1,000-49,999 exploration pool, which is allowed for training
  seeds. Phase 4c states which of its checks are evaluated on seeds disjoint from its learning
  episodes.
- **Guards:** every analysis module that refuses the reserved range in exploration or tuning mode
  refuses 51,000-59,999 as well. One shared definition of the reserved ranges is used, not one
  constant per phase.
- **Unchanged:** training seeds 1-99,999 (now less both reserved ranges, for learning); the
  1,000-49,999 exploration and tuning pool; test seeds 1,000,000 and up.

*Amended by ADR-011 (Phase 4c): the seed manifest `configs/seeds.json` and the 4c training-seed note (first episode seed 60,000).*

*Amended by ADR-012 (Phase 6, 2026-12-24): the second regime is defined there and named "selective". Seeds 2,000-3,899 of the exploration pool are assigned to it, as listed in its Decision 2 (3,700-3,899 is the reported equilibrium check of the selective N = 4 run), 3,900-4,099 to the Phase 6 sensitivity grid, and 4,100-5,099 to the one repeat of its step 8 for the selective N = 4 population (2026-12-25); 3,500-3,699 was selection round 2 and 1,900-1,949 its plumbing.*

## Note, 2026-12-24 (Phase 6 headline plan; approved by the user before any 4c result was read)

- **Baseline grid:** every cell's fixed-spread rival is the best of 24 widths (1 to 20, 24, 32, 48, 64). The coarser grids of 4a and 4b left gaps next to the field's own width.
- **Number of seeds:** `n = max(200, n_power)` is now capped at 50,000. The target is a 95% half-width of 2,000 tick-shares in `pnl_fund`.
- **Diverged runs with no defect behind them** stay in the headline, which is labelled and shown beside the interval without them.
- Details: `.10x/sanity/phase-6-headline-plan.md`.

## Note, 2026-12-26 (Phase 8a, ADR-013; approved by the user): demo seeds

- **Seeds 100,000 to 999,999 are assigned to the browser demo.** They are in neither the training range (1-99,999) nor the test range (1,000,000 up), and are never used for tuning, learning or a reported result. The demo module refuses any other seed.
- **100,000-100,199** are used once for the demo's release check, which prints counts of halted and diverged runs and nothing else (ADR-013 item 4). The demo's tests also run on seeds of this range.
- No market was run on this range before. The order-book fuzz test uses numbers from 100,000 as its own stream seeds, and a tool test uses 999,999 as a label; neither runs a market.
