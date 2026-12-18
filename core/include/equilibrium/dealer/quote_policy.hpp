#pragma once
// QuotePolicy (ADR-010 s2, s4): owns the dealer's three estimators and the m0 state, and
// turns a BookView plus the dealer's inventory into the plain QuoteInputs that QuoteBuilder
// consumes. It submits nothing and draws no random number.
//
// inputs() is called once per step, at the dealer's act in step t (t = view.step()). It
//   1. reads the tape trades it has not seen, by seq, in order, and stops at the first
//      trade of step t or later: a trade of step t can be on the tape at a maker's act (an
//      earlier maker's crossing), and it is not information for step t - 1's volume nor for
//      OFI(t). It is read at step t + 1. Each trade read goes to OrderFlowImbalance, and the
//      aggressor volume of step t - 1 is summed by side;
//   2. feeds AdverseSelectionEstimator step t - 1 with that volume and
//      pre_arrival_ref[t - 1] (nothing at step 1, so step 2 feeds step 1; the observation of
//      step s enters at step s + h + 1);
//   3. feeds VolatilityEstimator ref[t - 1] - ref[t - 2] when t >= 3;
//   4. takes the rivals from bestExcludingSelf();
//   5. sets m0: the mid of the rivals when both sides exist, else the fallback chain
//      (the last trade price, then the previous m0, then the opening price given at
//      construction). The previous m0 is the m0 of the previous act, never m = m0 + beta *
//      OFI, so beta * OFI is not counted twice;
//   6. fills QuoteInputs with ofi = OFI.value(t), sigma, a, beta and the inventory.
// Calling inputs() again for a step it has already played re-reads the book and the view
// but feeds nothing again.
//
// Contract: the view carries the pre-arrival reference series (BookView's six-argument
// constructor). When the series is shorter than t - 1 the feeding is skipped and
// consistent() goes false for good.

#include <cstdint>
#include <optional>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/dealer/estimators.hpp"
#include "equilibrium/dealer/quote_builder.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

class QuotePolicy {
public:
    // `opening_price` is the last link of the m0 fallback chain (the market's opening price).
    QuotePolicy(const CompetitiveDealerConfig& config, double opening_price);

    [[nodiscard]] QuoteInputs inputs(const BookView& view, Qty inventory);

    [[nodiscard]] const OrderFlowImbalance& orderFlow() const noexcept { return ofi_; }
    [[nodiscard]] const VolatilityEstimator& volatility() const noexcept { return volatility_; }
    [[nodiscard]] const AdverseSelectionEstimator& adverseSelection() const noexcept {
        return adverse_;
    }
    // The m0 of the latest act (the mid, or the fallback that stood in for it).
    [[nodiscard]] std::optional<double> lastM0() const noexcept { return last_m0_; }
    // The policy's own feeding was complete, and all three estimators report consistent.
    [[nodiscard]] bool consistent() const noexcept;
    [[nodiscard]] bool feedingConsistent() const noexcept { return feeding_ok_; }

private:
    double beta_;
    double opening_price_;
    OrderFlowImbalance ofi_;
    VolatilityEstimator volatility_;
    AdverseSelectionEstimator adverse_;
    std::uint64_t last_seq_ = 0;       // the newest tape trade read
    std::int64_t last_step_ = 0;       // the latest step fed
    std::optional<double> last_m0_;      // this step's m0
    std::optional<double> previous_m0_;  // the m0 of the step before (the chain's second link)
    bool feeding_ok_ = true;
};

}  // namespace equilibrium
