#include "book_fuzz.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <sstream>
#include <string>
#include <vector>

namespace equilibrium::fuzz {

// =================================================================================
// Formatting
// =================================================================================

namespace {

std::string str(Side side) {
    return side == Side::Buy ? "Buy" : "Sell";
}

std::string str(OrderType type) {
    switch (type) {
        case OrderType::Limit: return "Limit";
        case OrderType::Ioc: return "Ioc";
        case OrderType::Market: return "Market";
    }
    return "?";
}

std::string str(SubmitStatus status) {
    switch (status) {
        case SubmitStatus::Accepted: return "Accepted";
        case SubmitStatus::InvalidQuantity: return "InvalidQuantity";
        case SubmitStatus::InvalidPrice: return "InvalidPrice";
        case SubmitStatus::DuplicateId: return "DuplicateId";
    }
    return "?";
}

std::string str(const std::optional<Price>& price) {
    return price ? std::to_string(*price) : "none";
}

std::string str(const RestingOrder& o) {
    std::ostringstream out;
    out << "{id " << o.id.value << ", agent " << o.agent.value << ", " << str(o.side) << " "
        << o.remaining << "@" << o.price << "}";
    return out.str();
}

std::string str(const std::optional<RestingOrder>& o) {
    return o ? str(*o) : "none";
}

std::string str(const std::vector<RestingOrder>& orders) {
    std::string out = "[";
    for (const RestingOrder& o : orders) {
        out += (out.size() > 1 ? ", " : "") + str(o);
    }
    return out + "]";
}

std::string str(const LevelSummary& level) {
    return "{" + std::to_string(level.qty) + "@" + std::to_string(level.price) + " in " +
           std::to_string(level.orders) + "}";
}

std::string str(const std::vector<LevelSummary>& levels) {
    std::string out = "[";
    for (const LevelSummary& level : levels) {
        out += (out.size() > 1 ? ", " : "") + str(level);
    }
    return out + "]";
}

std::string str(const BestPrices& best) {
    return "{bid " + str(best.bid) + ", ask " + str(best.ask) + "}";
}

std::string str(const Trade& t) {
    std::ostringstream out;
    out << "{resting " << t.resting_id.value << " (agent " << t.resting_agent.value
        << "), incoming " << t.incoming_id.value << " (agent " << t.incoming_agent.value << ", "
        << str(t.aggressor) << "), " << t.qty << "@" << t.price << ", resting_remaining "
        << t.resting_remaining << "}";
    return out.str();
}

std::string fail(const std::string& what) {
    return "property violated: " + what;
}

}  // namespace

std::string describe(const Operation& op) {
    std::ostringstream out;
    if (op.kind == Operation::Kind::Cancel) {
        out << "cancel(id " << op.cancel_id.value << ")";
    } else {
        const NewOrder& o = op.order;
        out << "submit(id " << o.id.value << ", agent " << o.agent.value << ", " << str(o.side)
            << " " << str(o.type) << " " << o.qty << " @ " << o.price << ")";
    }
    return out.str();
}

std::string describe(const SubmitResult& result) {
    std::string out = str(result.status) + ", trades [";
    for (std::size_t i = 0; i < result.trades.size(); ++i) {
        out += (i ? ", " : "") + str(result.trades[i]);
    }
    out += "], self_trade_cancelled [";
    for (std::size_t i = 0; i < result.self_trade_cancelled.size(); ++i) {
        out += (i ? ", " : "") + std::to_string(result.self_trade_cancelled[i].value);
    }
    return out + "], resting_qty " + std::to_string(result.resting_qty);
}

std::string describe(const std::optional<Qty>& cancel_result) {
    return cancel_result ? "cancelled " + std::to_string(*cancel_result) : "nullopt";
}

// =================================================================================
// Coverage
// =================================================================================

const std::vector<CoverageField>& coverageFields() {
    static const std::vector<CoverageField> fields{
        {"ops", &Coverage::ops},
        {"submits", &Coverage::submits},
        {"cancels", &Coverage::cancels},
        {"trades", &Coverage::trades},
        {"sweeps_multi_price", &Coverage::sweeps_multi_price},
        {"partial_fills_of_resting", &Coverage::partial_fills_of_resting},
        {"noise_self_trades", &Coverage::noise_self_trades},
        {"stp_no_trade", &Coverage::stp_no_trade},
        {"stp_with_trade", &Coverage::stp_with_trade},
        {"stp_with_rest", &Coverage::stp_with_rest},
        {"stp_cancelled_orders", &Coverage::stp_cancelled_orders},
        {"ioc_drops", &Coverage::ioc_drops},
        {"market_drops", &Coverage::market_drops},
        {"market_into_empty", &Coverage::market_into_empty},
        {"rejected_qty", &Coverage::rejected_qty},
        {"rejected_price", &Coverage::rejected_price},
        {"rejected_duplicate", &Coverage::rejected_duplicate},
        {"cancel_live", &Coverage::cancel_live},
        {"cancel_partly_filled", &Coverage::cancel_partly_filled},
        {"cancel_filled", &Coverage::cancel_filled},
        {"cancel_stp", &Coverage::cancel_stp},
        {"cancel_already_cancelled", &Coverage::cancel_already_cancelled},
        {"cancel_never_rested", &Coverage::cancel_never_rested},
        {"cancel_never_issued", &Coverage::cancel_never_issued},
        {"ids_reused", &Coverage::ids_reused},
        {"accepted_at_min_price", &Coverage::accepted_at_min_price},
        {"accepted_at_max_price", &Coverage::accepted_at_max_price},
        {"states_empty", &Coverage::states_empty},
        {"states_one_sided", &Coverage::states_one_sided},
        {"states_two_sided", &Coverage::states_two_sided},
    };
    return fields;
}

Coverage& Coverage::operator+=(const Coverage& other) {
    for (const CoverageField& field : coverageFields()) {
        this->*field.member += other.*field.member;
    }
    return *this;
}

std::string describe(const Coverage& coverage) {
    std::string out = "coverage:";
    for (const CoverageField& field : coverageFields()) {
        out += "\n  " + std::string(field.name) + ": " + std::to_string(coverage.*field.member);
    }
    return out;
}

// Written before the first run of the default tier (300,000 operations: 1,000 streams of
// 200 and 50 of 2,000). Rough expectations were: about 80% of operations are submits,
// about 20% cancels, books mostly two-sided. Each floor is well below that expectation
// but far above "seen once", so a generator that stopped reaching a situation fails.
Coverage defaultTierMinimums() {
    Coverage m;
    m.ops = 300'000;
    m.submits = 200'000;
    m.cancels = 30'000;
    m.trades = 50'000;
    m.sweeps_multi_price = 3'000;
    m.partial_fills_of_resting = 8'000;
    m.noise_self_trades = 300;
    m.stp_no_trade = 500;
    m.stp_with_trade = 500;
    m.stp_with_rest = 500;
    m.stp_cancelled_orders = 1'000;
    m.ioc_drops = 5'000;
    m.market_drops = 500;
    m.market_into_empty = 300;
    m.rejected_qty = 1'500;
    m.rejected_price = 1'500;
    m.rejected_duplicate = 1'000;
    m.cancel_live = 8'000;
    m.cancel_partly_filled = 800;
    m.cancel_filled = 1'500;
    m.cancel_stp = 150;
    m.cancel_already_cancelled = 1'000;
    m.cancel_never_rested = 500;
    m.cancel_never_issued = 1'000;
    m.ids_reused = 1'000;
    m.accepted_at_min_price = 500;
    m.accepted_at_max_price = 500;
    m.states_empty = 3'000;
    m.states_one_sided = 15'000;
    m.states_two_sided = 100'000;
    return m;
}

std::string coverageShortfalls(const Coverage& actual, const Coverage& minimums) {
    std::string out;
    for (const CoverageField& field : coverageFields()) {
        if (actual.*field.member < minimums.*field.member) {
            out += std::string(field.name) + ": " + std::to_string(actual.*field.member) +
                   " < minimum " + std::to_string(minimums.*field.member) + "\n";
        }
    }
    return out;
}

Tier defaultTier() {
    return Tier{{1000, 200}, {50, 2000}};
}

// =================================================================================
// Snapshot comparison
// =================================================================================

namespace {

template <class T>
std::string differs(const char* field, const T& a, const T& b) {
    return std::string("state differs in ") + field + "\n  A: " + str(a) + "\n  B: " + str(b);
}

}  // namespace

std::string compareSnapshots(const BookSnapshot& a, const BookSnapshot& b) {
    if (a.bids != b.bids) return differs("orders(Buy)", a.bids, b.bids);
    if (a.asks != b.asks) return differs("orders(Sell)", a.asks, b.asks);
    if (!(a.best == b.best)) return differs("best()", a.best, b.best);
    if (a.best_bid != b.best_bid) return differs("bestBid()", a.best_bid, b.best_bid);
    if (a.best_ask != b.best_ask) return differs("bestAsk()", a.best_ask, b.best_ask);
    for (std::size_t i = 0; i < a.best_excluding.size(); ++i) {
        if (!(a.best_excluding[i] == b.best_excluding[i])) {
            return differs(("bestExcluding(probe " + std::to_string(i) + ")").c_str(),
                           a.best_excluding[i], b.best_excluding[i]);
        }
    }
    if (a.last_trade != b.last_trade) return differs("lastTradePrice()", a.last_trade, b.last_trade);
    if (!(a.reference_price == b.reference_price)) {
        return "state differs in referencePrice()\n  A: " + std::to_string(a.reference_price) +
               "\n  B: " + std::to_string(b.reference_price);
    }
    for (std::size_t i = 0; i < a.depth.size(); ++i) {
        if (a.depth[i] != b.depth[i]) {
            const std::string name = std::string("depth(") +
                                     (i < kDepthLevels.size() ? "Buy" : "Sell") + ", " +
                                     std::to_string(kDepthLevels[i % kDepthLevels.size()]) + ")";
            return differs(name.c_str(), a.depth[i], b.depth[i]);
        }
    }
    if (a.found_live != b.found_live) return differs("find(live probe)", a.found_live, b.found_live);
    if (a.found_dead != b.found_dead) return differs("find(dead probe)", a.found_dead, b.found_dead);
    if (a.order_count != b.order_count) {
        return "state differs in orderCount()\n  A: " + std::to_string(a.order_count) +
               "\n  B: " + std::to_string(b.order_count);
    }
    if (!a.invariant.empty() || !b.invariant.empty()) {
        return "invariantViolation() not empty\n  A: \"" + a.invariant + "\"\n  B: \"" +
               b.invariant + "\"";
    }
    return "";
}

// =================================================================================
// The stream: profile and generator
// =================================================================================

namespace {

constexpr std::uint64_t kNeverIssuedBase = 1'000'000'000'000ULL;  // ids no stream issues
constexpr std::uint32_t kGhostAgent = 99;                         // an agent with no orders

std::int64_t rangeOf(Rng& rng, std::int64_t lo, std::int64_t hi) {
    return lo + static_cast<std::int64_t>(rng.uniformInt(static_cast<std::uint64_t>(hi - lo) + 1));
}

double uniformIn(Rng& rng, double lo, double hi) {
    return lo + (hi - lo) * rng.uniform01();
}

// Drawn first from the stream's Rng, so a seed fixes the whole stream.
StreamProfile drawProfile(Rng& rng) {
    StreamProfile p;
    p.half_width = rangeOf(rng, 3, 40);
    const double where = rng.uniform01();
    if (where < 0.07) {
        p.centre = rangeOf(rng, kMinPriceTicks, kMinPriceTicks + 2);  // at the lower boundary
    } else if (where < 0.14) {
        p.centre = kMaxPriceTicks - rangeOf(rng, 0, 2);               // at the upper boundary
    } else {
        p.centre = rangeOf(rng, 100, 20'000);
    }
    p.opening_price = p.centre;
    p.drift_prob = uniformIn(rng, 0.0, 0.3);
    p.p_cancel = uniformIn(rng, 0.05, 0.35);
    p.p_burst = uniformIn(rng, 0.0, 0.02);
    p.p_invalid = uniformIn(rng, 0.01, 0.06);
    p.p_duplicate_id = uniformIn(rng, 0.005, 0.04);
    p.p_reuse_id = uniformIn(rng, 0.01, 0.08);
    p.p_noise = uniformIn(rng, 0.05, 0.4);
    p.p_aggressive = uniformIn(rng, 0.1, 0.45);
    p.w_ioc = uniformIn(rng, 0.05, 0.2);
    p.w_market = uniformIn(rng, 0.05, 0.2);
    p.w_limit = 1.0 - p.w_ioc - p.w_market;
    p.agents = static_cast<int>(rangeOf(rng, 1, 4));
    p.small_qty_max = rangeOf(rng, 3, 30);
    return p;
}

}  // namespace

FuzzStream::FuzzStream(std::uint64_t seed) : rng_(seed), profile_(drawProfile(rng_)) {}

std::int64_t FuzzStream::range(std::int64_t lo, std::int64_t hi) {
    return rangeOf(rng_, lo, hi);
}

Price FuzzStream::clampPrice(Price price) const {
    return std::clamp(price, kMinPriceTicks, kMaxPriceTicks);
}

// Passive: 1..w ticks away from the centre on the side's own half. Aggressive: 0..w ticks
// on the other half, so it crosses resting orders on the far side of the centre.
Price FuzzStream::bandPrice(Side side, bool aggressive) {
    const Price offset = range(aggressive ? 0 : 1, profile_.half_width);
    const bool above_centre = (side == Side::Sell) != aggressive;
    return clampPrice(above_centre ? profile_.centre + offset : profile_.centre - offset);
}

Qty FuzzStream::drawQty() {
    const double u = rng_.uniform01();
    if (u < 0.70) return range(1, profile_.small_qty_max);
    if (u < 0.98) return range(1, profile_.small_qty_max * 8);
    return range(1, kMaxOrderQty);
}

AgentId FuzzStream::drawAgent() {
    if (chance(profile_.p_noise)) {
        return kNoiseAgent;
    }
    return AgentId{static_cast<std::uint32_t>(range(1, profile_.agents))};
}

// ---- the log of issued ids -------------------------------------------------------

FuzzStream::Record* FuzzStream::findResting(std::uint64_t id) {
    const auto it = records_.find(id);
    if (it == records_.end() || !isResting(it->second.state)) {
        return nullptr;
    }
    return &it->second;
}

void FuzzStream::setState(std::uint64_t id, Record record) {
    buckets_[static_cast<std::size_t>(record.state)].push_back(id);
    records_[id] = record;
}

void FuzzStream::leaveBook(std::uint64_t id, State new_state) {
    Record& record = records_.at(id);
    --live_count_[static_cast<std::size_t>(record.side)];
    record.state = new_state;
    record.remaining = 0;
    buckets_[static_cast<std::size_t>(new_state)].push_back(id);
}

// A random id currently in `state`. Buckets are not cleaned when an id changes state, so
// a drawn id is checked and, if stale, dropped from the bucket. An id can sit in a bucket
// more than once (it is pushed again on every partial fill and on reuse), so the draw is
// not uniform over ids; that is harmless for a fuzz test. Buckets are vectors rather
// than a scan of records_ because unordered_map iteration order is implementation-
// defined: a scan would make the streams differ between compilers.
std::optional<std::uint64_t> FuzzStream::pick(State state) {
    std::vector<std::uint64_t>& bucket = buckets_[static_cast<std::size_t>(state)];
    while (!bucket.empty()) {
        const std::size_t i = static_cast<std::size_t>(rng_.uniformInt(bucket.size()));
        const std::uint64_t id = bucket[i];
        const auto it = records_.find(id);
        if (it != records_.end() && it->second.state == state) {
            return id;
        }
        bucket[i] = bucket.back();
        bucket.pop_back();
    }
    return std::nullopt;
}

std::uint64_t FuzzStream::chooseId() {
    if (chance(profile_.p_duplicate_id)) {
        // The id of a resting order: the book must answer DuplicateId (or an earlier error).
        const bool partly = chance(0.5);
        auto id = pick(partly ? State::PartlyFilled : State::Live);
        if (!id) id = pick(partly ? State::Live : State::PartlyFilled);
        if (id) return *id;
    }
    if (chance(profile_.p_reuse_id)) {
        // The id of an order that has left the book: allowed again.
        constexpr std::array<State, 4> kDead{State::Filled, State::StpCancelled, State::Cancelled,
                                             State::Gone};
        const std::size_t start = static_cast<std::size_t>(rng_.uniformInt(kDead.size()));
        for (std::size_t k = 0; k < kDead.size(); ++k) {
            if (const auto id = pick(kDead[(start + k) % kDead.size()])) return *id;
        }
    }
    return next_id_++;
}

// ---- operations --------------------------------------------------------------------

Operation FuzzStream::next() {
    ++coverage_.ops;
    if (chance(profile_.drift_prob)) {
        const Price step = range(1, 2);
        profile_.centre = clampPrice(chance(0.5) ? profile_.centre + step : profile_.centre - step);
    }
    if (burst_left_ == 0 && chance(profile_.p_burst)) {
        burst_left_ = static_cast<std::size_t>(range(2, 5));
        burst_side_ = chance(0.5) ? Side::Buy : Side::Sell;
    }
    if (burst_left_ > 0) {
        --burst_left_;
        return makeDrain();
    }
    if (chance(profile_.p_cancel)) {
        return makeCancel();
    }
    return makeSubmit();
}

// A drain burst: a few large market orders on one side, to empty it out.
Operation FuzzStream::makeDrain() {
    Operation op;
    op.kind = Operation::Kind::Submit;
    op.order.agent = drawAgent();
    op.order.side = burst_side_;
    op.order.type = OrderType::Market;
    op.order.price = 0;
    op.order.qty = range(kMaxOrderQty / 4, kMaxOrderQty);
    op.order.id = OrderId{chooseId()};
    return op;
}

Operation FuzzStream::makeSubmit() {
    Operation op;
    op.kind = Operation::Kind::Submit;
    NewOrder& o = op.order;
    o.agent = drawAgent();
    o.side = chance(0.5) ? Side::Buy : Side::Sell;

    const double u = rng_.uniform01() * (profile_.w_limit + profile_.w_ioc + profile_.w_market);
    if (u < profile_.w_limit) {
        o.type = OrderType::Limit;
    } else if (u < profile_.w_limit + profile_.w_ioc) {
        o.type = OrderType::Ioc;
    } else {
        o.type = OrderType::Market;
    }
    o.qty = drawQty();

    if (o.type == OrderType::Market) {
        // The price field of a Market order must be ignored: make it look sensible, zero
        // or junk (including negative), so a book that reads it is caught.
        const double v = rng_.uniform01();
        if (v < 0.5) {
            o.price = bandPrice(o.side, chance(0.5));
        } else if (v < 0.7) {
            o.price = 0;
        } else {
            o.price = range(-2'000'000'000, 2'000'000'000);
        }
    } else {
        o.price = bandPrice(o.side, chance(o.type == OrderType::Ioc ? 0.6 : profile_.p_aggressive));
    }

    if (chance(profile_.p_invalid)) {
        // Edge values: two valid (1 and the maximum) and two invalid (0 and maximum + 1).
        // Only one field is made invalid at a time, and quantities are never negative,
        // so the check order (quantity before price) and negative quantities are covered
        // by the hand tests only (test_order_book.cpp, test_reference_book.cpp).
        if (o.type == OrderType::Market || chance(0.5)) {
            constexpr std::array<Qty, 4> kQtys{0, kMinOrderQty, kMaxOrderQty, kMaxOrderQty + 1};
            o.qty = kQtys[static_cast<std::size_t>(rng_.uniformInt(kQtys.size()))];
        } else {
            constexpr std::array<Price, 4> kPrices{0, kMinPriceTicks, kMaxPriceTicks,
                                                   kMaxPriceTicks + 1};
            o.price = kPrices[static_cast<std::size_t>(rng_.uniformInt(kPrices.size()))];
        }
    }
    o.id = OrderId{chooseId()};
    return op;
}

// Cancel targets are drawn by kind from the stream's own log, so every kind is hit.
Operation FuzzStream::makeCancel() {
    constexpr std::array<double, 7> kWeights{
        0.35,  // Live
        0.15,  // PartlyFilled
        0.12,  // Filled
        0.10,  // StpCancelled
        0.12,  // Cancelled (already)
        0.06,  // Gone (Ioc, Market or rejected: never rested)
        0.10,  // never issued
    };
    Operation op;
    op.kind = Operation::Kind::Cancel;
    const std::size_t kind = rng_.categorical(kWeights);  // matches State's order for 0..5
    std::optional<std::uint64_t> id;
    if (kind < kStates) {
        id = pick(static_cast<State>(kind));
    }
    op.cancel_id = OrderId{id ? *id : kNeverIssuedBase + static_cast<std::uint64_t>(range(0, 999))};
    return op;
}

Probes FuzzStream::probes() {
    Probes p;
    p.agents.push_back(kNoiseAgent);
    for (int a = 1; a <= profile_.agents; ++a) {
        p.agents.push_back(AgentId{static_cast<std::uint32_t>(a)});
    }
    p.agents.push_back(AgentId{kGhostAgent});

    auto live = pick(chance(0.5) ? State::Live : State::PartlyFilled);
    if (!live) live = pick(State::Live);
    if (!live) live = pick(State::PartlyFilled);
    p.live_id = OrderId{live ? *live : 1};

    constexpr std::array<State, 4> kDead{State::Filled, State::StpCancelled, State::Cancelled,
                                         State::Gone};
    std::optional<std::uint64_t> dead;
    const std::size_t start = static_cast<std::size_t>(rng_.uniformInt(kDead.size()));
    for (std::size_t k = 0; k < kDead.size() && !dead; ++k) {
        dead = pick(kDead[(start + k) % kDead.size()]);
    }
    p.dead_id = OrderId{dead ? *dead : kNeverIssuedBase + 7};

    current_probes_ = p;
    return p;
}

// =================================================================================
// Property checks on results
// =================================================================================

std::string FuzzStream::observeCancel(OrderId id, const std::optional<Qty>& result) {
    ++coverage_.cancels;
    const auto it = records_.find(id.value);
    std::optional<Qty> expected;
    if (it == records_.end()) {
        ++coverage_.cancel_never_issued;
    } else {
        switch (it->second.state) {
            case State::Live: ++coverage_.cancel_live; break;
            case State::PartlyFilled: ++coverage_.cancel_partly_filled; break;
            case State::Filled: ++coverage_.cancel_filled; break;
            case State::StpCancelled: ++coverage_.cancel_stp; break;
            case State::Cancelled: ++coverage_.cancel_already_cancelled; break;
            case State::Gone: ++coverage_.cancel_never_rested; break;
        }
        if (isResting(it->second.state)) {
            expected = it->second.remaining;
        }
    }
    if (result != expected) {
        return fail("cancel returned " + describe(result) + " but the log of this order says " +
                    describe(expected));
    }
    if (expected) {
        cancelled_qty_ += *expected;
        leaveBook(id.value, State::Cancelled);
    }
    return "";
}

std::string FuzzStream::observeSubmit(const NewOrder& o, const SubmitResult& r) {
    ++coverage_.submits;
    drop_check_ = DropCheck{};
    const std::uint64_t id = o.id.value;
    const bool is_buy = o.side == Side::Buy;

    // 1. The status must follow the validation order, judged from the stream's own log.
    SubmitStatus expected = SubmitStatus::Accepted;
    if (o.qty < kMinOrderQty || o.qty > kMaxOrderQty) {
        expected = SubmitStatus::InvalidQuantity;
    } else if (o.type != OrderType::Market &&
               (o.price < kMinPriceTicks || o.price > kMaxPriceTicks)) {
        expected = SubmitStatus::InvalidPrice;
    } else if (findResting(id) != nullptr) {
        expected = SubmitStatus::DuplicateId;
    }
    if (r.status != expected) {
        return fail("status is " + str(r.status) + " but the validation order gives " +
                    str(expected));
    }

    // 2. A rejected order has no effect.
    if (r.status != SubmitStatus::Accepted) {
        if (r.status == SubmitStatus::InvalidQuantity) ++coverage_.rejected_qty;
        if (r.status == SubmitStatus::InvalidPrice) ++coverage_.rejected_price;
        if (r.status == SubmitStatus::DuplicateId) ++coverage_.rejected_duplicate;
        if (!r.trades.empty() || !r.self_trade_cancelled.empty() || r.resting_qty != 0) {
            return fail("a rejected order reported trades, STP cancels or resting quantity");
        }
        if (records_.find(id) == records_.end()) {
            setState(id, Record{});  // issued, never rested: State::Gone
        }
        return "";
    }

    // 3. Accepted: bookkeeping before the walk's effects are applied to the log.
    if (records_.find(id) != records_.end()) ++coverage_.ids_reused;
    if (o.type != OrderType::Market) {
        if (o.price == kMinPriceTicks) ++coverage_.accepted_at_min_price;
        if (o.price == kMaxPriceTicks) ++coverage_.accepted_at_max_price;
    }
    const std::size_t opposite_before = live_count_[static_cast<std::size_t>(opposite(o.side))];
    const bool bounded = o.type != OrderType::Market;

    // 4. Every trade: against a resting order, at its price, inside the limit, in walk order.
    Qty traded = 0;
    std::optional<Price> previous_price;
    std::size_t distinct_prices = 0;
    for (const Trade& t : r.trades) {
        Record* resting = findResting(t.resting_id.value);
        if (resting == nullptr) return fail("trade against an order not resting: " + str(t));
        if (t.qty < 1) return fail("trade of non-positive quantity: " + str(t));
        if (t.aggressor != o.side || !(t.incoming_id == o.id) || !(t.incoming_agent == o.agent)) {
            return fail("trade does not name the incoming order: " + str(t));
        }
        if (resting->side == o.side) return fail("trade against the same side: " + str(t));
        if (!(resting->agent == t.resting_agent)) return fail("wrong resting agent: " + str(t));
        if (t.price != resting->price) return fail("trade not at the resting price: " + str(t));
        if (t.qty > resting->remaining) return fail("trade larger than the resting order: " + str(t));
        if (t.resting_remaining != resting->remaining - t.qty) {
            return fail("wrong resting_remaining: " + str(t));
        }
        if (t.resting_agent == o.agent && !(o.agent == kNoiseAgent)) {
            return fail("a self-trade other than noise: " + str(t));
        }
        if (bounded && (is_buy ? t.price > o.price : t.price < o.price)) {
            return fail("trade outside the incoming limit " + std::to_string(o.price) + ": " + str(t));
        }
        if (previous_price && (is_buy ? t.price < *previous_price : t.price > *previous_price)) {
            return fail("the walk went back to a worse price: " + str(t));
        }
        if (!previous_price || t.price != *previous_price) ++distinct_prices;
        previous_price = t.price;

        traded += t.qty;
        if (traded > o.qty) return fail("traded more than the incoming quantity");

        ++coverage_.trades;
        if (t.resting_remaining > 0) ++coverage_.partial_fills_of_resting;
        if (t.resting_agent == kNoiseAgent && o.agent == kNoiseAgent) ++coverage_.noise_self_trades;

        if (t.resting_remaining == 0) {
            leaveBook(t.resting_id.value, State::Filled);
        } else {
            resting->remaining = t.resting_remaining;
            resting->state = State::PartlyFilled;
            buckets_[static_cast<std::size_t>(State::PartlyFilled)].push_back(t.resting_id.value);
        }
    }
    if (distinct_prices >= 2) ++coverage_.sweeps_multi_price;

    // 5. Every self-trade cancel: an own, non-noise, crossable, resting order.
    for (const OrderId stp : r.self_trade_cancelled) {
        Record* resting = findResting(stp.value);
        if (resting == nullptr) return fail("STP cancelled an order not resting");
        if (!(resting->agent == o.agent) || o.agent == kNoiseAgent) {
            return fail("STP cancelled an order of another agent, or noise's");
        }
        if (resting->side == o.side) return fail("STP cancelled an order on the incoming side");
        if (bounded && (is_buy ? resting->price > o.price : resting->price < o.price)) {
            return fail("STP cancelled an order the incoming limit does not reach");
        }
        stp_qty_ += resting->remaining;
        leaveBook(stp.value, State::StpCancelled);
        ++coverage_.stp_cancelled_orders;
    }
    const bool had_stp = !r.self_trade_cancelled.empty();
    if (had_stp && r.trades.empty()) ++coverage_.stp_no_trade;
    if (had_stp && !r.trades.empty()) ++coverage_.stp_with_trade;
    if (had_stp && r.resting_qty > 0) ++coverage_.stp_with_rest;

    // 6. Quantity accounting for this order.
    Qty dropped = 0;
    if (o.type == OrderType::Limit) {
        if (r.resting_qty < 0 || traded + r.resting_qty != o.qty) {
            return fail("a Limit order's quantity " + std::to_string(o.qty) + " != traded " +
                        std::to_string(traded) + " + resting " + std::to_string(r.resting_qty));
        }
    } else {
        if (r.resting_qty != 0) return fail("an Ioc or Market order rested");
        dropped = o.qty - traded;
        if (dropped > 0) {
            if (o.type == OrderType::Ioc) ++coverage_.ioc_drops;
            if (o.type == OrderType::Market) ++coverage_.market_drops;
            drop_check_ = DropCheck{true, opposite(o.side),
                                    bounded ? std::optional<Price>(o.price) : std::nullopt, is_buy};
        }
    }
    if (o.type == OrderType::Market && opposite_before == 0) ++coverage_.market_into_empty;
    submitted_ += o.qty;
    traded_ += traded;
    dropped_ += dropped;
    if (!r.trades.empty()) expected_last_trade_ = r.trades.back().price;

    // 7. The incoming order's own record.
    Record record;
    record.agent = o.agent;
    record.side = o.side;
    record.price = o.price;
    record.original = o.qty;
    if (r.resting_qty > 0) {
        record.state = traded > 0 ? State::PartlyFilled : State::Live;
        record.remaining = r.resting_qty;
        record.arrival = next_arrival_++;
        ++live_count_[static_cast<std::size_t>(o.side)];
    } else {
        record.state = o.type == OrderType::Limit ? State::Filled : State::Gone;
    }
    setState(id, record);
    return "";
}

// =================================================================================
// Property checks on the whole book
// =================================================================================

namespace {

// Levels of an already priority-ordered list of orders (equal prices are adjacent).
std::vector<LevelSummary> levelsOf(const std::vector<RestingOrder>& orders) {
    std::vector<LevelSummary> levels;
    for (const RestingOrder& o : orders) {
        if (!levels.empty() && levels.back().price == o.price) {
            levels.back().qty += o.remaining;
            levels.back().orders += 1;
        } else {
            levels.push_back(LevelSummary{o.price, o.remaining, 1});
        }
    }
    return levels;
}

std::optional<Price> bestOf(const std::vector<RestingOrder>& orders, const AgentId* excluded) {
    for (const RestingOrder& o : orders) {  // best first
        if (excluded == nullptr || !(o.agent == *excluded)) {
            return o.price;
        }
    }
    return std::nullopt;
}

}  // namespace

std::string FuzzStream::checkSnapshot(const BookSnapshot& s) {
    const std::size_t total = s.bids.size() + s.asks.size();
    if (total == 0) {
        ++coverage_.states_empty;
    } else if (s.bids.empty() || s.asks.empty()) {
        ++coverage_.states_one_sided;
    } else {
        ++coverage_.states_two_sided;
    }

    // The book holds exactly the orders the log says are resting.
    if (s.order_count != total) return fail("orderCount() != number of orders listed");
    if (live_count_[0] + live_count_[1] != total) {
        return fail("the log expects " + std::to_string(live_count_[0] + live_count_[1]) +
                    " resting orders, the book lists " + std::to_string(total));
    }

    // Each side: every order is one the log says rests, with its remaining quantity, and
    // the list is in priority order (best price first, older first within a price).
    for (const Side side : {Side::Buy, Side::Sell}) {
        const std::vector<RestingOrder>& list = side == Side::Buy ? s.bids : s.asks;
        const Record* previous = nullptr;
        const RestingOrder* previous_order = nullptr;
        for (const RestingOrder& o : list) {
            const auto it = records_.find(o.id.value);
            if (it == records_.end() || !isResting(it->second.state)) {
                return fail("the book lists an order the log says is not resting: " + str(o));
            }
            const Record& rec = it->second;
            if (!(rec.agent == o.agent) || rec.side != o.side || o.side != side ||
                rec.price != o.price || rec.remaining != o.remaining) {
                return fail("the book lists an order differing from the log: " + str(o));
            }
            if (o.remaining < kMinOrderQty) return fail("order with no remaining quantity");
            if (previous_order != nullptr) {
                const bool better_price = side == Side::Buy ? previous_order->price > o.price
                                                            : previous_order->price < o.price;
                const bool same_price = previous_order->price == o.price;
                if (!better_price && !(same_price && previous->arrival < rec.arrival)) {
                    return fail("orders not in priority order: " + str(*previous_order) +
                                " before " + str(o));
                }
            }
            previous = &rec;
            previous_order = &o;
        }
    }

    // Best prices agree with the order lists, and the book is not crossed.
    if (s.best.bid != bestOf(s.bids, nullptr) || s.best.ask != bestOf(s.asks, nullptr) ||
        s.best_bid != s.best.bid || s.best_ask != s.best.ask) {
        return fail("best prices differ from the order lists: " + str(s.best));
    }
    if (s.best.bid && s.best.ask && !(*s.best.bid < *s.best.ask)) {
        return fail("crossed or locked book: " + str(s.best));
    }
    for (std::size_t i = 0; i < s.best_excluding.size(); ++i) {
        const AgentId agent = current_probes_.agents[i];
        const BestPrices want{bestOf(s.bids, &agent), bestOf(s.asks, &agent)};
        if (!(s.best_excluding[i] == want)) {
            return fail("bestExcluding(agent " + std::to_string(agent.value) + ") is " +
                        str(s.best_excluding[i]) + ", the order lists give " + str(want));
        }
    }

    // Depth is the order lists grouped by price.
    const std::vector<LevelSummary> bid_levels = levelsOf(s.bids);
    const std::vector<LevelSummary> ask_levels = levelsOf(s.asks);
    for (std::size_t side = 0; side < 2; ++side) {
        const std::vector<LevelSummary>& levels = side == 0 ? bid_levels : ask_levels;
        for (std::size_t k = 0; k < kDepthLevels.size(); ++k) {
            const std::size_t n = std::min(kDepthLevels[k], levels.size());
            const std::vector<LevelSummary> want(levels.begin(),
                                                 levels.begin() + static_cast<std::ptrdiff_t>(n));
            if (s.depth[side * kDepthLevels.size() + k] != want) {
                return fail(std::string("depth(") + (side == 0 ? "Buy" : "Sell") + ", " +
                            std::to_string(kDepthLevels[k]) + ") is " +
                            str(s.depth[side * kDepthLevels.size() + k]) +
                            ", the order lists give " + str(want));
            }
        }
    }

    // find() agrees with the log for a probable live id and a probable dead id.
    const auto expectFind = [this](OrderId id) -> std::optional<RestingOrder> {
        const Record* rec = findResting(id.value);
        if (rec == nullptr) return std::nullopt;
        return RestingOrder{id, rec->agent, rec->side, rec->price, rec->remaining};
    };
    if (s.found_live != expectFind(current_probes_.live_id)) {
        return fail("find(live probe) is " + str(s.found_live));
    }
    if (s.found_dead != expectFind(current_probes_.dead_id)) {
        return fail("find(dead probe) is " + str(s.found_dead));
    }

    // lastTradePrice and referencePrice follow from the log and the best prices.
    if (s.last_trade != expected_last_trade_) {
        return fail("lastTradePrice() is " + str(s.last_trade) + ", the last trade was at " +
                    str(expected_last_trade_));
    }
    double want_reference = static_cast<double>(profile_.opening_price);
    if (s.best.bid && s.best.ask) {
        want_reference = (static_cast<double>(*s.best.bid) + static_cast<double>(*s.best.ask)) / 2.0;
    } else if (expected_last_trade_) {
        want_reference = static_cast<double>(*expected_last_trade_);
    }
    if (!(s.reference_price == want_reference)) {
        return fail("referencePrice() is " + std::to_string(s.reference_price) + ", expected " +
                    std::to_string(want_reference));
    }

    // An Ioc or Market order that dropped quantity met everything it could.
    if (drop_check_.active) {
        const std::vector<RestingOrder>& far_side =
            drop_check_.opposite_side == Side::Buy ? s.bids : s.asks;
        if (!far_side.empty()) {
            const bool reachable = !drop_check_.bound ||
                                   (drop_check_.is_buy ? far_side.front().price <= *drop_check_.bound
                                                       : far_side.front().price >= *drop_check_.bound);
            if (reachable) {
                return fail("an Ioc or Market order dropped quantity while it could still trade "
                            "with " + str(far_side.front()));
            }
        }
    }

    if (!s.invariant.empty()) return fail("invariantViolation(): " + s.invariant);
    return "";
}

// Each trade removes its quantity from two orders, the incoming one and the resting one,
// so the totals read:
//   submitted = 2 * traded + dropped + (removed by STP) + (removed by cancel) + (still resting)
// This follows from the per-operation checks (each order's accounting, each cancel's
// result against the log, the book against the log). It cross-checks the harness's own
// bookkeeping; it is not a new property of the book.
std::string FuzzStream::finish(const BookSnapshot& s) const {
    Qty still_resting = 0;
    for (const RestingOrder& o : s.bids) still_resting += o.remaining;
    for (const RestingOrder& o : s.asks) still_resting += o.remaining;
    const Qty accounted = 2 * traded_ + dropped_ + stp_qty_ + cancelled_qty_ + still_resting;
    if (submitted_ != accounted) {
        return fail("conservation: submitted " + std::to_string(submitted_) + " != 2 * traded " +
                    std::to_string(traded_) + " + dropped " + std::to_string(dropped_) +
                    " + STP " + std::to_string(stp_qty_) + " + cancelled " +
                    std::to_string(cancelled_qty_) + " + resting " +
                    std::to_string(still_resting));
    }
    return "";
}

}  // namespace equilibrium::fuzz
