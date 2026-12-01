#pragma once
// Dealer diagnostics export (ADR-010 s7), with no core header change. The runner's seat
// factory builds the seats with makeSeats (so every seat is built by the same code path as
// without the runner) and keeps non-owning pointers to the CompetitiveDealer seats. After
// a seed's run, and before that seed's engine is destroyed, collect() reads each dealer's
// diagnostics(), which run_meta.json writes under "dealers".
//
// A collector serves one engine: make a new one per seed. The pointers it holds are valid
// only while that engine exists.

#include <cstddef>
#include <cstdint>
#include <vector>

#include "equilibrium/agents/competitive_dealer.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"

namespace equilibrium::runner {

// One dealer seat's diagnostics at the end of a run.
struct DealerSeatReport {
    std::size_t seat_index = 0;   // 0-based position in config.seats
    std::uint32_t agent_id = 0;   // seat_index + 1
    DealerDiagnostics diagnostics;
    double burnin_shares = 0.0;   // volume behind raw_markout_mean_after_burnin
    bool estimators_consistent = true;  // OFI, volatility, adverse selection and the policy
};

class DealerSeatCollector {
public:
    explicit DealerSeatCollector(const Config& config);

    // True if the config has at least one competitive_dealer seat (run_meta writes the
    // "dealers" object only then).
    [[nodiscard]] bool hasDealers() const noexcept { return !dealer_seats_.empty(); }

    // The factory to hand to SimulationEngine. It captures `this`: the collector must
    // outlive the engine's construction, and the engine must be destroyed after collect().
    [[nodiscard]] SeatFactory factory();

    // One report per dealer seat in seat order; empty without dealer seats. Call only while
    // the engine built with factory() is alive.
    [[nodiscard]] std::vector<DealerSeatReport> collect() const;

private:
    Config config_;
    std::vector<std::size_t> dealer_seats_;  // seat indices of the dealer seats
    std::vector<const CompetitiveDealer*> dealers_;  // parallel to dealer_seats_, non-owning
};

}  // namespace equilibrium::runner
