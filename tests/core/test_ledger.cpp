#include "equilibrium/ledger.hpp"

#include <catch2/catch_test_macros.hpp>
#include <catch2/matchers/catch_matchers_string.hpp>

#include <cstddef>
#include <cstdint>
#include <limits>
#include <string>
#include <utility>
#include <vector>

#include "equilibrium/order_book.hpp"
#include "equilibrium/rng.hpp"
#include "equilibrium/types.hpp"

// Seam into ledger.cpp: the arithmetic under Ledger::apply and invariantViolation,
// declared in the core's private header (see its comment for why the tests use it).
#include "ledger_detail.hpp"

// Test policy (ADR-006): every case is exact (hand-computed values, or a fixed-seed
// property test compared against a reference recomputation). The seed below is a small
// arbitrary integer fixed in the source before any run, not a test seed (>= 1,000,000).

using Catch::Matchers::ContainsSubstring;
using equilibrium::AgentId;
using equilibrium::Cash;
using equilibrium::kMaxOrderQty;
using equilibrium::kMaxPriceTicks;
using equilibrium::kMinOrderQty;
using equilibrium::kMinPriceTicks;
using equilibrium::Ledger;
using equilibrium::Price;
using equilibrium::Qty;
using equilibrium::Rng;
using equilibrium::Side;
using equilibrium::Trade;

namespace {

constexpr std::int64_t kMax = std::numeric_limits<std::int64_t>::max();
constexpr std::int64_t kMin = std::numeric_limits<std::int64_t>::min();

Trade makeTrade(std::uint32_t incoming, std::uint32_t resting, Side aggressor, Price price,
                Qty qty) {
    Trade t;
    t.resting_id = equilibrium::OrderId{1};
    t.resting_agent = AgentId{resting};
    t.incoming_id = equilibrium::OrderId{2};
    t.incoming_agent = AgentId{incoming};
    t.aggressor = aggressor;
    t.price = price;
    t.qty = qty;
    return t;
}

struct Snapshot {
    std::vector<Qty> inventory;
    std::vector<Cash> cash;
    bool operator==(const Snapshot&) const = default;
};

Snapshot snapshot(const Ledger& ledger) {
    Snapshot s;
    for (std::size_t i = 0; i < ledger.accounts(); ++i) {
        const AgentId id{static_cast<std::uint32_t>(i)};
        s.inventory.push_back(ledger.inventory(id));
        s.cash.push_back(ledger.cash(id));
    }
    return s;
}

// Moves exactly `amount` (> 0) cash from `payer` to `payee` through legal trades:
// the payer buys, so the payee's inventory falls and the payer's rises.
void pay(Ledger& ledger, std::uint32_t payer, std::uint32_t payee, std::int64_t amount) {
    constexpr std::int64_t kMaxNotional = kMaxOrderQty * kMaxPriceTicks;  // 10^14
    const auto trade = [&](Price price, Qty qty) {
        REQUIRE(ledger.apply(makeTrade(payer, payee, Side::Buy, price, qty)));
    };
    for (std::int64_t whole = amount / kMaxNotional; whole > 0; --whole) {
        trade(kMaxPriceTicks, kMaxOrderQty);
    }
    const std::int64_t rest = amount % kMaxNotional;
    if (rest / kMaxPriceTicks > 0) {
        trade(kMaxPriceTicks, rest / kMaxPriceTicks);
    }
    if (rest % kMaxPriceTicks > 0) {
        trade(rest % kMaxPriceTicks, 1);
    }
}

}  // namespace

TEST_CASE("Ledger starts with every account at zero", "[ledger]") {
    const Ledger ledger(4);
    REQUIRE(ledger.accounts() == 4);
    for (std::uint32_t i = 0; i < 4; ++i) {
        CHECK(ledger.inventory(AgentId{i}) == 0);
        CHECK(ledger.cash(AgentId{i}) == 0);
    }
    CHECK(ledger.invariantViolation().empty());
}

TEST_CASE("Ledger: a buyer-aggressor trade moves shares and cash", "[ledger]") {
    // Agent 2 (incoming) buys 5 at 100 from agent 1 (resting).
    Ledger ledger(4);
    REQUIRE(ledger.apply(makeTrade(2, 1, Side::Buy, 100, 5)));
    CHECK(ledger.inventory(AgentId{2}) == 5);
    CHECK(ledger.cash(AgentId{2}) == -500);
    CHECK(ledger.inventory(AgentId{1}) == -5);
    CHECK(ledger.cash(AgentId{1}) == 500);
    CHECK(ledger.inventory(AgentId{0}) == 0);
    CHECK(ledger.cash(AgentId{0}) == 0);
    CHECK(ledger.inventory(AgentId{3}) == 0);
    CHECK(ledger.cash(AgentId{3}) == 0);
    CHECK(ledger.invariantViolation().empty());
}

TEST_CASE("Ledger: a seller-aggressor trade moves shares and cash", "[ledger]") {
    // Agent 2 (incoming) sells 7 at 30 to agent 1 (resting), who is the buyer.
    Ledger ledger(4);
    REQUIRE(ledger.apply(makeTrade(2, 1, Side::Sell, 30, 7)));
    CHECK(ledger.inventory(AgentId{1}) == 7);
    CHECK(ledger.cash(AgentId{1}) == -210);
    CHECK(ledger.inventory(AgentId{2}) == -7);
    CHECK(ledger.cash(AgentId{2}) == 210);
    CHECK(ledger.inventory(AgentId{0}) == 0);
    CHECK(ledger.cash(AgentId{0}) == 0);
    CHECK(ledger.inventory(AgentId{3}) == 0);
    CHECK(ledger.cash(AgentId{3}) == 0);
    CHECK(ledger.invariantViolation().empty());
}

TEST_CASE("Ledger: a sequence of trades, conserved after each", "[ledger]") {
    Ledger ledger(3);
    // {incoming, resting, aggressor, price, qty}
    struct Step {
        std::uint32_t incoming;
        std::uint32_t resting;
        Side aggressor;
        Price price;
        Qty qty;
    };
    const std::vector<Step> steps = {
        {1, 0, Side::Buy, 100, 10},   // 1: +10 / -1000;  0: -10 / +1000
        {2, 1, Side::Sell, 101, 4},   // 1 buys 4 @101 from 2: 1: +14 / -1404;  2: -4 / +404
        {0, 2, Side::Buy, 99, 6},     // 0 buys 6 @99 from 2: 0: -4 / +406;  2: -10 / +998
        {1, 2, Side::Buy, 100, 1},    // 1 buys 1 @100 from 2: 1: +15 / -1504;  2: -11 / +1098
    };
    for (const Step& s : steps) {
        REQUIRE(ledger.apply(makeTrade(s.incoming, s.resting, s.aggressor, s.price, s.qty)));
        CHECK(ledger.invariantViolation().empty());
    }
    CHECK(ledger.inventory(AgentId{0}) == -4);
    CHECK(ledger.cash(AgentId{0}) == 406);
    CHECK(ledger.inventory(AgentId{1}) == 15);
    CHECK(ledger.cash(AgentId{1}) == -1504);
    CHECK(ledger.inventory(AgentId{2}) == -11);
    CHECK(ledger.cash(AgentId{2}) == 1098);
}

TEST_CASE("Ledger: noise against noise leaves the account unchanged", "[ledger]") {
    Ledger ledger(3);
    REQUIRE(ledger.apply(makeTrade(1, 0, Side::Buy, 50, 3)));
    const Snapshot before = snapshot(ledger);
    REQUIRE(ledger.apply(makeTrade(0, 0, Side::Buy, 77, 9)));
    REQUIRE(ledger.apply(makeTrade(0, 0, Side::Sell, 12, 4)));
    CHECK(snapshot(ledger) == before);
    CHECK(ledger.invariantViolation().empty());
}

TEST_CASE("Ledger: a self-trade at an extreme balance succeeds and changes nothing",
          "[ledger]") {
    // Account 1 is paid exactly INT64_MAX in cash through legal trades, so a naive
    // "add the notional, then subtract it" would overflow on the way. Account 2 pays.
    Ledger ledger(3);
    pay(ledger, 2, 1, kMax);
    REQUIRE(ledger.cash(AgentId{1}) == kMax);
    REQUIRE(ledger.cash(AgentId{2}) == -kMax);
    const Snapshot before = snapshot(ledger);

    CHECK(ledger.apply(makeTrade(1, 1, Side::Buy, kMaxPriceTicks, kMaxOrderQty)));
    CHECK(snapshot(ledger) == before);
    CHECK(ledger.apply(makeTrade(1, 1, Side::Sell, kMaxPriceTicks, kMaxOrderQty)));
    CHECK(snapshot(ledger) == before);
    CHECK(ledger.invariantViolation().empty());

    // Same at the other end.
    CHECK(ledger.apply(makeTrade(2, 2, Side::Buy, kMaxPriceTicks, kMaxOrderQty)));
    CHECK(snapshot(ledger) == before);
}

TEST_CASE("Ledger: a trade at the largest valid price and quantity succeeds", "[ledger]") {
    Ledger ledger(2);
    REQUIRE(ledger.apply(makeTrade(1, 0, Side::Buy, kMaxPriceTicks, kMaxOrderQty)));
    CHECK(ledger.inventory(AgentId{1}) == 100'000);
    CHECK(ledger.cash(AgentId{1}) == -100'000'000'000'000);
    CHECK(ledger.inventory(AgentId{0}) == -100'000);
    CHECK(ledger.cash(AgentId{0}) == 100'000'000'000'000);
    CHECK(ledger.invariantViolation().empty());
}

TEST_CASE("Ledger: a trade at the smallest valid price and quantity succeeds", "[ledger]") {
    Ledger ledger(2);
    REQUIRE(ledger.apply(makeTrade(1, 0, Side::Sell, kMinPriceTicks, kMinOrderQty)));
    CHECK(ledger.inventory(AgentId{0}) == 1);
    CHECK(ledger.cash(AgentId{0}) == -1);
    CHECK(ledger.inventory(AgentId{1}) == -1);
    CHECK(ledger.cash(AgentId{1}) == 1);
}

TEST_CASE("Ledger: a seller's cash that would overflow is refused, atomically", "[ledger]") {
    Ledger ledger(4);
    pay(ledger, 2, 1, kMax);  // account 1 holds exactly INT64_MAX cash
    REQUIRE(ledger.cash(AgentId{1}) == kMax);
    const Snapshot before = snapshot(ledger);

    // Account 1 sells (aggressor) 1 share at 1 tick to account 3: its cash would
    // be INT64_MAX + 1.
    CHECK_FALSE(ledger.apply(makeTrade(1, 3, Side::Sell, 1, 1)));
    CHECK(snapshot(ledger) == before);
    // Same with account 1 as the resting seller.
    CHECK_FALSE(ledger.apply(makeTrade(3, 1, Side::Buy, 1, 1)));
    CHECK(snapshot(ledger) == before);
    CHECK(ledger.invariantViolation().empty());

    // Account 1 as the buyer is fine: its cash falls.
    CHECK(ledger.apply(makeTrade(1, 3, Side::Buy, 1, 1)));
    CHECK(ledger.cash(AgentId{1}) == kMax - 1);
    CHECK(ledger.cash(AgentId{3}) == 1);
    CHECK(ledger.invariantViolation().empty());
}

TEST_CASE("Ledger: a buyer's cash that would overflow is refused, atomically", "[ledger]") {
    Ledger ledger(4);
    pay(ledger, 2, 1, kMax);  // account 2 holds -INT64_MAX cash
    REQUIRE(ledger.cash(AgentId{2}) == -kMax);

    // Down to exactly INT64_MIN is allowed ...
    REQUIRE(ledger.apply(makeTrade(2, 3, Side::Buy, 1, 1)));
    REQUIRE(ledger.cash(AgentId{2}) == kMin);
    const Snapshot before = snapshot(ledger);

    // ... one tick further is not.
    CHECK_FALSE(ledger.apply(makeTrade(2, 3, Side::Buy, 1, 1)));
    CHECK(snapshot(ledger) == before);
    CHECK_FALSE(ledger.apply(makeTrade(3, 2, Side::Sell, 1, 1)));
    CHECK(snapshot(ledger) == before);
    CHECK(ledger.invariantViolation().empty());
}

TEST_CASE("Ledger: a refused trade does not move the counterparty either", "[ledger]") {
    // The buyer's cash overflows; the seller's side would have been fine. The seller
    // must not be credited: the check happens before any write.
    Ledger ledger(4);
    pay(ledger, 2, 1, kMax);
    REQUIRE(ledger.apply(makeTrade(2, 3, Side::Buy, 1, 1)));  // account 2 at INT64_MIN
    const Snapshot before = snapshot(ledger);
    CHECK_FALSE(ledger.apply(makeTrade(2, 0, Side::Buy, 1000, 3)));
    CHECK(snapshot(ledger) == before);
    CHECK(ledger.inventory(AgentId{0}) == 0);
    CHECK(ledger.cash(AgentId{0}) == 0);
}

TEST_CASE("Ledger arithmetic: inventory overflow is refused on either side", "[ledger]") {
    // Inventory near INT64_MAX is not reachable through apply (about 10^14 trades), so
    // this tests the arithmetic apply is built on, with the balances set directly.
    Qty bi = kMax - 5;
    Cash bc = 0;
    Qty si = 0;
    Cash sc = 0;

    // Buyer inventory: (INT64_MAX - 5) + 5 is exactly INT64_MAX, allowed.
    REQUIRE(equilibrium::detail::settleTrade(bi, bc, si, sc, 5, 10));
    CHECK(bi == kMax);
    CHECK(bc == -50);
    CHECK(si == -5);
    CHECK(sc == 50);

    // One more share: buyer inventory would overflow. Nothing changes.
    CHECK_FALSE(equilibrium::detail::settleTrade(bi, bc, si, sc, 1, 10));
    CHECK(bi == kMax);
    CHECK(bc == -50);
    CHECK(si == -5);
    CHECK(sc == 50);

    // Seller inventory: INT64_MIN + 5 - 5 is exactly INT64_MIN, allowed; one more is not.
    Qty bi2 = 0;
    Cash bc2 = 0;
    Qty si2 = kMin + 5;
    Cash sc2 = 0;
    REQUIRE(equilibrium::detail::settleTrade(bi2, bc2, si2, sc2, 5, 10));
    CHECK(si2 == kMin);
    CHECK(bi2 == 5);
    CHECK_FALSE(equilibrium::detail::settleTrade(bi2, bc2, si2, sc2, 1, 10));
    CHECK(si2 == kMin);
    CHECK(bi2 == 5);
    CHECK(bc2 == -50);
    CHECK(sc2 == 50);
}

TEST_CASE("Ledger arithmetic: a cash overflow leaves the inventories untouched", "[ledger]") {
    // Cash is the later check; the inventories are written only after all four new
    // values have passed.
    Qty bi = 3;
    Cash bc = kMin + 99;  // paying 100 would overflow
    Qty si = 4;
    Cash sc = 0;
    CHECK_FALSE(equilibrium::detail::settleTrade(bi, bc, si, sc, 10, 10));
    CHECK(bi == 3);
    CHECK(bc == kMin + 99);
    CHECK(si == 4);
    CHECK(sc == 0);

    Qty bi2 = 3;
    Cash bc2 = 0;
    Qty si2 = 4;
    Cash sc2 = kMax - 99;  // receiving 100 would overflow
    CHECK_FALSE(equilibrium::detail::settleTrade(bi2, bc2, si2, sc2, 10, 10));
    CHECK(bi2 == 3);
    CHECK(bc2 == 0);
    CHECK(si2 == 4);
    CHECK(sc2 == kMax - 99);
}

TEST_CASE("Ledger arithmetic: an overflowing product is refused", "[ledger]") {
    // Outside the valid ranges (apply asserts them), the product itself is checked.
    Qty bi = 0;
    Cash bc = 0;
    Qty si = 0;
    Cash sc = 0;
    CHECK_FALSE(equilibrium::detail::settleTrade(bi, bc, si, sc, kMax, 2));
    CHECK_FALSE(equilibrium::detail::settleTrade(bi, bc, si, sc, 3'037'000'500, 3'037'000'500));
    CHECK(bi == 0);
    CHECK(bc == 0);
    CHECK(si == 0);
    CHECK(sc == 0);
    // 3,037,000,499^2 = 9,223,372,030,926,249,001 < INT64_MAX: fits.
    CHECK(equilibrium::detail::settleTrade(bi, bc, si, sc, 3'037'000'499, 3'037'000'499));
    CHECK(bc == -9'223'372'030'926'249'001);
    CHECK(sc == 9'223'372'030'926'249'001);
}

TEST_CASE("Ledger: invariantViolation is empty when partial sums leave the int64 range",
          "[ledger]") {
    // Cash +9e18, +9e18, -9e18, -9e18 (accounts 0..3), reached through legal trades:
    // the sum of the first two accounts is 1.8e19, above INT64_MAX. Inventories are
    // also non-trivial (about +-9e9). Account 4 stays at zero.
    constexpr std::int64_t kNineE18 = 9'000'000'000'000'000'000;
    Ledger ledger(5);
    pay(ledger, 2, 0, kNineE18);
    pay(ledger, 3, 1, kNineE18);
    REQUIRE(ledger.cash(AgentId{0}) == kNineE18);
    REQUIRE(ledger.cash(AgentId{1}) == kNineE18);
    REQUIRE(ledger.cash(AgentId{2}) == -kNineE18);
    REQUIRE(ledger.cash(AgentId{3}) == -kNineE18);
    CHECK(ledger.invariantViolation().empty());
}

TEST_CASE("Ledger sums: exact, and nonzero is reported", "[ledger]") {
    using equilibrium::detail::describeSum;

    SECTION("zero sums give an empty description") {
        CHECK(describeSum("cash", {}).empty());
        CHECK(describeSum("cash", {0, 0, 0}).empty());
        CHECK(describeSum("cash", {5, -5}).empty());
        CHECK(describeSum("cash", {kMax, kMin, 1}).empty());
        const std::int64_t nine = 9'000'000'000'000'000'000;
        CHECK(describeSum("cash", {nine, nine, -nine, -nine}).empty());
        CHECK(describeSum("cash", {nine, nine, nine, -nine, -nine, -nine}).empty());
        CHECK(describeSum("cash", {kMin, kMin, kMax, kMax, 2}).empty());
    }

    SECTION("a small nonzero sum names the sum and its value") {
        const std::string text = describeSum("inventory", {5, -3});
        CHECK_THAT(text, ContainsSubstring("inventory"));
        CHECK_THAT(text, ContainsSubstring("2"));
        const std::string negative = describeSum("cash", {-7, 1, 2});
        CHECK_THAT(negative, ContainsSubstring("cash"));
        CHECK_THAT(negative, ContainsSubstring("-4"));
    }

    SECTION("a sum that is a multiple of 2^64 is still nonzero") {
        // Four times 2^62 is exactly 2^64: a sum computed modulo 2^64 would be 0 and
        // would wrongly pass. The exact sum is not zero.
        const std::int64_t quarter = std::int64_t{1} << 62;
        CHECK_FALSE(describeSum("cash", {quarter, quarter, quarter, quarter}).empty());
        // (2^63 - 1) + (2^63 - 1) + 2 is also exactly 2^64.
        CHECK_FALSE(describeSum("cash", {kMax, kMax, 2}).empty());
    }

    SECTION("a sum outside the int64 range is reported, not wrapped") {
        const std::string text = describeSum("cash", {kMax, kMax, kMax});
        CHECK_THAT(text, ContainsSubstring("cash"));
        CHECK_THAT(text, ContainsSubstring("int64"));
        CHECK_FALSE(describeSum("inventory", {kMin, kMin, kMin}).empty());
    }

    SECTION("a one-off sum is found at the extremes") {
        CHECK_FALSE(describeSum("cash", {kMax, kMin}).empty());     // -1
        CHECK_FALSE(describeSum("cash", {kMax, kMin, 2}).empty());  // +1
        CHECK_THAT(describeSum("cash", {kMax, kMin}), ContainsSubstring("-1"));
    }
}

TEST_CASE("Ledger: 100,000 random trades among 5 accounts match a reference", "[ledger]") {
    constexpr std::size_t kAccounts = 5;
    constexpr int kTrades = 100'000;
    Rng rng(4242);

    Ledger ledger(kAccounts);
    std::vector<Trade> trades;
    trades.reserve(kTrades);

    for (int i = 0; i < kTrades; ++i) {
        const auto incoming = static_cast<std::uint32_t>(rng.uniformInt(kAccounts));
        const auto resting = static_cast<std::uint32_t>(rng.uniformInt(kAccounts));
        const Side side = rng.uniformInt(2) == 0 ? Side::Buy : Side::Sell;
        const auto price = static_cast<Price>(1 + rng.uniformInt(kMaxPriceTicks));
        const auto qty = static_cast<Qty>(1 + rng.uniformInt(kMaxOrderQty));
        const Trade trade = makeTrade(incoming, resting, side, price, qty);
        trades.push_back(trade);
        REQUIRE(ledger.apply(trade));
        REQUIRE(ledger.invariantViolation().empty());
    }

    // Reference: straight-line recomputation from the trade list (these magnitudes stay
    // well inside int64: a random walk of 10^5 steps of about 3 x 10^13).
    std::vector<Qty> inventory(kAccounts, 0);
    std::vector<Cash> cash(kAccounts, 0);
    for (const Trade& t : trades) {
        const std::size_t buyer =
            (t.aggressor == Side::Buy ? t.incoming_agent : t.resting_agent).value;
        const std::size_t seller =
            (t.aggressor == Side::Buy ? t.resting_agent : t.incoming_agent).value;
        if (buyer == seller) {
            continue;
        }
        inventory[buyer] += t.qty;
        inventory[seller] -= t.qty;
        cash[buyer] -= t.qty * t.price;
        cash[seller] += t.qty * t.price;
    }
    for (std::size_t a = 0; a < kAccounts; ++a) {
        const AgentId id{static_cast<std::uint32_t>(a)};
        CHECK(ledger.inventory(id) == inventory[a]);
        CHECK(ledger.cash(id) == cash[a]);
    }
}
