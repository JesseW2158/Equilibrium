#pragma once
// What the runner writes: the CSV sink, the summary rows, run_meta.json. Everything
// is written against std::ostream& (or returns a string), so it is unit-testable;
// the runner's main() owns the files and directories. The core does no file I/O
// (hard rule 2), so these sinks live here.
//
// Formats (Python depends on them):
//  - CSV: a header row, comma-separated, '\n' line endings, no quoting (no field
//    contains a comma). Integers in decimal; doubles in the shortest form that reads
//    back exactly (std::to_chars, locale-free); an absent optional value is an empty
//    field; enums are lower-case words. The caller opens files in binary mode so
//    Windows writes no '\r'.
//  - summary.csv: written in BOTH log modes (ADR-009 s1, revision 4), at <out>/summary.csv,
//    one row per account per seed in id order. Columns, in this order: seed, agent,
//    final_inventory, final_cash, final_pnl_mid, final_pnl_fund, max_drawdown_fund,
//    mean_sq_inventory, volume, fills, steps, status, edge_fund, inventory_fund. The last
//    two are appended at the END so readers by position keep working: edge_fund is
//    E = sum over the account's trades of s * q * (V_t - p) and inventory_fund is
//    H = sum over steps of q_{t-1} * (V_t - V_{t-1}) (q_0 = 0, V_0 = the opening price), so
//    E + H = final_pnl_fund up to rounding (see EdgeAccumulator).

#include <cstdint>
#include <initializer_list>
#include <iosfwd>
#include <string>
#include <string_view>
#include <vector>

#include "dealer_export.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/run_summary.hpp"
#include "equilibrium/step_sink.hpp"

namespace equilibrium::runner {

// FNV-1a, 64 bit, over the bytes of the text.
[[nodiscard]] std::uint64_t fnv1a64(std::string_view bytes) noexcept;

// 16 lower-case hexadecimal digits.
[[nodiscard]] std::string hex16(std::uint64_t value);

// FNV-1a 64 over toJson(config) with run.seed set to 0, as hex16. All seeds of one
// batch share it; run.steps is part of it.
[[nodiscard]] std::string configHash(const Config& config);

// Shortest decimal form that reads back to the same double.
[[nodiscard]] std::string formatDouble(double value);

// "running" or "ledger_overflow".
[[nodiscard]] std::string_view statusName(EngineStatus status) noexcept;

// Writes market.csv, agents.csv, trades.csv and parents.csv. The headers are written by
// the constructor. The streams must outlive the sink. Write failures are left in the
// streams' state for the caller to check.
//
// parents.csv: one row per TWAP parent order that closed (StepSnapshot::parent_records),
// in closing order. Columns, in this order: agent (AgentId), start_step, end_step, side
// (buy|sell), parent_qty, filled_qty, filled_notional (sum of price * qty over the
// parent's fills), arrival_reference (reference price at the start step), unfilled_qty
// (parent_qty - filled_qty, the quantity shortfall). A parent still open when the run
// stops has no row (agent.hpp, Agent::drainParentRecords). Without institutional seats
// the file holds the header only.
class CsvFullSink final : public StepSink {
public:
    CsvFullSink(std::ostream& market, std::ostream& agents, std::ostream& trades,
                std::ostream& parents);
    void onStep(const StepSnapshot& snapshot) override;

private:
    std::ostream& market_;
    std::ostream& agents_;
    std::ostream& trades_;
    std::ostream& parents_;
    std::string line_;  // reused buffer
};

// Passes every snapshot to each sink in the order given. The engine takes one StepSink*;
// this composes several. The sinks are not owned and must outlive the fan-out.
class FanOutSink final : public StepSink {
public:
    FanOutSink(std::initializer_list<StepSink*> sinks);
    void onStep(const StepSnapshot& snapshot) override;

private:
    std::vector<StepSink*> sinks_;
};

// Per account, in id order (the noise account 0 first, as SummaryAccumulator), the split of
// the fundamental-marked PnL into edge and inventory term (ADR-009 s1). With V_t the
// snapshot's fundamental, p a trade's price, q its quantity:
//   edge_fund      E = sum over the account's trades of s * q * (V_t - p), V_t of the step the
//                  trade is in; s = +1 for a buy, -1 for a sell: the incoming account buys if
//                  the aggressor is Buy, the resting account takes the other side.
//   inventory_fund H = sum over steps t of q_{t-1} * (V_t - V_{t-1}), q_{t-1} the account's
//                  inventory in the previous snapshot (0 before step 1) and V_0 the opening
//                  price given to the constructor.
// E + H = final_pnl_fund, because cash + q * V telescopes. Computed in double. A trade
// between the noise account and itself nets to 0.
struct AgentEdge {
    AgentId agent;
    double edge_fund = 0.0;
    double inventory_fund = 0.0;
};

class EdgeAccumulator final : public StepSink {
public:
    explicit EdgeAccumulator(double opening_fundamental);
    void onStep(const StepSnapshot& snapshot) override;

    // One entry per account in id order; empty before the first step.
    [[nodiscard]] const std::vector<AgentEdge>& edges() const noexcept { return edges_; }

    // False once a snapshot changed the number of accounts or a trade named an account that
    // is not in the snapshot. Such a step is not accumulated (no out-of-range access, in any
    // build); writeSummaryRows refuses to write while this is false.
    [[nodiscard]] bool consistent() const noexcept { return consistent_; }

private:
    bool consistent_ = true;
    double previous_fundamental_;
    std::vector<AgentEdge> edges_;
    std::vector<Qty> previous_inventory_;
};

// summary.csv: the header, then the rows of one finished run (one per account in id
// order). `steps` is the accumulator's step count; `status` the engine's. `edge` must have
// seen the same steps as `summary`: if the two disagree on the number of accounts, or `edge`
// is not consistent(), the function writes nothing and returns false (checked in every build;
// the caller reports it and exits non-zero). Otherwise true; stream errors stay in `out` for
// the caller.
void writeSummaryHeader(std::ostream& out);
[[nodiscard]] bool writeSummaryRows(std::ostream& out, std::uint64_t seed,
                                    const SummaryAccumulator& summary,
                                    const EdgeAccumulator& edge, EngineStatus status);

struct RunMetaInput {
    Config config;  // resolved, with run.seed set to the seed that ran
    std::int64_t steps_completed = 0;
    EngineStatus status = EngineStatus::Running;
    std::string_view log;         // "full" or "summary"
    std::string_view git_commit;  // as built, see cmake/git_info.cmake
    std::string_view version;
    EngineStats stats;
    // One per competitive_dealer seat (ADR-010 s7). run_meta.json gets a "dealers" array
    // only when this is non-empty, so a config without a dealer seat writes the same bytes
    // as before.
    std::vector<DealerSeatReport> dealers;
};

// The text of run_meta.json (2-space indent, final newline).
[[nodiscard]] std::string runMetaJson(const RunMetaInput& input);

}  // namespace equilibrium::runner
