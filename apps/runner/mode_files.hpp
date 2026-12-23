#pragma once
// The files a learning run writes and the other 4c modes read (ADR-011 s8): final.json (the
// mixes file) and episodes.jsonl (the episodes file). One writer of their provenance, one
// reader. The synthetic plumbing inputs (configs/phase4c/plumbing/) use the same writers.

#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <vector>

#include "equilibrium/engine.hpp"
#include "equilibrium/learn/payoff.hpp"

namespace equilibrium::runner {

// Carried by final.json and by the header line of episodes.jsonl.
struct Provenance {
    std::vector<std::size_t> learning_seats;
    std::string config_hash;  // of the base config
    std::string learn_hash;
    std::uint64_t learning_seed = 0;  // L
    double scale = 0.0;               // S
    std::string estimator;            // "pnl_fund" or "edge"
    std::int64_t episodes_requested = 0;
    std::string git_commit;
    bool synthetic = false;  // written only when true

    bool operator==(const Provenance&) const = default;
};

// One line of episodes.jsonl. The per-learner vectors are in learning_seats order.
struct EpisodeRecord {
    std::int64_t episode = 0;
    std::uint64_t seed = 0;
    std::vector<std::size_t> profile;
    std::vector<std::vector<double>> u;
    std::vector<std::vector<double>> u_other;
    std::vector<std::vector<double>> mixes;  // in force when the profile was drawn
    ClipCounts clips;                        // of this episode
    EngineStats integrity;
    bool conserved = true;
    bool voided = false;
};

// The rest of final.json.
struct FinalState {
    bool complete = false;  // true only after the last episode
    std::int64_t episodes_run = 0;
    std::vector<std::vector<double>> average_mixes;
    std::vector<std::vector<double>> played_frequencies;
    std::vector<std::vector<double>> cumulative_regrets;
    ClipCounts clips;
    std::int64_t voided_episodes = 0;
    std::int64_t reproduce_failures = 0;
};

// Each ends with a newline.
[[nodiscard]] std::string episodesHeaderLine(const Provenance& provenance);
[[nodiscard]] std::string episodeLine(const EpisodeRecord& record);
[[nodiscard]] std::string finalJson(const Provenance& provenance, const FinalState& state);

struct MixesFile {
    Provenance provenance;
    std::vector<std::vector<double>> mixes;  // the average mixes, each normalized to sum 1
};

struct EpisodesFile {
    Provenance provenance;
    // The non-voided episodes: their index (0-based line order) and played profile.
    std::vector<std::size_t> episodes;
    std::vector<std::vector<std::size_t>> profiles;
};

// "" and `out`, or why the file is refused. Never throw. A final.json without complete =
// true, or an episodes file that does not hold as many episode lines as its header requests
// (a truncated last line included), is incomplete.
[[nodiscard]] std::string parseMixesFile(std::string_view text, MixesFile& out);
[[nodiscard]] std::string parseEpisodesFile(std::string_view text, EpisodesFile& out);

}  // namespace equilibrium::runner
