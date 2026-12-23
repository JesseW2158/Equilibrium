#include "equilibrium/learn/strategy_grid.hpp"

#include <cassert>

namespace equilibrium {

QuoteParams strategyAt(std::size_t k) {
    assert(k < kNumStrategies);
    constexpr Placement kPlacements[] = {Placement::Improve, Placement::Join, Placement::Behind};
    return {kPlacements[k / 4], (k / 2) % 2 == 0 ? 1.0 : 4.0, k % 2 == 0 ? 0.0 : 1.0};
}

CompetitiveDealerConfig withStrategy(CompetitiveDealerConfig base, const QuoteParams& p) {
    base.placement = p.placement;
    base.skew_multiplier = p.skew_multiplier;
    base.floor_multiplier = p.floor_multiplier;
    return base;
}

}  // namespace equilibrium
