#pragma once
// One run, summary only (ADR-011 s8). Reentrant: no static mutable state in the core,
// so apps may call it from several threads.

#include <vector>

#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/run_summary.hpp"

namespace equilibrium {

struct RunOutcome {
    EngineStatus status = EngineStatus::Running;
    EngineStats stats;
    // Id order, noise first: seat i is summaries[i + 1].
    std::vector<AgentSummary> summaries;

    bool operator==(const RunOutcome&) const = default;  // the reproduce check (ADR-011 s3)
};

// Runs config for config.run.steps steps (or until a halt). Precondition: validate(config)
// is empty.
[[nodiscard]] RunOutcome runSummaries(const Config& config);

}  // namespace equilibrium
