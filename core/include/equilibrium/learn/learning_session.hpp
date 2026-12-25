#pragma once
// The counterfactual episode loop of one learning run (ADR-011 s3, s8). The caller runs
// episodeConfigs (in any order, or in parallel), then assemble and apply.

#include <cstddef>
#include <cstdint>
#include <span>
#include <vector>

#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/learn/payoff.hpp"
#include "equilibrium/learn/regret_learner.hpp"
#include "equilibrium/learn/run.hpp"
#include "equilibrium/rng.hpp"

namespace equilibrium {

struct LearnConfig {
    std::vector<std::size_t> learning_seats;  // indices into Config::seats
    std::uint64_t learning_seed = 0;          // L
    std::uint64_t first_episode_seed = 60'000;
    PayoffEstimator estimator = PayoffEstimator::PnlFund;
    double eta = 0.0;    // >= 0
    double scale = 0.0;  // S > 0

    bool operator==(const LearnConfig&) const = default;
};

// Empty iff: validate(base) is empty; learning_seats is non-empty, strictly increasing, in
// range, and each names a CompetitiveDealerConfig seat; eta is finite and >= 0; scale is
// finite and > 0.
[[nodiscard]] std::vector<ConfigError> validateLearn(const Config& base,
                                                     const LearnConfig& config);

struct EpisodeResult {
    std::uint64_t episode_seed = 0;
    std::vector<std::size_t> played;  // one k per learner
    // [learner][k], unscaled; zero for every entry of a halted episode.
    std::vector<std::vector<double>> u;        // the selected estimator
    std::vector<std::vector<double>> u_other;  // the unselected one (reported only)
    bool halted = false;                       // any run halted: no update
    bool played_reproduced = true;             // whole RunOutcome equal
    EngineStats integrity;                     // summed over the episode's runs
    bool conserved = true;                     // CONS-T on every run
    std::int64_t diverged_runs = 0;            // runs for which diverged() is true

    bool operator==(const EpisodeResult&) const = default;
};

class LearningSession {
public:
    // Precondition: validateLearn(base, config) is empty.
    LearningSession(Config base, LearnConfig config);
    // Move-only: it owns the learners' Rngs.
    LearningSession(const LearningSession&) = delete;
    LearningSession& operator=(const LearningSession&) = delete;
    LearningSession(LearningSession&&) noexcept = default;
    LearningSession& operator=(LearningSession&&) noexcept = default;
    ~LearningSession() = default;

    [[nodiscard]] std::uint64_t episodeSeed(std::int64_t e) const noexcept;
    // One draw per learner from its own stream (Stream::Learner, index = seat).
    [[nodiscard]] std::vector<std::size_t> sampleProfile();
    // The 1 + 12N configs of an episode: profileConfigs (frozen.hpp).
    [[nodiscard]] std::vector<Config> episodeConfigs(std::span<const std::size_t> profile,
                                                     std::uint64_t seed) const;
    // runs[j] is the outcome of episodeConfigs(...)[j].
    [[nodiscard]] EpisodeResult assemble(std::uint64_t seed, std::span<const std::size_t> profile,
                                         std::span<const RunOutcome> runs) const;
    // Scaled regret update. Does nothing at all if the episode has a diverged run (ADR-011
    // s3: it is not voided, the caller stops). Does nothing to the learners or clip counts if
    // it is halted (it is counted as voided) or !played_reproduced. All in every build.
    void apply(const EpisodeResult& result);
    [[nodiscard]] const RegretLearner& learner(std::size_t i) const;
    [[nodiscard]] const ClipCounts& clips() const noexcept;
    [[nodiscard]] std::int64_t voidedEpisodes() const noexcept;

private:
    Config base_;
    LearnConfig config_;
    std::vector<RegretLearner> learners_;
    std::vector<Rng> rngs_;
    ClipCounts clips_;
    std::int64_t voided_ = 0;
};

}  // namespace equilibrium
