#include "equilibrium/market.hpp"

#include <cmath>
#include <utility>

namespace equilibrium {

MarketGenerator::MarketGenerator(const MarketConfig& config, Rng rng)
    : config_(config),
      rng_(std::move(rng)),
      value_(static_cast<double>(config.opening_price_ticks)) {}

// Always one uniform01 (1 engine output) then one normal (2 outputs), so the path
// depends on the seed alone and never on the regime (ADR-004). The sigma used for
// the value update is that of the regime chosen in this same step.
void MarketGenerator::step() noexcept {
    const double u = rng_.uniform01();
    const double p = regime_ == Regime::Quiet ? config_.p_quiet_to_stressed
                                              : config_.p_stressed_to_quiet;
    if (u < p) regime_ = regime_ == Regime::Quiet ? Regime::Stressed : Regime::Quiet;

    const double s = regime_ == Regime::Quiet ? config_.sigma_quiet : config_.sigma_stressed;
    const double z = rng_.normal();
    value_ = value_ * std::exp((config_.drift_per_step - s * s / 2) + s * z);
    ++steps_;
}

double MarketGenerator::fundamental() const noexcept {
    return value_;
}

Regime MarketGenerator::regime() const noexcept {
    return regime_;
}

std::int64_t MarketGenerator::stepsTaken() const noexcept {
    return steps_;
}

}  // namespace equilibrium
