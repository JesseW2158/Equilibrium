#include "equilibrium/agents/competitive_dealer.hpp"

#include <catch2/catch_test_macros.hpp>
#include <catch2/matchers/catch_matchers_floating_point.hpp>

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <optional>
#include <utility>
#include <vector>

#include "engine_test_agents.hpp"
#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/engine.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/types.hpp"

// CompetitiveDealer (ADR-010 s2, s7). The unit cases drive act() with hand-built views.
// The engine cases run the dealer in a noisy market with fixed-spread makers beside it, on
// seeds 1-10 (plumbing seeds, never evaluation seeds, ADR-006) and 2,000 steps, and check
// properties that must hold on every step: the dealer never takes liquidity, cancels and
// reposts every step, tracks inventory exactly, and never breaks its floor.

namespace et = equilibrium::engine_test;
using equilibrium::AgentAction;
using equilibrium::AgentId;
using equilibrium::BookView;
using equilibrium::CompetitiveDealer;
using equilibrium::CompetitiveDealerConfig;
using equilibrium::Config;
using equilibrium::DealerDiagnostics;
using equilibrium::EngineStatus;
using equilibrium::Fill;
using equilibrium::NewOrder;
using equilibrium::OrderBook;
using equilibrium::OrderId;
using equilibrium::OrderRequest;
using equilibrium::OrderType;
using equilibrium::Placement;
using equilibrium::Price;
using equilibrium::Qty;
using equilibrium::RestingOrder;
using equilibrium::Seat;
using equilibrium::SeatRole;
using equilibrium::Side;
using equilibrium::SimulationEngine;
using Catch::Matchers::WithinAbs;

namespace {

constexpr std::size_t kDealerSeat = 0;
const AgentId kDealerId{1};

CompetitiveDealerConfig dealerConfig(Placement placement = Placement::Join, double s = 1.0,
                                     double f = 1.0) {
    CompetitiveDealerConfig c;
    c.placement = placement;
    c.skew_multiplier = s;
    c.floor_multiplier = f;
    // kappa = s * gamma * sigma^2 * h = 1 tick per lot at the sigma prior (1) and h = 10.
    c.gamma = 0.1;
    c.sigma_prior_ticks = 1.0;
    c.horizon_steps = 10;
    c.beta_ticks = 1.0;
    c.a_prior_ticks = 0.0;
    c.a_volume_memory_shares = 1000.0;
    c.quote_qty = 10;
    c.inventory_limit_shares = 1000;
    return c;
}

// The dealer at seat 0, then a tight and a wide fixed-spread maker, in a noisy market.
Config marketConfig(std::uint64_t seed, std::int64_t steps, const CompetitiveDealerConfig& dealer) {
    Config config = et::makeConfig(seed, steps);
    config.seats.push_back(dealer);
    et::addFixedMaker(config, 3, 10);
    et::addFixedMaker(config, 16, 10);
    REQUIRE(equilibrium::validate(config).empty());
    return config;
}

// Wraps the real seat: forwards, records what the dealer did at each act.
class Recorder final : public equilibrium::Agent {
public:
    struct Act {
        std::int64_t step = 0;
        std::vector<OrderId> own_ids;  // what the view showed as resting
        AgentAction action;
    };

    explicit Recorder(std::unique_ptr<equilibrium::Agent> inner) : inner_(std::move(inner)) {}

    AgentAction act(const BookView& view) override {
        AgentAction action = inner_->act(view);
        Act record;
        record.step = view.step();
        for (const RestingOrder& order : view.ownOrders()) {
            record.own_ids.push_back(order.id);
        }
        record.action = action;
        acts.push_back(std::move(record));
        return action;
    }
    void onFill(const Fill& fill) override { inner_->onFill(fill); }

    std::vector<Act> acts;

private:
    std::unique_ptr<equilibrium::Agent> inner_;
};

// An engine whose seat 0 (the dealer, built by makeSeats) is wrapped by a Recorder.
struct Rig {
    explicit Rig(const Config& config, et::RecordingSink* sink = nullptr)
        : engine(config,
                 [&](const equilibrium::MarketGenerator& market) {
                     std::vector<Seat> seats = equilibrium::makeSeats(config, market);
                     dealer = dynamic_cast<CompetitiveDealer*>(seats[kDealerSeat].agent.get());
                     REQUIRE(dealer != nullptr);
                     auto recorder = std::make_unique<Recorder>(std::move(seats[kDealerSeat].agent));
                     recorder_ptr = recorder.get();
                     seats[kDealerSeat].agent = std::move(recorder);
                     return seats;
                 },
                 sink) {}

    CompetitiveDealer* dealer = nullptr;
    Recorder* recorder_ptr = nullptr;
    SimulationEngine engine;
};

void rest(OrderBook& book, std::uint64_t id, std::uint32_t agent, Side side, Price price, Qty qty) {
    const auto r =
        book.submit(NewOrder{OrderId{id}, AgentId{agent}, side, OrderType::Limit, price, qty});
    REQUIRE(r.trades.empty());
}

}  // namespace

TEST_CASE("CompetitiveDealer: join quotes the rival prices, one bid and one ask of quote_qty",
          "[competitive_dealer]") {
    // Rivals 100 / 110, gamma 0 effects absent at q = 0, a = 0 so w = 0.5, r = m0 = 105:
    // bid = min(floor(100), floor(104.5) = 104, 109) = 100; ask = max(110, ceil(105.5) = 106,
    // 101) = 110.
    CompetitiveDealer dealer(dealerConfig(), 10'000.0);
    OrderBook book(105);
    rest(book, 1, 2, Side::Buy, 100, 5);
    rest(book, 2, 3, Side::Sell, 110, 5);
    const std::vector<RestingOrder> own;
    const BookView view(book, kDealerId, 1, {}, own, {});
    const AgentAction action = dealer.act(view);
    REQUIRE(action.orders.size() == 2);
    CHECK(action.orders[0] == OrderRequest{Side::Buy, OrderType::Limit, 100, 10});
    CHECK(action.orders[1] == OrderRequest{Side::Sell, OrderType::Limit, 110, 10});
    CHECK(action.cancels.empty());
}

TEST_CASE("CompetitiveDealer: onFill tracks inventory", "[competitive_dealer]") {
    CompetitiveDealer dealer(dealerConfig(), 10'000.0);
    CHECK(dealer.inventory() == 0);
    Fill buy;
    buy.side = Side::Buy;
    buy.qty = 7;
    dealer.onFill(buy);
    Fill sell;
    sell.side = Side::Sell;
    sell.qty = 12;
    dealer.onFill(sell);
    CHECK(dealer.inventory() == -5);
}

TEST_CASE("CompetitiveDealer: skew moves both quotes by kappa * q", "[competitive_dealer]") {
    // Long 20 shares = 2 lots, kappa = 1 tick per lot (sigma 1, gamma 0.1, h 10, s 1), beta 0
    // effect (ofi 0): shift = -2. Rivals 100 / 110: bid = min(floor(100 - 2) = 98,
    // floor(r - w) = floor(103 - 0.5) = 102, 109) = 98; ask = max(ceil(110 - 2) = 108,
    // ceil(103.5) = 104, 101) = 108.
    CompetitiveDealer dealer(dealerConfig(), 10'000.0);
    Fill buy;
    buy.side = Side::Buy;
    buy.qty = 20;
    dealer.onFill(buy);
    OrderBook book(105);
    rest(book, 1, 2, Side::Buy, 100, 50);
    rest(book, 2, 3, Side::Sell, 110, 50);
    const std::vector<RestingOrder> own;
    const BookView view(book, kDealerId, 1, {}, own, {});
    const AgentAction action = dealer.act(view);
    REQUIRE(action.orders.size() == 2);
    CHECK(action.orders[0].price == 98);
    CHECK(action.orders[1].price == 108);
}

TEST_CASE("CompetitiveDealer: diagnostics count the step, the small rival and the flags",
          "[competitive_dealer]") {
    // Rival bid 100 holds 7 shares and the dealer's own resting bid of 4 sits at the same
    // price: the level shows 11 shares, but the rival level is 7 < quote_qty 10, so it is
    // small. The rival ask holds 50: not small.
    CompetitiveDealer dealer(dealerConfig(), 10'000.0);
    OrderBook book(105);
    rest(book, 1, 2, Side::Buy, 100, 7);
    rest(book, 2, 1, Side::Buy, 100, 4);  // the dealer's own order (agent 1)
    rest(book, 3, 3, Side::Sell, 110, 50);
    const std::vector<RestingOrder> own = {*book.find(OrderId{2})};
    const BookView view(book, kDealerId, 1, {}, own, {});
    static_cast<void>(dealer.act(view));
    const DealerDiagnostics d = dealer.diagnostics();
    CHECK(d.steps_acted == 1);
    CHECK(d.steps_quoted == 1);
    CHECK(d.small_rival_steps == 1);
    CHECK(d.small_rival_share == 1.0);
    CHECK(d.fallback_steps == 0);
    CHECK(d.limit_binding_steps == 0);
    CHECK(d.floor_violations == 0);
    CHECK(d.builder_violations == 0);
    CHECK(d.kappa_samples.size() == 1);
    CHECK(d.abs_shift_samples.size() == 1);
    CHECK(d.sigma_mean == 1.0);
    CHECK(d.ofi_consistent);
    CHECK(d.volatility_consistent);
    CHECK(d.adverse_selection_consistent);
    CHECK(d.policy_consistent);
    CHECK_FALSE(d.raw_markout_mean_after_burnin.has_value());
}

TEST_CASE("CompetitiveDealer: a rival level of at least quote_qty is not small",
          "[competitive_dealer]") {
    CompetitiveDealer dealer(dealerConfig(), 10'000.0);
    OrderBook book(105);
    rest(book, 1, 2, Side::Buy, 100, 10);
    rest(book, 2, 3, Side::Sell, 110, 50);
    const std::vector<RestingOrder> own;
    const BookView view(book, kDealerId, 1, {}, own, {});
    static_cast<void>(dealer.act(view));
    CHECK(dealer.diagnostics().small_rival_steps == 0);
}

TEST_CASE("CompetitiveDealer: the diagnostics quantile helper interpolates linearly",
          "[competitive_dealer]") {
    const std::vector<double> samples = {4.0, 1.0, 3.0, 2.0, 5.0};
    CHECK(equilibrium::quantile(samples, 0.0) == 1.0);
    CHECK(equilibrium::quantile(samples, 0.5) == 3.0);
    CHECK(equilibrium::quantile(samples, 1.0) == 5.0);
    CHECK_THAT(equilibrium::quantile(samples, 0.05), WithinAbs(1.2, 1e-12));
    CHECK_THAT(equilibrium::quantile(samples, 0.95), WithinAbs(4.8, 1e-12));
    CHECK(equilibrium::quantile({}, 0.5) == 0.0);
}

TEST_CASE("CompetitiveDealer: cancels every own order and reposts every step",
          "[competitive_dealer][engine]") {
    constexpr std::int64_t kSteps = 300;
    Rig rig(marketConfig(3, kSteps, dealerConfig()));
    REQUIRE(rig.engine.run(kSteps) == EngineStatus::Running);
    const auto& acts = rig.recorder_ptr->acts;
    REQUIRE(acts.size() == static_cast<std::size_t>(kSteps));

    std::size_t non_empty_cancels = 0;
    std::vector<OrderId> previous_orders_in_book;
    for (const auto& act : acts) {
        // At most one bid and one ask.
        CHECK(act.action.orders.size() <= 2);
        std::size_t bids = 0;
        std::size_t asks = 0;
        for (const OrderRequest& o : act.action.orders) {
            CHECK(o.type == OrderType::Limit);
            (o.side == Side::Buy ? bids : asks) += 1;
        }
        CHECK(bids <= 1);
        CHECK(asks <= 1);
        // It cancels exactly what the view shows as resting: all of it, every step.
        std::vector<OrderId> cancels = act.action.cancels;
        std::vector<OrderId> shown = act.own_ids;
        std::sort(cancels.begin(), cancels.end());
        std::sort(shown.begin(), shown.end());
        CHECK(cancels == shown);
        non_empty_cancels += cancels.empty() ? 0U : 1U;
        // From step 2 on there is something to cancel unless both sides were filled away
        // or not quoted: it quotes both sides every step here (the book is never empty of
        // rivals), so a resting order from the previous step is the rule.
        if (act.step >= 2) {
            CHECK(act.action.orders.size() == 2);
        }
    }
    // Non-vacuous: the cancel branch ran on most steps (a quote can be filled away).
    CHECK(non_empty_cancels > static_cast<std::size_t>(kSteps) / 2);
    CHECK(rig.engine.stats().rejected_cancels == 0);
    CHECK(rig.engine.stats().rejected_orders == 0);
}

TEST_CASE("CompetitiveDealer: never takes liquidity in a noisy run (seeds 1-10)",
          "[competitive_dealer][engine]") {
    constexpr std::int64_t kSteps = 2000;
    std::int64_t dealer_fills = 0;
    for (std::uint64_t seed = 1; seed <= 10; ++seed) {
        et::RecordingSink sink;
        Rig rig(marketConfig(seed, kSteps, dealerConfig()), &sink);
        REQUIRE(rig.engine.run(kSteps) == EngineStatus::Running);
        std::int64_t trades = 0;
        for (const auto& step : sink.steps) {
            for (const auto& trade : step.trade_records) {
                ++trades;
                INFO("seed " << seed << " step " << step.step << " seq " << trade.seq);
                CHECK(trade.incoming_agent != kDealerId);
                if (trade.resting_agent == kDealerId) {
                    ++dealer_fills;
                }
            }
        }
        CHECK(trades > 1000);
        CHECK(rig.engine.stats().maker_marketable == 0);
        CHECK(rig.engine.stats().rejected_orders == 0);
        CHECK(rig.engine.stats().rejected_cancels == 0);
    }
    CHECK(dealer_fills > 100);  // non-vacuous: the dealer was traded against
}

TEST_CASE("CompetitiveDealer: inventory from fills equals the ledger on every step",
          "[competitive_dealer][engine]") {
    constexpr std::int64_t kSteps = 1000;
    for (const std::uint64_t seed : {1ULL, 2ULL, 3ULL}) {
        Rig rig(marketConfig(seed, kSteps, dealerConfig()));
        bool moved = false;
        for (std::int64_t i = 0; i < kSteps; ++i) {
            REQUIRE(rig.engine.step() == EngineStatus::Running);
            const Qty ledger = rig.engine.ledger().inventory(kDealerId);
            INFO("seed " << seed << " step " << i + 1);
            REQUIRE(rig.dealer->inventory() == ledger);
            moved = moved || ledger != 0;
        }
        CHECK(moved);
    }
}

TEST_CASE("CompetitiveDealer: floor_violations is 0 over noisy runs, for every placement",
          "[competitive_dealer][engine]") {
    constexpr std::int64_t kSteps = 2000;
    struct Case {
        Placement placement;
        double s;
        double f;
        double a_prior;
    };
    // a_prior 2 makes the floor bind often (w = f * a = 2 or 8 ticks).
    const std::vector<Case> cases = {{Placement::Join, 1.0, 1.0, 0.0},
                                     {Placement::Improve, 4.0, 1.0, 2.0},
                                     {Placement::Behind, 1.0, 4.0, 2.0},
                                     {Placement::Join, 0.0, 4.0, 2.0}};
    std::int64_t floor_binding_total = 0;
    for (const Case& c : cases) {
        for (std::uint64_t seed = 1; seed <= 4; ++seed) {
            CompetitiveDealerConfig dc = dealerConfig(c.placement, c.s, c.f);
            dc.a_prior_ticks = c.a_prior;
            Rig rig(marketConfig(seed, kSteps, dc));
            REQUIRE(rig.engine.run(kSteps) == EngineStatus::Running);
            const DealerDiagnostics d = rig.dealer->diagnostics();
            INFO("placement " << static_cast<int>(c.placement) << " seed " << seed);
            CHECK(d.floor_violations == 0);
            CHECK(d.builder_violations == 0);
            floor_binding_total += d.floor_binding_steps;
        }
    }
    CHECK(floor_binding_total > 0);  // non-vacuous: the floor did bind somewhere
}

TEST_CASE("CompetitiveDealer: the diagnostics are consistent over a noisy run",
          "[competitive_dealer][engine]") {
    constexpr std::int64_t kSteps = 2000;
    Rig rig(marketConfig(5, kSteps, dealerConfig()));
    REQUIRE(rig.engine.run(kSteps) == EngineStatus::Running);
    const DealerDiagnostics d = rig.dealer->diagnostics();

    CHECK(d.steps_acted == kSteps);
    CHECK(d.steps_quoted <= d.steps_acted);
    CHECK(d.steps_quoted > 0);
    for (const std::int64_t count :
         {d.floor_binding_steps, d.fallback_steps, d.limit_binding_steps,
          d.fractional_shift_steps, d.small_rival_steps}) {
        CHECK(count >= 0);
        CHECK(count <= d.steps_acted);
    }
    for (const double share : {d.floor_binding_share, d.fallback_share, d.limit_binding_share,
                               d.fractional_shift_share, d.small_rival_share}) {
        CHECK(share >= 0.0);
        CHECK(share <= 1.0);
    }
    CHECK(d.floor_binding_share ==
          static_cast<double>(d.floor_binding_steps) / static_cast<double>(d.steps_acted));
    CHECK(d.fallback_share ==
          static_cast<double>(d.fallback_steps) / static_cast<double>(d.steps_acted));
    CHECK(d.kappa_samples.size() == static_cast<std::size_t>(d.steps_acted));
    CHECK(d.abs_shift_samples.size() == static_cast<std::size_t>(d.steps_acted));
    CHECK(std::all_of(d.kappa_samples.begin(), d.kappa_samples.end(),
                      [](double k) { return std::isfinite(k) && k >= 0.0; }));
    CHECK(std::all_of(d.abs_shift_samples.begin(), d.abs_shift_samples.end(),
                      [](double x) { return std::isfinite(x) && x >= 0.0; }));
    CHECK(d.sigma_mean > 0.0);
    CHECK(std::isfinite(d.sigma_mean));
    const double q05 = equilibrium::quantile(d.kappa_samples, 0.05);
    const double q50 = equilibrium::quantile(d.kappa_samples, 0.5);
    const double q95 = equilibrium::quantile(d.kappa_samples, 0.95);
    CHECK(q05 <= q50);
    CHECK(q50 <= q95);
    CHECK(d.ofi_consistent);
    CHECK(d.volatility_consistent);
    CHECK(d.adverse_selection_consistent);
    CHECK(d.policy_consistent);
    CHECK(d.builder_violations == 0);
    CHECK(d.floor_violations == 0);
    // With 2,000 steps the burn-in (step >= 501) has observations if the dealer or anyone
    // was traded against: market-wide aggressor volume is not zero.
    REQUIRE(d.raw_markout_mean_after_burnin.has_value());
    CHECK(std::isfinite(*d.raw_markout_mean_after_burnin));
}

TEST_CASE("CompetitiveDealer: a dealer with no rival and no trade quotes around the opening price",
          "[competitive_dealer]") {
    // Empty book, no tape: m0 = opening 10,000 (given to the constructor, not the book's 500),
    // a = 0, w = 0.5, markup 1: bid = floor(10,000 - 0.5 - 1) = 9,998, ask = ceil(10,001.5) =
    // 10,002.
    CompetitiveDealer dealer(dealerConfig(), 10'000.0);
    const OrderBook book(500);
    const std::vector<RestingOrder> own;
    const BookView view(book, kDealerId, 1, {}, own, {});
    const AgentAction action = dealer.act(view);
    REQUIRE(action.orders.size() == 2);
    CHECK(action.orders[0].price == 9'998);
    CHECK(action.orders[1].price == 10'002);
    const DealerDiagnostics d = dealer.diagnostics();
    CHECK(d.fallback_steps == 1);
    CHECK(d.fallback_share == 1.0);
}

TEST_CASE("CompetitiveDealer: the quote is a pure function of state and view",
          "[competitive_dealer]") {
    // Two dealers fed the same views give the same actions step by step.
    CompetitiveDealer a(dealerConfig(), 10'000.0);
    CompetitiveDealer b(dealerConfig(), 10'000.0);
    OrderBook book(105);
    rest(book, 1, 2, Side::Buy, 100, 50);
    rest(book, 2, 3, Side::Sell, 110, 50);
    const std::vector<RestingOrder> own;
    std::vector<double> refs;
    for (std::int64_t step = 1; step <= 5; ++step) {
        const BookView va(book, kDealerId, step, {}, own, refs);
        const BookView vb(book, kDealerId, step, {}, own, refs);
        CHECK(a.act(va) .orders == b.act(vb).orders);
        refs.push_back(105.0 + static_cast<double>(step));
    }
}

namespace {

// Appends its seat index to a shared log each time the wrapped seat acts.
class OrderLogger final : public equilibrium::Agent {
public:
    OrderLogger(std::unique_ptr<equilibrium::Agent> inner, std::size_t seat,
                std::vector<std::size_t>& log)
        : inner_(std::move(inner)), seat_(seat), log_(log) {}
    AgentAction act(const BookView& view) override {
        log_.push_back(seat_);
        return inner_->act(view);
    }
    void onFill(const Fill& fill) override { inner_->onFill(fill); }

private:
    std::unique_ptr<equilibrium::Agent> inner_;
    std::size_t seat_;
    std::vector<std::size_t>& log_;
};

}  // namespace

TEST_CASE("CompetitiveDealer: a dealer seat is a Maker seat and is reshuffled every step",
          "[competitive_dealer][engine]") {
    constexpr std::int64_t kSteps = 300;
    const Config config = marketConfig(1'900, kSteps, dealerConfig());  // seats 0 (dealer), 1, 2
    std::vector<std::size_t> log;
    SimulationEngine engine(
        config,
        [&](const equilibrium::MarketGenerator& market) {
            std::vector<Seat> seats = equilibrium::makeSeats(config, market);
            REQUIRE(seats.size() == 3);
            for (const Seat& seat : seats) {
                REQUIRE(seat.role == SeatRole::Maker);  // the dealer by SeatRole, like the fixed makers
            }
            for (std::size_t i = 0; i < seats.size(); ++i) {
                seats[i].agent = std::make_unique<OrderLogger>(std::move(seats[i].agent), i, log);
            }
            return seats;
        });
    REQUIRE(engine.run(kSteps) == EngineStatus::Running);
    // Makers act first and only makers exist as non-noise seats: 3 acts per step, each seat once.
    REQUIRE(log.size() == 3 * static_cast<std::size_t>(kSteps));
    std::vector<std::size_t> dealer_position_count(3, 0);
    for (std::size_t step = 0; step < static_cast<std::size_t>(kSteps); ++step) {
        std::vector<std::size_t> seen(log.begin() + static_cast<std::ptrdiff_t>(3 * step),
                                      log.begin() + static_cast<std::ptrdiff_t>(3 * step + 3));
        for (std::size_t position = 0; position < 3; ++position) {
            if (seen[position] == kDealerSeat) {
                ++dealer_position_count[position];
            }
        }
        std::sort(seen.begin(), seen.end());
        CHECK(seen == std::vector<std::size_t>{0, 1, 2});
    }
    // Reshuffled: the dealer acts first, in the middle and last, each in a real share of steps
    // (a uniform shuffle gives 100 of 300 each; a fixed order would give 300 in one position).
    for (std::size_t position = 0; position < 3; ++position) {
        INFO("position " << position << " count " << dealer_position_count[position]);
        CHECK(dealer_position_count[position] > 50);
    }
}
