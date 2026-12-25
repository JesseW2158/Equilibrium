#include "equilibrium/learn/payoff.hpp"

#include <cassert>

namespace equilibrium {

double payoff(const AgentSummary& seat, PayoffEstimator estimator, double eta) {
    const double p = estimator == PayoffEstimator::Edge ? seat.edge_fund : seat.final_pnl_fund;
    return p - eta * seat.mean_sq_inventory;
}

double scaledPayoff(double u, double scale, ClipCounts& counts) {
    assert(scale > 0.0);
    ++counts.evaluations;
    const double x = u / scale;
    if (x > 1.0) {
        ++counts.clipped_high;
        return 1.0;
    }
    if (x < -1.0) {
        ++counts.clipped_low;
        return -1.0;
    }
    return x;
}

}  // namespace equilibrium
