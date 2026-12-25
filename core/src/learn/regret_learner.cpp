#include "equilibrium/learn/regret_learner.hpp"

#include <algorithm>
#include <cassert>
#include <utility>

namespace equilibrium {

namespace {

// values / total, or uniform when total is 0.
std::vector<double> normalised(std::vector<double> values, double total) {
    for (double& v : values) {
        v = total > 0.0 ? v / total : 1.0 / static_cast<double>(values.size());
    }
    return values;
}

}  // namespace

RegretLearner::RegretLearner(std::size_t num_actions)
    : regret_(num_actions, 0.0), mix_sum_(num_actions, 0.0), play_count_(num_actions, 0) {
    assert(num_actions >= 1);
}

std::size_t RegretLearner::numActions() const noexcept { return regret_.size(); }

std::vector<double> RegretLearner::mix() const {
    std::vector<double> positive(regret_.size());
    double total = 0.0;
    for (std::size_t k = 0; k < regret_.size(); ++k) {
        positive[k] = std::max(regret_[k], 0.0);
        total += positive[k];
    }
    return normalised(std::move(positive), total);
}

std::size_t RegretLearner::sample(Rng& rng) const { return rng.categorical(mix()); }

void RegretLearner::update(std::span<const double> payoffs, std::size_t played) {
    assert(payoffs.size() == regret_.size() && played < regret_.size());
    const std::vector<double> in_force = mix();
    for (std::size_t k = 0; k < regret_.size(); ++k) {
        mix_sum_[k] += in_force[k];
        regret_[k] += payoffs[k] - payoffs[played];
    }
    ++play_count_[played];
    ++updates_;
}

std::span<const double> RegretLearner::cumulativeRegret() const noexcept { return regret_; }

std::vector<double> RegretLearner::averageMix() const {
    return normalised(mix_sum_, static_cast<double>(updates_));
}

std::vector<double> RegretLearner::playedFrequencies() const {
    std::vector<double> counts(play_count_.size());
    for (std::size_t k = 0; k < counts.size(); ++k) {
        counts[k] = static_cast<double>(play_count_[k]);
    }
    return normalised(std::move(counts), static_cast<double>(updates_));
}

double RegretLearner::averageRegret() const {
    if (updates_ == 0) return 0.0;
    const double largest = *std::max_element(regret_.begin(), regret_.end());
    return std::max(largest, 0.0) / static_cast<double>(updates_);
}

std::int64_t RegretLearner::updates() const noexcept { return updates_; }

}  // namespace equilibrium
