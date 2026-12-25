#include "equilibrium/learn/run.hpp"

#include <cmath>
#include <cstddef>
#include <variant>

#include "equilibrium/agents/competitive_dealer.hpp"

namespace equilibrium {

RunOutcome runSummaries(const Config& config) {
    SummaryAccumulator summary;
    // The seats of makeSeats, keeping the dealers to read their diagnostics while the engine
    // is alive.
    std::vector<const CompetitiveDealer*> dealers;
    const SeatFactory seats = [&config, &dealers](const MarketGenerator& market) {
        std::vector<Seat> built = makeSeats(config, market);
        for (std::size_t i = 0; i < config.seats.size(); ++i) {
            if (std::holds_alternative<CompetitiveDealerConfig>(config.seats[i])) {
                // makeSeats builds a CompetitiveDealer for exactly these seats.
                dealers.push_back(static_cast<const CompetitiveDealer*>(built[i].agent.get()));
            }
        }
        return built;
    };
    SimulationEngine engine(config, seats, &summary);
    RunOutcome outcome;
    outcome.status = engine.run(config.run.steps);
    outcome.stats = engine.stats();
    outcome.summaries = summary.summaries();
    outcome.max_reference_gap = summary.maxReferenceGap();
    outcome.consistent = summary.consistent();
    for (const CompetitiveDealer* dealer : dealers) {
        const DealerDiagnostics diagnostics = dealer->diagnostics();
        outcome.builder_violations += diagnostics.builder_violations;
        outcome.consistent = outcome.consistent && diagnostics.estimatorsConsistent();
    }
    return outcome;
}

bool diverged(const RunOutcome& run) noexcept {
    return run.builder_violations != 0 || !run.consistent ||
           !std::isfinite(run.max_reference_gap) || run.max_reference_gap > kMaxReferenceGapTicks;
}

}  // namespace equilibrium
