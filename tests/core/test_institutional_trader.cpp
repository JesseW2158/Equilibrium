#include "equilibrium/agents/institutional_trader.hpp"

#include <catch2/catch_test_macros.hpp>

#include <cstddef>
#include <cstdint>
#include <functional>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/rng.hpp"
#include "equilibrium/types.hpp"

// InstitutionalTrader, driven the way the engine drives it: act() every step from step
// 1, each returned order submitted to a real OrderBook, every trade delivered through
// onFill, and drainParentRecords() at the end of the step. A rival rests the liquidity the
// test wants before the trader acts. Hand-computed schedule: parent_qty 100, duration 10,
// slices 5 (interval 2), gap 4, so parent 0 occupies steps 5..14 with slices at 5, 7, 9,
// 11, 13, and parent 1 starts at 5 + 10 + 4 = 19.

using equilibrium::AgentAction;
using equilibrium::AgentId;
using equilibrium::BookView;
using equilibrium::Fill;
using equilibrium::InstitutionalTrader;
using equilibrium::InstitutionalTraderConfig;
using equilibrium::NewOrder;
using equilibrium::OrderBook;
using equilibrium::OrderId;
using equilibrium::OrderRequest;
using equilibrium::OrderType;
using equilibrium::ParentRecord;
using equilibrium::Price;
using equilibrium::Qty;
using equilibrium::Rng;
using equilibrium::Side;
using equilibrium::SubmitStatus;

namespace {

const AgentId kMe{1};
const AgentId kRival{2};
constexpr Price kOpening = 10'000;

InstitutionalTraderConfig config(std::int64_t parent, std::int64_t duration, std::int64_t slices,
                                 std::int64_t gap, double offset) {
    InstitutionalTraderConfig c;
    c.parent_qty = parent;
    c.duration_steps = duration;
    c.slices = slices;
    c.gap_steps = gap;
    c.limit_offset_ticks = offset;
    return c;
}

// What the rival offers at the start of a step: quantities at 9999 (bid) and 10001 (ask),
// so the reference price is 10000 and a buy child at floor(10000 + 2) = 10002 crosses the
// ask, a sell child at ceil(10000 - 2) = 9998 crosses the bid.
struct Liquidity {
    Qty bid_qty = 0;
    Qty ask_qty = 0;
};

struct Child {
    std::int64_t step = 0;
    OrderRequest request;
    Qty filled = 0;
};

class Driver {
public:
    Driver(const InstitutionalTraderConfig& c, std::uint64_t rng_seed)
        : trader_(c, Rng(rng_seed)), book_(kOpening) {}

    // Plays one step: rest the liquidity, act, submit, fills, end-of-step drain.
    // `reference_shift` moves both rival quotes (and so the reference price).
    void step(Liquidity liquidity, Price reference_shift = 0, bool drain = true) {
        ++step_;
        if (liquidity.bid_qty > 0) {
            rest(Side::Buy, kOpening - 1 + reference_shift, liquidity.bid_qty);
        }
        if (liquidity.ask_qty > 0) {
            rest(Side::Sell, kOpening + 1 + reference_shift, liquidity.ask_qty);
        }
        const BookView view(book_, kMe, step_, {}, {});
        reference_at_act = view.referencePrice();
        const AgentAction action = trader_.act(view);
        CHECK(action.cancels.empty());
        for (const OrderRequest& request : action.orders) {
            Child child;
            child.step = step_;
            child.request = request;
            const auto result = book_.submit(NewOrder{OrderId{next_id_++}, kMe, request.side,
                                                      request.type, request.price, request.qty});
            REQUIRE(result.status == SubmitStatus::Accepted);
            for (const auto& trade : result.trades) {
                child.filled += trade.qty;
                trader_.onFill(Fill{++seq_, step_, trade.incoming_id, request.side, trade.price,
                                    trade.qty, 0, false});
            }
            children.push_back(child);
        }
        // Clear the rival's leftovers: it re-quotes every step.
        clearRival();
        if (drain) {
            trader_.drainParentRecords(records);
        }
    }

    void run(std::int64_t steps, const std::function<Liquidity(std::int64_t)>& liquidity) {
        for (std::int64_t i = 0; i < steps; ++i) {
            step(liquidity(step_ + 1));
        }
    }

    InstitutionalTrader& trader() { return trader_; }
    std::int64_t now() const { return step_; }

    std::vector<Child> children;
    std::vector<ParentRecord> records;
    double reference_at_act = 0.0;

private:
    void rest(Side side, Price price, Qty qty) {
        const auto result = book_.submit(
            NewOrder{OrderId{next_id_++}, kRival, side, OrderType::Limit, price, qty});
        REQUIRE(result.status == SubmitStatus::Accepted);
        REQUIRE(result.trades.empty());
    }

    void clearRival() {
        std::vector<OrderId> ids;
        for (const Side side : {Side::Buy, Side::Sell}) {
            for (const auto& order : book_.orders(side)) {
                if (order.agent == kRival) {
                    ids.push_back(order.id);
                }
            }
        }
        for (const OrderId id : ids) {
            REQUIRE(book_.cancel(id).has_value());
        }
    }

    InstitutionalTrader trader_;
    OrderBook book_;
    std::int64_t step_ = 0;
    std::uint64_t next_id_ = 1;
    std::uint64_t seq_ = 0;
};

constexpr Liquidity kPlenty{1'000, 1'000};
constexpr Liquidity kNone{0, 0};

// The side the seat's coin gives, parent by parent, replicated from the same seed.
std::vector<Side> coinSides(std::uint64_t seed, std::size_t parents) {
    Rng rng(seed);
    std::vector<Side> sides;
    for (std::size_t i = 0; i < parents; ++i) {
        sides.push_back(rng.bernoulli(0.5) ? Side::Buy : Side::Sell);
    }
    return sides;
}

Price expectedFillPrice(Side side) { return side == Side::Buy ? 10'001 : 9'999; }

}  // namespace

TEST_CASE("InstitutionalTrader: first parent starts at gap_steps + 1, no order before",
          "[institutional_trader]") {
    Driver d(config(100, 10, 5, 4, 2.0), 1);
    d.run(4, [](std::int64_t) { return kPlenty; });
    CHECK(d.children.empty());
    d.step(kPlenty);  // step 5
    REQUIRE(d.children.size() == 1);
    CHECK(d.children[0].step == 5);

    Driver zero(config(100, 10, 5, 0, 2.0), 1);  // gap 0: starts at step 1
    zero.step(kPlenty);
    REQUIRE(zero.children.size() == 1);
    CHECK(zero.children[0].step == 1);
}

TEST_CASE("InstitutionalTrader: every child is an IOC at reference -/+ offset, rounded out",
          "[institutional_trader]") {
    // Reference price 10000 (bid 9999 / ask 10001); coin from seed 1 decides the side.
    const Side side = coinSides(1, 1)[0];
    {
        Driver d(config(100, 10, 5, 0, 2.0), 1);
        d.step(kPlenty);
        REQUIRE(d.children.size() == 1);
        const OrderRequest& r = d.children[0].request;
        CHECK(r.side == side);
        CHECK(r.type == OrderType::Ioc);
        CHECK(r.qty == 20);
        CHECK(r.price == (side == Side::Buy ? 10'002 : 9'998));
    }
    {
        // A fractional offset: buy floor(10000 + 1.25) = 10001, sell ceil(10000 - 1.25) = 10000.
        Driver d(config(100, 10, 5, 0, 1.25), 1);
        d.step(kPlenty);
        REQUIRE(d.children.size() == 1);
        CHECK(d.children[0].request.price == (side == Side::Buy ? 10'001 : 10'000));
    }
    {
        // Offset 0: at the reference price itself.
        Driver d(config(100, 10, 5, 0, 0.0), 1);
        d.step(kPlenty);
        REQUIRE(d.children.size() == 1);
        CHECK(d.children[0].request.price == 10'000);
    }
}

TEST_CASE("InstitutionalTrader: children at the slice steps sum to the parent",
          "[institutional_trader]") {
    Driver d(config(100, 10, 5, 4, 2.0), 1);
    d.run(14, [](std::int64_t) { return kPlenty; });
    REQUIRE(d.children.size() == 5);
    const std::vector<std::int64_t> expected_steps = {5, 7, 9, 11, 13};
    Qty total = 0;
    for (std::size_t j = 0; j < 5; ++j) {
        CHECK(d.children[j].step == expected_steps[j]);
        CHECK(d.children[j].request.qty == 20);
        CHECK(d.children[j].filled == 20);
        total += d.children[j].request.qty;
    }
    CHECK(total == 100);

    // Closed at the end of step 14 (the parent's last step), with the full fill.
    REQUIRE(d.records.size() == 1);
    const ParentRecord& rec = d.records[0];
    CHECK(rec.start_step == 5);
    CHECK(rec.end_step == 14);
    CHECK(rec.parent_qty == 100);
    CHECK(rec.filled_qty == 100);
    CHECK(rec.unfilledQty() == 0);
    CHECK(rec.side == coinSides(1, 1)[0]);
    CHECK(rec.filled_notional == 100 * expectedFillPrice(rec.side));
    CHECK(rec.arrival_reference == 10'000.0);
}

TEST_CASE("InstitutionalTrader: scheduled targets are floor(parent * (j + 1) / slices)",
          "[institutional_trader]") {
    // parent 10, slices 4: targets 2, 5, 7, 10 -> children 2, 3, 2, 3.
    Driver d(config(10, 8, 4, 0, 2.0), 1);
    d.run(8, [](std::int64_t) { return kPlenty; });
    REQUIRE(d.children.size() == 4);
    const std::vector<Qty> expected = {2, 3, 2, 3};
    for (std::size_t j = 0; j < 4; ++j) {
        CHECK(d.children[j].request.qty == expected[j]);
        CHECK(d.children[j].step == static_cast<std::int64_t>(1 + 2 * j));
    }
    REQUIRE(d.records.size() == 1);
    CHECK(d.records[0].filled_qty == 10);
}

TEST_CASE("InstitutionalTrader: an unfilled remainder rolls into the next slice",
          "[institutional_trader]") {
    // No liquidity at step 5 (slice 0): the 20 are not filled. At step 7 the target is
    // 40 and nothing is filled, so the child is 40; then 20, 20, 20: 100 in the end.
    Driver d(config(100, 10, 5, 4, 2.0), 1);
    d.run(14, [](std::int64_t t) { return t == 5 ? kNone : kPlenty; });
    REQUIRE(d.children.size() == 5);
    const std::vector<Qty> sent = {20, 40, 20, 20, 20};
    const std::vector<Qty> filled = {0, 40, 20, 20, 20};
    for (std::size_t j = 0; j < 5; ++j) {
        CHECK(d.children[j].request.qty == sent[j]);
        CHECK(d.children[j].filled == filled[j]);
    }
    REQUIRE(d.records.size() == 1);
    CHECK(d.records[0].filled_qty == 100);
    CHECK(d.records[0].unfilledQty() == 0);
}

TEST_CASE("InstitutionalTrader: a partial fill rolls its remainder on", "[institutional_trader]") {
    // Only 12 shares on the trader's side at step 5: filled 12, so at step 7 the child
    // is 40 - 12 = 28.
    const Side side = coinSides(1, 1)[0];
    Driver d(config(100, 10, 5, 4, 2.0), 1);
    d.run(14, [&](std::int64_t t) {
        if (t == 5) {
            return side == Side::Buy ? Liquidity{1'000, 12} : Liquidity{12, 1'000};
        }
        return kPlenty;
    });
    REQUIRE(d.children.size() == 5);
    CHECK(d.children[0].request.qty == 20);
    CHECK(d.children[0].filled == 12);
    CHECK(d.children[1].request.qty == 28);
    CHECK(d.children[2].request.qty == 20);
    REQUIRE(d.records.size() == 1);
    CHECK(d.records[0].filled_qty == 100);
}

TEST_CASE("InstitutionalTrader: a shortfall is reported, then abandoned, not carried over",
          "[institutional_trader]") {
    // Plenty of liquidity only at step 5 and 7: 20 + 40 filled... then none until the
    // second parent. Parent 0 ends with filled 40 (the child at 7 is 40 - 20 = 20, the
    // step-5 child filled 20): filled 40, unfilled 60.
    Driver d(config(100, 10, 5, 4, 2.0), 1);
    d.run(14, [](std::int64_t t) { return t <= 7 ? kPlenty : kNone; });
    REQUIRE(d.records.size() == 1);
    CHECK(d.records[0].parent_qty == 100);
    CHECK(d.records[0].filled_qty == 40);
    CHECK(d.records[0].unfilledQty() == 60);
    CHECK(d.records[0].end_step == 14);

    // The next parent (steps 19..28) starts from zero: its first child is 20, not 20 + 60.
    const std::size_t before = d.children.size();
    d.run(5, [](std::int64_t) { return kPlenty; });  // steps 15..19
    REQUIRE(d.children.size() == before + 1);
    CHECK(d.children.back().step == 19);
    CHECK(d.children.back().request.qty == 20);
}

TEST_CASE("InstitutionalTrader: a parent with no fills at all still closes and is reported",
          "[institutional_trader]") {
    Driver d(config(100, 10, 5, 4, 2.0), 1);
    d.run(14, [](std::int64_t) { return kNone; });
    REQUIRE(d.records.size() == 1);
    CHECK(d.records[0].filled_qty == 0);
    CHECK(d.records[0].filled_notional == 0);
    CHECK(d.records[0].unfilledQty() == 100);
}

TEST_CASE("InstitutionalTrader: parents repeat every duration + gap steps, one coin each",
          "[institutional_trader]") {
    constexpr std::uint64_t kSeed = 77;
    Driver d(config(100, 10, 5, 4, 2.0), kSeed);
    d.run(5 + 14 * 6, [](std::int64_t) { return kPlenty; });
    // Parent p occupies [5 + 14p, 14 + 14p]; the run is 89 steps, so p = 0..5 (the last
    // ends at 84) are closed and parent 6, which opens at step 89, is still open.
    REQUIRE(d.records.size() == 6);
    const std::vector<Side> sides = coinSides(kSeed, 6);
    for (std::size_t p = 0; p < 6; ++p) {
        INFO("parent " << p);
        CHECK(d.records[p].start_step == static_cast<std::int64_t>(5 + 14 * p));
        CHECK(d.records[p].end_step == static_cast<std::int64_t>(14 + 14 * p));
        CHECK(d.records[p].side == sides[p]);
        CHECK(d.records[p].filled_qty == 100);
    }
    // Not vacuous: both sides occur among these six coins.
    bool buy = false;
    bool sell = false;
    for (const Side s : sides) {
        (s == Side::Buy ? buy : sell) = true;
    }
    CHECK(buy);
    CHECK(sell);
}

TEST_CASE("InstitutionalTrader: the side schedule does not depend on the book",
          "[institutional_trader]") {
    constexpr std::uint64_t kSeed = 31;
    constexpr std::int64_t kSteps = 5 + 14 * 8;
    Driver rich(config(100, 10, 5, 4, 2.0), kSeed);
    rich.run(kSteps, [](std::int64_t) { return kPlenty; });
    Driver poor(config(100, 10, 5, 4, 2.0), kSeed);
    poor.run(kSteps, [](std::int64_t t) { return t % 3 == 0 ? Liquidity{7, 7} : kNone; });
    Driver shifted(config(100, 10, 5, 4, 2.0), kSeed);
    for (std::int64_t t = 1; t <= kSteps; ++t) {
        shifted.step(kPlenty, (t % 5) - 2);  // a moving reference price
    }

    REQUIRE(rich.records.size() == 8);
    REQUIRE(poor.records.size() == 8);
    REQUIRE(shifted.records.size() == 8);
    bool outcomes_differ = false;
    for (std::size_t p = 0; p < 8; ++p) {
        CHECK(rich.records[p].side == poor.records[p].side);
        CHECK(rich.records[p].side == shifted.records[p].side);
        CHECK(rich.records[p].start_step == poor.records[p].start_step);
        CHECK(rich.records[p].end_step == poor.records[p].end_step);
        outcomes_differ = outcomes_differ || rich.records[p].filled_qty != poor.records[p].filled_qty;
    }
    CHECK(outcomes_differ);  // the books really did produce different fills
}

TEST_CASE("InstitutionalTrader: a parent closes in drainParentRecords, with the last child's "
          "fills",
          "[institutional_trader]") {
    // duration 5, slices 5: a child every step, so the last slice is at the end step (9).
    Driver d(config(50, 5, 5, 4, 2.0), 3);
    for (int i = 0; i < 8; ++i) {
        d.step(kPlenty);  // steps 1..8: parent opens at 5
        CHECK(d.records.empty());
    }
    // Step 9 by hand: act, then the fills, then drain. The record is not there before.
    d.step(kPlenty, 0, /*drain=*/false);
    CHECK(d.records.empty());
    CHECK(d.children.size() == 5);
    CHECK(d.children.back().step == 9);
    CHECK(d.children.back().filled == 10);

    std::vector<ParentRecord> out;
    ParentRecord sentinel;
    sentinel.parent_qty = 999;
    out.push_back(sentinel);
    d.trader().drainParentRecords(out);
    REQUIRE(out.size() == 2);  // appended, not overwritten
    CHECK(out[0] == sentinel);
    CHECK(out[1].end_step == 9);
    CHECK(out[1].filled_qty == 50);  // including the last child's fills
    CHECK(out[1].filled_notional == 50 * expectedFillPrice(out[1].side));

    std::vector<ParentRecord> again;
    d.trader().drainParentRecords(again);
    CHECK(again.empty());  // forgotten after the drain
}

TEST_CASE("InstitutionalTrader: a drain before the end step reports nothing and keeps the parent "
          "open",
          "[institutional_trader]") {
    Driver d(config(100, 10, 5, 4, 2.0), 3);
    d.run(13, [](std::int64_t) { return kPlenty; });  // steps 1..13, parent ends at 14
    CHECK(d.records.empty());
    d.step(kPlenty);  // step 14
    CHECK(d.records.size() == 1);
}

TEST_CASE("InstitutionalTrader: arrival_reference is the reference price at the start step's "
          "act",
          "[institutional_trader]") {
    Driver d(config(100, 10, 5, 4, 2.0), 1);
    for (std::int64_t t = 1; t <= 14; ++t) {
        d.step(kPlenty, t == 5 ? 3 : 0);  // the reference price is 10003 at the start step only
        if (t == 5) {
            CHECK(d.reference_at_act == 10'003.0);
        }
    }
    REQUIRE(d.records.size() == 1);
    CHECK(d.records[0].arrival_reference == 10'003.0);
}

TEST_CASE("InstitutionalTrader: a child price outside the valid range is not sent, the quantity "
          "rolls on",
          "[institutional_trader]") {
    // Book bid 1 / ask 2: reference 1.5. A sell child at ceil(1.5 - 5) = -3 is out of
    // range; a buy child at floor(6.5) = 6 is fine. Use the side the coin gives.
    const Side side = coinSides(1, 1)[0];
    OrderBook book(kOpening);
    REQUIRE(book.submit(NewOrder{OrderId{1}, kRival, Side::Buy, OrderType::Limit, 1, 100})
                .status == SubmitStatus::Accepted);
    REQUIRE(book.submit(NewOrder{OrderId{2}, kRival, Side::Sell, OrderType::Limit, 2, 100})
                .status == SubmitStatus::Accepted);
    InstitutionalTrader trader(config(100, 4, 2, 0, 5.0), Rng(1));
    const BookView view(book, kMe, 1, {}, {});
    const AgentAction action = trader.act(view);
    if (side == Side::Sell) {
        CHECK(action.orders.empty());
    } else {
        REQUIRE(action.orders.size() == 1);
        CHECK(action.orders[0].price == 6);
        CHECK(action.orders[0].qty == 50);
    }
}
