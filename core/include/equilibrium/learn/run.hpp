#pragma once
// One run, summary only (ADR-011 s8). Reentrant: no static mutable state in the core,
// so apps may call it from several threads.

#include <cstdint>
#include <vector>

#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/run_summary.hpp"

namespace equilibrium {

// A run whose largest |reference price - fundamental| is above this has diverged (ADR-011 s3).
inline constexpr double kMaxReferenceGapTicks = 1000.0;

struct RunOutcome {
    EngineStatus status = EngineStatus::Running;
    EngineStats stats;
    // Id order, noise first: seat i is summaries[i + 1].
    std::vector<AgentSummary> summaries;
    double max_reference_gap = 0.0;       // SummaryAccumulator::maxReferenceGap()
    std::int64_t builder_violations = 0;  // summed over the competitive-dealer seats
    bool consistent = true;               // every dealer's estimators, and the accumulator

    bool operator==(const RunOutcome&) const = default;  // the reproduce check (ADR-011 s3)
};

// Runs config for config.run.steps steps (or until a halt). Precondition: validate(config)
// is empty.
[[nodiscard]] RunOutcome runSummaries(const Config& config);

// ADR-011 s3: a builder violation, an inconsistent estimator or accumulator, or a largest
// gap above kMaxReferenceGapTicks or not finite.
[[nodiscard]] bool diverged(const RunOutcome& run) noexcept;

}  // namespace equilibrium
