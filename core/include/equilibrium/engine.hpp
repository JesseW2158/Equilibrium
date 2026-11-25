#pragma once
// The simulation engine: seats, the step loop, order routing, the ledger. See
// ADR-003, ADR-004 and spec 4.5.
//
// The engine is the only caller of OrderBook::submit() and cancel(). It owns the
// book, the market generator, the noise flow, the ledger and the agents, and it
// keeps the tables the book does not know about: who owns each resting order and
// when each noise order expires.

#include <cstdint>
#include <functional>
#include <memory>
#include <string>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/fundamental_oracle.hpp"
#include "equilibrium/ledger.hpp"
#include "equilibrium/market.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/step_sink.hpp"

namespace equilibrium {

enum class SeatRole : std::uint8_t {
    Maker,   // acts in the maker phase, in an order reshuffled every step
    Trader,  // acts in its arrival slot (Phase 3: informed, institutional)
};

struct Seat {
    SeatRole role = SeatRole::Maker;
    std::unique_ptr<Agent> agent;  // never null
};

// One Seat per entry of config.seats, in order: a FixedSpreadMakerConfig becomes a
// Maker seat holding a FixedSpreadMaker; an InformedTraderConfig a Trader seat holding
// an InformedTrader, built with FundamentalOracle(market, that seat's lag_steps); an
// InstitutionalTraderConfig a Trader seat holding an InstitutionalTrader.
// Preconditions: config passed validate(), and market.maxLagSteps() >= every informed
// seat's lag_steps (the engine builds its market with the largest, so this holds for
// the engine's own market). The oracle is copied into the trader, so nothing but the
// market must outlive the seats.
// This is the only place a seed becomes an agent's random stream: an agent is
// built from its own *Config and, if it draws randomness, an Rng moved in, keyed by
// its seat index, the 0-based position in config.seats (ADR-004): the institutional
// trader gets Rng::forStream(config.run.seed, Stream::Institutional, seat index). No
// agent ever receives a seed, a RunConfig or a Config.
[[nodiscard]] std::vector<Seat> makeSeats(const Config& config, const MarketGenerator& market);

// Builds the seats once, inside the engine's constructor, given the engine's own
// market (for oracles). makeSeats is the standard factory; tests pass their own, which
// may ignore the market. The engine builds the market from config.seats even when the
// factory builds other seats, so a test double that reads an oracle needs an
// InformedTraderConfig in config.seats to size the history (max_lag_steps).
using SeatFactory = std::function<std::vector<Seat>(const MarketGenerator& market)>;

// Counters over the run. The ones marked "expected 0" are checked by the tests and
// reported in run_meta.json; a non-zero value is a bug somewhere.
struct EngineStats {
    std::int64_t orders_submitted = 0;      // orders passed to the book (noise and agents)
    std::int64_t trades = 0;
    std::int64_t noise_orders = 0;          // noise intents drawn
    std::int64_t noise_dropped_price = 0;   // limit price outside the valid range
    std::int64_t noise_expired = 0;         // noise orders cancelled at expiry
    std::int64_t rejected_orders = 0;       // agent orders with qty or price out of range
    std::int64_t rejected_cancels = 0;      // cancels of an order not owned or not resting
    std::int64_t maker_marketable = 0;      // maker orders that traded or caused a
                                            // self-trade cancel; expected 0

    bool operator==(const EngineStats&) const = default;
};

enum class EngineStatus : std::uint8_t {
    Running,
    LedgerOverflow,  // a trade would have overflowed the ledger (ADR-001); halted
};

class SimulationEngine {
public:
    // Seats from makeSeats(config, market). Preconditions: validate(config) is empty.
    // The engine builds the MarketGenerator with max_lag_steps = the largest
    // lag_steps among config.seats' informed traders (0 if none).
    // Seat i gets AgentId{i + 1}. All random streams derive from config.run.seed
    // (ADR-004). `sink` may be null; it is not owned and must outlive the engine.
    // The engine does not stop at config.run.steps; the caller decides how many
    // steps to run, and must not run more than config.run.steps, the value the
    // bounded-path rule in validate() was checked against (a runner --steps flag
    // overwrites run.steps before validate()).
    explicit SimulationEngine(const Config& config, StepSink* sink = nullptr);

    // As above, but the seats come from `make_seats`, called once here; config.seats
    // is ignored. For test doubles. Precondition: every returned agent is non-null.
    SimulationEngine(const Config& config, const SeatFactory& make_seats,
                     StepSink* sink = nullptr);
    ~SimulationEngine();

    // Not copyable or movable: agents and views hold references into the engine.
    SimulationEngine(const SimulationEngine&) = delete;
    SimulationEngine& operator=(const SimulationEngine&) = delete;
    SimulationEngine(SimulationEngine&&) = delete;
    SimulationEngine& operator=(SimulationEngine&&) = delete;

    // Plays one step t = stepsCompleted() + 1 (spec 4.5):
    //   1. market().step().
    //   2. Noise orders whose expiry step is t are cancelled, in ascending OrderId.
    //      A noise order submitted in step s with lifetime L expires in step s + L.
    //   3. Maker phase. The Maker seats, listed in seat order, are shuffled with the
    //      MakerOrder stream. Each in turn gets act(view) and its action is applied
    //      at once, so a later maker sees an earlier maker's new quotes.
    //   4. Arrival phase. noise.drawStep() gives this step's k noise intents. The
    //      slot list is [noise 0 .. noise k-1, then every Trader seat in seat
    //      order], shuffled with the ArrivalOrder stream. Its length depends only on
    //      the noise stream and the seats, never on the book (ADR-003). Each slot
    //      acts in turn against the book as it is then: a noise Limit order is
    //      priced with noiseLimitPrice(referencePrice()) and dropped if out of
    //      range; a noise Market order is submitted as is; a Trader seat gets
    //      act(view) and its action is applied at once.
    //   5. After every submit, each trade, in execution order: the ledger books it,
    //      it is appended to the public tape, then the resting agent's onFill and
    //      then the incoming agent's onFill are called (none for the noise account).
    //   6. Agent::drainParentRecords is called on every seat, in seat order (whatever
    //      its role); the records get the seat's AgentId.
    //   7. The sink, if any, receives the snapshot (with those parent records).
    // OrderIds are 1, 2, 3, ... in the order orders are passed to the book.
    // In debug builds, asserts invariantViolation().empty() at the end of the step.
    // A maker order that trades or causes a self-trade cancel is not asserted but
    // counted in stats().maker_marketable (expected 0, checked by every simulation
    // test and reported in run_meta.json), so that the counter itself can be tested
    // in a debug build.
    // If the ledger reports an overflow, the engine stops at once (no snapshot for
    // that step, no further trade of that submit booked), and step() returns
    // LedgerOverflow from then on and does nothing. After the halt only status(),
    // stepsCompleted(), stats() and ledger() are meaningful (the ledger still
    // conserves, because Ledger::apply is atomic); the book may be ahead of the
    // ledger and invariantViolation() is not meaningful.
    [[nodiscard]] EngineStatus step();

    // Calls step() `steps` times, or until it stops returning Running.
    [[nodiscard]] EngineStatus run(std::int64_t steps);

    [[nodiscard]] EngineStatus status() const noexcept;
    [[nodiscard]] std::int64_t stepsCompleted() const noexcept;
    [[nodiscard]] const OrderBook& book() const noexcept;
    [[nodiscard]] const Ledger& ledger() const noexcept;
    [[nodiscard]] const MarketGenerator& market() const noexcept;
    [[nodiscard]] const EngineStats& stats() const noexcept;

    // "" if all hold, else the first violation: the book's own invariants; the
    // ledger's (inventories and cash each sum to 0); the engine's ownership table
    // holds exactly the book's resting orders, each with its true owner; every
    // resting noise order expires in a later step. O(orders); tests and debug builds.
    [[nodiscard]] std::string invariantViolation() const;

private:
    // The engine's tables are an implementation detail, kept out of this header so
    // they can change without a reviewed header change.
    struct State;
    std::unique_ptr<State> state_;
};

}  // namespace equilibrium
