#include "equilibrium/dealer/quote_policy.hpp"

#include <catch2/catch_test_macros.hpp>
#include <catch2/matchers/catch_matchers_floating_point.hpp>

#include <cmath>
#include <cstdint>
#include <optional>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/types.hpp"

// QuotePolicy (ADR-010 s2, s4): turns a BookView plus inventory into QuoteInputs. The views
// here are built by hand (a book, a tape and a reference series), so the book's own last
// trade and the tape can differ, and every number is worked out in the comments.
//
// Config: h = 2, adverse-selection memory N = 1 share (so the EWMA equals the latest
// observation: weight 1 - (1 - 1/1)^n = 1), a prior 0, OFI window W = 3, sigma prior 2 with
// half-life 1 (lambda = 1/2), beta 2.

using equilibrium::AgentId;
using equilibrium::BookView;
using equilibrium::CompetitiveDealerConfig;
using equilibrium::NewOrder;
using equilibrium::OrderBook;
using equilibrium::OrderId;
using equilibrium::OrderType;
using equilibrium::Price;
using equilibrium::PublicTrade;
using equilibrium::Qty;
using equilibrium::QuoteInputs;
using equilibrium::QuotePolicy;
using equilibrium::RestingOrder;
using equilibrium::Side;
using Catch::Matchers::WithinAbs;

namespace {

CompetitiveDealerConfig policyConfig() {
    CompetitiveDealerConfig c;
    c.horizon_steps = 2;
    c.a_volume_memory_shares = 1.0;
    c.a_prior_ticks = 0.0;
    c.ofi_window_steps = 3;
    c.sigma_prior_ticks = 2.0;
    c.sigma_half_life_steps = 1.0;
    c.beta_ticks = 2.0;
    return c;
}

constexpr double kOpening = 777.0;  // differs from every book's opening price below

PublicTrade trade(std::uint64_t seq, std::int64_t step, Side aggressor, Qty qty, Price price = 100) {
    PublicTrade t;
    t.seq = seq;
    t.step = step;
    t.price = price;
    t.qty = qty;
    t.aggressor = aggressor;
    return t;
}

// One view at `step` over a book, a tape and the reference series 1..step-1.
QuoteInputs inputsAt(QuotePolicy& policy, const OrderBook& book, std::int64_t step,
                     const std::vector<PublicTrade>& tape, const std::vector<double>& refs,
                     Qty inventory = 0) {
    const std::vector<RestingOrder> own;
    const BookView view(book, AgentId{9}, step, tape, own, refs);
    return policy.inputs(view, inventory);
}

void rest(OrderBook& book, std::uint64_t id, Side side, Price price, Qty qty = 5) {
    const auto r = book.submit(NewOrder{OrderId{id}, AgentId{1}, side, OrderType::Limit, price, qty});
    REQUIRE(r.trades.empty());
}

}  // namespace

TEST_CASE("QuotePolicy: a markout observation from step t enters at step t + h + 1",
          "[quote_policy]") {
    // Step 1: one buy aggressor of 10 shares. Reference series 100, 101, 103, 104 for
    // steps 1..4. h = 2: the observation of step 1 is ref[3] - ref[1] = 3, known once step 3
    // is fed, which the policy does at its act in step 4 (it feeds step t - 1).
    QuotePolicy policy(policyConfig(), kOpening);
    OrderBook book(100);
    const std::vector<double> refs = {100.0, 101.0, 103.0, 104.0};
    const auto prefix = [&](std::size_t n) {
        return std::vector<double>(refs.begin(), refs.begin() + static_cast<std::ptrdiff_t>(n));
    };

    // Step 1: nothing to feed.
    CHECK(inputsAt(policy, book, 1, {}, prefix(0)).a == 0.0);
    // Step 2 feeds step 1 (volume 10 buy, ref 100). Step 3 feeds step 2. No observation yet.
    CHECK(inputsAt(policy, book, 2, {trade(1, 1, Side::Buy, 10)}, prefix(1)).a == 0.0);
    CHECK(inputsAt(policy, book, 3, {}, prefix(2)).a == 0.0);
    // Step 4 feeds step 3 (ref 103), which resolves step 1: a = max(0, 103 - 100) = 3.
    CHECK(inputsAt(policy, book, 4, {}, prefix(3)).a == 3.0);
    CHECK(policy.adverseSelection().raw() == 3.0);
}

TEST_CASE("QuotePolicy: trades of step t never enter step t-1's volume or OFI(t)",
          "[quote_policy]") {
    // At step 2 the tape holds step 1's buy of 10 and a step-2 sell of 5 (an earlier maker's
    // crossing). Step 1's volume is 10 buy and 0 sell: the step-1 observation is a single
    // buy, value ref[3] - ref[1] = 3, so a = 3 (with the sell counted in, the second
    // observation would be -3 and a would be 0). OFI(2) sees step 1 only: 10/10 = 1.
    // At step 3 the step-2 sell is read (once): OFI(3) = (10 - 5) / 15 = 1/3.
    QuotePolicy policy(policyConfig(), kOpening);
    OrderBook book(100);
    const std::vector<PublicTrade> buy1 = {trade(1, 1, Side::Buy, 10)};
    const std::vector<PublicTrade> both = {trade(1, 1, Side::Buy, 10), trade(2, 2, Side::Sell, 5)};
    const std::vector<PublicTrade> sell2 = {trade(2, 2, Side::Sell, 5)};

    CHECK(inputsAt(policy, book, 1, {}, {}).ofi == 0.0);
    CHECK(inputsAt(policy, book, 2, both, {100.0}).ofi == 1.0);
    CHECK_THAT(inputsAt(policy, book, 3, sell2, {100.0, 101.0}).ofi, WithinAbs(1.0 / 3.0, 1e-15));
    CHECK(inputsAt(policy, book, 4, {}, {100.0, 101.0, 103.0}).a == 3.0);
}

TEST_CASE("QuotePolicy: a trade is read once however long the tape keeps it", "[quote_policy]") {
    // The step-1 buy is read at step 2 and is still on the tape at step 3 (a tape that is
    // not trimmed), next to a new step-2 sell of 10. Read once: OFI(3) = (10 - 10) / 20 = 0.
    // Read twice it would be (20 - 10) / 30.
    QuotePolicy policy(policyConfig(), kOpening);
    OrderBook book(100);
    const std::vector<PublicTrade> t1 = {trade(1, 1, Side::Buy, 10)};
    static_cast<void>(inputsAt(policy, book, 2, t1, {100.0}));
    const std::vector<PublicTrade> t1_and_sell = {trade(1, 1, Side::Buy, 10),
                                                  trade(2, 2, Side::Sell, 10)};
    // Step 3: the buy is kept on the tape, the sell is new. OFI = (10 - 10) / 20 = 0.
    CHECK(inputsAt(policy, book, 3, t1_and_sell, {100.0, 101.0}).ofi == 0.0);
}

TEST_CASE("QuotePolicy: the volatility estimator gets ref[t-1] - ref[t-2] from step 3",
          "[quote_policy]") {
    // sigma prior 2 (variance 4), lambda = 2^(-1/1) = 1/2: variance' = 0.5 v + 0.5 d^2.
    QuotePolicy policy(policyConfig(), kOpening);
    OrderBook book(100);
    CHECK(inputsAt(policy, book, 1, {}, {}).sigma == 2.0);
    CHECK(inputsAt(policy, book, 2, {}, {100.0}).sigma == 2.0);  // one reference: no difference
    // Step 3: refs 100, 103: d = 3, variance = 2 + 4.5 = 6.5.
    CHECK_THAT(inputsAt(policy, book, 3, {}, {100.0, 103.0}).sigma, WithinAbs(std::sqrt(6.5), 1e-12));
    // Step 4: refs 100, 103, 101: d = -2, variance = 3.25 + 2 = 5.25.
    CHECK_THAT(inputsAt(policy, book, 4, {}, {100.0, 103.0, 101.0}).sigma,
               WithinAbs(std::sqrt(5.25), 1e-12));
}

TEST_CASE("QuotePolicy: the m0 fallback chain is last trade, previous m0, opening price",
          "[quote_policy]") {
    SECTION("an empty book with no trade falls back to the opening price given at construction") {
        QuotePolicy policy(policyConfig(), kOpening);
        const OrderBook book(100);
        const QuoteInputs in = inputsAt(policy, book, 1, {}, {});
        CHECK_FALSE(in.rival_bid.has_value());
        CHECK_FALSE(in.rival_ask.has_value());
        CHECK(in.m0_fallback == kOpening);
    }
    SECTION("the last trade comes first, even when the previous m0 exists") {
        QuotePolicy policy(policyConfig(), kOpening);
        OrderBook book(100);
        rest(book, 1, Side::Buy, 100);
        rest(book, 2, Side::Sell, 103);
        static_cast<void>(inputsAt(policy, book, 1, {}, {}));  // m0 = 101.5
        // Remove the ask, then trade at 105 against a new ask and a buy: the book now has a
        // last trade at 105 and one side only (a bid).
        REQUIRE(book.cancel(OrderId{2}).has_value());
        rest(book, 3, Side::Sell, 105, 1);
        const auto r = book.submit(NewOrder{OrderId{4}, AgentId{2}, Side::Buy, OrderType::Limit, 105, 1});
        REQUIRE(r.trades.size() == 1);
        const QuoteInputs in = inputsAt(policy, book, 2, {}, {100.0});
        REQUIRE(in.rival_bid.has_value());
        CHECK_FALSE(in.rival_ask.has_value());
        CHECK(in.m0_fallback == 105.0);
    }
    SECTION("with no trade, the previous m0 is used, not the previous m (no beta * OFI twice)") {
        QuotePolicy policy(policyConfig(), kOpening);
        OrderBook book(100);
        rest(book, 1, Side::Buy, 100);
        rest(book, 2, Side::Sell, 103);
        // Step 1: both sides, m0 = 101.5.
        const QuoteInputs one = inputsAt(policy, book, 1, {}, {});
        REQUIRE(one.rival_bid.has_value());
        REQUIRE(one.rival_ask.has_value());
        // Step 2: the ask is gone; the tape (not the book) holds a buy of 10, so OFI(2) = 1
        // and with beta 2 the previous m would be 101.5 + 2 = 103.5. The fallback is 101.5.
        REQUIRE(book.cancel(OrderId{2}).has_value());
        REQUIRE_FALSE(book.lastTradePrice().has_value());
        const QuoteInputs two =
            inputsAt(policy, book, 2, {trade(1, 1, Side::Buy, 10)}, {100.0});
        CHECK(two.ofi == 1.0);
        CHECK(two.beta == 2.0);
        CHECK(two.m0_fallback == 101.5);
        // Step 3: still one-sided, still no trade: the chain keeps the same m0.
        const QuoteInputs three = inputsAt(policy, book, 3, {}, {100.0, 100.0});
        CHECK(three.m0_fallback == 101.5);
    }
    SECTION("both sides present: the mid becomes the new previous m0") {
        QuotePolicy policy(policyConfig(), kOpening);
        OrderBook book(100);
        rest(book, 1, Side::Buy, 100);
        rest(book, 2, Side::Sell, 103);
        static_cast<void>(inputsAt(policy, book, 1, {}, {}));
        REQUIRE(book.cancel(OrderId{1}).has_value());
        rest(book, 3, Side::Buy, 98);
        REQUIRE(book.cancel(OrderId{2}).has_value());
        rest(book, 4, Side::Sell, 104);  // mid 101
        static_cast<void>(inputsAt(policy, book, 2, {}, {100.0}));
        REQUIRE(book.cancel(OrderId{4}).has_value());
        CHECK(inputsAt(policy, book, 3, {}, {100.0, 100.0}).m0_fallback == 101.0);
    }
}

TEST_CASE("QuotePolicy: the inputs carry the config's beta, the inventory and the estimates",
          "[quote_policy]") {
    QuotePolicy policy(policyConfig(), kOpening);
    OrderBook book(100);
    rest(book, 1, Side::Buy, 100);
    rest(book, 2, Side::Sell, 103);
    const QuoteInputs in = inputsAt(policy, book, 1, {}, {}, -30);
    CHECK(in.rival_bid == std::optional<Price>{100});
    CHECK(in.rival_ask == std::optional<Price>{103});
    CHECK(in.beta == 2.0);
    CHECK(in.inventory == -30);
    CHECK(in.sigma == 2.0);
    CHECK(in.a == 0.0);
    CHECK(in.ofi == 0.0);
}

TEST_CASE("QuotePolicy: an empty reference series at a later step flags the inputs",
          "[quote_policy]") {
    QuotePolicy policy(policyConfig(), kOpening);
    const OrderBook book(100);
    CHECK(policy.consistent());
    static_cast<void>(inputsAt(policy, book, 1, {}, {}));
    CHECK(policy.consistent());
    static_cast<void>(inputsAt(policy, book, 2, {}, {}));  // step 2 needs one reference
    CHECK_FALSE(policy.consistent());
}
