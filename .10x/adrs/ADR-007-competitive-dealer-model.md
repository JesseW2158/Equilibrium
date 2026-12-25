# ADR-007: Competitive dealer model

**Status:** Accepted (Phase 0, advisor review 2026-11-12)
**Date:** 2026-11-11, revised 2026-11-12 after advisor review
**Spec:** sections 2 (C5), 4.7, 4.8

## Context

The brief's adaptive maker used Avellaneda and Stoikov (2008). That model has one dealer facing a fill-probability curve `lambda(delta) = A exp(-k delta)`; it prices as if no rival quote exists. With several makers in one book, fills depend on where rivals quote, so `k` has no stable meaning and the A-S quotes either sit behind the best price or undercut into losses.

## Decision

The adaptive maker's quote is assembled from four pieces, each with a source in the literature and each testable on its own. `QuotePolicy` produces `QuoteParams`; `QuoteBuilder` turns params and a `BookView` into at most one bid and one ask. The learner (ADR-005) chooses among params, never among raw orders.

1. **Value estimate.** `m = mid(bestExcluding(self)) + beta * OFI`, where `OFI = (buy volume - sell volume) / total volume` over the last `W` steps of the public tape, in [-1, 1]; `OFI = 0` when the window has no volume. `beta` is in ticks. Falls back to last trade, then the previous `m`, then the opening price, when one side is empty.
2. **Inventory skew** (Ho and Stoll 1983). Reservation price `r = m - kappa * q`, with `q` in lots of the quote size and `kappa = gamma * sigma^2 * h`. `sigma` is the maker's rolling estimate of the per-step standard deviation of reference-price changes, in ticks, starting from a configured prior. `h` is a holding horizon in steps.
3. **Adverse-selection floor** (Glosten and Milgrom 1985).
   - *Sample:* one observation per aggressor order, aggregating all trades that order caused, weighted by its filled quantity. `ref(t)` is the reference price at the start of step `t`'s arrival phase (after makers quote, before any arrival). The move *against the passive side* is `ref(t+h) - ref(t)` for a buyer-initiated order and `ref(t) - ref(t+h)` for a seller-initiated one. An observation enters the volume-weighted EWMA only once `h` steps have passed.
   - *Why the reference and not the trade price:* the half-spread earned is not counted as protection. This is the standard price-impact measure.
   - *Floor:* `a = max(0, EWMA)`, starting from a configured prior. Quoting inside `r +/- a` loses money on average.
   - *Half-width:* `w = max(a, 0.5)` ticks, so the floor is `bid <= floor(r - w)` and `ask >= ceil(r + w)`. With a half-width of at least half a tick, these two can never collide, so no tie-break rule is needed.
4. **Placement against rivals.** On each side, relative to the best rival quote from `bestExcluding(self)`: improve by one tick, join, or sit one tick behind. Then clamp to the floor in (3). With no rival on a side, quote `floor(r - w - default_markup)` or `ceil(r + w + default_markup)`.

**Rounding and safety.**

- Bid prices are floored and ask prices ceiled (ADR-001).
- Post-only, as formulas: `bid = min(bid, rival_ask - 1)` and `ask = max(ask, rival_bid + 1)`, using `bestExcluding(self)`. The maker never takes liquidity.
- Inventory limit: quote size on each side is capped at the room left under the hard limit on that side (`limit - q` for bids, `limit + q` for asks). A side with no room is not quoted.

**Open for the Phase 4b header review.**

- As composed above, inventory and order flow move the quotes *only when the floor clamp binds*. When the placement price sits outside the floor, a long maker's ask is no lower than a flat maker's. That weakens the Ho-Stoll prediction below. One alternative: let the reservation-based quote win whenever it is more aggressive than the placement price, `ask = max(floor_ask, min(placement_ask, ceil(r + w + markup)))`. Decided in Phase 4b, before any Phase 4b result.
- "Rival" currently includes one-share noise orders. Whether to ignore rival levels below a minimum size is decided at the same review.

**The learner's grid** (12 strategies): placement {improve, join, behind} x skew strength {low, high} (multipliers on `gamma`) x floor multiplier {low, high} (multipliers on `a`). The numeric multipliers are chosen in Phase 4b on training seeds, recorded, and frozen before Phase 4c.

**What the model predicts, tested in Phase 4c (spec 4.9):**

- The maker with the longest inventory tends to hold the best ask; the shortest, the best bid (Ho-Stoll).
- As the number of makers grows, the quoted spread falls toward `2a` and profit per trade net of the post-trade move falls toward zero, floored by the tick size (Glosten-Milgrom's competitive limit).

**Measurement checks against self-deception.**

- Makers' own inventory skew and the book-anchored noise move the reference price after a trade with no information behind it, so the makers' `a` can be inflated by the market's own mechanics. Phase 4b therefore checks, over many seeds, that the estimated `a` is near 0 with informed traders switched off.
- The `2a` benchmark used in the Phase 4c checks 5 and 6 is computed in the analysis from the markout against the *fundamental*, not from the makers' own estimate of `a`.

## Consequences

- Every input comes from public data; the model uses no fundamental value.
- All adaptive makers share the same estimators on the same public data, so they differ only in their chosen params and inventory. This is honest, and it means their quotes can be correlated.
- There is no closed-form optimal spread to point to. The defence is that each piece is standard and the composite is tested piece by piece.
- Avellaneda-Stoikov is cited as the single-dealer case in the writeup and not built.

## Alternatives considered

- **Avellaneda-Stoikov:** rejected for the reason above.
- **A-S kept as an extra seat for comparison:** extra code for a comparison the context already says is unfair to A-S.
- **Pure learning over raw quote offsets:** no economic structure to explain, and a far larger action space.

## Note, 2026-11-26 (Phase 4b, ADR-010): open items settled

- **Open item 1 (composition):** the placement price is shifted on both sides by `shift = r - m0`, then clamped to the floor and the post-only bounds (ADR-010 section 2). Skew therefore moves the quotes whether or not the floor binds.
- **Open item 2 (rival size):** no minimum size (ADR-010 section 3).
- **`ref(t)`** is the public pre-arrival reference `pre_arrival_ref[t]`, exposed as `BookView::preArrivalReferences()`. The volatility estimator uses its first differences.
- **Fallback chain:** last trade, then the previous `m0` (not the previous `m`), then the opening price, whenever either rival side is empty.
- **Multipliers:** `kappa = s * gamma * sigma^2 * h` and `w = max(f * a, 0.5)`. The values of `s` and `f` on the 4c grid are fixed by ADR-010 section 4, never by payoff.
- **Grouping:** the adverse-selection estimator takes one observation per (step, side) at total aggressor volume, which equals one observation per aggressor order under the volume weighting (ADR-010 section 4).
- **The `2a` benchmark** of 4c checks 5 and 6 is the adverse component of ADR-009 section 6, against V.

*Amended by ADR-011 (Phase 4c): the strategy grid's floor axis is f in {0, 1} (option E, decisions.md 2026-12-17). The sigma half-life of 4c's dealers is 1e6 steps, so their skew does not respond to volatility (user, 2026-12-23).*
