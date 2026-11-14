#include "equilibrium/order_book.hpp"

#include <algorithm>
#include <cassert>
#include <iterator>
#include <string>

// Implementation of OrderBook. The semantics are the header's; comments here explain
// how the code gets there. Bids and asks are maps with different comparators, so the
// code that works on "one side" is written once as a template over the map type.

namespace equilibrium {

namespace {

using OrderNode = std::list<RestingOrder>::iterator;
using OrderIndex = std::unordered_map<OrderId, OrderNode>;

// Removes one resting order from its level and from the id index, and removes the
// level if it became empty. `side_map` must be the map the order is resting in.
// Returns nothing; the caller has already read what it needs from the order.
template <typename SideMap>
void removeResting(SideMap& side_map, OrderIndex& index, OrderNode node) {
    const auto level_it = side_map.find(node->price);
    assert(level_it != side_map.end());
    level_it->second.total -= node->remaining;
    index.erase(node->id);
    level_it->second.orders.erase(node);
    if (level_it->second.orders.empty()) {
        side_map.erase(level_it);
    }
}

// Puts `remaining` of `order` at the back of its price level (time priority) and
// records it in the id index.
template <typename SideMap>
void addResting(SideMap& side_map, OrderIndex& index, const NewOrder& order, Qty remaining) {
    auto& level = side_map[order.price];  // creates an empty level if there is none
    level.orders.push_back(RestingOrder{order.id, order.agent, order.side, order.price, remaining});
    level.total += remaining;
    index[order.id] = std::prev(level.orders.end());
}

// The matching walk (see the header's "Matching rule"), for either side of the
// incoming order. `opposite` is the side the order meets (asks for a buy, bids for a
// sell); `crosses(price)` says whether a resting price is acceptable to the incoming
// order. Fills `result`, lowers `remaining`, and updates `last_trade_price`.
template <typename SideMap, typename Crosses>
void walk(SideMap& opposite, OrderIndex& index, std::optional<Price>& last_trade_price,
          const NewOrder& order, Qty& remaining, SubmitResult& result, Crosses crosses) {
    while (remaining > 0 && !opposite.empty()) {
        const auto level_it = opposite.begin();  // the best price on that side
        if (!crosses(level_it->first)) {
            break;  // nothing deeper can cross either
        }
        auto& level = level_it->second;

        auto node = level.orders.begin();
        while (node != level.orders.end() && remaining > 0) {
            if (node->agent == order.agent && order.agent != kNoiseAgent) {
                // Self-trade prevention: cancel the resting order, trade nothing, and
                // leave the incoming quantity as it is.
                result.self_trade_cancelled.push_back(node->id);
                level.total -= node->remaining;
                index.erase(node->id);
                node = level.orders.erase(node);
                continue;
            }

            const Qty fill = std::min(remaining, node->remaining);
            node->remaining -= fill;
            level.total -= fill;
            remaining -= fill;
            result.trades.push_back(Trade{node->id, node->agent, order.id, order.agent,
                                          order.side, level_it->first, fill, node->remaining});
            last_trade_price = level_it->first;

            if (node->remaining == 0) {
                index.erase(node->id);
                node = level.orders.erase(node);
            }
            // else: the incoming order is used up and the loop ends; the partly filled
            // resting order stays where it is, at the front of its level.
        }

        if (level.orders.empty()) {
            opposite.erase(level_it);
        }
    }
}

// The best price on one side that has at least one order not owned by `agent`.
template <typename SideMap>
std::optional<Price> bestExcludingOn(const SideMap& side_map, AgentId agent) {
    for (const auto& [price, level] : side_map) {
        for (const RestingOrder& resting : level.orders) {
            if (resting.agent != agent) {
                return price;
            }
        }
    }
    return std::nullopt;
}

template <typename SideMap>
std::vector<LevelSummary> depthOf(const SideMap& side_map, std::size_t max_levels) {
    std::vector<LevelSummary> out;
    for (const auto& [price, level] : side_map) {
        if (out.size() == max_levels) {
            break;
        }
        out.push_back(LevelSummary{price, level.total, level.orders.size()});
    }
    return out;
}

template <typename SideMap>
std::vector<RestingOrder> ordersOf(const SideMap& side_map) {
    std::vector<RestingOrder> out;
    for (const auto& entry : side_map) {
        out.insert(out.end(), entry.second.orders.begin(), entry.second.orders.end());
    }
    return out;
}

std::string describe(OrderId id) {
    return "order " + std::to_string(id.value);
}

// Checks every level of one side; adds the number of orders seen to `seen`. Returns
// "" or the first violation.
template <typename SideMap>
std::string checkSide(const SideMap& side_map, Side side, const OrderIndex& index,
                      std::size_t& seen) {
    const std::string side_name = side == Side::Buy ? "bid" : "ask";
    for (const auto& [price, level] : side_map) {
        const std::string where = side_name + " level " + std::to_string(price);
        if (level.orders.empty()) {
            return where + " is empty";
        }
        Qty sum = 0;
        for (auto node = level.orders.begin(); node != level.orders.end(); ++node) {
            const RestingOrder& resting = *node;
            if (resting.remaining < kMinOrderQty || resting.remaining > kMaxOrderQty) {
                return describe(resting.id) + " at " + where + " has remaining " +
                       std::to_string(resting.remaining) + " outside [" +
                       std::to_string(kMinOrderQty) + ", " + std::to_string(kMaxOrderQty) + "]";
            }
            if (resting.price < kMinPriceTicks || resting.price > kMaxPriceTicks) {
                return describe(resting.id) + " at " + where + " has price " +
                       std::to_string(resting.price) + " outside [" +
                       std::to_string(kMinPriceTicks) + ", " + std::to_string(kMaxPriceTicks) + "]";
            }
            if (resting.price != price) {
                return describe(resting.id) + " has price " + std::to_string(resting.price) +
                       " but sits in " + where;
            }
            if (resting.side != side) {
                return describe(resting.id) + " has the wrong side for " + where;
            }
            const auto indexed = index.find(resting.id);
            if (indexed == index.end()) {
                return describe(resting.id) + " at " + where + " is not in the id index";
            }
            if (std::list<RestingOrder>::const_iterator(indexed->second) != node) {
                return "the id index entry for " + describe(resting.id) + " at " + where +
                       " points at a different node";
            }
            sum += resting.remaining;
            ++seen;
        }
        if (level.total != sum) {
            return where + " has total " + std::to_string(level.total) + " but its orders sum to " +
                   std::to_string(sum);
        }
    }
    return "";
}

}  // namespace

OrderBook::OrderBook(Price opening_price) : opening_price_(opening_price) {
    assert(opening_price >= kMinPriceTicks && opening_price <= kMaxPriceTicks);
}

SubmitResult OrderBook::submit(const NewOrder& order) {
    SubmitResult result;

    // Checks in the header's documented order; the first failure is reported.
    if (order.qty < kMinOrderQty || order.qty > kMaxOrderQty) {
        result.status = SubmitStatus::InvalidQuantity;
        return result;
    }
    if (order.type != OrderType::Market &&
        (order.price < kMinPriceTicks || order.price > kMaxPriceTicks)) {
        result.status = SubmitStatus::InvalidPrice;
        return result;
    }
    if (index_.contains(order.id)) {
        result.status = SubmitStatus::DuplicateId;
        return result;
    }

    const bool any_price = order.type == OrderType::Market;
    Qty remaining = order.qty;

    if (order.side == Side::Buy) {
        walk(asks_, index_, last_trade_price_, order, remaining, result,
             [&](Price resting_price) { return any_price || resting_price <= order.price; });
    } else {
        walk(bids_, index_, last_trade_price_, order, remaining, result,
             [&](Price resting_price) { return any_price || resting_price >= order.price; });
    }

    // Only a Limit order keeps its remainder; Ioc and Market drop it.
    if (order.type == OrderType::Limit && remaining > 0) {
        if (order.side == Side::Buy) {
            addResting(bids_, index_, order, remaining);
        } else {
            addResting(asks_, index_, order, remaining);
        }
        result.resting_qty = remaining;
    }
    return result;
}

std::optional<Qty> OrderBook::cancel(OrderId id) {
    const auto indexed = index_.find(id);
    if (indexed == index_.end()) {
        return std::nullopt;
    }
    const OrderNode node = indexed->second;
    const Qty remaining = node->remaining;
    // The order carries its own side and price, so the level can be found again.
    if (node->side == Side::Buy) {
        removeResting(bids_, index_, node);
    } else {
        removeResting(asks_, index_, node);
    }
    return remaining;
}

std::optional<Price> OrderBook::bestBid() const {
    if (bids_.empty()) {
        return std::nullopt;
    }
    return bids_.begin()->first;
}

std::optional<Price> OrderBook::bestAsk() const {
    if (asks_.empty()) {
        return std::nullopt;
    }
    return asks_.begin()->first;
}

BestPrices OrderBook::best() const {
    return BestPrices{bestBid(), bestAsk()};
}

BestPrices OrderBook::bestExcluding(AgentId agent) const {
    return BestPrices{bestExcludingOn(bids_, agent), bestExcludingOn(asks_, agent)};
}

std::optional<Price> OrderBook::lastTradePrice() const {
    return last_trade_price_;
}

double OrderBook::referencePrice() const {
    const std::optional<Price> bid = bestBid();
    const std::optional<Price> ask = bestAsk();
    if (bid && ask) {
        // Cast the integer sum, not the halves: the sum is exact, and halving a
        // double is exact too.
        return static_cast<double>(*bid + *ask) / 2.0;
    }
    if (last_trade_price_) {
        return static_cast<double>(*last_trade_price_);
    }
    return static_cast<double>(opening_price_);
}

std::vector<LevelSummary> OrderBook::depth(Side side, std::size_t max_levels) const {
    return side == Side::Buy ? depthOf(bids_, max_levels) : depthOf(asks_, max_levels);
}

std::vector<RestingOrder> OrderBook::orders(Side side) const {
    return side == Side::Buy ? ordersOf(bids_) : ordersOf(asks_);
}

std::optional<RestingOrder> OrderBook::find(OrderId id) const {
    const auto indexed = index_.find(id);
    if (indexed == index_.end()) {
        return std::nullopt;
    }
    return *indexed->second;
}

std::size_t OrderBook::orderCount() const {
    return index_.size();
}

std::string OrderBook::invariantViolation() const {
    // Not crossed.
    if (!bids_.empty() && !asks_.empty() && bids_.begin()->first >= asks_.begin()->first) {
        return "book is crossed: best bid " + std::to_string(bids_.begin()->first) +
               " >= best ask " + std::to_string(asks_.begin()->first);
    }

    std::size_t seen = 0;
    std::string problem = checkSide(bids_, Side::Buy, index_, seen);
    if (!problem.empty()) {
        return problem;
    }
    problem = checkSide(asks_, Side::Sell, index_, seen);
    if (!problem.empty()) {
        return problem;
    }

    // Every order in the levels is in the index (checked above), so the index can
    // only have extra entries; count them.
    if (seen != index_.size()) {
        return "the id index holds " + std::to_string(index_.size()) + " orders but the levels hold " +
               std::to_string(seen);
    }
    return "";
}

}  // namespace equilibrium
