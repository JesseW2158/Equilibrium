#pragma once
// One row per agent per run, accumulated online from step snapshots. Used by the
// runner's --log summary (spec 4.10) and, later, by the demo's batch view. No
// per-step history is kept, so memory does not grow with the run length.

#include <cstdint>
#include <vector>

#include "equilibrium/step_sink.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

struct AgentSummary {
    AgentId agent;
    Qty final_inventory = 0;
    Cash final_cash = 0;
    double final_pnl_mid = 0.0;
    double final_pnl_fund = 0.0;
    // Largest fall of pnl_fund from its running peak, >= 0. The peak starts at 0,
    // the PnL before step 1.
    double max_drawdown_fund = 0.0;
    double mean_sq_inventory = 0.0;  // mean over steps of inventory^2
    Qty volume = 0;
    std::int64_t fills = 0;

    bool operator==(const AgentSummary&) const = default;
};

class SummaryAccumulator final : public StepSink {
public:
    void onStep(const StepSnapshot& snapshot) override;

    [[nodiscard]] std::int64_t steps() const noexcept;  // snapshots seen
    // One entry per account in id order, noise first. Empty before the first step.
    [[nodiscard]] const std::vector<AgentSummary>& summaries() const noexcept;

private:
    std::int64_t steps_ = 0;
    std::vector<AgentSummary> summaries_;
    std::vector<double> peak_fund_;
    std::vector<double> sum_sq_inventory_;
};

}  // namespace equilibrium
