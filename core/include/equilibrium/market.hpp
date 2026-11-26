#pragma once
// The fundamental value and the volatility regime. See ADR-002 and spec 4.3.
//
// Owned by the engine. Agents never see this type: the fundamental reaches the
// informed traders only through FundamentalOracle (ADR-003), and the dependency
// guard forbids every file under agents/ from including this header.

#include <cstdint>
#include <vector>

#include "equilibrium/config.hpp"
#include "equilibrium/rng.hpp"

namespace equilibrium {

enum class Regime : std::uint8_t { Quiet, Stressed };

class MarketGenerator {
public:
    // Precondition: config passed validate(). `rng` is the run's Fundamental stream
    // (ADR-004). Starts at step 0 in the Quiet regime with V_0 = opening_price_ticks.
    //
    // `max_lag_steps` >= 0 is the largest lag any FundamentalOracle on this market
    // will use (the engine passes the largest informed lag_steps in its config, 0 if
    // none). The generator keeps the last max_lag_steps + 1 values (steps t -
    // max_lag_steps .. t) in a ring buffer of that fixed size: memory is bounded
    // however long the run (the Phase 8 demo has no step limit). Retaining history
    // does not change the path: step() draws exactly what it drew before.
    // Precondition, asserted: max_lag_steps >= 0. There is no default: every caller
    // states it (0 keeps only the current value).
    // Decision: constructor argument. Alternatives considered: a separate retainHistory(n) call
    // before the first step (a window that can be forgotten), or keeping the whole
    // path (unbounded; rejected for the demo).
    MarketGenerator(const MarketConfig& config, Rng rng, std::int64_t max_lag_steps);

    // Advances one step, in this order:
    //   1. Regime: u = uniform01(); switch regime if u < p, where p is
    //      p_quiet_to_stressed in Quiet and p_stressed_to_quiet in Stressed.
    //   2. Value: z = normal(); V = V * exp((mu - s^2 / 2) + s * z), with s the
    //      sigma of the regime chosen in 1 and mu = drift_per_step.
    // Exactly three engine outputs per call, whatever the state, so the path
    // depends on the seed alone (ADR-004).
    void step() noexcept;

    [[nodiscard]] double fundamental() const noexcept;  // V after the last step(), in ticks

    // V at `step`, in ticks. Precondition (asserted): max(0, stepsTaken() -
    // maxLagSteps()) <= step <= stepsTaken(). fundamentalAt(stepsTaken()) == fundamental(); step 0 is
    // V_0. Used by FundamentalOracle; the engine and sinks may use it too.
    [[nodiscard]] double fundamentalAt(std::int64_t step) const noexcept;
    [[nodiscard]] std::int64_t maxLagSteps() const noexcept;
    [[nodiscard]] Regime regime() const noexcept;
    [[nodiscard]] std::int64_t stepsTaken() const noexcept;

private:
    MarketConfig config_;
    Rng rng_;
    double value_;
    Regime regime_ = Regime::Quiet;
    std::int64_t steps_ = 0;
    std::int64_t max_lag_steps_;
    std::vector<double> history_;  // ring of max_lag_steps_ + 1 values; V_t at index
                                   // t % history_.size()
};

}  // namespace equilibrium
