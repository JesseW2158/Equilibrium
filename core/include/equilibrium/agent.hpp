#pragma once
// What an agent may see and do. See ADR-003 and spec 4.4.
//
// An agent sees the market only through a BookView and acts only by returning
// requests. Only the engine calls OrderBook::submit() and cancel(). Agents never
// see the fundamental value (except InformedTrader, through FundamentalOracle),
// the ledger, other agents' orders by id, or anything private to another agent.

#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <vector>

#include "equilibrium/order_book.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

// One trade on the public tape: no order ids, no agent ids.
struct PublicTrade {
    std::uint64_t seq = 0;   // 1, 2, 3, ... over the run, in execution order
    std::int64_t step = 0;   // the step in which it executed
    Price price = 0;
    Qty qty = 0;
    Side aggressor = Side::Buy;

    bool operator==(const PublicTrade&) const = default;
};

// One fill of one of the agent's own orders.
struct Fill {
    std::uint64_t seq = 0;   // the trade's PublicTrade::seq on the tape
    std::int64_t step = 0;
    OrderId order;
    Side side = Side::Buy;   // the agent's side: Buy means it bought
    Price price = 0;
    Qty qty = 0;
    Qty order_remaining = 0; // the order's quantity still resting after this fill;
                             // always 0 for an aggressive fill
    bool passive = false;    // true if the agent's order was the resting one

    bool operator==(const Fill&) const = default;
};

struct OrderRequest {
    Side side = Side::Buy;
    OrderType type = OrderType::Limit;
    Price price = 0;  // ignored for Market
    Qty qty = 0;

    bool operator==(const OrderRequest&) const = default;
};

// What an agent wants done now. The engine applies `cancels` in order, then
// submits `orders` in order, immediately, before any other agent acts. A cancel
// of an order the agent does not own, or that is no longer resting, and an order
// with a quantity or (Limit, Ioc) price outside its valid range, are rejected,
// counted in EngineStats, and have no effect. Order ids are assigned by the
// engine.
struct AgentAction {
    std::vector<OrderId> cancels;
    std::vector<OrderRequest> orders;
};

// Read-only view of the market for one agent at one moment. Built by the engine
// for each call to Agent::act and valid only during that call.
class BookView {
public:
    // `tape` and `own_orders` must stay alive and unchanged while the view is used.
    BookView(const OrderBook& book, AgentId self, std::int64_t step,
             std::span<const PublicTrade> tape,
             std::span<const RestingOrder> own_orders) noexcept;

    // Not copyable or movable: an agent must not keep a view and read the book
    // outside its own turn.
    BookView(const BookView&) = delete;
    BookView& operator=(const BookView&) = delete;
    BookView(BookView&&) = delete;
    BookView& operator=(BookView&&) = delete;
    ~BookView() = default;

    [[nodiscard]] AgentId self() const noexcept;
    [[nodiscard]] std::int64_t step() const noexcept;  // the step being played, from 1

    [[nodiscard]] BestPrices best() const;
    // Best bid and ask ignoring this agent's own orders (spec 4.2). There is
    // deliberately no way to exclude any other agent.
    [[nodiscard]] BestPrices bestExcludingSelf() const;
    [[nodiscard]] std::vector<LevelSummary> depth(Side side, std::size_t max_levels) const;
    [[nodiscard]] double referencePrice() const;
    [[nodiscard]] std::optional<Price> lastTradePrice() const;

    // Public trades from the start of the previous step up to now, oldest first.
    // Every agent acts once per step, so an agent that remembers the last `seq`
    // it read sees every trade exactly once.
    [[nodiscard]] std::span<const PublicTrade> tape() const noexcept;

    // This agent's resting orders, in ascending OrderId. Nobody else's.
    [[nodiscard]] std::span<const RestingOrder> ownOrders() const noexcept;

private:
    const OrderBook* book_;
    AgentId self_;
    std::int64_t step_;
    std::span<const PublicTrade> tape_;
    std::span<const RestingOrder> own_orders_;
};

class Agent {
public:
    Agent() = default;
    Agent(const Agent&) = delete;
    Agent& operator=(const Agent&) = delete;
    virtual ~Agent() = default;

    // Called once per step: a maker in the maker phase (in shuffled order), a
    // trader in its arrival slot (spec 4.5). The engine applies the result at once.
    [[nodiscard]] virtual AgentAction act(const BookView& view) = 0;

    // Called once per fill of this agent's orders, passive or aggressive, in
    // execution order, after the ledger has booked it.
    virtual void onFill(const Fill& fill) = 0;
};

}  // namespace equilibrium
