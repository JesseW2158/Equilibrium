#include "equilibrium/run_summary.hpp"

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <limits>

namespace equilibrium {

void SummaryAccumulator::onStep(const StepSnapshot& snapshot) {
    const std::size_t n = snapshot.agents.size();
    if (steps_ == 0) {
        summaries_.assign(n, AgentSummary{});
        peak_fund_.assign(n, 0.0);
        sum_sq_inventory_.assign(n, 0.0);
        previous_inventory_.assign(n, 0);
    }
    if (n != summaries_.size()) {
        consistent_ = false;  // not an assert: it must hold in release builds too
        return;
    }
    ++steps_;
    // A non-finite gap makes the maximum infinite, and no later gap can lower that.
    const double gap = std::abs(snapshot.reference_price - snapshot.fundamental);
    max_reference_gap_ = std::isfinite(gap) ? std::max(max_reference_gap_, gap)
                                            : std::numeric_limits<double>::infinity();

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

    // Edge and inventory term (run_summary.hpp). A trade naming an account that is not in the
    // snapshot leaves both unaccumulated for this step.
    for (const TradeRecord& t : snapshot.trade_records) {
        if (t.incoming_agent.value >= n || t.resting_agent.value >= n) {
            consistent_ = false;
            return;
        }
    }

    // Inventory term: the inventory held going into this step against this step's move of V.
    // It is 0 at step 1 (no inventory yet), whatever the previous fundamental is.
    const double move = snapshot.fundamental - previous_fundamental_;
    for (std::size_t i = 0; i < n; ++i) {
        summaries_[i].inventory_fund += static_cast<double>(previous_inventory_[i]) * move;
        previous_inventory_[i] = snapshot.agents[i].inventory;
    }
    previous_fundamental_ = snapshot.fundamental;

    // Edge: every trade of the step is marked against this step's V.
    for (const TradeRecord& t : snapshot.trade_records) {
        const double sign_incoming = t.aggressor == Side::Buy ? 1.0 : -1.0;
        const double value =
            static_cast<double>(t.qty) * (snapshot.fundamental - static_cast<double>(t.price));
        summaries_[t.incoming_agent.value].edge_fund += sign_incoming * value;
        summaries_[t.resting_agent.value].edge_fund -= sign_incoming * value;
    }
}

std::int64_t SummaryAccumulator::steps() const noexcept { return steps_; }

bool SummaryAccumulator::consistent() const noexcept { return consistent_; }

double SummaryAccumulator::maxReferenceGap() const noexcept { return max_reference_gap_; }

const std::vector<AgentSummary>& SummaryAccumulator::summaries() const noexcept {
    return summaries_;
}

}  // namespace equilibrium
