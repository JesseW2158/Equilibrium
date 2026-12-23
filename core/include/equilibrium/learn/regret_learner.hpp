#pragma once
// Unconditional regret matching (Hart and Mas-Colell 2000, s4(c); ADR-005, ADR-011 s8).

#include <cstddef>
#include <cstdint>
#include <span>
#include <vector>

#include "equilibrium/rng.hpp"

namespace equilibrium {

class RegretLearner {
public:
    explicit RegretLearner(std::size_t num_actions);  // >= 1

    [[nodiscard]] std::size_t numActions() const noexcept;
    // Proportional to max(R, 0); uniform if no regret is positive.
    [[nodiscard]] std::vector<double> mix() const;
    // rng.categorical(mix()), one draw.
    [[nodiscard]] std::size_t sample(Rng& rng) const;
    // payoffs.size() == numActions(), all finite; played < numActions().
    // R[k] += payoffs[k] - payoffs[played]; the mix in force before the update enters
    // the average.
    void update(std::span<const double> payoffs, std::size_t played);
    [[nodiscard]] std::span<const double> cumulativeRegret() const noexcept;
    // Time average of the mixes in force; uniform before any update.
    [[nodiscard]] std::vector<double> averageMix() const;
    // Empirical frequencies of the played actions; uniform before any update.
    [[nodiscard]] std::vector<double> playedFrequencies() const;
    // max(0, max_k R_k) / updates(); 0 before any update.
    [[nodiscard]] double averageRegret() const;
    [[nodiscard]] std::int64_t updates() const noexcept;

private:
    std::vector<double> regret_;
    std::vector<double> mix_sum_;
    std::vector<std::int64_t> play_count_;
    std::int64_t updates_ = 0;
};

}  // namespace equilibrium
