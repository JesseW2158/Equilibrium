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
//
// KNOWN LIMITATION (not fixed in Phase 3): OrderIds are sequential (1, 2, 3, ... in the
// order orders reach the book), so the ids of an agent's own orders, in Fill::order
// and ownOrders(), let it count how many orders everyone else submitted between two
// of its own submissions. That is a small information leak about other participants'
// activity (the noise flow and the other agents) that the public tape does not give.
// No agent uses it; the engine does not hide it. Fixing it would mean per-agent opaque
// ids. Decision: document only. Alternative considered: give agents an engine-side per-agent id that
// is dense in the agent's own submissions.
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

// One TWAP parent order of an InstitutionalTrader, closed (spec 4.6). unfilledQty() is
// the quantity shortfall, parent_qty - filled_qty (not an implementation shortfall in
// cash terms; the cash fields below let an analysis compute that). Produced by the
// agent; `agent` is filled in by the engine.
struct ParentRecord {
    AgentId agent;               // set by the engine, not by the agent
    std::int64_t start_step = 0; // first step of the parent
    std::int64_t end_step = 0;   // last step of the parent (the step it closed in)
    Side side = Side::Buy;
    Qty parent_qty = 0;
    Qty filled_qty = 0;
    Cash filled_notional = 0;    // sum of price * qty over the parent's fills, so a
                                 // sink can compute the average fill price
    double arrival_reference = 0.0;  // the referencePrice() the trader saw at its own
                                     // act in start_step, i.e. after any arrivals ahead
                                     // of it in that step's shuffled slot order
                                     // (extra fields beyond quantity are kept
                                     // so analysis can use them)

    [[nodiscard]] Qty unfilledQty() const noexcept { return parent_qty - filled_qty; }

    bool operator==(const ParentRecord&) const = default;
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
    // As above, with the public pre-arrival reference series (ADR-010 s1). The old
    // constructor gives an empty series.
    BookView(const OrderBook& book, AgentId self, std::int64_t step,
             std::span<const PublicTrade> tape, std::span<const RestingOrder> own_orders,
             std::span<const double> pre_arrival_references) noexcept;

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

    // The public pre-arrival reference series (ADR-010 s1): entry i is the reference
    // price of step i + 1, read after every maker had acted in that step and before any
    // arrival. Covers steps 1..step()-1 at every act in step(), by a maker or a trader:
    // the current step is never included, so every agent sees the same series whatever
    // its shuffle position. Empty in step 1. Carries nothing about the fundamental or
    // about any agent. Not the same as ParentRecord::arrival_reference, which is the
    // reference at a trader's own act.
    [[nodiscard]] std::span<const double> preArrivalReferences() const noexcept;

private:
    const OrderBook* book_;
    AgentId self_;
    std::int64_t step_;
    std::span<const PublicTrade> tape_;
    std::span<const RestingOrder> own_orders_;
    std::span<const double> pre_arrival_references_;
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

    // Appends to `out` every ParentRecord that closed since the last call, in closing
    // order, and forgets them. The engine calls it on EVERY seat, whatever its role, at
    // the end of every step (after all arrivals, so every fill of the step is in), and
    // attaches the agent's id. Only InstitutionalTrader overrides it; the default
    // appends nothing.
    // Censoring: a parent still open when the run stops is not reported. Parent close
    // times are fixed by the config alone, so which parent is censored does not depend
    // on its outcome: the completed parents are an unbiased sample. The trader's PnL
    // still includes the partial parent, through the ledger. An analysis reports the
    // number of completed parents.
    // Decision: a non-pure virtual on Agent, delivered to sinks as
    // StepSnapshot::parent_records. Alternatives considered: (a) an engine accessor
    // parentRecords(seat), which still needs this virtual, and which the runner cannot
    // call per step; (b) a per-seat shortfall counter in AgentState, which loses the
    // per-parent detail and still needs the virtual. Chosen: the event list reuses the
    // trade_records pattern, so the runner only adds a parents.csv sink writer.
    virtual void drainParentRecords(std::vector<ParentRecord>& out) { static_cast<void>(out); }
};

}  // namespace equilibrium
