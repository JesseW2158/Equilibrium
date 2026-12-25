#pragma once
// The learner's payoff u = P - eta * mean_t(q^2) and its scaling (ADR-005, ADR-011 s2).

#include <cstdint>

#include "equilibrium/run_summary.hpp"

namespace equilibrium {

// P: PnlFund = final_pnl_fund, Edge = edge_fund (ADR-011 s2, decision U3).
enum class PayoffEstimator : std::uint8_t { PnlFund, Edge };

struct ClipCounts {
    std::int64_t evaluations = 0;
    std::int64_t clipped_high = 0;
    std::int64_t clipped_low = 0;

    bool operator==(const ClipCounts&) const = default;
};

[[nodiscard]] double payoff(const AgentSummary& seat, PayoffEstimator estimator, double eta);

// clamp(u / scale, -1, 1), counting the evaluation and, by sign, a clip. scale > 0.
[[nodiscard]] double scaledPayoff(double u, double scale, ClipCounts& counts);

}  // namespace equilibrium
