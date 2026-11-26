#pragma once
// JSON <-> Config. Lives outside equilibrium_core so the core stays free of any
// JSON library and of text parsing (spec 4.11). Used by the runner and tests.
//
// JSON keys are the struct member names, nested by section:
//   { "run": { "seed": 7, "steps": 5000 },
//     "market": { "opening_price_ticks": 10000, ... },
//     "noise": { "arrival_rate": 2.0, ... },
//     "seats": [ { "type": "fixed_spread_maker", "half_spread_ticks": 2,
//                  "quote_qty": 10 } ] }
// "seats" is an array; each element is an object whose "type" names the
// SeatConfig alternative, plus that alternative's keys (missing keys keep their
// defaults). The types are "fixed_spread_maker", "informed_trader" (keys
// entry_threshold_ticks, exit_threshold_ticks, inventory_cap, order_qty, lag_steps,
// max_participation)
// and "institutional_trader" (keys parent_qty, duration_steps, slices, gap_steps,
// limit_offset_ticks); see config.hpp for ranges and cross-field rules. A missing or unknown "type" is an error reported at "seats[i].type";
// other errors in an element at "seats[i].<key>".
//
// Because a missing key keeps its default, a config file alone does not say
// what ran. Anything that records a run (run_meta.json, a config hash) must use
// toJson() of the resolved Config, never the input text. Configs used for
// reported results are committed in canonical (toJson) form.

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
//  - Errors: malformed JSON; a non-object where an object is expected; an
//    unknown section or key; a value of the wrong type.
//  - Types: a double field accepts any JSON number, including an integer
//    literal (Python writes 2, not 2.0). A signed integer field accepts any
//    integer that fits int64_t; its range is then checked by validate(), so
//    "steps": -5 is a range error. A floating-point literal for an integer field
//    is a type error, even 2.0. The unsigned seed rejects negative numbers as a
//    type error.
//  - If the document has no structural errors (malformed JSON, non-object,
//    unknown section or key, wrong type), validate() runs and its errors are
//    appended. Range errors are therefore reported only once the structure is
//    right; a misspelt key plus an out-of-range value reports the key first.
//  - Duplicate keys: the last one wins (nlohmann/json behaviour). Accepted
//    limitation, not detected.
// Reports every problem it can find, not just the first. Never throws, and is
// implemented without letting a nlohmann/json exception escape.
[[nodiscard]] ConfigParseResult parseConfig(std::string_view json_text);

// Canonical JSON for a Config: every key present, sections and keys in
// declaration order, 2-space indent, doubles written so they read back exactly.
// parseConfig(toJson(c)) reproduces c exactly for every valid c.
[[nodiscard]] std::string toJson(const Config& config);

}  // namespace equilibrium::io
