#include "equilibrium/noise_flow.hpp"

#include <algorithm>
#include <cassert>
#include <cmath>
#include <utility>

namespace equilibrium {

NoiseFlow::NoiseFlow(const NoiseConfig& config, Rng rng)
    : config_(config), rng_(std::move(rng)) {}

// Every variate of every order is drawn, in the documented order, whether or not
// it will be used (ADR-004). The two sizes below go through the helpers, which
// consume no randomness.
std::vector<NoiseIntent> NoiseFlow::drawStep() {
    const std::int64_t count = rng_.poisson(config_.arrival_rate);
    std::vector<NoiseIntent> orders;
    orders.reserve(static_cast<std::size_t>(count));
    for (std::int64_t i = 0; i < count; ++i) {
        NoiseIntent intent;
        intent.side = rng_.bernoulli(0.5) ? Side::Buy : Side::Sell;
        intent.market = rng_.bernoulli(config_.p_market);
        intent.offset_ticks = rng_.exponential(config_.offset_mean_ticks);
        const double size = rng_.lognormal(config_.size_log_mu, config_.size_log_sigma);
        intent.qty = noiseOrderQty(size, config_.max_order_qty);
        const double life = rng_.exponential(config_.lifetime_mean_steps);
        intent.lifetime_steps = noiseLifetimeSteps(life);
        orders.push_back(intent);
    }
    return orders;
}

// floor/ceil in double, then a range check in double, then the conversion: an
// out-of-range double is never converted to an integer (undefined behaviour). The
// check is written so that NaN fails it. Both bounds are exactly representable.
std::optional<Price> noiseLimitPrice(Side side, double offset_ticks,
                                     double reference_price) noexcept {
    assert(std::isfinite(offset_ticks) && offset_ticks >= 0.0);
    assert(std::isfinite(reference_price));
    const double raw = side == Side::Buy ? std::floor(reference_price - offset_ticks)
                                         : std::ceil(reference_price + offset_ticks);
    if (!(raw >= static_cast<double>(kMinPriceTicks) &&
          raw <= static_cast<double>(kMaxPriceTicks))) {
        return std::nullopt;
    }
    return static_cast<Price>(raw);
}

// Clamp in double to [1, max], then round half away from zero (std::round), then
// convert. The comparisons send NaN to 1, so the conversion is always in range.
Qty noiseOrderQty(double raw_size, Qty max_order_qty) noexcept {
    assert(raw_size >= 0.0);
    assert(max_order_qty >= kMinOrderQty && max_order_qty <= kMaxOrderQty);
    const double max_size = static_cast<double>(max_order_qty);
    double clamped = 1.0;
    if (raw_size > 1.0) clamped = raw_size < max_size ? raw_size : max_size;
    return static_cast<Qty>(std::round(clamped));
}

// ceil(raw), at least 1. raw is clamped in double to kMaxLifetime before the
// conversion so that no out-of-range double is converted. 1e15 is far above any run
// length (validate() caps steps at 10^6) and exactly representable, and an order
// that lives that long is indistinguishable from one that lives for ever.
std::int64_t noiseLifetimeSteps(double raw_lifetime) noexcept {
    assert(std::isfinite(raw_lifetime) && raw_lifetime >= 0.0);
    constexpr double kMaxLifetime = 1e15;
    double clamped = 1.0;
    if (raw_lifetime > 1.0) clamped = raw_lifetime < kMaxLifetime ? raw_lifetime : kMaxLifetime;
    return std::max<std::int64_t>(1, static_cast<std::int64_t>(std::ceil(clamped)));
}

}  // namespace equilibrium
