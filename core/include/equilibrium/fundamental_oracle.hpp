#pragma once
// The only way an agent can learn the fundamental value. See ADR-003.
//
// Only InformedTrader (Phase 3) is constructed with a FundamentalOracle. The
// dependency guard enforces that no file under agents/ includes this header
// except informed_trader.{hpp,cpp}. Phase 3 adds lagged reads through a reviewed
// header change.

namespace equilibrium {

class MarketGenerator;

class FundamentalOracle {
public:
    // Reads `market`, which must outlive the oracle. The engine owns both.
    explicit FundamentalOracle(const MarketGenerator& market) noexcept;

    // The current fundamental value, in ticks (a double; never a book price).
    [[nodiscard]] double value() const noexcept;

private:
    const MarketGenerator* market_;
};

}  // namespace equilibrium
