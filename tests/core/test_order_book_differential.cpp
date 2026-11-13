#include "book_fuzz.hpp"
#include "reference_book.hpp"

#include "equilibrium/order_book.hpp"

#include <catch2/catch_test_macros.hpp>

#include <cstddef>
#include <cstdint>
#include <string>

// The differential fuzz test (spec section 7, Phase 1): random order streams are fed to
// the real equilibrium::OrderBook and to the naive ReferenceBook, and everything either
// book can report must match exactly after every operation. See book_fuzz.hpp for what
// is compared and for the independent property checks run on the real book.
//
// The reference book is checked on its own, and the harness is checked by mutation, in
// test_reference_book.cpp. This file only points the harness at the real book.
//
// Seeds are small and fixed (1, 2, 3, ...), never the simulation's test seeds.

using namespace equilibrium;
using namespace equilibrium::fuzz;

namespace {

OrderBook makeRealBook(Price opening) {
    return OrderBook(opening);
}

ReferenceBook makeReferenceBook(Price opening) {
    return ReferenceBook(opening);
}

}  // namespace

TEST_CASE("order book matches the reference book on the default tier",
          "[order_book][fuzz][slow]") {
    // 1,000 streams of 200 operations and 50 streams of 2,000 operations.
    const TierOutcome out = runTier<OrderBook, ReferenceBook>(
        defaultTier(), kDefaultFirstSeed, kAllStreams, makeRealBook, makeReferenceBook);
    INFO(out.message);
    REQUIRE(out.ok);
    CHECK(out.operations == 1000 * 200 + 50 * 2000);

    // The same coverage minimums as the harness's own test: a run that never reached
    // self-trade prevention, sweeps or rejects would prove little.
    const std::string shortfalls = coverageShortfalls(out.coverage, defaultTierMinimums());
    INFO(shortfalls);
    CHECK(shortfalls.empty());
}

// About 10^7 operations: 5,000 streams of 2,000. Hidden: run with "[.long]" or by name.
TEST_CASE("order book matches the reference book on the long tier",
          "[.long][order_book][fuzz]") {
    const Tier tier{{5000, 2000}};
    constexpr std::uint64_t kFirstSeed = 100'000;  // disjoint from the default tier's seeds
    const TierOutcome out = runTier<OrderBook, ReferenceBook>(tier, kFirstSeed, kAllStreams,
                                                              makeRealBook, makeReferenceBook);
    INFO(out.message);
    REQUIRE(out.ok);
    CHECK(out.operations == 5000 * 2000);

    const std::string shortfalls = coverageShortfalls(out.coverage, defaultTierMinimums());
    INFO(shortfalls);
    CHECK(shortfalls.empty());
}
