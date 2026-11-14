#pragma once
// A deliberately naive reference order book: the oracle of the differential fuzz test.
//
// It implements the semantics written in the comments of equilibrium/order_book.hpp
// and nothing else. It shares no code with equilibrium::OrderBook and uses none of its
// structures: the whole book is one flat std::vector of resting orders, each stamped
// with an arrival number. There is no map, no list and no id index. Every operation is
// a linear scan, and every query that needs an order (orders, depth, best) sorts a copy.
// It is O(n) per fill and O(n log n) per query, and that is the point: each line can be
// checked against the header's rules by reading it.
//
// The public API (names, signatures, result types) is the real book's, so the fuzz
// harness is a template over the book type.
//
// ReferenceBugs switches on one deliberate defect each. They exist only so the harness
// can be shown to catch each class of mistake (mutation testing, test_reference_book.cpp).

#include "equilibrium/order_book.hpp"

#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace equilibrium {

// All false: the correct book. Each flag breaks exactly one rule.
struct ReferenceBugs {
    bool lifo_within_level = false;            // newest first at a price
    bool strict_cross = false;                 // buy meets asks only below its limit
    bool trade_at_incoming_price = false;      // Limit/Ioc trade at their own limit
    bool stp_off = false;                      // no self-trade prevention at all
    bool stp_on_noise = false;                 // kNoiseAgent is not exempt
    bool stp_past_exhaustion = false;          // keeps cancelling own orders once filled
    bool stp_consumes_qty = false;             // a self-trade cancel eats incoming qty
    bool ioc_rests = false;                    // an Ioc remainder rests like a Limit
    bool partial_fill_loses_priority = false;  // partly filled order goes to the back
    bool best_excluding_drops_level = false;   // skips a level holding any of the agent's
    bool market_honours_price = false;         // Market bounded by its price field
    bool last_trade_from_first_fill = false;   // lastTradePrice = first fill of the walk
    bool depth_uses_original_qty = false;      // depth() reports quantities at arrival
};

class ReferenceBook {
public:
    explicit ReferenceBook(Price opening_price, ReferenceBugs bugs = {});

    [[nodiscard]] SubmitResult submit(const NewOrder& order);
    [[nodiscard]] std::optional<Qty> cancel(OrderId id);

    [[nodiscard]] std::optional<Price> bestBid() const;
    [[nodiscard]] std::optional<Price> bestAsk() const;
    [[nodiscard]] BestPrices best() const;
    [[nodiscard]] BestPrices bestExcluding(AgentId agent) const;
    [[nodiscard]] std::optional<Price> lastTradePrice() const;
    [[nodiscard]] double referencePrice() const;
    [[nodiscard]] std::vector<LevelSummary> depth(Side side, std::size_t max_levels) const;
    [[nodiscard]] std::vector<RestingOrder> orders(Side side) const;
    [[nodiscard]] std::optional<RestingOrder> find(OrderId id) const;
    [[nodiscard]] std::size_t orderCount() const;

    // Structural checks only (ranges, unique ids). Crossing is deliberately not checked
    // here: the harness must find a crossed book by comparison, not be told by the oracle.
    [[nodiscard]] std::string invariantViolation() const;

private:
    struct Entry {
        RestingOrder order;
        std::uint64_t arrival = 0;  // priority within a price: lower is older
        Qty original_qty = 0;       // quantity when it came to rest (for the depth bug)
    };

    [[nodiscard]] std::optional<std::size_t> indexOf(OrderId id) const;
    // True if entry a has priority over entry b (same side assumed).
    [[nodiscard]] bool hasPriority(const Entry& a, const Entry& b) const;
    // Highest-priority resting order of the side opposite to `incoming` that crosses its
    // limit (no limit if `bounded` is false). Scans every entry.
    [[nodiscard]] std::optional<std::size_t> bestCrossable(const NewOrder& incoming,
                                                           bool bounded) const;
    [[nodiscard]] std::vector<Entry> sortedSide(Side side) const;

    std::vector<Entry> entries_;
    std::uint64_t next_arrival_ = 0;
    Price opening_price_;
    std::optional<Price> last_trade_price_;
    ReferenceBugs bugs_;
};

}  // namespace equilibrium
