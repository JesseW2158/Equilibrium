#pragma once
// JSON <-> LearnConfig (learn.json, ADR-011 s8). Same rules as parseConfig
// (config_json.hpp).

#include <optional>
#include <string>
#include <string_view>
#include <vector>

#include "equilibrium/config.hpp"
#include "equilibrium/learn/learning_session.hpp"

namespace equilibrium::io {

struct LearnParseResult {
    std::optional<LearnConfig> config;  // engaged iff errors is empty
    std::vector<ConfigError> errors;
};

// Unknown keys and wrong types are errors; never throws. Required keys: learning_seats,
// learning_seed, estimator ("pnl_fund" | "edge"), eta, scale. first_episode_seed is
// optional. validateLearn(base, ...) runs once the structure is right.
[[nodiscard]] LearnParseResult parseLearnConfig(std::string_view json_text, const Config& base);

// Canonical JSON: every key, in declaration order, 2-space indent. The learn hash is over it.
[[nodiscard]] std::string toJson(const LearnConfig& config);

}  // namespace equilibrium::io
