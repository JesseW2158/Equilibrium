#include "equilibrium/fundamental_oracle.hpp"

#include "equilibrium/market.hpp"

namespace equilibrium {

FundamentalOracle::FundamentalOracle(const MarketGenerator& market) noexcept
    : market_(&market) {}

double FundamentalOracle::value() const noexcept {
    return market_->fundamental();
}

}  // namespace equilibrium
