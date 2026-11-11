# ADR-005: Learner feedback and payoff

**Status:** Proposed (Phase 0)
**Date:** 2026-11-11
**Spec:** sections 2 (C4, C9), 4.8, 4.9

## Context

Regret matching updates on the payoff of every strategy, including the ones not played. The brief had a "regret-matching loop" with no source for those counterfactual payoffs. It also cited Zinkevich et al. (2007), which is counterfactual regret minimisation for extensive-form games, for an algorithm that is Hart and Mas-Colell's.

## Decision

**Algorithm.** Unconditional (external) regret matching: the next mixed strategy is proportional to the positive part of cumulative regret, uniform when no regret is positive. The empirical joint play of several such learners converges to the set of *coarse correlated equilibria*. That is the claim the project makes, not Nash. Citation: Hart and Mas-Colell (2000), Econometrica, which introduced regret matching; the unconditional variant and its CCE guarantee are to be confirmed against the paper (and Hart and Mas-Colell 2001, JET) in the Phase 7 citation check. Zinkevich et al. (2007) is cited only as later work that builds on regret matching.

**Episodes.** An episode is one simulation of a fixed number of steps on one training seed. Each learning maker samples one strategy from its current mix at the start of the episode (from its own learner stream, ADR-004) and keeps it for the whole episode. Episode `e` uses training seed `e`.

**Counterfactual feedback.** After an episode, for each learning seat `i` and each of the 12 strategies `k`, the episode is re-run from the same master seed with every other seat's strategy held at what it played and seat `i` switched to `k`. `regret_i[k] += u_i(k) - u_i(played_i)`. Cost: `learners x 12` re-runs per episode (one of the 12 equals the played run and is used as a check: it must reproduce the played payoff exactly). Common random numbers (ADR-004) keep the counterfactuals comparable.

**Payoff.** For seat `i` in an episode:

`u_i = PnL_fund_i(T) - eta * mean_t(q_i,t ^ 2)`

where `PnL_fund` is cash plus inventory marked to the fundamental at the last step, in ticks, `q` is inventory in shares, and `eta >= 0` is in ticks per share squared. The learner updates on `u_hat = clamp(u / S, -1, 1)`.

- `S > 0` is a fixed scale, set once from a pilot on training seeds (the 99th percentile of `|u|` across all 12 strategies under uniform play) and recorded in the run config. It is never changed after the test seeds are touched.
- Regret matching's mix is invariant to a positive rescaling of payoffs, so `S` changes nothing except through clipping. It exists to give the 1/sqrt(T) regret bound a bounded payoff range and to report regret in comparable units.
- The fraction of clipped episodes is logged. Above 2%, `S` is too small and the pilot is redone before any learning result is reported.
- `eta` is set in Phase 4c on training seeds and recorded. With `eta = 0` the payoff is plain PnL.

**What is frozen.** After learning, each maker is frozen at its *time-averaged* strategy, not the last iterate. The average is what the regret guarantee is about; the last iterate of several learners can cycle.

## Consequences

- The learner sees the full payoff vector each episode, so no importance weighting or bandit estimator is needed, and convergence is faster.
- The cost grows linearly with learners and strategies. At 4 learners and 12 strategies that is 48 re-runs per episode, acceptable in C++ for short episodes. Phase 4c measures it.
- Holding the other seats fixed in the replay is the textbook counterfactual, but the other seats' *quotes* still react to the changed book. That is correct: it is the payoff seat `i` would have got by playing `k` against opponents using the same strategies.
- The payoff includes an inventory penalty, so the adaptive maker is not optimising raw PnL. The evaluation (ADR-006) tunes the fixed-spread baseline on the same objective and reports both.

## Alternatives considered

- **Bandit feedback (EXP3):** no replay needed, but much slower convergence over 12 arms, and the replay is cheap here.
- **Conditional (internal) regret matching:** converges to correlated, not just coarse correlated, equilibrium. Costs a 12 x 12 regret table per learner. Reserved as an extension if the CCE result is uninformative.
- **Payoff scaled by the episode's own range:** makes the update depend on the sample, so the learner optimises a moving target.
- **Raw PnL as payoff:** a valid choice and available by setting `eta = 0`, but a maker that wins by carrying large inventory through a drift is not making markets.
