#include "equilibrium/dealer/quote_builder.hpp"

#include <catch2/catch_test_macros.hpp>

#include <cmath>
#include <cstdint>
#include <limits>
#include <optional>

#include "equilibrium/dealer/quote_params.hpp"
#include "equilibrium/rng.hpp"
#include "equilibrium/types.hpp"

// QuoteBuilder (ADR-010 s2). Every expected value is worked out by hand in the comments.
//
// Constants: quote_qty 10, gamma 1/16, h 8, default_markup 1. With sigma = 2 the skew
// coefficient is kappa = s * (1/16) * 4 * 8 = 2 s ticks per lot, exact in binary.
// Base inputs: rivals 100 / 110, ofi = 0, a = 1, so w = max(f * 1, 0.5) = f when f >= 0.5,
// q = 0, and m0 = 105 (the fallback is 105 too).

using equilibrium::kMaxPriceTicks;
using equilibrium::kMinPriceTicks;
using equilibrium::Placement;
using equilibrium::Price;
using equilibrium::Qty;
using equilibrium::Quote;
using equilibrium::QuoteBuilder;
using equilibrium::QuoteConstants;
using equilibrium::QuoteInputs;
using equilibrium::QuoteParams;
using equilibrium::Rng;

namespace {

QuoteConstants constants(Qty limit = 1000) {
    QuoteConstants c;
    c.quote_qty = 10;
    c.gamma = 0.0625;
    c.h = 8.0;
    c.default_markup = 1.0;
    c.inventory_limit = limit;
    return c;
}

QuoteInputs base() {
    QuoteInputs in;
    in.rival_bid = 100;
    in.rival_ask = 110;
    in.m0_fallback = 105.0;
    in.ofi = 0.0;
    in.beta = 0.0;
    in.sigma = 2.0;
    in.a = 1.0;
    in.inventory = 0;
    return in;
}

QuoteParams params(Placement p, double s = 1.0, double f = 1.0) {
    QuoteParams q;
    q.placement = p;
    q.skew_multiplier = s;
    q.floor_multiplier = f;
    return q;
}

Quote build(const QuoteInputs& in, const QuoteParams& p, Qty limit = 1000) {
    return QuoteBuilder(constants(limit)).build(in, p);
}

// Check both sides of a quote against hand-computed prices (full size 10).
void expectBook(const Quote& q, Price bid, Price ask) {
    REQUIRE(q.bid.has_value());
    REQUIRE(q.ask.has_value());
    CHECK(q.bid->price == bid);
    CHECK(q.ask->price == ask);
    CHECK(q.bid->qty == 10);
    CHECK(q.ask->qty == 10);
    CHECK_FALSE(q.violation);
}

}  // namespace

TEST_CASE("placementOffset is +1, 0, -1 for improve, join, behind", "[quote_builder]") {
    CHECK(equilibrium::placementOffset(Placement::Improve) == 1);
    CHECK(equilibrium::placementOffset(Placement::Join) == 0);
    CHECK(equilibrium::placementOffset(Placement::Behind) == -1);
}

TEST_CASE("improve, join and behind land on the right tick, integer shift zero",
          "[quote_builder]") {
    // shift 0, r = 105, w = 1.
    // join:    bid min(floor(100), floor(104), 109) = 100; ask max(ceil(110), ceil(106), 101) = 110
    // improve: bid min(101, 104, 109) = 101;               ask max(109, 106, 101) = 109
    // behind:  bid min(99, 104, 109) = 99;                 ask max(111, 106, 101) = 111
    expectBook(build(base(), params(Placement::Join)), 100, 110);
    expectBook(build(base(), params(Placement::Improve)), 101, 109);
    expectBook(build(base(), params(Placement::Behind)), 99, 111);
    CHECK_FALSE(build(base(), params(Placement::Join)).fractional_shift);
}

TEST_CASE("placement with an integer nonzero shift", "[quote_builder]") {
    // q = 10 shares = 1 lot, kappa = 2, shift = -2, r = 103, w = 1:
    // join:    bid min(floor(98), floor(102), 109) = 98;  ask max(ceil(108), ceil(104), 101) = 108
    // improve: bid min(99, 102, 109) = 99;                ask max(107, 104, 101) = 107
    // behind:  bid min(97, 102, 109) = 97;                ask max(109, 104, 101) = 109
    QuoteInputs in = base();
    in.inventory = 10;
    expectBook(build(in, params(Placement::Join)), 98, 108);
    expectBook(build(in, params(Placement::Improve)), 99, 107);
    expectBook(build(in, params(Placement::Behind)), 97, 109);

    // Short: q = -10, shift = +2, r = 107, w = 1; floor terms floor(106), ceil(108) loose.
    // join: bid min(floor(102), 106, 109) = 102; ask max(ceil(112), 108, 101) = 112.
    in.inventory = -10;
    expectBook(build(in, params(Placement::Join)), 102, 112);
}

TEST_CASE("placement with a fractional shift is one tick wider than its target",
          "[quote_builder]") {
    // ofi = 0.5, beta = 1: shift = 0.5, m = 105.5, r = 105.5, w = 1; floor terms
    // floor(104.5) = 104 and ceil(106.5) = 107 do not bind.
    // join:    bid floor(100.5) = 100; ask ceil(110.5) = 111. width 11 = 10 - 0 + 1.
    // improve: bid floor(101.5) = 101; ask ceil(109.5) = 110. width 9  = 10 - 2 + 1.
    // behind:  bid floor(99.5) = 99;   ask ceil(111.5) = 112. width 13 = 10 + 2 + 1.
    QuoteInputs in = base();
    in.ofi = 0.5;
    in.beta = 1.0;
    expectBook(build(in, params(Placement::Join)), 100, 111);
    expectBook(build(in, params(Placement::Improve)), 101, 110);
    expectBook(build(in, params(Placement::Behind)), 99, 112);
    CHECK(build(in, params(Placement::Join)).fractional_shift);

    // Negative fractional shift: s = 0.75, kappa = 1.5, q = 10 (1 lot): shift = -1.5,
    // r = 103.5, floor terms floor(102.5) = 102 and ceil(104.5) = 105.
    // join: bid floor(98.5) = 98; ask ceil(108.5) = 109. width 11.
    QuoteInputs held = base();
    held.inventory = 10;
    const Quote q = build(held, params(Placement::Join, 0.75));
    expectBook(q, 98, 109);
    CHECK(q.fractional_shift);
}

TEST_CASE("the reservation price falls as inventory rises", "[quote_builder]") {
    // join, kappa = 2: q = -20, -10, 0, 10, 20 shares give shift +4, +2, 0, -2, -4.
    // r = 109, 107, 105, 103, 101; w = 1 (floor terms 108/110, 106/108, 104/106, 102/104,
    // 100/102, none binding against the placement terms):
    //   bid = floor(100 + shift) = 104, 102, 100, 98, 96
    //   ask = ceil(110 + shift)  = 114, 112, 110, 108, 106
    // (the bid post-only bound rival_ask - 1 = 109 and the ask bound 101 never bind).
    const Price expect_bid[] = {104, 102, 100, 98, 96};
    const Price expect_ask[] = {114, 112, 110, 108, 106};
    const Qty inventories[] = {-20, -10, 0, 10, 20};
    for (int i = 0; i < 5; ++i) {
        QuoteInputs in = base();
        in.inventory = inventories[i];
        expectBook(build(in, params(Placement::Join)), expect_bid[i], expect_ask[i]);
    }
}

TEST_CASE("s = 0 removes the inventory effect", "[quote_builder]") {
    QuoteInputs flat = base();
    QuoteInputs long_book = base();
    long_book.inventory = 50;  // 5 lots; with s = 1 the shift would be -10
    const Quote a = build(flat, params(Placement::Join, 0.0));
    const Quote b = build(long_book, params(Placement::Join, 0.0));
    expectBook(a, 100, 110);
    expectBook(b, 100, 110);
    CHECK_FALSE(b.fractional_shift);
    // with s = 1 the same inventory does move the quote: shift -10, r = 95, w = 1:
    // bid min(floor(90), floor(94), 109) = 90; ask max(ceil(100), ceil(96), 101) = 101
    // (the post-only bound rival_bid + 1 binds).
    expectBook(build(long_book, params(Placement::Join, 1.0)), 90, 101);
}

TEST_CASE("no quote is tighter than the floor, and f scales the floor", "[quote_builder]") {
    QuoteInputs in = base();
    in.a = 3.0;
    // r = 105. f = 2: w = 6: floor terms floor(99) = 99, ceil(111) = 111.
    //   join: bid min(100, 99, 109) = 99; ask max(110, 111, 101) = 111. Both floor-bound.
    Quote q = build(in, params(Placement::Join, 1.0, 2.0));
    expectBook(q, 99, 111);
    CHECK(q.floor_bound_bid);
    CHECK(q.floor_bound_ask);
    // f = 1: w = 3: floor(102) = 102, ceil(108) = 108: not binding, bid 100, ask 110.
    q = build(in, params(Placement::Join, 1.0, 1.0));
    expectBook(q, 100, 110);
    CHECK_FALSE(q.floor_bound_bid);
    CHECK_FALSE(q.floor_bound_ask);
    // f = 4: w = 12: floor(93) = 93, ceil(117) = 117, also under improve and behind.
    expectBook(build(in, params(Placement::Join, 1.0, 4.0)), 93, 117);
    expectBook(build(in, params(Placement::Improve, 1.0, 4.0)), 93, 117);
    expectBook(build(in, params(Placement::Behind, 1.0, 4.0)), 93, 117);
    // f = 0: w = max(0, 0.5) = 0.5: floor(104.5) = 104, ceil(105.5) = 106: not binding.
    q = build(in, params(Placement::Join, 1.0, 0.0));
    expectBook(q, 100, 110);
    // a = 0 gives the same minimum width: improve at rivals 104 / 106 (mid 105, r = 105):
    // bid min(105, 104, 105) = 104, ask max(105, 106, 105) = 106 (the half-tick floor).
    QuoteInputs tight = base();
    tight.rival_bid = 104;
    tight.rival_ask = 106;
    tight.a = 0.0;
    expectBook(build(tight, params(Placement::Improve)), 104, 106);
}

TEST_CASE("the floor holds with inventory: bid <= floor(r - w), ask >= ceil(r + w)",
          "[quote_builder]") {
    // q = 10, kappa = 2, shift -2, r = 103; a = 8, w = 8: floor(95) = 95, ceil(111) = 111.
    // join: bid min(98, 95, 109) = 95; ask max(108, 111, 101) = 111.
    QuoteInputs in = base();
    in.inventory = 10;
    in.a = 8.0;
    const Quote q = build(in, params(Placement::Join));
    expectBook(q, 95, 111);
    CHECK(q.floor_bound_bid);
    CHECK(q.floor_bound_ask);
}

TEST_CASE("no-rival fallback on each side and on both", "[quote_builder]") {
    // markup 1, w = 1, m0_fallback 105.
    // Both empty, q = 0: bid floor(105 - 1 - 1) = 103; ask ceil(105 + 1 + 1) = 107.
    QuoteInputs in = base();
    in.rival_bid.reset();
    in.rival_ask.reset();
    Quote q = build(in, params(Placement::Join));
    expectBook(q, 103, 107);
    CHECK(q.fallback_used);
    CHECK_FALSE(q.floor_bound_bid);
    CHECK_FALSE(q.floor_bound_ask);
    // placement does not matter with no rival
    expectBook(build(in, params(Placement::Improve)), 103, 107);
    expectBook(build(in, params(Placement::Behind)), 103, 107);

    // Both empty, q = 10 (1 lot), kappa 2: r = 103: bid floor(101) = 101; ask ceil(105) = 105.
    in.inventory = 10;
    expectBook(build(in, params(Placement::Join)), 101, 105);

    // Both empty with ofi: fallback 100, beta 2, ofi 0.5 -> m = 101, r = 101:
    // bid floor(99) = 99, ask ceil(103) = 103.
    QuoteInputs flow = base();
    flow.rival_bid.reset();
    flow.rival_ask.reset();
    flow.m0_fallback = 100.0;
    flow.beta = 2.0;
    flow.ofi = 0.5;
    expectBook(build(flow, params(Placement::Join)), 99, 103);

    // Only the ask has a rival (110), m0 = fallback 105, r = 105, w = 1:
    //   bid (no rival): floor(105 - 1 - 1) = 103, bounded by rival_ask - 1 = 109 -> 103.
    //   ask: max(ceil(110), ceil(106)) = 110; no rival_bid, so no post-only term.
    QuoteInputs ask_only = base();
    ask_only.rival_bid.reset();
    q = build(ask_only, params(Placement::Join));
    expectBook(q, 103, 110);
    CHECK(q.fallback_used);

    // Only the bid has a rival (100): bid min(100, 104) = 100; ask (no rival):
    // ceil(105 + 1 + 1) = 107, bounded by rival_bid + 1 = 101 -> 107.
    QuoteInputs bid_only = base();
    bid_only.rival_ask.reset();
    q = build(bid_only, params(Placement::Join));
    expectBook(q, 100, 107);
    CHECK(q.fallback_used);
}

TEST_CASE("the post-only bound binds on each side", "[quote_builder]") {
    // ofi = 20, beta = 1: shift +20, r = 125, w = 1.
    // bid min(floor(120 + 0 + 100... : floor(100 + 20) = 120, floor(124) = 124, 109) = 109.
    // ask max(ceil(110 + 20) = 130, ceil(126) = 126, 101) = 130.
    QuoteInputs up = base();
    up.beta = 1.0;
    up.ofi = 20.0;
    expectBook(build(up, params(Placement::Join)), 109, 130);
    // ofi = -20: shift -20, r = 85.
    // bid min(floor(80), floor(84), 109) = 80; ask max(ceil(90), ceil(86), 101) = 101.
    QuoteInputs down = base();
    down.beta = 1.0;
    down.ofi = -20.0;
    expectBook(build(down, params(Placement::Join)), 80, 101);

    // Post-only against a rival on the other side when this side has none:
    // only rival_ask = 102, fallback 105, w = 1: bid floor(105 - 2) = 103 -> min(103, 101) = 101.
    // ask: max(ceil(102), ceil(106)) = 106.
    QuoteInputs thin = base();
    thin.rival_bid.reset();
    thin.rival_ask = 102;
    expectBook(build(thin, params(Placement::Join)), 101, 106);
    // only rival_bid = 108, fallback 105: ask ceil(107) = 107 -> max(107, 109) = 109;
    // bid min(108, floor(104)) = 104.
    QuoteInputs thin2 = base();
    thin2.rival_ask.reset();
    thin2.rival_bid = 108;
    expectBook(build(thin2, params(Placement::Join)), 104, 109);
}

TEST_CASE("the inventory limit suppresses a side at the bound and shrinks the size",
          "[quote_builder]") {
    // limit 100 shares, quote_qty 10.
    QuoteInputs in = base();

    in.inventory = 100;  // bid room 0, ask room 200
    Quote q = build(in, params(Placement::Join, 0.0), 100);
    CHECK_FALSE(q.bid.has_value());
    REQUIRE(q.ask.has_value());
    CHECK(q.ask->qty == 10);
    CHECK(q.limit_bound);
    CHECK_FALSE(q.violation);

    in.inventory = 95;  // bid room 5
    q = build(in, params(Placement::Join, 0.0), 100);
    REQUIRE(q.bid.has_value());
    CHECK(q.bid->qty == 5);
    CHECK(q.ask->qty == 10);
    CHECK(q.limit_bound);

    in.inventory = 90;  // bid room exactly 10: full size, not limit-bound
    q = build(in, params(Placement::Join, 0.0), 100);
    CHECK(q.bid->qty == 10);
    CHECK_FALSE(q.limit_bound);

    in.inventory = -95;  // ask room 5
    q = build(in, params(Placement::Join, 0.0), 100);
    CHECK(q.ask->qty == 5);
    CHECK(q.bid->qty == 10);
    CHECK(q.limit_bound);

    in.inventory = -100;  // ask suppressed
    q = build(in, params(Placement::Join, 0.0), 100);
    CHECK_FALSE(q.ask.has_value());
    REQUIRE(q.bid.has_value());
    CHECK(q.limit_bound);

    in.inventory = 105;  // over the limit: bid suppressed (room -5), not a violation
    q = build(in, params(Placement::Join, 0.0), 100);
    CHECK_FALSE(q.bid.has_value());
    CHECK_FALSE(q.violation);

    in.inventory = 0;
    q = build(in, params(Placement::Join, 0.0), 100);
    CHECK_FALSE(q.limit_bound);
}

TEST_CASE("the flags", "[quote_builder]") {
    // all clear
    Quote q = build(base(), params(Placement::Join));
    CHECK_FALSE(q.floor_bound_bid);
    CHECK_FALSE(q.floor_bound_ask);
    CHECK_FALSE(q.fallback_used);
    CHECK_FALSE(q.limit_bound);
    CHECK_FALSE(q.fractional_shift);
    CHECK_FALSE(q.violation);

    // floor-bound on the bid only: rival_bid = 100 alone, fallback 102, w = 3:
    // bid min(100, floor(99)) = 99, floor strictly tighter, bound. The ask has no rival.
    QuoteInputs in = base();
    in.rival_ask.reset();
    in.m0_fallback = 102.0;
    in.a = 3.0;
    q = build(in, params(Placement::Join));
    REQUIRE(q.bid.has_value());
    CHECK(q.bid->price == 99);
    CHECK(q.floor_bound_bid);
    CHECK_FALSE(q.floor_bound_ask);
    CHECK(q.fallback_used);

    // floor-bound on the ask only: rival_ask = 110 alone, fallback 108, w = 3:
    // ask max(110, ceil(111)) = 111 bound; the bid has no rival.
    QuoteInputs in2 = base();
    in2.rival_bid.reset();
    in2.m0_fallback = 108.0;
    in2.a = 3.0;
    q = build(in2, params(Placement::Join));
    REQUIRE(q.ask.has_value());
    CHECK(q.ask->price == 111);
    CHECK(q.floor_bound_ask);
    CHECK_FALSE(q.floor_bound_bid);

    // a tie is not floor-bound: rival 100 alone, fallback 102, w = 2: floor(100) == 100.
    QuoteInputs tie = in;
    tie.a = 2.0;
    q = build(tie, params(Placement::Join));
    CHECK(q.bid->price == 100);
    CHECK_FALSE(q.floor_bound_bid);
}

TEST_CASE("NaN and huge inputs are refused without undefined behaviour", "[quote_builder]") {
    constexpr double nan = std::numeric_limits<double>::quiet_NaN();
    constexpr double inf = std::numeric_limits<double>::infinity();

    const auto refused = [](const Quote& q) {
        CHECK_FALSE(q.bid.has_value());
        CHECK_FALSE(q.ask.has_value());
        CHECK(q.violation);
    };

    QuoteInputs in = base();
    in.ofi = nan;
    in.beta = 1.0;
    refused(build(in, params(Placement::Join)));

    in = base();
    in.sigma = nan;
    refused(build(in, params(Placement::Join)));

    in = base();
    in.a = nan;
    refused(build(in, params(Placement::Join)));

    in = base();
    in.a = inf;
    refused(build(in, params(Placement::Join)));

    in = base();
    in.sigma = 1e200;  // sigma^2 overflows to infinity, kappa * q is infinite
    in.inventory = 10;
    refused(build(in, params(Placement::Join)));

    // no rival and a NaN fallback: nothing to quote from
    in = base();
    in.rival_bid.reset();
    in.rival_ask.reset();
    in.m0_fallback = nan;
    refused(build(in, params(Placement::Join)));

    // with both rivals a NaN fallback is never read
    in = base();
    in.m0_fallback = nan;
    expectBook(build(in, params(Placement::Join)), 100, 110);

    // huge but finite fallback: saturates outside the valid range, side not quoted
    in = base();
    in.rival_bid.reset();
    in.rival_ask.reset();
    in.m0_fallback = 1e300;
    Quote q = build(in, params(Placement::Join));
    CHECK_FALSE(q.bid.has_value());  // floor(1e300 - 2) is far above the valid range
    CHECK_FALSE(q.ask.has_value());
    CHECK(q.violation);
    in.m0_fallback = -1e300;
    q = build(in, params(Placement::Join));
    CHECK_FALSE(q.bid.has_value());
    CHECK_FALSE(q.ask.has_value());
    CHECK(q.violation);

    // huge finite kappa * q: shift is about -1e30 for a long dealer. The bid has no valid
    // price (violation). The ask is rival_bid + 1 = 101 by the post-only bound, a valid price.
    QuoteConstants c = constants();
    c.gamma = 1e6;
    c.h = 1e6;
    c.inventory_limit = 2'000'000'000;  // so that the limit does not suppress the bid
    in = base();
    in.sigma = 1e4;
    in.inventory = 1'000'000'000;
    q = QuoteBuilder(c).build(in, params(Placement::Join, 100.0));
    CHECK_FALSE(q.bid.has_value());
    CHECK(q.violation);
    REQUIRE(q.ask.has_value());
    CHECK(q.ask->price == 101);

    // extreme inventory values do not overflow the room arithmetic
    in = base();
    in.inventory = std::numeric_limits<Qty>::max();
    q = build(in, params(Placement::Join, 0.0));
    CHECK_FALSE(q.bid.has_value());
    REQUIRE(q.ask.has_value());
    in.inventory = std::numeric_limits<Qty>::min();
    q = build(in, params(Placement::Join, 0.0));
    CHECK_FALSE(q.ask.has_value());
    REQUIRE(q.bid.has_value());
}

TEST_CASE("quotes never cross, whatever the inputs", "[quote_builder]") {
    Rng rng(20261127);
    const Placement placements[] = {Placement::Improve, Placement::Join, Placement::Behind};
    int both_quoted = 0;
    for (int i = 0; i < 40000; ++i) {
        QuoteInputs in;
        const bool edge = rng.bernoulli(0.05);
        const Price bid = edge ? kMinPriceTicks
                               : static_cast<Price>(2 + rng.uniformInt(1000));
        const Price gap = edge ? kMaxPriceTicks - kMinPriceTicks
                               : static_cast<Price>(1 + rng.uniformInt(20));
        if (rng.bernoulli(0.8)) {
            in.rival_bid = bid;
        }
        if (rng.bernoulli(0.8)) {
            in.rival_ask = bid + gap;
        }
        in.m0_fallback = 1.0 + 1000.0 * rng.uniform01();
        in.beta = 5.0 * rng.normal();
        in.ofi = 2.0 * rng.uniform01() - 1.0;
        in.sigma = 5.0 * rng.uniform01();
        in.a = rng.bernoulli(0.5) ? 0.0 : 20.0 * rng.uniform01();
        in.inventory = static_cast<Qty>(rng.uniformInt(401)) - 200;
        if (rng.bernoulli(0.02)) {
            in.inventory *= 1'000'000;  // large shifts: saturation and refusals
        }
        QuoteParams p;
        p.placement = placements[rng.uniformInt(3)];
        p.skew_multiplier = 4.0 * rng.uniform01();
        p.floor_multiplier = 8.0 * rng.uniform01();
        QuoteConstants c = constants(rng.bernoulli(0.5) ? 100 : 1'000'000'000);
        c.gamma = 0.2 * rng.uniform01();

        const Quote q = QuoteBuilder(c).build(in, p);
        if (q.bid) {
            CHECK(q.bid->price >= kMinPriceTicks);
            CHECK(q.bid->price <= kMaxPriceTicks);
            CHECK(q.bid->qty >= 1);
            if (in.rival_ask) {
                CHECK(q.bid->price < *in.rival_ask);
            }
        }
        if (q.ask) {
            CHECK(q.ask->price >= kMinPriceTicks);
            CHECK(q.ask->price <= kMaxPriceTicks);
            CHECK(q.ask->qty >= 1);
            if (in.rival_bid) {
                CHECK(q.ask->price > *in.rival_bid);
            }
        }
        if (q.bid && q.ask) {
            ++both_quoted;
            CHECK(q.bid->price < q.ask->price);
        }
    }
    // the test must exercise the interesting case
    CHECK(both_quoted > 20000);
}
