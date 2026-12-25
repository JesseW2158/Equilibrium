#include "equilibrium/learn/learning_session.hpp"

#include <cassert>
#include <cmath>
#include <string>
#include <utility>
#include <variant>

#include "equilibrium/learn/frozen.hpp"
#include "equilibrium/learn/strategy_grid.hpp"

namespace equilibrium {

namespace {

// CONS-T: final inventories and cash each sum to 0. Summed in unsigned arithmetic, which is
// defined when it wraps. The ledger that produced the balances keeps them far below the size
// at which a non-zero sum could wrap to 0 (the exact check in core/src/ledger_detail.hpp is
// not reachable from learn/ under the include guard).
bool conserves(const std::vector<AgentSummary>& summaries) {
    std::uint64_t inventory = 0;
    std::uint64_t cash = 0;
    for (const AgentSummary& s : summaries) {
        inventory += static_cast<std::uint64_t>(s.final_inventory);
        cash += static_cast<std::uint64_t>(s.final_cash);
    }
    return inventory == 0 && cash == 0;
}

void add(EngineStats& total, const EngineStats& s) {
    total.orders_submitted += s.orders_submitted;
    total.trades += s.trades;
    total.noise_orders += s.noise_orders;
    total.noise_dropped_price += s.noise_dropped_price;
    total.noise_expired += s.noise_expired;
    total.rejected_orders += s.rejected_orders;
    total.rejected_cancels += s.rejected_cancels;
    total.maker_marketable += s.maker_marketable;
}

}  // namespace

std::vector<ConfigError> validateLearn(const Config& base, const LearnConfig& config) {
    std::vector<ConfigError> errors = validate(base);
    const std::vector<std::size_t>& seats = config.learning_seats;
    if (seats.empty()) {
        errors.push_back({"learning_seats", "must name at least one seat"});
    }
    for (std::size_t i = 0; i < seats.size(); ++i) {
        const std::string path = "learning_seats[" + std::to_string(i) + "]";
        if (i > 0 && seats[i] <= seats[i - 1]) {
            errors.push_back({path, "seats must be strictly increasing"});
        } else if (seats[i] >= base.seats.size()) {
            errors.push_back({path, "no such seat"});
        } else if (!std::holds_alternative<CompetitiveDealerConfig>(base.seats[seats[i]])) {
            errors.push_back({path, "not a competitive_dealer seat"});
        }
    }
    if (!std::isfinite(config.eta) || config.eta < 0.0) {
        errors.push_back({"eta", "must be finite and >= 0"});
    }
    if (!std::isfinite(config.scale) || config.scale <= 0.0) {
        errors.push_back({"scale", "must be finite and > 0"});
    }
    return errors;
}

LearningSession::LearningSession(Config base, LearnConfig config)
    : base_(std::move(base)), config_(std::move(config)) {
    for (const std::size_t seat : config_.learning_seats) {
        learners_.emplace_back(kNumStrategies);
        rngs_.push_back(Rng::forStream(config_.learning_seed, Stream::Learner, seat));
    }
}

std::uint64_t LearningSession::episodeSeed(std::int64_t e) const noexcept {
    return config_.first_episode_seed + static_cast<std::uint64_t>(e);
}

std::vector<std::size_t> LearningSession::sampleProfile() {
    std::vector<std::size_t> profile;
    profile.reserve(learners_.size());
    for (std::size_t i = 0; i < learners_.size(); ++i) {
        profile.push_back(learners_[i].sample(rngs_[i]));
    }
    return profile;
}

std::vector<Config> LearningSession::episodeConfigs(std::span<const std::size_t> profile,
                                                    std::uint64_t seed) const {
    return profileConfigs(base_, config_.learning_seats, profile, seed);
}

EpisodeResult LearningSession::assemble(std::uint64_t seed, std::span<const std::size_t> profile,
                                        std::span<const RunOutcome> runs) const {
    const std::size_t n = learners_.size();
    assert(profile.size() == n && runs.size() == 1 + kNumStrategies * n);

    EpisodeResult result;
    result.episode_seed = seed;
    result.played.assign(profile.begin(), profile.end());
    result.u.assign(n, std::vector<double>(kNumStrategies, 0.0));
    result.u_other = result.u;

    for (const RunOutcome& run : runs) {
        // A halt before the first snapshot leaves no summaries.
        result.halted = result.halted || run.status != EngineStatus::Running ||
                        run.summaries.size() != base_.seats.size() + 1;
        result.diverged_runs += diverged(run) ? 1 : 0;
        add(result.integrity, run.stats);
        result.conserved = result.conserved && conserves(run.summaries);
    }
    for (std::size_t i = 0; i < n; ++i) {
        result.played_reproduced =
            result.played_reproduced && runs[1 + kNumStrategies * i + profile[i]] == runs[0];
    }
    if (result.halted) {
        return result;
    }

    const PayoffEstimator other = config_.estimator == PayoffEstimator::Edge
                                      ? PayoffEstimator::PnlFund
                                      : PayoffEstimator::Edge;
    for (std::size_t i = 0; i < n; ++i) {
        for (std::size_t k = 0; k < kNumStrategies; ++k) {
            const AgentSummary& seat =
                runs[1 + kNumStrategies * i + k].summaries[config_.learning_seats[i] + 1];
            result.u[i][k] = payoff(seat, config_.estimator, config_.eta);
            result.u_other[i][k] = payoff(seat, other, config_.eta);
        }
    }
    return result;
}

void LearningSession::apply(const EpisodeResult& result) {
    if (result.diverged_runs != 0) {
        return;
    }
    if (result.halted) {
        ++voided_;
        return;
    }
    if (!result.played_reproduced) {
        return;
    }
    for (std::size_t i = 0; i < learners_.size(); ++i) {
        std::vector<double> scaled;
        scaled.reserve(kNumStrategies);
        for (const double u : result.u[i]) {
            scaled.push_back(scaledPayoff(u, config_.scale, clips_));
        }
        learners_[i].update(scaled, result.played[i]);
    }
}

const RegretLearner& LearningSession::learner(std::size_t i) const {
    assert(i < learners_.size());
    return learners_[i];
}

const ClipCounts& LearningSession::clips() const noexcept { return clips_; }

std::int64_t LearningSession::voidedEpisodes() const noexcept { return voided_; }

}  // namespace equilibrium
