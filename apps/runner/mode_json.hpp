#pragma once
// The JSON pieces that the mode files and the modes' own outputs share. Private to
// runner_modes (nlohmann/json stays out of its headers' users).

#include <nlohmann/json.hpp>

#include "equilibrium/engine.hpp"
#include "mode_files.hpp"

namespace equilibrium::runner {

// Adds the provenance keys to `out`.
void writeProvenance(nlohmann::ordered_json& out, const Provenance& provenance);

// {maker_marketable, rejected_orders, rejected_cancels}, each expected 0.
[[nodiscard]] nlohmann::ordered_json integrityJson(const EngineStats& stats);

}  // namespace equilibrium::runner
