#pragma once
// The fundamental value and the volatility regime. See ADR-002 and spec 4.3.
//
// Owned by the engine. Agents never see this type: the fundamental reaches the
// informed traders only through FundamentalOracle (ADR-003), and the dependency
// guard forbids every file under agents/ from including this header.

#include <cstdint>

#include "equilibrium/config.hpp"
#include "equilibrium/rng.hpp"

namespace equilibrium {

enum class Regime : std::uint8_t { Quiet, Stressed };

class MarketGenerator {
public:
    // Precondition: config passed validate(). `rng` is the run's Fundamental stream
    // (ADR-004). Starts at step 0 in the Quiet regime with V_0 = opening_price_ticks.
    MarketGenerator(const MarketConfig& config, Rng rng);

    // Advances one step, in this order:
    //   1. Regime: u = uniform01(); switch regime if u < p, where p is
    //      p_quiet_to_stressed in Quiet and p_stressed_to_quiet in Stressed.
    //   2. Value: z = normal(); V = V * exp((mu - s^2 / 2) + s * z), with s the
    //      sigma of the regime chosen in 1 and mu = drift_per_step.
    // Exactly three engine outputs per call, whatever the state, so the path
    // depends on the seed alone (ADR-004).
    void step() noexcept;

    [[nodiscard]] double fundamental() const noexcept;  // V after the last step(), in ticks
    [[nodiscard]] Regime regime() const noexcept;
    [[nodiscard]] std::int64_t stepsTaken() const noexcept;

private:
    MarketConfig config_;
    Rng rng_;
    double value_;
    Regime regime_ = Regime::Quiet;
    std::int64_t steps_ = 0;
};

}  // namespace equilibrium
