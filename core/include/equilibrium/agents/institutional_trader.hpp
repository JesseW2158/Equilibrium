#pragma once
// The institutional trader (spec 4.6, Phase 3): TWAP parent orders sliced into IOC
// children. Schedule, side coin, child sizing and pricing are specified exactly on
// InstitutionalTraderConfig (config.hpp).
//
// Randomness: one bernoulli(0.5) per parent at its first step, from the Rng the engine
// moves in (the seat's Institutional stream, index = seat index, ADR-004). The draw
// count depends on the config and the step number alone, never on the book.
// An agent never receives a seed (dependency guard); it receives an Rng.

#include <cstdint>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/rng.hpp"

namespace equilibrium {

class InstitutionalTrader final : public Agent {
public:
    // Precondition: config passed validate().
    InstitutionalTrader(const InstitutionalTraderConfig& config, Rng rng);

    [[nodiscard]] AgentAction act(const BookView& view) override;
    // Adds the fill to the open parent's filled quantity and notional.
    void onFill(const Fill& fill) override;
    // Reports parents closed at the end of this step or earlier (see Agent).
    void drainParentRecords(std::vector<ParentRecord>& out) override;

// Implementer notes. A parent is closed inside drainParentRecords, when the step of the
// last act() equals the parent's end_step, never inside act(): the IOC fills of the last
// slice arrive through onFill after act() returns, and the engine drains at the end of
// the step, so the record is complete by then. onFill asserts that a parent is open.
private:
    InstitutionalTraderConfig config_;
    Rng rng_;
    ParentRecord open_;                // the parent in progress (if is_open_)
    bool is_open_ = false;
    std::int64_t last_act_step_ = 0;   // view.step() of the latest act()
    std::int64_t next_start_step_;     // first step of the next parent; initially
                                       // gap_steps + 1
    std::vector<ParentRecord> closed_; // closed, not yet drained
};

}  // namespace equilibrium
