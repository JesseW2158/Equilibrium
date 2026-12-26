#pragma once
// One live market for the demo, and the flat Snapshot the page draws. See ADR-013 and spec 4.12.
//
// Watch-only: nothing here can submit an order or change a running market. A Snapshot shows
// everything, the fundamental included; it is built from the engine's public accessors and a
// StepSink, so no agent can reach it (ADR-003).

#include <cstddef>
#include <cstdint>
#include <memory>
#include <optional>
#include <vector>

#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/market.hpp"
#include "equilibrium/step_sink.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium::web {

inline constexpr std::size_t kSnapshotLevels = 10;  // price levels per side
inline constexpr std::size_t kSnapshotTape = 50;    // most recent trades

struct SnapshotLevel {
    Price price = 0;
    Qty qty = 0;           // all resting quantity at this price
    Qty followed_qty = 0;  // the part that belongs to the followed account

    bool operator==(const SnapshotLevel&) const = default;
};

struct SnapshotTrade {
    std::int64_t step = 0;
    TradeRecord trade;  // seq, price, qty, aggressor, both accounts

    bool operator==(const SnapshotTrade&) const = default;
};

// The market at the end of step `step`. Before the first step: step 0, the opening price as
// fundamental and reference price, an empty book and tape, every account at zero.
struct Snapshot {
    std::int64_t step = 0;
    std::int64_t total_steps = 0;  // run.steps; the run is over when step reaches it
    EngineStatus status = EngineStatus::Running;
    // The largest |reference price - fundamental| so far is above kMaxReferenceGapTicks or not
    // finite (learn/run.hpp). The other parts of diverged() are only checked in runMarket().
    bool diverged = false;
    double fundamental = 0.0;
    double reference_price = 0.0;
    Regime regime = Regime::Quiet;
    AgentId followed;
    std::vector<SnapshotLevel> bids;   // best first, at most kSnapshotLevels
    std::vector<SnapshotLevel> asks;
    std::vector<SnapshotTrade> tape;   // oldest first, at most kSnapshotTape
    std::vector<AgentState> agents;    // every account in id order, noise first

    bool operator==(const Snapshot&) const = default;
};

class LiveSession {
public:
    // Precondition: validate(config) is empty.
    explicit LiveSession(const Config& config);
    ~LiveSession();
    LiveSession(const LiveSession&) = delete;
    LiveSession& operator=(const LiveSession&) = delete;
    LiveSession(LiveSession&&) = delete;
    LiveSession& operator=(LiveSession&&) = delete;

    // Plays up to `steps` steps, stopping at total_steps or at a halt. steps <= 0 does nothing.
    // How the steps are split over calls does not change the run.
    void advance(std::int64_t steps);

    // After a halt (LedgerOverflow) the snapshot is the last completed step, with the status
    // set and an empty book: the engine's book and market are then ahead of its ledger
    // (engine.hpp), so every other field comes from the recorder.
    // O(resting orders): called once per frame, not once per step.
    // Precondition: followed < accounts().
    [[nodiscard]] Snapshot snapshot(AgentId followed) const;

    [[nodiscard]] std::size_t accounts() const noexcept;  // seats + 1

private:
    class Recorder;  // the StepSink: the last step's state and the tape
    std::unique_ptr<Recorder> recorder_;
    std::unique_ptr<SimulationEngine> engine_;
    std::int64_t total_steps_ = 0;
};

}  // namespace equilibrium::web
