#include "equilibrium/run_summary.hpp"

#include <algorithm>
#include <cassert>
#include <cstddef>

namespace equilibrium {

void SummaryAccumulator::onStep(const StepSnapshot& snapshot) {
    const std::size_t n = snapshot.agents.size();
    if (steps_ == 0) {
        summaries_.assign(n, AgentSummary{});
        peak_fund_.assign(n, 0.0);
        sum_sq_inventory_.assign(n, 0.0);
    }
    assert(n == summaries_.size());
    ++steps_;

    for (std::size_t i = 0; i < n; ++i) {
        const AgentState& a = snapshot.agents[i];
        AgentSummary& s = summaries_[i];
        assert(steps_ == 1 || s.agent == a.agent);
        s.agent = a.agent;
        s.final_inventory = a.inventory;
        s.final_cash = a.cash;
        s.final_pnl_mid = a.pnl_mid;
        s.final_pnl_fund = a.pnl_fund;
        s.volume = a.volume;
        s.fills = a.fills;

        peak_fund_[i] = std::max(peak_fund_[i], a.pnl_fund);
        s.max_drawdown_fund = std::max(s.max_drawdown_fund, peak_fund_[i] - a.pnl_fund);

        const double inventory = static_cast<double>(a.inventory);
        sum_sq_inventory_[i] += inventory * inventory;
        s.mean_sq_inventory = sum_sq_inventory_[i] / static_cast<double>(steps_);
    }
}

std::int64_t SummaryAccumulator::steps() const noexcept { return steps_; }

const std::vector<AgentSummary>& SummaryAccumulator::summaries() const noexcept {
    return summaries_;
}

}  // namespace equilibrium
