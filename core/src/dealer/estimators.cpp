#include "equilibrium/dealer/estimators.hpp"

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

// --- OrderFlowImbalance ---------------------------------------------------------------

OrderFlowImbalance::OrderFlowImbalance(std::int64_t window_steps) : window_(window_steps) {
    if (window_ < 1) {
        window_ = 1;
        consistent_ = false;
    }
}

void OrderFlowImbalance::add(const PublicTrade& trade) {
    if (trade.qty < 0 || (any_trade_ && trade.step < latest_step_)) {
        consistent_ = false;
        return;
    }
    any_trade_ = true;
    latest_step_ = trade.step;
    if (steps_.empty() || steps_.back().step != trade.step) {
        steps_.push_back(StepVolume{trade.step, 0.0, 0.0});
    }
    const double qty = static_cast<double>(trade.qty);
    if (trade.aggressor == Side::Buy) {
        steps_.back().buy += qty;
    } else {
        steps_.back().sell += qty;
    }
    // Keep only the steps a query at or after the next step can need.
    while (!steps_.empty() && steps_.front().step < latest_step_ - window_) {
        steps_.pop_front();
    }
}

double OrderFlowImbalance::value(std::int64_t step) const {
    double buy = 0.0;
    double sell = 0.0;
    // Newest first: skip steps >= `step`, stop below step - W.
    for (std::size_t i = steps_.size(); i-- > 0;) {
        const StepVolume& entry = steps_[i];
        if (entry.step >= step) {
            continue;
        }
        if (entry.step < step - window_) {
            break;
        }
        buy += entry.buy;
        sell += entry.sell;
    }
    const double total = buy + sell;
    return total > 0.0 ? (buy - sell) / total : 0.0;
}

// --- VolatilityEstimator --------------------------------------------------------------

VolatilityEstimator::VolatilityEstimator(double prior_sigma, double half_life_steps) {
    if (!std::isfinite(half_life_steps) || half_life_steps <= 0.0) {
        half_life_steps = 1.0;
        consistent_ = false;
    }
    if (!std::isfinite(prior_sigma) || prior_sigma < 0.0) {
        prior_sigma = 0.0;
        consistent_ = false;
    }
    lambda_ = std::exp2(-1.0 / half_life_steps);
    variance_ = prior_sigma * prior_sigma;
}

void VolatilityEstimator::update(double difference) {
    if (!std::isfinite(difference)) {
        consistent_ = false;
        return;
    }
    variance_ = lambda_ * variance_ + (1.0 - lambda_) * difference * difference;
}

double VolatilityEstimator::sigma() const { return std::sqrt(variance_); }

// --- AdverseSelectionEstimator --------------------------------------------------------

AdverseSelectionEstimator::AdverseSelectionEstimator(std::int64_t horizon_steps, double prior,
                                                     double volume_memory_shares,
                                                     std::int64_t burn_in_from)
    : horizon_(horizon_steps), burn_in_from_(burn_in_from), raw_(prior) {
    if (horizon_ < 1) {
        horizon_ = 1;
        consistent_ = false;
    }
    if (!std::isfinite(volume_memory_shares) || volume_memory_shares < 1.0) {
        volume_memory_shares = 1.0;
        consistent_ = false;
    }
    if (!std::isfinite(raw_)) {
        raw_ = 0.0;
        consistent_ = false;
    }
    decay_log_ = std::log1p(-1.0 / volume_memory_shares);
}

void AdverseSelectionEstimator::observe(const Observation& observation) {
    if (!std::isfinite(observation.value) || !std::isfinite(observation.shares) ||
        observation.shares < 0.0) {
        consistent_ = false;
        return;
    }
    if (observation.shares == 0.0) {
        return;
    }
    // 1 - (1 - 1/N)^n, by expm1 for accuracy at small 1/N. With N = 1 the log is -inf and
    // the weight is exactly 1.
    const double weight = -std::expm1(observation.shares * decay_log_);
    raw_ += weight * (observation.value - raw_);
    if (observation.step >= burn_in_from_) {
        burn_in_sum_ += observation.value * observation.shares;
        burn_in_shares_ += observation.shares;
    }
}

std::span<const Observation> AdverseSelectionEstimator::feedStep(std::int64_t step,
                                                                 double buy_volume,
                                                                 double sell_volume,
                                                                 double reference) {
    emitted_.clear();
    if (step != last_step_ + 1 || !std::isfinite(buy_volume) || !std::isfinite(sell_volume) ||
        !std::isfinite(reference) || buy_volume < 0.0 || sell_volume < 0.0) {
        consistent_ = false;
        return emitted_;
    }
    last_step_ = step;
    pending_.push_back(Pending{step, buy_volume, sell_volume, reference});
    while (pending_.front().step < step - horizon_) {
        pending_.pop_front();
    }
    // Resolve the step that is h behind this one.
    if (pending_.front().step == step - horizon_) {
        const Pending origin = pending_.front();
        pending_.pop_front();
        const double move = reference - origin.reference;
        if (origin.buy > 0.0) {
            emitted_.push_back(Observation{origin.step, move, origin.buy});
        }
        if (origin.sell > 0.0) {
            emitted_.push_back(Observation{origin.step, -move, origin.sell});
        }
    }
    for (const Observation& observation : emitted_) {
        observe(observation);
    }
    return emitted_;
}

std::optional<double> AdverseSelectionEstimator::burnInMean() const {
    if (burn_in_shares_ <= 0.0) {
        return std::nullopt;
    }
    return burn_in_sum_ / burn_in_shares_;
}

}  // namespace equilibrium
