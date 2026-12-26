#pragma once
// The whole surface of the WebAssembly module, as JSON text in and out. See ADR-013.
//
// bindings.cpp exports each member as one C function (signatures in ADR-013); there is no
// other export. JSON keeps the C++ and TypeScript sides free of a shared memory layout.
// Integers are written as JSON integers; every quantity, price and cash value of a demo run is
// far below 2^53, so JavaScript reads them exactly (a run halted by a ledger overflow could be
// above it, and is flagged). Doubles are written so they read back exactly.
//
// Every reply is one object: the documented one, or {"errors": [{"field", "message"}, ...]}.
// No member throws (demo_data.hpp says how). The TypeScript types of the replies are in
// web/wrapper/src/protocol.ts.

#include <cstdint>
#include <memory>
#include <string>
#include <string_view>
#include <vector>

#include "equilibrium/types.hpp"
#include "equilibrium_web/demo_data.hpp"
#include "equilibrium_web/live_session.hpp"

namespace equilibrium::web {

class DemoApi {
public:
    // The data file's text. Reply: {"markets": [{"id", "agent_types": [...]}, ...]}, the types
    // in account order with "noise" first. Every other call before a successful load is an
    // error. A second load replaces the data and ends the live run; a failed one changes
    // nothing.
    [[nodiscard]] std::string load(std::string_view data_json);

    // Starts a live run, replacing the current one. Request: {"market", "volatility", "seed",
    // "followed"}. Reply: {"agents": [AgentInfo, ...], "snapshot": Snapshot} at step 0.
    // An error leaves the current run as it was.
    // AgentInfo is {"agent": id} plus that seat's object as io::toJson writes it for the config
    // being run, so "type", and a dealer's "placement", "skew_multiplier" and
    // "floor_multiplier" as drawn for this seed. Account 0 is {"agent": 0, "type": "noise"}.
    [[nodiscard]] std::string start(std::string_view request_json);

    // Plays `steps` steps of the live run (none if steps <= 0). Reply: Snapshot.
    [[nodiscard]] std::string advance(std::int32_t steps);

    // Follows another account. Reply: Snapshot of the same step.
    [[nodiscard]] std::string follow(std::uint32_t agent);

    // One whole run without a live view: the unit of "run 200 markets". Request:
    // {"market", "volatility", "seed"}. Reply: {"seed", "halted", "diverged", "agents":
    // [AgentSummary, ...]}, from runSummaries() and diverged() (learn/run.hpp): the same
    // engine, summary accumulator and divergence rule as the evaluation. Does not touch the
    // live run. The caller loops over seeds, so it can report progress and cancel.
    [[nodiscard]] std::string runMarket(std::string_view request_json) const;

private:
    std::vector<DemoMarket> markets_;
    std::unique_ptr<LiveSession> live_;
    AgentId followed_;
};

}  // namespace equilibrium::web
