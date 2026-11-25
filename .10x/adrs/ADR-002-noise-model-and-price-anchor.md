# ADR-002: Noise model and price anchor

**Status:** Accepted (Phase 0, advisor review 2026-11-12); wording amended 2026-11-13 (Phase 2 header review)
**Date:** 2026-11-11, revised 2026-11-12 after advisor review
**Spec:** sections 2 (C1), 4.3

## Context

In the brief, the naive maker quotes around mid while noise flow is described once as marketable and once as "offset from mid". If only makers rest orders, mid is the makers' own quotes and nothing anchors the price. If noise were priced off the fundamental instead, noise would carry the secret and there would be little adverse selection left to study.

## Decision

**Fundamental value.** Geometric Brownian motion with time step `dt = 1` step:
`V_t = V_{t-1} * exp((mu - sigma_s^2 / 2) + sigma_s * Z_t)`, `Z_t ~ N(0, 1)`. `V` is a `double` in ticks and never enters the book. `mu` and `sigma_s` are per step.

**Volatility regime.** Two states, quiet and stressed, each with its own `sigma`. A run starts quiet. Each step the regime switches with a fixed probability that depends on the current state (`p_quiet_to_stressed`, `p_stressed_to_quiet`). Two probabilities rather than one, so that stressed periods can be rare and short; with one symmetric probability the market would be stressed half the time. This amends the spec's "fixed per-step switch probability"; the user approved the change on 2026-11-12, and the spec was updated to match.

**Bounded path.** `validate()` requires `4 * sigma_stressed * sqrt(steps) + |mu| * steps <= ln 10`, so a four-sigma path of `V` stays within about a factor of ten of the opening price (the GBM `-sigma^2/2` term widens the downside bound to `ln 10 + 0.17`, a factor of about 11.8). This keeps `V` away from 0 and from the integer price range (ADR-001).

**Noise flow, each step.**

- The number of orders is `Poisson(arrival_rate)`.
- Each order: side is buy or sell with probability 1/2; it is a market order with probability `p_market`, otherwise a GTC limit order.
- Limit price: `offset ~ Exp(mean offset_mean_ticks)`, a buy at `floor(ref - offset)` and a sell at `ceil(ref + offset)`, where `ref` is the book's reference price (mid if both sides exist, else last trade, else the configured opening price). Rounding away from the touch as in ADR-001. A buy can therefore never be priced above `ref`, nor a sell below it. *(Wording amended 2026-11-13; see the amendment below.)*
- Size: `clamp(round(LogNormal(size_log_mu, size_log_sigma)), 1, max_order_qty)` shares.
- A limit price outside `[1, kMaxPriceTicks]` (ADR-001) means the order is dropped. Its variates have still been drawn, so the stream stays in step.
- Lifetime: `max(1, ceil(Exp(mean lifetime_mean_steps)))` steps. The engine cancels the order when it expires, so resting depth reaches a stationary level instead of growing for ever.
- Every noise variate is drawn for every order whether it is used or not (a market order still draws an offset and a lifetime). Noise therefore consumes the same random numbers whatever the state of the book; see ADR-004 on common random numbers.

**The anchor.** Noise is priced off the book, never off `V`. Fundamental value reaches the price only through the informed traders (Phase 3). With informed traders switched off the price is a random walk driven by noise imbalance; with them on, it should track `V`. Phase 3 measures exactly that (`|mid - V|` with and without informed traders).

**Ledger.** All noise orders belong to `AgentId{0}`. One account keeps conservation exact and gives a free "dumb money" PnL line. It is exempt from self-trade prevention (ADR-001).

## Consequences

- The book has depth from the first step without any maker, so a maker's quotes compete with something.
- Seven noise parameters (`NoiseConfig`) must be set so that depth and spread are stationary. The Phase 2 stationarity check over at least 100 seeds is a gate for everything after it.
- `ref` is the book's own mid, so noise reinforces wherever the price currently is. Mean reversion toward `V` comes only from informed trading. That is the intended mechanism, and it is stated as a modelling choice in the limitations.

## Alternatives considered

- **Market orders only:** the level-2 book would hold only maker quotes, and nothing to compete with.
- **Noise limit prices around `V`:** leaks the fundamental into the book and removes most of the adverse selection the project is about.
- **One symmetric regime switch probability (original spec wording):** forces half the time to be stressed. The two-probability form is a strict generalisation (equal probabilities recover the old form).

**Defaults** in `config.hpp` are provisional placeholders. For example, stressed volatility is about 10 ticks per step against a 4-tick mean offset. They are settled at the Phase 2 stationarity gate and the Phase 3 tracking gate, and tests do not pin them.

## Amendment, 2026-11-13 (Phase 2 header review)

**Change.** "A buy can never be priced at or above `ref`" now reads "never above". `Rng::exponential` can return exactly 0 (when `uniform01()` returns 0), and with an integer `ref` a buy is then priced at `floor(ref - 0) = ref`. That order cannot cross a two-sided book, because a mid that is an integer lies at least one tick below the best ask. When one side is empty, `ref` is the last trade or the opening price, and a noise limit order may cross the remaining side; that is allowed, since noise both rests and hits.

**Why.** Wording only: the formula was right and is unchanged. Flagged in the Phase 1 reviews and carried in `handoff.md`.
