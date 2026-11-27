#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <charconv>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <sstream>
#include <string>
#include <vector>

#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/run_summary.hpp"
#include "equilibrium/step_sink.hpp"
#include "output.hpp"

// EdgeAccumulator, FanOutSink and the summary.csv columns (ADR-009 s1).

namespace er = equilibrium::runner;
using equilibrium::AgentId;
using equilibrium::AgentState;
using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::FixedSpreadMakerConfig;
using equilibrium::InformedTraderConfig;
using equilibrium::InstitutionalTraderConfig;
using equilibrium::Side;
using equilibrium::SimulationEngine;
using equilibrium::StepSnapshot;
using equilibrium::SummaryAccumulator;
using equilibrium::TradeRecord;

namespace {

std::vector<std::string> split(const std::string& text, char sep) {
    std::vector<std::string> parts;
    std::size_t start = 0;
    while (true) {
        const std::size_t pos = text.find(sep, start);
        if (pos == std::string::npos) {
            parts.push_back(text.substr(start));
            return parts;
        }
        parts.push_back(text.substr(start, pos - start));
        start = pos + 1;
    }
}

std::vector<std::string> lines(const std::string& text) {
    REQUIRE_FALSE(text.empty());
    REQUIRE(text.back() == '\n');
    std::vector<std::string> result = split(text, '\n');
    result.pop_back();
    return result;
}

// Hand-computed cases use integers only, so every double is exact and compared with ==.
StepSnapshot scripted(std::int64_t step, double fundamental, const std::vector<AgentState>& agents,
                      const std::vector<TradeRecord>& records) {
    StepSnapshot snapshot;
    snapshot.step = step;
    snapshot.fundamental = fundamental;
    snapshot.agents = agents;
    snapshot.trade_records = records;
    return snapshot;
}

AgentState inventoryOnly(std::uint32_t agent, equilibrium::Qty inventory) {
    AgentState state;
    state.agent = AgentId{agent};
    state.inventory = inventory;
    return state;
}

TradeRecord trade(equilibrium::Price price, equilibrium::Qty qty, Side aggressor,
                  std::uint32_t resting, std::uint32_t incoming) {
    TradeRecord record;
    record.seq = 1;
    record.price = price;
    record.qty = qty;
    record.aggressor = aggressor;
    record.resting_agent = AgentId{resting};
    record.incoming_agent = AgentId{incoming};
    return record;
}

// F's market, noise and four trader seats (configs/phase3_f.json), spelt out, then maker
// seats at the given half-spreads (traders first, ADR-009 s3).
Config fieldConfig(std::uint64_t seed, std::int64_t steps,
                   const std::vector<std::int64_t>& widths) {
    Config config;
    config.run.seed = seed;
    config.run.steps = steps;
    config.market.opening_price_ticks = 10'000;
    config.market.drift_per_step = 0.0;
    config.market.sigma_quiet = 0.0002;
    config.market.sigma_stressed = 0.001;
    config.market.p_quiet_to_stressed = 0.001;
    config.market.p_stressed_to_quiet = 0.01;
    config.noise.arrival_rate = 2.0;
    config.noise.p_market = 0.3;
    config.noise.offset_mean_ticks = 4.0;
    config.noise.size_log_mu = 2.3;
    config.noise.size_log_sigma = 0.5;
    config.noise.max_order_qty = 1000;
    config.noise.lifetime_mean_steps = 30.0;
    for (const std::int64_t lag : {0, 5, 20}) {
        InformedTraderConfig informed;
        informed.entry_threshold_ticks = 3.0;
        informed.exit_threshold_ticks = 1.0;
        informed.inventory_cap = 10'000;
        informed.order_qty = 10;
        informed.lag_steps = lag;
        informed.max_participation = 0.5;
        config.seats.emplace_back(informed);
    }
    InstitutionalTraderConfig inst;
    inst.parent_qty = 500;
    inst.duration_steps = 100;
    inst.slices = 10;
    inst.gap_steps = 400;
    inst.limit_offset_ticks = 10.0;
    config.seats.emplace_back(inst);
    for (const std::int64_t w : widths) {
        FixedSpreadMakerConfig maker;
        maker.half_spread_ticks = w;
        maker.quote_qty = 10;
        config.seats.emplace_back(maker);
    }
    return config;
}

// Records the fundamental of the last step.
class LastFundamental final : public equilibrium::StepSink {
public:
    void onStep(const StepSnapshot& snapshot) override { value = snapshot.fundamental; }
    double value = 0.0;
};

double toDouble(const std::string& s) {
    double value = 0.0;
    const auto [ptr, ec] = std::from_chars(s.data(), s.data() + s.size(), value);
    REQUIRE(ec == std::errc{});
    REQUIRE(ptr == s.data() + s.size());
    return value;
}

}  // namespace

// V_0 = 100. Signs: the incoming account has s = +1 if the aggressor is Buy, the resting
// account the opposite. E = sum s q (V_t - p); H = sum_t q_{t-1} (V_t - V_{t-1}), q_0 = 0.
TEST_CASE("EdgeAccumulator: hand-computed edge and inventory term over scripted steps",
          "[output][edge]") {
    er::EdgeAccumulator acc(100.0);
    CHECK(acc.edges().empty());

    // Step 1, V = 101: noise (0) buys 5 at 100 from the maker (1), who rests.
    //   incoming 0: s = +1, 5 * (101 - 100) = +5; resting 1: s = -1, -5.
    //   q_0 = 0, so H = 0 for everyone.
    const std::vector<TradeRecord> t1 = {trade(100, 5, Side::Buy, 1, 0)};
    acc.onStep(scripted(1, 101.0, {inventoryOnly(0, 5), inventoryOnly(1, -5), inventoryOnly(2, 0)},
                        t1));
    REQUIRE(acc.edges().size() == 3);
    CHECK(acc.edges()[0].edge_fund == 5.0);
    CHECK(acc.edges()[1].edge_fund == -5.0);
    CHECK(acc.edges()[2].edge_fund == 0.0);
    CHECK(acc.edges()[0].inventory_fund == 0.0);
    CHECK(acc.edges()[1].inventory_fund == 0.0);
    CHECK(acc.edges()[0].agent == AgentId{0});
    CHECK(acc.edges()[2].agent == AgentId{2});

    // Step 2, V = 103, no trades: H += q_1 * (103 - 101): noise 5 * 2 = +10, maker -5 * 2 = -10.
    acc.onStep(scripted(2, 103.0, {inventoryOnly(0, 5), inventoryOnly(1, -5), inventoryOnly(2, 0)},
                        {}));
    CHECK(acc.edges()[0].edge_fund == 5.0);
    CHECK(acc.edges()[0].inventory_fund == 10.0);
    CHECK(acc.edges()[1].inventory_fund == -10.0);

    // Step 3, V = 102: the maker (incoming) sells 2 at 104 to the trader's (2) resting bid.
    //   incoming 1: s = -1, -1 * 2 * (102 - 104) = +4; resting 2: s = +1, 2 * (102 - 104) = -4.
    //   H with q_2 = (5, -5, 0) and dV = 102 - 103 = -1: noise -5, maker +5, trader 0.
    const std::vector<TradeRecord> t3 = {trade(104, 2, Side::Sell, 2, 1)};
    acc.onStep(scripted(3, 102.0, {inventoryOnly(0, 5), inventoryOnly(1, -7), inventoryOnly(2, 2)},
                        t3));
    CHECK(acc.edges()[0].edge_fund == 5.0);
    CHECK(acc.edges()[1].edge_fund == -1.0);
    CHECK(acc.edges()[2].edge_fund == -4.0);
    CHECK(acc.edges()[0].inventory_fund == 5.0);
    CHECK(acc.edges()[1].inventory_fund == -5.0);
    CHECK(acc.edges()[2].inventory_fund == 0.0);

    // Step 4, V = 102 (unchanged), two trades in one step:
    //   (a) trader (incoming) buys 3 at 101 from the maker: trader +3 * 1 = +3, maker -3;
    //   (b) trader (incoming) sells 1 at 103 into the noise bid: trader -1 * 1 * (102 - 103)
    //       = +1, noise (resting, s = +1) 1 * (102 - 103) = -1.
    //   dV = 0, so H is unchanged.
    const std::vector<TradeRecord> t4 = {trade(101, 3, Side::Buy, 1, 2),
                                         trade(103, 1, Side::Sell, 0, 2)};
    acc.onStep(scripted(4, 102.0, {inventoryOnly(0, 6), inventoryOnly(1, -10), inventoryOnly(2, 4)},
                        t4));
    CHECK(acc.edges()[0].edge_fund == 4.0);
    CHECK(acc.edges()[1].edge_fund == -4.0);
    CHECK(acc.edges()[2].edge_fund == 0.0);
    CHECK(acc.edges()[0].inventory_fund == 5.0);
    CHECK(acc.edges()[1].inventory_fund == -5.0);
    CHECK(acc.edges()[2].inventory_fund == 0.0);

    // Step 5, V = 100: a noise-vs-noise trade (account 0 on both sides) nets to 0.
    //   incoming s = +1: 4 * (100 - 99) = +4; resting s = -1: -4. dV = -2 on q_4 = (6, -10, 4):
    //   H += -12, +20, -8.
    const std::vector<TradeRecord> t5 = {trade(99, 4, Side::Buy, 0, 0)};
    acc.onStep(scripted(5, 100.0, {inventoryOnly(0, 6), inventoryOnly(1, -10), inventoryOnly(2, 4)},
                        t5));
    CHECK(acc.edges()[0].edge_fund == 4.0);
    CHECK(acc.edges()[1].edge_fund == -4.0);
    CHECK(acc.edges()[2].edge_fund == 0.0);
    CHECK(acc.edges()[0].inventory_fund == -7.0);
    CHECK(acc.edges()[1].inventory_fund == 15.0);
    CHECK(acc.edges()[2].inventory_fund == -8.0);

    double edge_sum = 0.0;
    double inventory_sum = 0.0;
    for (const auto& e : acc.edges()) {
        edge_sum += e.edge_fund;
        inventory_sum += e.inventory_fund;
    }
    CHECK(edge_sum == 0.0);
    CHECK(inventory_sum == 0.0);
}

TEST_CASE("EdgeAccumulator: V_{t-1} of step 2 is the fundamental of step 1", "[output][edge]") {
    er::EdgeAccumulator acc(7.0);
    const std::vector<TradeRecord> t1 = {trade(10, 2, Side::Buy, 1, 0)};
    acc.onStep(scripted(1, 20.0, {inventoryOnly(0, 2), inventoryOnly(1, -2)}, t1));
    CHECK(acc.edges()[0].edge_fund == 20.0);  // 2 * (20 - 10)
    CHECK(acc.edges()[0].inventory_fund == 0.0);  // q_0 = 0, whatever V_0 is
    acc.onStep(scripted(2, 25.0, {inventoryOnly(0, 2), inventoryOnly(1, -2)}, {}));
    CHECK(acc.edges()[0].inventory_fund == 10.0);  // q_1 = 2, V_2 - V_1 = 5
    CHECK(acc.edges()[1].inventory_fund == -10.0);
}

TEST_CASE("FanOutSink passes every snapshot to every sink, in order", "[output][edge]") {
    struct Counter final : equilibrium::StepSink {
        std::vector<std::int64_t>* log = nullptr;
        std::int64_t tag = 0;
        void onStep(const StepSnapshot& s) override { log->push_back(tag * 1000 + s.step); }
    };
    std::vector<std::int64_t> log;
    Counter a;
    Counter b;
    a.log = &log;
    b.log = &log;
    a.tag = 1;
    b.tag = 2;
    er::FanOutSink fan({&a, &b});
    StepSnapshot s1;
    s1.step = 1;
    StepSnapshot s2;
    s2.step = 2;
    fan.onStep(s1);
    fan.onStep(s2);
    CHECK(log == std::vector<std::int64_t>{1001, 2001, 1002, 2002});
}

// Tolerances fixed before the first run (ADR-009 s1, thresholds file): per account
// 1e-6 * max(1, |final_cash| + |q_T V_T| + |E| + |H|); for a sum over accounts,
// 1e-6 * max(1, the sum over accounts of that scale).
TEST_CASE("EdgeAccumulator on real runs: E + H = final_pnl_fund, and both sum to zero over "
          "accounts",
          "[output][edge]") {
    for (const std::uint64_t seed : {11ULL, 12ULL, 13ULL}) {
        const Config config = fieldConfig(seed, 3000, {1, 2, 4, 8});
        SummaryAccumulator summary;
        er::EdgeAccumulator edge(static_cast<double>(config.market.opening_price_ticks));
        LastFundamental last;
        er::FanOutSink sink({&summary, &edge, &last});
        SimulationEngine engine(config, &sink);
        REQUIRE(engine.run(config.run.steps) == EngineStatus::Running);
        REQUIRE(summary.summaries().size() == config.seats.size() + 1);
        REQUIRE(edge.edges().size() == summary.summaries().size());

        double scale_sum = 0.0;
        double edge_sum = 0.0;
        double inventory_sum = 0.0;
        double max_abs_edge = 0.0;
        for (std::size_t i = 0; i < summary.summaries().size(); ++i) {
            const auto& s = summary.summaries()[i];
            const auto& e = edge.edges()[i];
            REQUIRE(e.agent == s.agent);
            const double scale = std::abs(static_cast<double>(s.final_cash)) +
                                 std::abs(static_cast<double>(s.final_inventory) * last.value) +
                                 std::abs(e.edge_fund) + std::abs(e.inventory_fund);
            INFO("seed " << seed << " account " << i << " E " << e.edge_fund << " H "
                         << e.inventory_fund << " pnl " << s.final_pnl_fund);
            CHECK(std::abs(e.edge_fund + e.inventory_fund - s.final_pnl_fund) <=
                  1e-6 * std::max(1.0, scale));
            scale_sum += scale;
            edge_sum += e.edge_fund;
            inventory_sum += e.inventory_fund;
            max_abs_edge = std::max(max_abs_edge, std::abs(e.edge_fund));
        }
        INFO("seed " << seed << " edge sum " << edge_sum << " inventory sum " << inventory_sum);
        CHECK(std::abs(edge_sum) <= 1e-6 * std::max(1.0, scale_sum));
        CHECK(std::abs(inventory_sum) <= 1e-6 * std::max(1.0, scale_sum));
        CHECK(max_abs_edge > 0.0);  // not vacuous: somebody earned or lost edge
    }
}

TEST_CASE("summary.csv from the full-log composite sink is byte-identical to the summary-log "
          "one, edge columns last",
          "[output][edge]") {
    for (const std::uint64_t seed : {21ULL, 22ULL}) {
        const Config config = fieldConfig(seed, 1500, {2, 4, 6, 10});

        double last_fundamental = 0.0;
        auto summaryText = [&](bool full) {
            std::ostringstream market;
            std::ostringstream agents;
            std::ostringstream trades;
            std::ostringstream parents;
            er::CsvFullSink csv(market, agents, trades, parents);
            SummaryAccumulator summary;
            er::EdgeAccumulator edge(static_cast<double>(config.market.opening_price_ticks));
            LastFundamental last;
            er::FanOutSink composite({&csv, &summary, &edge, &last});
            er::FanOutSink summary_only({&summary, &edge, &last});
            SimulationEngine engine(config, full ? &composite : &summary_only);
            REQUIRE(engine.run(config.run.steps) == EngineStatus::Running);
            std::ostringstream out;
            er::writeSummaryHeader(out);
            REQUIRE(er::writeSummaryRows(out, seed, summary, edge, engine.status()));
            last_fundamental = last.value;
            return out.str();
        };
        const std::string from_summary = summaryText(false);
        const std::string from_full = summaryText(true);
        CHECK(from_summary == from_full);
        const auto rows = lines(from_full);
        REQUIRE(rows.size() == 1 + config.seats.size() + 1);
        const auto header = split(rows[0], ',');
        REQUIRE(header.size() == 14);
        CHECK(header[11] == "status");
        CHECK(header[12] == "edge_fund");
        CHECK(header[13] == "inventory_fund");
        // The edge columns are not silently zero: some maker (seats after the four traders,
        // accounts 5 and up) has a non-zero edge_fund, and every row satisfies
        // E + H = final_pnl_fund within 1e-6 * max(1, |cash| + |q V_T| + |E| + |H|).
        bool some_maker_edge = false;
        for (std::size_t i = 1; i < rows.size(); ++i) {
            const auto fields = split(rows[i], ',');
            REQUIRE(fields.size() == 14);
            const double edge_fund = toDouble(fields[12]);
            const double inventory_fund = toDouble(fields[13]);
            const double pnl = toDouble(fields[5]);
            const double cash = toDouble(fields[3]);
            const double inventory = toDouble(fields[2]);
            const double scale = std::abs(cash) + std::abs(inventory * last_fundamental) +
                                 std::abs(edge_fund) + std::abs(inventory_fund);
            CHECK(std::abs(edge_fund + inventory_fund - pnl) <= 1e-6 * std::max(1.0, scale));
            if (i - 1 >= 5 && edge_fund != 0.0) {
                some_maker_edge = true;
            }
        }
        CHECK(some_maker_edge);
    }
}

TEST_CASE("writeSummaryRows reports an accumulator mismatch as an error, in every build",
          "[output][edge]") {
    // The edge accumulator saw no steps while the summary saw 100: writing would index past
    // its rows. The function must return false and write nothing, not rely on an assert.
    const Config config = fieldConfig(31, 100, {2});
    SummaryAccumulator summary;
    SimulationEngine engine(config, &summary);
    REQUIRE(engine.run(config.run.steps) == EngineStatus::Running);
    const er::EdgeAccumulator unfed(10'000.0);
    std::ostringstream out;
    CHECK_FALSE(er::writeSummaryRows(out, 31, summary, unfed, engine.status()));
    CHECK(out.str().empty());
}

TEST_CASE("EdgeAccumulator records a trade naming an unknown account instead of indexing past "
          "its rows, and writeSummaryRows then refuses",
          "[output][edge]") {
    // A trade whose incoming account (7) is beyond the three accounts of the snapshot. In a
    // release build an assert is gone; the accumulator must flag it and write nothing.
    er::EdgeAccumulator acc(100.0);
    CHECK(acc.consistent());
    const std::vector<AgentState> agents = {inventoryOnly(0, 0), inventoryOnly(1, 0),
                                            inventoryOnly(2, 0)};
    acc.onStep(scripted(1, 101.0, agents, {trade(100, 5, Side::Buy, 1, 7)}));
    CHECK_FALSE(acc.consistent());
    CHECK(acc.edges()[0].edge_fund == 0.0);
    CHECK(acc.edges()[1].edge_fund == 0.0);
    CHECK(acc.edges()[2].edge_fund == 0.0);

    // Same for a resting account out of range.
    er::EdgeAccumulator resting(100.0);
    resting.onStep(scripted(1, 101.0, agents, {trade(100, 5, Side::Buy, 9, 0)}));
    CHECK_FALSE(resting.consistent());

    // The flag keeps writeSummaryRows from writing, even when the account counts agree.
    er::EdgeAccumulator matching(100.0);
    SummaryAccumulator three;
    // StepSnapshot holds spans, so the records must outlive the snapshot: a named vector, not a
    // temporary braced list.
    const std::vector<TradeRecord> records = {trade(100, 5, Side::Buy, 1, 7)};
    const StepSnapshot s = scripted(1, 101.0, agents, records);
    three.onStep(s);
    matching.onStep(s);
    REQUIRE(matching.edges().size() == three.summaries().size());
    std::ostringstream out;
    CHECK_FALSE(er::writeSummaryRows(out, 31, three, matching, EngineStatus::Running));
    CHECK(out.str().empty());
}

TEST_CASE("EdgeAccumulator records a change in the number of accounts between steps",
          "[output][edge]") {
    er::EdgeAccumulator acc(100.0);
    acc.onStep(scripted(1, 101.0, {inventoryOnly(0, 0), inventoryOnly(1, 0)}, {}));
    CHECK(acc.consistent());
    acc.onStep(scripted(2, 102.0, {inventoryOnly(0, 0), inventoryOnly(1, 0), inventoryOnly(2, 0)},
                        {}));
    CHECK_FALSE(acc.consistent());
    CHECK(acc.edges().size() == 2);
}
