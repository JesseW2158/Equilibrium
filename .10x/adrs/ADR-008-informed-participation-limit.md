# ADR-008: Informed trader participation limit

**Status:** Accepted (user, 2026-11-26, at the Phase 3 exit; outcome at the end)
**Date:** 2026-11-26
**Spec:** sections 4.6, 7 (Phase 3), 8 (C10)

## Context

Three exploration rounds on config F (seeds 401-500; decisions.md 2026-11-25 and 2026-11-26) found no informed and institutional parameter set that meets every Phase 3 population item. The book must be two-sided at the end of >= 99% of steps (ST3-F), and the price must stay anchored to V (ANCHOR-F). The two pass at different points, never together. Diagnostic D1 shows that in 81-96% of one-sided end-of-step snapshots an informed seat took the emptied side in that step, in quiet and stressed regimes alike. The informed trader sends an IOC of `order_qty` whatever the visible depth, so in a trend three seats drain a side faster than the passive flow refills it (about 15 shares per step per side; advisor review 4). Small `order_qty` keeps the book two-sided but tracks V too slowly for ANCHOR-F at the n = 100 power (advisor review 5).

## Decision

`InformedTraderConfig` gains `max_participation` (p), a double in (0, 1], default 1.0.

- **p = 1 (default): behaviour unchanged.** The trader does not read depth and sends exactly what it sends today (implemented as a bypass: depth is read only when p < 1). Runs at p = 1 give byte-identical `market.csv`, `agents.csv`, `trades.csv` and `parents.csv`, and a `run_meta.json` identical apart from `config`, `config_hash`, `git_commit` and `version` (in particular `stats`, including `orders_submitted`), against 548004f (a REPRO recorded in decisions.md; unit tests pin the bypass).
- **p < 1:** each IOC the trader would send (entry or unwind) has quantity `min(q, floor(p x D))`, where q is today's quantity (order_qty, capped by room under the cap for an entry or by |inventory| for an unwind) and D is the total resting quantity on the opposite side at prices the IOC accepts (asks <= its limit for a buy, bids >= its limit for a sell), read from `BookView::depth(opposite, SIZE_MAX)` in `act()`, summed best-first up to the first level outside the limit (no header change). D is bounded far below 2^53, so the double arithmetic is exact apart from the floor of p x D. If the result is 0, no order is sent that step.
- Consequence: with p < 1, floor(p x D) < D, so after any informed IOC at least D - floor(p x D) >= 1 share remains on that side at prices the IOC accepted: a seat with p < 1 never empties the side it trades against. (Seats have different lags and limits, so the per-seat bound does not compound across seats.) Noise market orders, institutional children, noise expiries and maker requotes can still empty a side.
- The trader stays deterministic and draws nothing; the depth it reads is public (`BookView`), so the information boundary (ADR-003) is unchanged. Side and limit price depend only on s, r and inventory, as before; p changes only the size, and a size of 0 means no order.

## Consequences

- ST3-F then mostly tests noise and institutional flow. That is disclosed in the Phase 3 walkthrough.
- The informed traders lag V under stress by design. This is expected to weaken anchoring: ANCHOR-F may get worse while ST3-F improves (stated before the grid runs).
- Config A: the lone maker quotes 10, so an informed entry takes floor(10p). p must be >= 0.1 for config A to have any informed fill; `validate()` accepts (0, 1] because that bound belongs to one experiment, and ACT-A catches an inert trader in A. At p < 1 config A stays two-sided at the end of each step, so the 2026-11-25 note that S is 0 by construction in A no longer holds there; MK3 may become evaluable in A (reported only). The grid uses p in {0.5, 0.25}. Every fill in A is still an entry at least `entry_threshold_ticks` against the maker, so P1's sign is unaffected; only its size falls.
- Every informed seat in a config shares one p (the thresholds file's "one parameter set" rule).
- Configs that omit the key read 1.0, so existing configs keep their behaviour. Their canonical JSON gains the key, which changes their config hashes; that is recorded, not hidden.

## Alternatives considered

- **ST3-F on quiet-regime steps only** (advisor review 5, path A): rejected by the user. D1 shows quiet steps go one-sided too, so it addresses only part of the cause, and it changes a threshold after seeing data.
- **Passive (resting) informed orders:** rejected; it breaks INF-PX and the picking-off mechanism of spec 4.6.
- **Small `order_qty` alone:** tried (order_qty 2): ST3-F passes, ANCHOR-F fails, and ANCHOR-F is badly underpowered there at n = 100.
- **A fixed per-step share of the maker's quote, or of top-of-book only:** top-of-book only would let a seat empty the best level every step, which is the failure being fixed.
- **Changing market or noise defaults:** forbidden; it reopens the Phase 2 gate.
- **A `BookView::quantityAtOrBetter(side, limit)` helper:** cleaner, but a public header change; `depth` with SIZE_MAX suffices.
- **An integer participation field (per mille):** removes the floor-of-double hazard (`floor(0.29 * 100) == 28`); rejected to keep the config style. The grid values 0.5 and 0.25 are exact binary fractions, so the grid is not affected.
- **Not a volume-participation slicer** (out of scope, spec section 2): this caps each order against standing depth, not against traded volume.

## Outcome (2026-11-26)

- p = 0.5 lives in the committed configs (`configs/phase3_*.json`, path-B point b01), not as the `config.hpp` default, which stays 1.0 (no limit).
- The participation limit raised ST3-F against paired p = 1 baselines (0.938-0.976 to 0.978-0.989 on seeds 601-700) but did not reach 0.99: Phase 3 attempt 1 fails ST3-F (pooled 0.981). The limit alone did not close the gap.
- DX-2 (decisions.md 2026-11-26) checks the per-seat bound in the data: on b01 (seeds 601-700) an informed seat was never the last taker of an emptied side (0 of 16,679 one-sided steps; noise market orders 88%, institutional children 12%). That zero holds by construction (floor(p x D) < D, makers act before arrivals, informed and institutional traders never cancel), so it is the guarantee confirmed, not evidence of cause. Informed seats took from the emptied side in 67.8% of one-sided steps, so they thin it and noise or institutional flow takes the last share. The two-sided share falls with informed seats (M 0.9999 with none, P-on 0.9961 with one, F 0.9812 with three), which suggests most of the gap comes with informed flow. ST3-F's cause is not established.
