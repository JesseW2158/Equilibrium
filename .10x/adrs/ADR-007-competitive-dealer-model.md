# ADR-007: Competitive dealer model

**Status:** Proposed (Phase 0)
**Date:** 2026-11-11
**Spec:** sections 2 (C5), 4.7, 4.8

## Context

The brief's adaptive maker used Avellaneda and Stoikov (2008). That model has one dealer facing a fill-probability curve `lambda(delta) = A exp(-k delta)`; it prices as if no rival quote exists. With several makers in one book, fills depend on where rivals quote, so `k` has no stable meaning and the A-S quotes either sit behind the best price or undercut into losses.

## Decision

The adaptive maker's quote is assembled from four pieces, each with a source in the literature and each testable on its own. `QuotePolicy` produces `QuoteParams`; `QuoteBuilder` turns params and a `BookView` into at most one bid and one ask. The learner (ADR-005) chooses among params, never among raw orders.

1. **Value estimate.** `m = mid(bestExcluding(self)) + beta * OFI`, where `OFI = (buy volume - sell volume) / total volume` over the last `W` steps of the public tape, in [-1, 1]. `beta` is in ticks. Falls back to last trade, then the previous `m`, when one side is empty.
2. **Inventory skew** (Ho and Stoll 1983). Reservation price `r = m - kappa * q`, with `q` in lots of the quote size and `kappa = gamma * sigma^2 * h`. `sigma` is the maker's rolling estimate of the per-step standard deviation of reference-price changes, in ticks. `h` is a holding horizon in steps. A long maker quotes lower on both sides, so its ask is more likely to be hit.
3. **Adverse-selection floor** (Glosten and Milgrom 1985). For each tape trade, the move of the reference price over the next `h` steps *against the passive side*: for a buyer-initiated trade, `ref(t+h) - ref(t)`; for a seller-initiated one, `ref(t) - ref(t+h)`. Measured from the reference price at the trade, not the trade price, so the half-spread earned is not counted as protection. `a = max(0, EWMA of that move)`. Quoting inside `r +/- a` loses money on average, so `bid <= r - a` and `ask >= r + a`.
4. **Placement against rivals.** On each side, relative to the best rival quote from `bestExcluding(self)`: improve by one tick, join, or sit one tick behind. Then clamp to the floor in (3). With no rival on a side, quote `r -/+ (a + default_markup)`.

**Rounding and safety.**

- Bid prices are floored and ask prices ceiled (ADR-001).
- Post-only: a quote that would cross the best rival on the other side is moved to one tick behind it, so the maker never takes liquidity.
- If the result has `ask <= bid`, the ask is raised to `bid + 1`.
- If inventory is at the maker's hard limit, it quotes only the side that reduces it.

**The learner's grid** (12 strategies): placement {improve, join, behind} x skew strength {low, high} (multipliers on `gamma`) x floor multiplier {low, high} (multipliers on `a`). The numeric multipliers are chosen in Phase 4b on training seeds, recorded, and frozen before Phase 4c.

**What the model predicts, tested in Phase 4c (spec 4.9):**

- The maker with the longest inventory tends to hold the best ask; the shortest, the best bid (Ho-Stoll).
- As the number of makers grows, the quoted spread falls toward `2a` and profit per trade net of the post-trade move falls toward zero, floored by the tick size (Glosten-Milgrom's competitive limit).

## Consequences

- Every input comes from public data; the model uses no fundamental value.
- All adaptive makers share the same estimators on the same public data, so they differ only in their chosen params and inventory. This is honest, and it means their quotes can be correlated.
- There is no closed-form optimal spread to point to. The defence is that each piece is standard and the composite is tested piece by piece.
- Avellaneda-Stoikov is cited as the single-dealer case in the writeup and not built.

## Alternatives considered

- **Avellaneda-Stoikov:** rejected for the reason above.
- **A-S kept as an extra seat for comparison:** extra code for a comparison the context already says is unfair to A-S.
- **Pure learning over raw quote offsets:** no economic structure to explain, and a far larger action space.
