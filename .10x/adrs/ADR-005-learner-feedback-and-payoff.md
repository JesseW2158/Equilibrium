# ADR-005: Learner feedback and payoff

**Status:** Accepted (Phase 0, advisor review 2026-11-12)
**Date:** 2026-11-11, revised 2026-11-12 after advisor review
**Spec:** sections 2 (C4, C9), 4.8, 4.9

## Context

Regret matching updates on the payoff of every strategy, including the ones not played. The brief had a "regret-matching loop" with no source for those counterfactual payoffs. It also cited Zinkevich et al. (2007), which is counterfactual regret minimisation for extensive-form games, for an algorithm that is Hart and Mas-Colell's.

## Decision

**Algorithm.** Unconditional regret matching: the next mixed strategy is proportional to the positive part of cumulative regret, uniform when no regret is positive.

**What the literature gives, and what we argue ourselves.**

- Hart and Mas-Colell (2000, Econometrica 68(5)) is the reference for the algorithm. Their main result (Theorem A) is about *conditional* regret matching converging to correlated equilibria. Section 4(c), equation (4.2) and Theorem B (p. 1139) give the *unconditional* variant used here and state that it is universally (Hannan) consistent for a single player: average regret goes to zero against any opponents. The advisor checked this against the paper on 2026-11-12.
- The paper does not state the multi-player claim. We make it with a one-line argument of our own, mirroring the proposition and corollary on p. 1134. If every player's average regret is at most epsilon, then the empirical *joint* distribution of play is an epsilon-coarse correlated equilibrium. That is just the definition of a coarse correlated equilibrium, applied to the time average.
- Supporting references, to be read and verified in the Phase 7 citation check before they are cited: Hannan (1957) for consistency, Moulin and Vial (1978) for the coarse correlated equilibrium concept. No theorem is cited that has not been read.
- Zinkevich et al. (2007) is cited only as later work that builds on regret matching.

**What each equilibrium check means (spec 4.9, amended 2026-11-12 with the user's approval).**

- Check 1, *every learner's average regret falls*: this is the evidence for convergence to a coarse correlated equilibrium. It concerns the joint distribution of play.
- Check 3, *exploitability of the frozen average strategies*: an approximate-Nash diagnostic, with no convergence theorem behind it. Freezing each seat at its own average strategy gives a *product of marginals*, which in a four-player general-sum game is not in general a coarse correlated equilibrium. Small exploitability is suggestive and is reported as such.

**Episodes.**

- An episode is one simulation of a fixed number of steps on one training seed; episode `e` uses training seed `e`.
- Every agent's state, and every estimator inside it (volatility, adverse selection, order flow), is reset at the start of each episode. Nothing carries over except the learners' cumulative regrets.
- Each learning maker samples one strategy from its current mix at the start of the episode and keeps it for the whole episode.
- A learning run has its own seed `L`, recorded with the run. Seat `i`'s learner generator is `Rng::forStream(L, Stream::Learner, i)`, created once and used across all episodes, so its draws do not depend on the episode seeds.

**Counterfactual feedback.**

- After an episode, for each learning seat `i` and each of the 12 strategies `k`, the episode is re-run from the same master seed with every other seat's strategy held at what it played and seat `i` switched to `k`. Then `regret_i[k] += u_i(k) - u_i(played_i)`.
- This is the normal-form payoff `u_i(k, s_-i)`. The other seats' strategies are held fixed, but their quotes still react to the changed book, which is correct.
- Cost: `learners x 12` re-runs per episode. One of the 12 equals the played run and is used as a check: it must reproduce the played payoff exactly.
- Common random numbers (ADR-004) keep the counterfactuals comparable.

**Payoff.** For seat `i` in an episode:

`u_i = PnL_fund_i(T) - eta * mean_t(q_i,t ^ 2)`

- `PnL_fund` is cash plus inventory marked to the fundamental at the last step, in tick-shares. `q` is inventory in shares. `eta >= 0` is in ticks per share.
- `eta` is fixed by a rule, not tuned. Mean-variance: inventory risk over the episode is about `sigma_V^2 * T * mean(q^2)`, so `eta = (lambda / 2) * sigma_V^2 * T`. Here `sigma_V` is the per-step standard deviation of `V` in ticks (from the config) and `lambda` is a risk aversion set in the Phase 4c config *before any learning run*, recorded in `decisions.md` and never changed. Every result is also reported at `eta = 0` (plain PnL).

**Scaling for the learner.** The learner updates on `u_hat = clamp(u / S, -1, 1)`.

- `S = 2 x` the largest `|u|` seen in a pilot on training seeds (all 12 strategies, uniform play). This makes clipping a guard that should never fire, not a design feature: clipping hides exactly the tail losses an aggressive maker takes, and in a large shock it flattens all 12 payoffs to the same value and destroys the regret signal.
- Regret matching's mix is invariant to a positive rescaling of payoffs, so `S` changes nothing unless clipping fires. It exists to give the regret bound a bounded payoff range and to report regret in comparable units.
- Every payoff evaluation, counterfactuals included, counts clips split by sign. Any clip is reported. If more than 0.1% of evaluations clip, the pilot is redone with a larger `S` before any learning result is reported.
- `S` is recorded in the run config and never changed after the test seeds are touched. Range [-1, 1] rather than the spec's [0, 1] is an affine difference with no effect on the mix (spec 4.8 leaves the final form to this ADR).

**What is frozen.** After learning, each maker is frozen at its *time-averaged* mixed strategy. This is a deliberate choice for the evaluation and the demo: one stationary policy per seat. It is *not* the object the regret guarantee is about (the joint distribution), and the evaluation (ADR-006) says so.

## Consequences

- The learner sees the full payoff vector each episode, so no importance weighting or bandit estimator is needed, and convergence is faster.
- Cost grows linearly with learners and strategies. At 4 learners and 12 strategies that is 48 re-runs per episode, acceptable in C++ for short episodes. Phase 4c measures it.
- The payoff includes an inventory penalty, so the adaptive maker is not optimising raw PnL. The evaluation tunes the fixed-spread baseline on the same `u` and reports both.
- The equilibrium claim is limited and precise: approximate coarse correlated equilibrium of empirical joint play, evidenced by regret. Anything stronger is not claimed.

## Alternatives considered

- **Bandit feedback (EXP3):** no replay needed, but much slower convergence over 12 arms, and the replay is cheap here.
- **Conditional (internal) regret matching:** converges to correlated, not just coarse correlated, equilibria (the paper's Theorem A). Costs a 12 x 12 regret table per learner. Reserved as an extension if the coarse correlated result is uninformative.
- **Payoff scaled by the episode's own range:** makes the update depend on the sample, so the learner optimises a moving target.
- **`S` at the 99th percentile of the pilot:** clips about 1% of payoffs by design; rejected for the reason above.
- **`eta` tuned on training seeds:** has no stopping rule and becomes a tune-to-win knob.

*Amended by ADR-011 (Phase 4c): the episode seed rule, the `S` clip rule (reset from the pilot plus the discarded run), and the payoff estimator (U3).*
