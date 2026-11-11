# ADR-006: Evaluation protocol

**Status:** Proposed (Phase 0)
**Date:** 2026-11-11
**Spec:** sections 1, 2 (C2, C3), 6

## Context

The brief's success test was "same random seed, naive versus your market maker, a measurable gap". One seed is a sample of one, the baseline was untuned, and the same seeds would have been used to learn and to evaluate. A result produced that way could not be defended.

## Decision

**Seed sets, fixed now, before any result exists.**

- Training seeds: 1 to 99,999. Used for baseline tuning, the payoff scale pilot (ADR-005), learning, and every exploratory run.
- Test seeds: 1,000,000 to 1,000,199 (200 seeds). Used only for reported numbers. If more power is needed, the set extends upward from 1,000,200 and the extension is recorded in `decisions.md` before it is run.
- `deriveSeed` (ADR-004) makes neighbouring master seeds statistically independent, so consecutive integers are fine as seeds.

**Seat swap.** The field (the other maker seats, the informed and institutional traders, the noise) is held fixed. One focal seat is switched between the tuned fixed-spread maker and the adaptive maker. Each test seed is run once per focal agent, so results are paired by seed. Makers are reshuffled every step (ADR-003), so the focal seat's index carries no advantage.

**Tuned baseline.** The fixed-spread maker's half-spread is chosen by grid search on training seeds, in the same field and regime it will be tested in, maximising the same objective the learner uses (`u` in ADR-005). Grid and winner are recorded.

**Two fields:** fixed-spread makers at tuned widths, and frozen learned competitive makers. **Two regimes:** informed-heavy and informed-light. Both regime configs are committed before the test seeds are first run.

**Metrics per field and regime**, as paired differences (adaptive minus fixed) across test seeds:

- Headline: terminal PnL marked to fundamental. Mean difference with a 95% bootstrap confidence interval.
- Also reported: the learner objective `u`, across-seed Sharpe (mean PnL / standard deviation of PnL over episodes), max drawdown of the per-step PnL path, mean squared inventory, share of volume captured.
- Bootstrap: percentile method, 10,000 resamples of seed indices, fixed bootstrap seed, resampling *pairs* so the pairing is kept.
- Only the headline is a test. The other metrics are descriptive; no correction for multiple comparisons is applied, and none is claimed as a finding on its own.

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
