#pragma once
// Exogenous noise order flow. See ADR-002, ADR-004 and spec 4.3.
//
// Noise is drawn in two stages so that its random numbers never depend on the
// book (common random numbers, ADR-004):
//   1. drawStep() draws every variate of every noise order of the step from the
//      Noise stream, before any of them is priced.
//   2. When the order's arrival slot comes up, the engine prices it against the
//      book's reference price at that moment with noiseLimitPrice().
// All noise orders belong to the noise account, AgentId 0.

#include <cstdint>
#include <optional>
#include <vector>

#include "equilibrium/config.hpp"
#include "equilibrium/rng.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

// One noise order before it is priced.
struct NoiseIntent {
    Side side = Side::Buy;
    bool market = false;              // a Market order; otherwise a GTC Limit order
    double offset_ticks = 0.0;        // >= 0; distance from the reference price (Limit only)
    Qty qty = 1;                      // noiseOrderQty() of the raw draw
    std::int64_t lifetime_steps = 1;  // noiseLifetimeSteps() of the raw draw (Limit only)

    bool operator==(const NoiseIntent&) const = default;
};

class NoiseFlow {
public:
    // Precondition: config passed validate(). `rng` is the run's Noise stream.
    NoiseFlow(const NoiseConfig& config, Rng rng);

    // This step's noise orders. Draws, in this order:
    //   count = poisson(arrival_rate)
    //   then, for each order, exactly:
    //     side   = bernoulli(0.5) ? Buy : Sell                 (1 engine output)
    //     market = bernoulli(p_market)                         (1)
    //     offset = exponential(offset_mean_ticks)              (1)
    //     size   = lognormal(size_log_mu, size_log_sigma)      (2)
    //     life   = exponential(lifetime_mean_steps)            (1)
    // Every variate is drawn whether it is used or not: a Market order still
    // draws an offset and a lifetime.
    [[nodiscard]] std::vector<NoiseIntent> drawStep();

private:
    NoiseConfig config_;
    Rng rng_;
};

// Limit price for a noise order (ADR-002), rounded away from the touch:
// a buy at floor(reference - offset), a sell at ceil(reference + offset).
// nullopt if that price is outside [kMinPriceTicks, kMaxPriceTicks]; the engine
// then drops the order (its variates were already drawn).
// With offset 0 and an integer reference, a buy is priced at the reference, so a
// buy is never priced above the reference and a sell never below it.
// Preconditions: offset_ticks >= 0 and finite; reference_price finite.
[[nodiscard]] std::optional<Price> noiseLimitPrice(Side side, double offset_ticks,
                                                   double reference_price) noexcept;

// clamp(round(raw_size), 1, max_order_qty), rounding half away from zero.
// Precondition: raw_size >= 0 (it is a lognormal draw); 1 <= max_order_qty <= kMaxOrderQty.
[[nodiscard]] Qty noiseOrderQty(double raw_size, Qty max_order_qty) noexcept;

// max(1, ceil(raw_lifetime)). Precondition: raw_lifetime >= 0 and finite.
[[nodiscard]] std::int64_t noiseLifetimeSteps(double raw_lifetime) noexcept;

}  // namespace equilibrium
