#pragma once
// The competitive dealer (ADR-010 s2, s7). See CompetitiveDealerConfig for the model.
//
// Every step, in the maker phase: it cancels all its own resting orders, asks QuotePolicy
// for the inputs and QuoteBuilder for the quote, and posts at most one bid and one ask. This
// is cancel and repost every step, as the fixed-spread maker does (ADR-010 s2, order
// lifecycle). Quotes are post-only by construction (QuoteBuilder), so the dealer never
// takes liquidity. It uses no random numbers: its quote is a pure function of its state and
// the view. onFill tracks inventory (every fill of its orders is delivered, so it equals the
// ledger's at every act).
//
// diagnostics() is read once per run, after the last step, and exported by the runner
// (ADR-010 s7). It carries counts, shares and samples only; it never changes the dealer.

#include <cstdint>
#include <optional>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/dealer/quote_builder.hpp"
#include "equilibrium/dealer/quote_params.hpp"
#include "equilibrium/dealer/quote_policy.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

// Quantile p in [0, 1] of `samples` (p clamped), by linear interpolation between order
// statistics at position p * (n - 1). 0 for an empty sample.
[[nodiscard]] double quantile(const std::vector<double>& samples, double p);

// Plain data. Every share is a count divided by steps_acted (0 when no step was played).
struct DealerDiagnostics {
    std::int64_t steps_acted = 0;   // calls of act()
    std::int64_t steps_quoted = 0;  // steps in which at least one side was posted

    // Independent re-check at each posted quote, recomputed from the inputs and not from
    // the builder's flags: bid <= floor(r - w) and ask >= ceil(r + w). Expected 0.
    std::int64_t floor_violations = 0;

    std::int64_t floor_binding_steps = 0;     // the floor is the price on some side
    std::int64_t fallback_steps = 0;          // a rival side was empty
    std::int64_t limit_binding_steps = 0;     // room on a side below quote_qty
    std::int64_t fractional_shift_steps = 0;  // the shift is not a whole number of ticks
    std::int64_t small_rival_steps = 0;       // the best rival level on a side with a rival
                                              // holds less than quote_qty shares (the
                                              // dealer's own orders excluded)
    double floor_binding_share = 0.0;
    double fallback_share = 0.0;
    double limit_binding_share = 0.0;
    double fractional_shift_share = 0.0;
    double small_rival_share = 0.0;

    double sigma_mean = 0.0;  // mean of the volatility estimate at each act

    // One sample per act: kappa = s * gamma * sigma^2 * h, and |shift| in ticks. For the
    // quantiles 0.05, 0.5 and 0.95 at the end of the run (see quantile()). Memory: 16 bytes
    // per step (160 kB at 10,000 steps).
    std::vector<double> kappa_samples;
    std::vector<double> abs_shift_samples;

    // The volume-weighted mean of the markout observations of steps >= 501, from the
    // estimator's own stream; empty when there is none.
    std::optional<double> raw_markout_mean_after_burnin;

    bool ofi_consistent = true;
    bool volatility_consistent = true;
    bool adverse_selection_consistent = true;
    bool policy_consistent = true;  // the policy's feeding was complete (all views had the series)
    std::int64_t builder_violations = 0;  // quotes in which QuoteBuilder set `violation`

    // The four estimator flags together (OFI, volatility, adverse selection, the policy).
    [[nodiscard]] bool estimatorsConsistent() const noexcept;
};

class CompetitiveDealer final : public Agent {
public:
    // Precondition: config passed validate(). `opening_price` is the market's opening
    // price, the last link of the m0 fallback chain.
    CompetitiveDealer(const CompetitiveDealerConfig& config, double opening_price);

    [[nodiscard]] AgentAction act(const BookView& view) override;
    void onFill(const Fill& fill) override;

    [[nodiscard]] Qty inventory() const noexcept { return inventory_; }
    [[nodiscard]] const QuotePolicy& policy() const noexcept { return policy_; }
    [[nodiscard]] DealerDiagnostics diagnostics() const;

private:
    void record(const BookView& view, const QuoteInputs& inputs, const Quote& quote);
    [[nodiscard]] bool smallRival(const BookView& view, Side side, Price rival) const;

    CompetitiveDealerConfig config_;
    QuoteParams params_;
    QuoteBuilder builder_;
    QuotePolicy policy_;
    Qty inventory_ = 0;

    std::int64_t steps_acted_ = 0;
    std::int64_t steps_quoted_ = 0;
    std::int64_t floor_violations_ = 0;
    std::int64_t floor_binding_steps_ = 0;
    std::int64_t fallback_steps_ = 0;
    std::int64_t limit_binding_steps_ = 0;
    std::int64_t fractional_shift_steps_ = 0;
    std::int64_t small_rival_steps_ = 0;
    std::int64_t builder_violations_ = 0;
    double sigma_sum_ = 0.0;
    std::vector<double> kappa_samples_;
    std::vector<double> abs_shift_samples_;
};

}  // namespace equilibrium
