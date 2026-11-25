// Core smoke test: builds a one-maker market, runs it, and checks the result.
// Links only equilibrium_core, so it also runs under Emscripten + Node (spec 7,
// Phase 2). Prints one line per fact; the last line is "core_smoke: OK" on success.

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <string>

#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/ledger.hpp"
#include "equilibrium/run_summary.hpp"

namespace {

constexpr std::int64_t kSteps = 2000;

int fail(const char* what) {
    std::printf("core_smoke: FAILED: %s\n", what);
    return 1;
}

}  // namespace

int main() {
    using namespace equilibrium;

    Config config;
    config.run.seed = 7;
    config.run.steps = kSteps;
    config.seats.emplace_back(FixedSpreadMakerConfig{});

    const auto errors = validate(config);
    if (!errors.empty()) {
        for (const auto& error : errors) {
            std::printf("config error: %s: %s\n", error.field.c_str(), error.message.c_str());
        }
        return 1;
    }

    SummaryAccumulator summary;
    SimulationEngine engine(config, &summary);
    const EngineStatus status = engine.run(kSteps);

    Qty inventory_sum = 0;
    Cash cash_sum = 0;
    const Ledger& ledger = engine.ledger();
    for (std::size_t i = 0; i < ledger.accounts(); ++i) {
        const AgentId id{static_cast<std::uint32_t>(i)};
        inventory_sum += ledger.inventory(id);
        cash_sum += ledger.cash(id);
    }

    // Seat 0 holds AgentId 1; summaries are in account order, noise first.
    const auto& rows = summary.summaries();
    const bool have_maker = rows.size() >= 2;
    const std::int64_t maker_fills = have_maker ? rows[1].fills : 0;
    const Qty maker_inventory = have_maker ? rows[1].final_inventory : 0;
    const std::string violation = engine.invariantViolation();

    std::printf("status: %s\n", status == EngineStatus::Running ? "Running" : "LedgerOverflow");
    std::printf("steps completed: %lld\n", static_cast<long long>(engine.stepsCompleted()));
    std::printf("trades: %lld\n", static_cast<long long>(engine.stats().trades));
    std::printf("maker fills: %lld\n", static_cast<long long>(maker_fills));
    std::printf("maker final inventory: %lld\n", static_cast<long long>(maker_inventory));
    std::printf("sum of inventories: %lld\n", static_cast<long long>(inventory_sum));
    std::printf("sum of cash: %lld\n", static_cast<long long>(cash_sum));
    std::printf("invariant violation: \"%s\"\n", violation.c_str());

    if (status != EngineStatus::Running) return fail("status is not Running");
    if (engine.stepsCompleted() != kSteps) return fail("steps completed != 2000");
    if (engine.stats().trades <= 0) return fail("no trades");
    if (!have_maker || maker_fills < 1) return fail("maker has no fills");
    if (inventory_sum != 0) return fail("inventories do not sum to 0");
    if (cash_sum != 0) return fail("cash does not sum to 0");
    if (!violation.empty()) return fail("engine invariant violated");

    std::printf("core_smoke: OK\n");
    return 0;
}
