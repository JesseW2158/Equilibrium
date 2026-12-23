#include "equilibrium/engine.hpp"

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <map>
#include <memory>
#include <numeric>
#include <optional>
#include <set>
#include <span>
#include <string>
#include <type_traits>
#include <unordered_map>
#include <utility>
#include <variant>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/agents/competitive_dealer.hpp"
#include "equilibrium/agents/fixed_spread_maker.hpp"
#include "equilibrium/agents/informed_trader.hpp"
#include "equilibrium/agents/institutional_trader.hpp"
#include "equilibrium/config.hpp"
#include "equilibrium/fundamental_oracle.hpp"
#include "equilibrium/ledger.hpp"
#include "equilibrium/market.hpp"
#include "equilibrium/noise_flow.hpp"
#include "equilibrium/order_book.hpp"
#include "equilibrium/rng.hpp"
#include "equilibrium/step_sink.hpp"
#include "equilibrium/types.hpp"

namespace equilibrium {

namespace {

template <typename T>
inline constexpr bool kDependentFalse = false;

// The largest informed lag in `config`: the history the market must retain.
std::int64_t largestInformedLag(const Config& config) {
    std::int64_t largest = 0;
    for (const SeatConfig& seat : config.seats) {
        if (const auto* informed = std::get_if<InformedTraderConfig>(&seat)) {
            largest = std::max(largest, informed->lag_steps);
        }
    }
    return largest;
}

}  // namespace

std::vector<Seat> makeSeats(const Config& config, const MarketGenerator& market) {
    std::vector<Seat> seats;
    seats.reserve(config.seats.size());
    for (std::size_t seat_index = 0; seat_index < config.seats.size(); ++seat_index) {
        // std::visit, never std::get: a new alternative that is not handled here is a
        // compile error (the static_assert below), not a runtime failure.
        seats.push_back(std::visit(
            [&](const auto& alternative) -> Seat {
                using Alternative = std::decay_t<decltype(alternative)>;
                if constexpr (std::is_same_v<Alternative, FixedSpreadMakerConfig>) {
                    return Seat{SeatRole::Maker, std::make_unique<FixedSpreadMaker>(alternative)};
                } else if constexpr (std::is_same_v<Alternative, InformedTraderConfig>) {
                    // One oracle per informed seat, its lag fixed from this seat's own config.
                    return Seat{SeatRole::Trader,
                                std::make_unique<InformedTrader>(
                                    alternative,
                                    FundamentalOracle(market, alternative.lag_steps))};
                } else if constexpr (std::is_same_v<Alternative, InstitutionalTraderConfig>) {
                    // The stream is keyed by the seat index, never by a count of
                    // institutional seats (ADR-004), so a swap elsewhere never shifts it.
                    return Seat{SeatRole::Trader,
                                std::make_unique<InstitutionalTrader>(
                                    alternative,
                                    Rng::forStream(config.run.seed, Stream::Institutional,
                                                   seat_index))};
                } else if constexpr (std::is_same_v<Alternative, CompetitiveDealerConfig>) {
                    // A maker; its m0 fallback chain ends at the market's opening price.
                    return Seat{SeatRole::Maker,
                                std::make_unique<CompetitiveDealer>(
                                    alternative,
                                    static_cast<double>(config.market.opening_price_ticks))};
                } else {
                    static_assert(kDependentFalse<Alternative>,
                                  "makeSeats: a SeatConfig alternative is not handled");
                }
            },
            config.seats[seat_index]));
    }
    return seats;
}

// Everything the engine owns. Not movable (informed traders' oracles point at the market, and
// the book holds iterators into itself), which is why it lives behind a unique_ptr.
struct SimulationEngine::State {
    // What the engine knows about one resting order.
    struct Owned {
        AgentId agent;
        std::int64_t expiry = 0;  // the step in which a noise order is cancelled; 0 otherwise
    };

    State(const Config& c, StepSink* s)
        : config(c),
          book(c.market.opening_price_ticks),
          market(c.market, Rng::forStream(c.run.seed, Stream::Fundamental),
                 largestInformedLag(c)),
          noise(c.noise, Rng::forStream(c.run.seed, Stream::Noise)),
          ledger(1),
          maker_rng(Rng::forStream(c.run.seed, Stream::MakerOrder)),
          arrival_rng(Rng::forStream(c.run.seed, Stream::ArrivalOrder)),
          sink(s) {}

    // Called once, after the market exists: takes the seats and sizes every
    // table that is per account.
    void installSeats(std::vector<Seat> built) {
        seats = std::move(built);
        for (std::size_t i = 0; i < seats.size(); ++i) {
            assert(seats[i].agent != nullptr);
            (seats[i].role == SeatRole::Maker ? maker_seats : trader_seats).push_back(i);
        }
        const std::size_t accounts = seats.size() + 1;
        ledger = Ledger(accounts);
        open_orders.assign(accounts, std::set<OrderId>{});
        volume.assign(accounts, 0);
        pre_arrival_ref.reserve(static_cast<std::size_t>(config.run.steps));
        fills.assign(accounts, 0);
    }

    // ---- the step ----------------------------------------------------------------

    EngineStatus playStep() {
        const std::int64_t t = steps + 1;

        // The tape holds the previous step's trades and this step's.
        const auto keep_from = std::find_if(tape.begin(), tape.end(), [t](const PublicTrade& trade) {
            return trade.step >= t - 1;
        });
        tape.erase(tape.begin(), keep_from);
        step_records.clear();
        step_volume = 0;

        // 1. The fundamental and the regime.
        market.step();

        // 2. Noise orders due this step.
        expireNoise(t);

        // 3. Makers, in an order reshuffled every step (ADR-003). The shuffle is always
        // called, so the stream's consumption never depends on anything else.
        maker_order = maker_seats;
        maker_rng.shuffle(maker_order);
        for (const std::size_t seat : maker_order) {
            if (!actSeat(seat, t)) {
                return halt();
            }
        }

        // The public pre-arrival reference (ADR-010 s1): after every maker, before any
        // arrival. Const read of the book; no RNG, no state change.
        pre_arrival_ref.push_back(book.referencePrice());

        // 4. Arrivals: this step's noise intents and every trader seat, one slot each,
        // shuffled together. The list length depends on the noise stream and the seats
        // only.
        const std::vector<NoiseIntent> intents = noise.drawStep();
        stats.noise_orders += static_cast<std::int64_t>(intents.size());
        const std::size_t noise_slots = intents.size();
        slots.resize(noise_slots + trader_seats.size());
        std::iota(slots.begin(), slots.end(), std::size_t{0});
        arrival_rng.shuffle(slots);
        for (const std::size_t slot : slots) {
            const bool ok = slot < noise_slots ? submitNoise(intents[slot], t)
                                               : actSeat(trader_seats[slot - noise_slots], t);
            if (!ok) {
                return halt();
            }
        }

        // The step is complete.
        steps = t;
#ifndef NDEBUG
        assert(violation().empty());
#endif
        // 6. Every seat reports the parents it closed in this step, in seat order; the
        // engine attaches the seat's AgentId. Drained whether or not a sink exists, so
        // that the agents' state never depends on the sink.
        parent_scratch.clear();
        for (std::size_t i = 0; i < seats.size(); ++i) {
            // Each seat fills an empty vector of its own: it never sees, and cannot change,
            // the records of the seats before it (ADR-003).
            std::vector<ParentRecord> drained;
            seats[i].agent->drainParentRecords(drained);
            for (ParentRecord& record : drained) {
                record.agent = AgentId{static_cast<std::uint32_t>(i + 1)};
                parent_scratch.push_back(record);
            }
        }
        // 7. The snapshot. It only reads; nothing here depends on whether a sink exists.
        if (sink != nullptr) {
            deliverSnapshot(t);
        }
        return EngineStatus::Running;
    }

    EngineStatus halt() {
        status = EngineStatus::LedgerOverflow;
        return status;
    }

    // Cancels every noise order scheduled for step t that is still resting, in
    // ascending OrderId (ids are scheduled in the order they were assigned). An order
    // that has been filled since it was scheduled is no longer in `owners`: skipped.
    void expireNoise(std::int64_t t) {
        const auto due = expiry_schedule.find(t);
        if (due == expiry_schedule.end()) {
            return;
        }
        for (const OrderId id : due->second) {
            const auto owned = owners.find(id);
            if (owned == owners.end()) {
                continue;
            }
            assert(owned->second.expiry == t);
            const std::optional<Qty> cancelled = book.cancel(id);
            assert(cancelled.has_value());  // else the ownership table is stale
            (void)cancelled;
            owners.erase(owned);
            ++stats.noise_expired;
        }
        expiry_schedule.erase(due);
    }

    // Builds the view for one seat, calls act and applies the result at once. False if
    // the ledger overflowed.
    bool actSeat(std::size_t seat_index, std::int64_t t) {
        const AgentId self{static_cast<std::uint32_t>(seat_index + 1)};
        own_scratch.clear();
        for (const OrderId id : open_orders[self.value]) {  // ascending OrderId
            const std::optional<RestingOrder> order = book.find(id);
            assert(order.has_value());
            if (order) {
                own_scratch.push_back(*order);
            }
        }
        const AgentAction action = [&] {
            const BookView view(book, self, t, std::span<const PublicTrade>(tape),
                                std::span<const RestingOrder>(own_scratch),
                                preArrivalSpan(t));
            return seats[seat_index].agent->act(view);
        }();
        return applyAction(seat_index, self, action, t);
    }

    // Steps 1..t-1 of the pre-arrival series: in step t's maker phase the vector holds
    // t - 1 entries, in the arrival phase t, and every agent gets the first t - 1.
    std::span<const double> preArrivalSpan(std::int64_t t) const {
        const auto count = static_cast<std::size_t>(t - 1);
        return std::span<const double>(pre_arrival_ref).first(count);
    }

    bool applyAction(std::size_t seat_index, AgentId self, const AgentAction& action,
                     std::int64_t t) {
        for (const OrderId id : action.cancels) {
            const auto owned = owners.find(id);
            if (owned == owners.end() || owned->second.agent != self) {
                ++stats.rejected_cancels;
                continue;
            }
            const std::optional<Qty> cancelled = book.cancel(id);
            assert(cancelled.has_value());  // else the ownership table is stale
            (void)cancelled;
            open_orders[self.value].erase(id);
            owners.erase(owned);
        }
        const bool maker = seats[seat_index].role == SeatRole::Maker;
        for (const OrderRequest& request : action.orders) {
            const bool qty_ok = request.qty >= kMinOrderQty && request.qty <= kMaxOrderQty;
            const bool price_ok = request.type == OrderType::Market ||
                                  (request.price >= kMinPriceTicks &&
                                   request.price <= kMaxPriceTicks);
            if (!qty_ok || !price_ok) {
                ++stats.rejected_orders;
                continue;
            }
            const NewOrder order{OrderId{next_order_id++}, self, request.side, request.type,
                                 request.price, request.qty};
            if (!submit(order, maker, 0, t)) {
                return false;
            }
        }
        return true;
    }

    // One noise intent in its arrival slot. False if the ledger overflowed.
    bool submitNoise(const NoiseIntent& intent, std::int64_t t) {
        if (intent.market) {
            // A Market order ignores its price; 0 is a placeholder.
            const NewOrder order{OrderId{next_order_id++}, kNoiseAgent, intent.side,
                                 OrderType::Market, 0, intent.qty};
            return submit(order, false, 0, t);
        }
        const std::optional<Price> price =
            noiseLimitPrice(intent.side, intent.offset_ticks, book.referencePrice());
        if (!price) {
            ++stats.noise_dropped_price;
            return true;
        }
        const NewOrder order{OrderId{next_order_id++}, kNoiseAgent, intent.side,
                             OrderType::Limit, *price, intent.qty};
        return submit(order, false, t + intent.lifetime_steps, t);
    }

    // Passes one valid order to the book and brings every table in step with the
    // result. `noise_expiry` is the expiry step of a noise Limit order, else 0.
    // False if the ledger overflowed (status already set).
    bool submit(const NewOrder& order, bool from_maker, std::int64_t noise_expiry,
                std::int64_t t) {
        ++stats.orders_submitted;
        const SubmitResult result = book.submit(order);
        if (result.status != SubmitStatus::Accepted) {
            // The engine validates before submitting, so this is a bug; count it so a
            // release build shows it too.
            assert(false);
            ++stats.rejected_orders;
            return true;
        }
        if (from_maker && (!result.trades.empty() || !result.self_trade_cancelled.empty())) {
            ++stats.maker_marketable;  // counted, not asserted: see the header
        }
        for (const OrderId id : result.self_trade_cancelled) {
            forget(id);
        }
        for (const Trade& trade : result.trades) {
            if (!ledger.apply(trade)) {
                status = EngineStatus::LedgerOverflow;
                return false;  // nothing further of this submit is booked
            }
            bookTrade(trade, t);
        }
        if (result.resting_qty > 0) {
            owners.emplace(order.id, Owned{order.agent, noise_expiry});
            if (order.agent == kNoiseAgent) {
                // Ids are assigned in increasing order, so each schedule vector stays
                // ascending.
                expiry_schedule[noise_expiry].push_back(order.id);
            } else {
                open_orders[order.agent.value].insert(order.id);
            }
        }
        return true;
    }

    // Removes a resting order from the ownership tables (not from the book).
    void forget(OrderId id) {
        const auto owned = owners.find(id);
        assert(owned != owners.end());
        if (owned == owners.end()) {
            return;
        }
        if (owned->second.agent != kNoiseAgent) {
            open_orders[owned->second.agent.value].erase(id);
        }
        owners.erase(owned);
    }

    // The ledger has accepted `trade`. Public tape, record, counters, then the agents
    // are told: the resting one first, then the incoming one (never the noise account).
    void bookTrade(const Trade& trade, std::int64_t t) {
        const std::uint64_t seq = next_trade_seq++;
        tape.push_back(PublicTrade{seq, t, trade.price, trade.qty, trade.aggressor});
        step_records.push_back(TradeRecord{seq, trade.price, trade.qty, trade.aggressor,
                                           trade.resting_agent, trade.incoming_agent});
        ++stats.trades;
        step_volume += trade.qty;
        // An account's volume is the shares it traded, each side of a trade counted
        // once: a trade of q shares adds q to the resting account and q to the incoming
        // one. A noise-against-noise trade therefore adds 2q to account 0 (it was both
        // sides), so the volumes of all accounts sum to twice the traded shares. Fills
        // are counted the same way.
        volume[trade.resting_agent.value] += trade.qty;
        volume[trade.incoming_agent.value] += trade.qty;
        ++fills[trade.resting_agent.value];
        ++fills[trade.incoming_agent.value];

        if (trade.resting_remaining == 0) {
            forget(trade.resting_id);
        }
        if (trade.resting_agent != kNoiseAgent) {
            seats[trade.resting_agent.value - 1].agent->onFill(
                Fill{seq, t, trade.resting_id, opposite(trade.aggressor), trade.price, trade.qty,
                     trade.resting_remaining, true});
        }
        if (trade.incoming_agent != kNoiseAgent) {
            // The header: order_remaining is always 0 for an aggressive fill.
            seats[trade.incoming_agent.value - 1].agent->onFill(
                Fill{seq, t, trade.incoming_id, trade.aggressor, trade.price, trade.qty, 0,
                     false});
        }
    }

    Qty totalDepth(Side side) const {
        Qty total = 0;
        for (const LevelSummary& level : book.depth(side, book.orderCount())) {
            total += level.qty;
        }
        return total;
    }

    void deliverSnapshot(std::int64_t t) {
        const double reference = book.referencePrice();
        const double fundamental = market.fundamental();
        agent_states.clear();
        for (std::size_t i = 0; i < ledger.accounts(); ++i) {
            const AgentId id{static_cast<std::uint32_t>(i)};
            AgentState state;
            state.agent = id;
            state.inventory = ledger.inventory(id);
            state.cash = ledger.cash(id);
            const double cash = static_cast<double>(state.cash);
            const double inventory = static_cast<double>(state.inventory);
            state.pnl_mid = cash + inventory * reference;
            state.pnl_fund = cash + inventory * fundamental;
            state.volume = volume[i];
            state.fills = fills[i];
            agent_states.push_back(state);
        }
        StepSnapshot snapshot;
        snapshot.step = t;
        snapshot.fundamental = fundamental;
        snapshot.regime = market.regime();
        snapshot.best_bid = book.bestBid();
        snapshot.best_ask = book.bestAsk();
        snapshot.reference_price = reference;
        snapshot.pre_arrival_ref = pre_arrival_ref.at(static_cast<std::size_t>(t - 1));
        snapshot.bid_depth = totalDepth(Side::Buy);
        snapshot.ask_depth = totalDepth(Side::Sell);
        snapshot.trades = static_cast<std::int64_t>(step_records.size());
        snapshot.volume = step_volume;
        snapshot.agents = std::span<const AgentState>(agent_states);
        snapshot.trade_records = std::span<const TradeRecord>(step_records);
        snapshot.parent_records = std::span<const ParentRecord>(parent_scratch);
        sink->onStep(snapshot);
    }

    // ---- invariants --------------------------------------------------------------

    std::string violation() const {
        if (std::string problem = book.invariantViolation(); !problem.empty()) {
            return "book: " + problem;
        }
        if (std::string problem = ledger.invariantViolation(); !problem.empty()) {
            return "ledger: " + problem;
        }
        return tableViolation();
    }

    // The ownership table holds exactly the book's resting orders, each with its true
    // owner; per-agent sets and the expiry schedule agree with it; every resting noise
    // order expires in a later step.
    std::string tableViolation() const {
        if (owners.size() != book.orderCount()) {
            return "engine: ownership table holds " + std::to_string(owners.size()) +
                   " orders, the book holds " + std::to_string(book.orderCount());
        }
        std::size_t agent_orders = 0;
        for (const Side side : {Side::Buy, Side::Sell}) {
            for (const RestingOrder& order : book.orders(side)) {
                const auto owned = owners.find(order.id);
                if (owned == owners.end()) {
                    return "engine: resting order " + std::to_string(order.id.value) +
                           " is not in the ownership table";
                }
                if (owned->second.agent != order.agent) {
                    return "engine: resting order " + std::to_string(order.id.value) +
                           " is owned by " + std::to_string(owned->second.agent.value) +
                           " in the table but by " + std::to_string(order.agent.value) +
                           " in the book";
                }
                if (order.agent == kNoiseAgent) {
                    if (owned->second.expiry <= steps) {
                        return "engine: resting noise order " + std::to_string(order.id.value) +
                               " expires in step " + std::to_string(owned->second.expiry) +
                               ", not after step " + std::to_string(steps);
                    }
                    const auto scheduled = expiry_schedule.find(owned->second.expiry);
                    if (scheduled == expiry_schedule.end() ||
                        !std::binary_search(scheduled->second.begin(), scheduled->second.end(),
                                            order.id)) {
                        return "engine: resting noise order " + std::to_string(order.id.value) +
                               " is not in the expiry schedule";
                    }
                } else {
                    ++agent_orders;
                }
            }
        }
        std::size_t in_sets = 0;
        for (std::size_t account = 1; account < open_orders.size(); ++account) {
            for (const OrderId id : open_orders[account]) {
                ++in_sets;
                const auto owned = owners.find(id);
                if (owned == owners.end() || owned->second.agent.value != account) {
                    return "engine: order " + std::to_string(id.value) + " is in agent " +
                           std::to_string(account) + "'s open set but not owned by it";
                }
            }
        }
        if (in_sets != agent_orders) {
            return "engine: per-agent open sets hold " + std::to_string(in_sets) +
                   " orders, the book holds " + std::to_string(agent_orders) + " agent orders";
        }
        return "";
    }

    // ---- data --------------------------------------------------------------------

    Config config;
    OrderBook book;
    MarketGenerator market;     // built first: oracles made by makeSeats point at it
    NoiseFlow noise;
    Ledger ledger;
    Rng maker_rng;
    Rng arrival_rng;
    StepSink* sink;

    std::vector<Seat> seats;
    std::vector<std::size_t> maker_seats;   // seat indices, in seat order
    std::vector<std::size_t> trader_seats;  // seat indices, in seat order

    std::unordered_map<OrderId, Owned> owners;  // every resting order; lookups only
    std::vector<std::set<OrderId>> open_orders; // per account (0 unused): ascending ids
    std::map<std::int64_t, std::vector<OrderId>> expiry_schedule;  // step -> noise ids

    std::vector<PublicTrade> tape;
    std::vector<double> pre_arrival_ref;  // entry t - 1 is step t's; reserved to run.steps
    std::vector<Qty> volume;
    std::vector<std::int64_t> fills;
    std::uint64_t next_order_id = 1;
    std::uint64_t next_trade_seq = 1;

    EngineStats stats;
    EngineStatus status = EngineStatus::Running;
    std::int64_t steps = 0;

    // Per-step scratch, kept to avoid reallocating every step.
    std::vector<TradeRecord> step_records;
    Qty step_volume = 0;
    std::vector<std::size_t> maker_order;
    std::vector<std::size_t> slots;
    std::vector<RestingOrder> own_scratch;
    std::vector<AgentState> agent_states;
    std::vector<ParentRecord> parent_scratch;
};

SimulationEngine::SimulationEngine(const Config& config, StepSink* sink)
    : SimulationEngine(
          config,
          SeatFactory([&config](const MarketGenerator& market) { return makeSeats(config, market); }),
          sink) {}

SimulationEngine::SimulationEngine(const Config& config, const SeatFactory& make_seats,
                                   StepSink* sink)
    : state_(std::make_unique<State>(config, sink)) {
    state_->installSeats(make_seats(state_->market));
}

SimulationEngine::~SimulationEngine() = default;

EngineStatus SimulationEngine::step() {
    if (state_->status != EngineStatus::Running) {
        return state_->status;
    }
    return state_->playStep();
}

EngineStatus SimulationEngine::run(std::int64_t steps) {
    for (std::int64_t i = 0; i < steps; ++i) {
        if (step() != EngineStatus::Running) {
            break;
        }
    }
    return state_->status;
}

EngineStatus SimulationEngine::status() const noexcept { return state_->status; }

std::int64_t SimulationEngine::stepsCompleted() const noexcept { return state_->steps; }

const OrderBook& SimulationEngine::book() const noexcept { return state_->book; }

const Ledger& SimulationEngine::ledger() const noexcept { return state_->ledger; }

const MarketGenerator& SimulationEngine::market() const noexcept { return state_->market; }

const EngineStats& SimulationEngine::stats() const noexcept { return state_->stats; }

std::string SimulationEngine::invariantViolation() const { return state_->violation(); }

}  // namespace equilibrium
