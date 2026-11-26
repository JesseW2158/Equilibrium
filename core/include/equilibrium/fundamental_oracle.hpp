#pragma once
// The only way an agent can learn the fundamental value. See ADR-003.
//
// Only InformedTrader (Phase 3) is constructed with a FundamentalOracle. The
// dependency guard enforces that no file under agents/ includes this header
// except informed_trader.{hpp,cpp}.
//
// One oracle per informed trader, with that trader's lag fixed at construction
// (spec 4.6: one trader sees the current value, others a value lagged by a
// configured number of steps). makeSeats builds each oracle from the informed seat's
// own config, and that trader stores it by value; no other agent can name the type.

#include <cstdint>

namespace equilibrium {

class MarketGenerator;

class FundamentalOracle {
public:
    // Reads `market`, which must outlive the oracle. The engine owns the market; each
    // InformedTrader holds its own oracle by value (copyable: a pointer and a lag).
    // Preconditions, asserted: 0 <= lag_steps <= market.maxLagSteps(), i.e. the market
    // was built to retain at least `lag_steps` steps of history. There is no default
    // lag: every caller states it (0 = the current value).
    // Decision: lag as a constructor argument. Alternative considered: a separate
    // LaggedOracle type.
    FundamentalOracle(const MarketGenerator& market, std::int64_t lag_steps) noexcept;

    // The fundamental value, in ticks (a double; never a book price), at step
    // max(0, t - lag_steps), where t is the market's current step
    // (MarketGenerator::stepsTaken()). Step 0 is V_0, the opening price. With
    // lag_steps == 0 this is the current value. Never reveals a step later than t.
    [[nodiscard]] double value() const noexcept;

    [[nodiscard]] std::int64_t lagSteps() const noexcept;

private:
    const MarketGenerator* market_;
    std::int64_t lag_steps_;
};

}  // namespace equilibrium
