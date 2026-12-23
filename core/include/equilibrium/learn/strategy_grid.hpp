#pragma once
// The learner's strategy grid (ADR-011 s1): placement {Improve, Join, Behind} x
// s {1, 4} x f {0, 1}. Index k = 4 * p + 2 * si + fi (p = 0, 1, 2 for Improve, Join,
// Behind; si = 0, 1 for s = 1, 4; fi = 0, 1 for f = 0, 1). Every output uses it.

#include <cstddef>

#include "equilibrium/config.hpp"
#include "equilibrium/dealer/quote_params.hpp"

namespace equilibrium {

inline constexpr std::size_t kNumStrategies = 12;

// Precondition: k < kNumStrategies.
[[nodiscard]] QuoteParams strategyAt(std::size_t k);

// base with its placement, skew_multiplier and floor_multiplier replaced by p's.
[[nodiscard]] CompetitiveDealerConfig withStrategy(CompetitiveDealerConfig base,
                                                   const QuoteParams& p);

}  // namespace equilibrium
