#include "equilibrium/agent.hpp"

#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <vector>

#include "equilibrium/order_book.hpp"
#include "equilibrium/types.hpp"

// BookView forwards to the book and returns the spans it was given, and nothing else
// (ADR-003): what an agent can see is exactly the list in the header.

namespace equilibrium {

BookView::BookView(const OrderBook& book, AgentId self, std::int64_t step,
                   std::span<const PublicTrade> tape,
                   std::span<const RestingOrder> own_orders) noexcept
    : book_(&book), self_(self), step_(step), tape_(tape), own_orders_(own_orders) {}

BookView::BookView(const OrderBook& book, AgentId self, std::int64_t step,
                   std::span<const PublicTrade> tape, std::span<const RestingOrder> own_orders,
                   std::span<const double> pre_arrival_references) noexcept
    : book_(&book),
      self_(self),
      step_(step),
      tape_(tape),
      own_orders_(own_orders),
      pre_arrival_references_(pre_arrival_references) {}

AgentId BookView::self() const noexcept { return self_; }

std::int64_t BookView::step() const noexcept { return step_; }

BestPrices BookView::best() const { return book_->best(); }

BestPrices BookView::bestExcludingSelf() const { return book_->bestExcluding(self_); }

std::vector<LevelSummary> BookView::depth(Side side, std::size_t max_levels) const {
    return book_->depth(side, max_levels);
}

double BookView::referencePrice() const { return book_->referencePrice(); }

std::optional<Price> BookView::lastTradePrice() const { return book_->lastTradePrice(); }

std::span<const PublicTrade> BookView::tape() const noexcept { return tape_; }

std::span<const RestingOrder> BookView::ownOrders() const noexcept { return own_orders_; }

std::span<const double> BookView::preArrivalReferences() const noexcept {
    return pre_arrival_references_;
}

}  // namespace equilibrium
