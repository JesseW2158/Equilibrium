#pragma once
// JSON <-> Config. Lives outside equilibrium_core so the core stays free of any
// JSON library and of text parsing (spec 4.11). Used by the runner and tests.
//
// JSON keys are the struct member names, nested by section:
//   { "run": { "seed": 7, "steps": 5000 },
//     "market": { "opening_price_ticks": 10000, ... },
//     "noise": { "arrival_rate": 2.0, ... } }

#include <optional>
#include <string>
#include <string_view>
#include <vector>

#include "equilibrium/config.hpp"

namespace equilibrium::io {

struct ConfigParseResult {
    std::optional<Config> config;     // engaged if and only if errors is empty
    std::vector<ConfigError> errors;  // all problems found
};

// Parses a JSON document into a Config, starting from the defaults.
//  - A missing section or key keeps its default.
//  - Malformed JSON, a non-object where an object is expected, an unknown
//    section or key, a value of the wrong type (including a float or negative
//    number for an integer field), or an integer that does not fit its field
//    type is an error.
//  - If the document parses, validate() runs and its errors are appended.
// Reports every problem it can find, not just the first. Never throws.
[[nodiscard]] ConfigParseResult parseConfig(std::string_view json_text);

// Canonical JSON for a Config: every key present, sections and keys in
// declaration order, 2-space indent, doubles written so they read back exactly.
// parseConfig(toJson(c)) reproduces c exactly for every valid c.
[[nodiscard]] std::string toJson(const Config& config);

}  // namespace equilibrium::io
