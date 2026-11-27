#pragma once
// The competitive dealer's three estimators (ADR-010 s2 and s4). Plain classes with no
// Agent dependency, reset by construction (a new object is a new run). They work in double
// ticks and never produce a Price (ADR-001): the dealer turns a double into a price only
// through the finite-checked floor and ceil in QuoteBuilder.

#include <cstddef>
#include <cstdint>
#include <deque>
#include <optional>
#include <span>
#include <vector>

#include "equilibrium/agent.hpp"

namespace equilibrium {

// Order-flow imbalance over the last W steps of the public tape:
//   value(t) = (buy volume - sell volume) / total volume, over trades in steps t-W .. t-1,
// and 0 when there is no volume. A trade from step t never enters value(t): it is not
// information the dealer has at its act in step t. Steps without trades count toward the
// window. "Buy" and "sell" are the aggressor side.
//
// Contract, checked: trades are added in nondecreasing step order with qty >= 0, and the
// window is >= 1 (a smaller one is clamped to 1). A violation clears consistent() for good
// and the offending input is ignored. Memory and cost: add() drops steps below
// (latest step) - W, so at most W+1 steps are kept and value() costs O(W). value(t) is
// exact for any t above the latest added step (the dealer's use) and for any t whose window
// is still stored; queries far below the latest step are not supported.
class OrderFlowImbalance {
public:
    explicit OrderFlowImbalance(std::int64_t window_steps);

    void add(const PublicTrade& trade);

    [[nodiscard]] double value(std::int64_t step) const;
    [[nodiscard]] bool consistent() const noexcept { return consistent_; }
    [[nodiscard]] std::size_t storedSteps() const noexcept { return steps_.size(); }

private:
    struct StepVolume {
        std::int64_t step;
        double buy;
        double sell;
    };
    std::int64_t window_;
    bool consistent_ = true;
    bool any_trade_ = false;
    std::int64_t latest_step_ = 0;
    std::deque<StepVolume> steps_;  // one entry per step with trades, ascending
};

// EWMA of squared first differences of the pre-arrival reference, decay
// lambda = 2^(-1/half_life) per step, starting at prior^2. sigma() = sqrt(EWMA).
// A non-finite difference is a violation (consistent() goes false) and is ignored; a bad
// constructor argument (half-life not finite and > 0, prior not finite and >= 0) is a
// violation too and is replaced by a safe value (half-life 1, prior 0).
class VolatilityEstimator {
public:
    VolatilityEstimator(double prior_sigma, double half_life_steps);

    // One first difference pre_arrival_ref[t] - pre_arrival_ref[t-1], one step at a time.
    void update(double difference);

    [[nodiscard]] double sigma() const;
    [[nodiscard]] bool consistent() const noexcept { return consistent_; }

private:
    bool consistent_ = true;
    double lambda_;
    double variance_;
};

// One markout observation: `value` is the markout against the passive side, in ticks per
// share, and `shares` is the aggressor volume it covers.
struct Observation {
    std::int64_t step = 0;  // the step of the aggressor trades (not the step it is emitted)
    double value = 0.0;
    double shares = 0.0;
};

// Adverse-selection estimator (ADR-010 s4). Per (step, side) with nonzero aggressor volume
// it emits one observation: value ref[t+h] - ref[t] for buys and ref[t] - ref[t+h] for
// sells, shares equal to that side's volume. An observation from step t exists only once
// ref[t+h] is known, so it is emitted by feedStep(t + h, ...). The dealer at its act in
// step s sees steps 1..s-1, so it feeds step s-1 there, which emits the observations of
// step s-1-h: "a markout observation enters at step t+h+1".
//
// Every observation, from feedStep or from observe(), updates the EWMA by
//   weight = 1 - (1 - 1/N)^n,  raw += weight * (value - raw)
// (so updates of n1 and n2 shares with one value equal one update of n1 + n2), and, when
// its step is >= burn_in_from, the volume-weighted running mean. raw() is the EWMA, which
// may be negative; a() = max(0, raw()).
//
// Contract, checked: the first step fed is 1 and each next one is exactly last + 1; volumes
// are finite and >= 0, the reference is finite; observations have finite value and
// shares >= 0; h >= 1, N finite and >= 1, prior finite. A violation clears consistent()
// for good and the input is ignored, so raw() and a() never become non-finite. A bad
// constructor argument is replaced by a safe value (h 1, N 1, prior 0) and also clears
// the flag. The pending buffer holds at most h+1 steps.
class AdverseSelectionEstimator {
public:
    static constexpr std::int64_t kDefaultBurnInFrom = 501;

    AdverseSelectionEstimator(std::int64_t horizon_steps, double prior, double volume_memory_shares,
                              std::int64_t burn_in_from = kDefaultBurnInFrom);

    // Feed the next step: the aggressor buy and sell volume of step `step` and
    // pre_arrival_ref[step]. Steps must be fed in increasing order, every step (a step with
    // no trades has volumes 0). Returns the observations emitted by this call, in order
    // (buy before sell); the span is valid until the next call. The same stream drives the
    // EWMA and the burn-in mean, and is what the runner tool reads.
    std::span<const Observation> feedStep(std::int64_t step, double buy_volume, double sell_volume,
                                          double reference);

    // Apply one observation directly (the EWMA and the burn-in mean).
    void observe(const Observation& observation);

    [[nodiscard]] double raw() const noexcept { return raw_; }
    [[nodiscard]] double a() const noexcept { return raw_ > 0.0 ? raw_ : 0.0; }

    // Volume-weighted mean of observations with step >= burn_in_from; empty if none.
    [[nodiscard]] std::optional<double> burnInMean() const;
    [[nodiscard]] double burnInShares() const noexcept { return burn_in_shares_; }
    [[nodiscard]] bool consistent() const noexcept { return consistent_; }
    [[nodiscard]] std::size_t pendingSteps() const noexcept { return pending_.size(); }

private:
    struct Pending {
        std::int64_t step;
        double buy;
        double sell;
        double reference;
    };
    bool consistent_ = true;
    std::int64_t horizon_;
    std::int64_t last_step_ = 0;  // the last step accepted by feedStep; the next is +1
    double decay_log_;  // log1p(-1/N)
    std::int64_t burn_in_from_;
    double raw_;
    double burn_in_sum_ = 0.0;     // sum of value * shares
    double burn_in_shares_ = 0.0;  // sum of shares
    std::deque<Pending> pending_;  // steps not yet resolved, ascending
    std::vector<Observation> emitted_;
};

}  // namespace equilibrium
