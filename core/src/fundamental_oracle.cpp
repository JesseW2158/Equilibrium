#include "equilibrium/fundamental_oracle.hpp"

#include <cassert>

#include "equilibrium/market.hpp"

namespace equilibrium {

FundamentalOracle::FundamentalOracle(const MarketGenerator& market,
                                     std::int64_t lag_steps) noexcept
    : market_(&market), lag_steps_(lag_steps) {
    assert(0 <= lag_steps && lag_steps <= market.maxLagSteps());
}

double FundamentalOracle::value() const noexcept {
    const std::int64_t t = market_->stepsTaken();
    return market_->fundamentalAt(t > lag_steps_ ? t - lag_steps_ : 0);
}

std::int64_t FundamentalOracle::lagSteps() const noexcept {
    return lag_steps_;
}

}  // namespace equilibrium
