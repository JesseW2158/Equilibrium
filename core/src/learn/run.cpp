#include "equilibrium/learn/run.hpp"

namespace equilibrium {

RunOutcome runSummaries(const Config& config) {
    SummaryAccumulator summary;
    SimulationEngine engine(config, &summary);
    RunOutcome outcome;
    outcome.status = engine.run(config.run.steps);
    outcome.stats = engine.stats();
    outcome.summaries = summary.summaries();
    return outcome;
}

}  // namespace equilibrium
