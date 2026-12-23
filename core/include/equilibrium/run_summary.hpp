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
    // The split of final_pnl_fund (ADR-009 s1). With V_t the step's fundamental, p a trade's
    // price and q its quantity:
    //   edge_fund      E = sum over the account's trades of s * q * (V_t - p), V_t of the step
    //                  the trade is in; s = +1 for a buy, -1 for a sell: the incoming account
    //                  buys if the aggressor is Buy, the resting account takes the other side.
    //   inventory_fund H = sum over steps t of q_{t-1} * (V_t - V_{t-1}), q_{t-1} the account's
    //                  inventory in the previous snapshot (0 before step 1, so V_0 is not used).
    // E + H = final_pnl_fund up to rounding, because cash + q * V telescopes. Computed in
    // double; E is never computed as final_pnl_fund - H. A trade between the noise account
    // and itself nets to 0.
    double edge_fund = 0.0;
    double inventory_fund = 0.0;

    bool operator==(const AgentSummary&) const = default;
};

class SummaryAccumulator final : public StepSink {
public:
    void onStep(const StepSnapshot& snapshot) override;

    [[nodiscard]] std::int64_t steps() const noexcept;  // snapshots seen
    // One entry per account in id order, noise first. Empty before the first step.
    [[nodiscard]] const std::vector<AgentSummary>& summaries() const noexcept;
    // False once a snapshot changed the number of accounts (that step is not accumulated) or
    // a trade named an account that is not in the snapshot (no edge or inventory term is
    // accumulated for that step). No out-of-range access, in any build.
    [[nodiscard]] bool consistent() const noexcept;
    // Largest |reference_price - fundamental| over the snapshots accumulated; 0 before the
    // first. A non-finite gap is returned as +infinity.
    [[nodiscard]] double maxReferenceGap() const noexcept;

private:
    bool consistent_ = true;
    double max_reference_gap_ = 0.0;
    double previous_fundamental_ = 0.0;
    std::vector<Qty> previous_inventory_;
    std::int64_t steps_ = 0;
    std::vector<AgentSummary> summaries_;
    std::vector<double> peak_fund_;
    std::vector<double> sum_sq_inventory_;
};

}  // namespace equilibrium
