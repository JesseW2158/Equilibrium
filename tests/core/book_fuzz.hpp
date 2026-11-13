#pragma once
// Differential fuzz harness for order books.
//
// runDifferential<BookA, BookB>(seed, ops, makeA, makeB) generates one random order
// stream from `seed`, feeds each operation to both books, and after EVERY operation
// compares everything either book can report. On the first difference it stops and
// reports the seed, the operation index, the operation, and both results.
//
// The books are template parameters, so the same harness checks
//   OrderBook   against ReferenceBook   (the real test), and
//   ReferenceBook against ReferenceBook (the harness's own tests: clean vs clean must
//                                        pass; clean vs a deliberately broken copy
//                                        must fail, see ReferenceBugs).
// BookA is "the book under test": the generator is steered by its results, and the
// property checks (independent of BookB) run on it.
//
// Layout: everything that does not depend on the book type (generator, model of what
// the book should contain, coverage counters, formatting) is in book_fuzz.cpp. Only
// the thin loop and the snapshot function are templates, here.
//
// Randomness: equilibrium::Rng only (hard rule 5). Seeds in tests are small (1, 2, ...).

#include "equilibrium/order_book.hpp"
#include "equilibrium/rng.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <optional>
#include <string>
#include <unordered_map>
#include <vector>

namespace equilibrium::fuzz {

// ---------------------------------------------------------------------------------
// Coverage: how often the streams reached each situation, summed over streams.
// ---------------------------------------------------------------------------------

struct Coverage {
    std::size_t ops = 0;      // operations generated (submits + cancels)
    std::size_t submits = 0;
    std::size_t cancels = 0;

    std::size_t trades = 0;
    std::size_t sweeps_multi_price = 0;     // one submit with trades at 2+ distinct prices
    std::size_t partial_fills_of_resting = 0;  // trade with resting_remaining > 0
    std::size_t noise_self_trades = 0;      // trade where both sides are kNoiseAgent

    // Self-trade prevention, by what the same submit did besides cancelling.
    std::size_t stp_no_trade = 0;           // cancelled own order(s), traded nothing
    std::size_t stp_with_trade = 0;         // cancelled own order(s) and traded
    std::size_t stp_with_rest = 0;          // cancelled own order(s), remainder rested
    std::size_t stp_cancelled_orders = 0;   // resting orders removed by STP

    std::size_t ioc_drops = 0;              // Ioc with an unfilled remainder dropped
    std::size_t market_drops = 0;           // Market with an unfilled remainder dropped
    std::size_t market_into_empty = 0;      // Market while the opposite side was empty

    std::size_t rejected_qty = 0;           // InvalidQuantity
    std::size_t rejected_price = 0;         // InvalidPrice
    std::size_t rejected_duplicate = 0;     // DuplicateId

    // Cancel targets, by what the test's log says the id is.
    std::size_t cancel_live = 0;            // resting, never filled
    std::size_t cancel_partly_filled = 0;   // resting with remaining < original
    std::size_t cancel_filled = 0;          // left the book by being filled
    std::size_t cancel_stp = 0;             // left the book by self-trade prevention
    std::size_t cancel_already_cancelled = 0;
    std::size_t cancel_never_rested = 0;    // Ioc, Market or rejected: never in the book
    std::size_t cancel_never_issued = 0;    // an id no order ever used

    std::size_t ids_reused = 0;             // accepted order reusing an id that left the book
    std::size_t accepted_at_min_price = 0;  // accepted Limit/Ioc at price 1
    std::size_t accepted_at_max_price = 0;  // accepted Limit/Ioc at kMaxPriceTicks

    // Book state after each operation.
    std::size_t states_empty = 0;
    std::size_t states_one_sided = 0;
    std::size_t states_two_sided = 0;

    Coverage& operator+=(const Coverage& other);
};

struct CoverageField {
    const char* name;
    std::size_t Coverage::* member;
};
// Every counter, in declaration order.
[[nodiscard]] const std::vector<CoverageField>& coverageFields();

[[nodiscard]] std::string describe(const Coverage& coverage);

// Minimums for the default tier, fixed before the first run and never lowered after a
// run (ADR-006 spirit: thresholds are stated in advance). A shortfall means the
// generator does not reach that situation often enough, so the generator is changed.
[[nodiscard]] Coverage defaultTierMinimums();

// One line per counter below its minimum; "" if every minimum is met.
[[nodiscard]] std::string coverageShortfalls(const Coverage& actual, const Coverage& minimums);

// ---------------------------------------------------------------------------------
// Operations and the per-stream profile.
// ---------------------------------------------------------------------------------

struct Operation {
    enum class Kind : std::uint8_t { Submit, Cancel };
    Kind kind = Kind::Submit;
    NewOrder order;       // Submit
    OrderId cancel_id;    // Cancel
};

[[nodiscard]] std::string describe(const Operation& op);
[[nodiscard]] std::string describe(const SubmitResult& result);
[[nodiscard]] std::string describe(const std::optional<Qty>& cancel_result);

// Parameters of one stream, drawn from its seed. Streams differ in shape: tight or wide
// price band, few or many agents, cancel-heavy or fill-heavy, near a price boundary.
struct StreamProfile {
    Price opening_price = 100;
    Price centre = 100;            // centre of the price band; drifts slowly
    Price half_width = 10;         // band is centre +- half_width, 3..40 ticks
    double drift_prob = 0.05;      // chance per operation that the centre moves 1-2 ticks
    double p_cancel = 0.2;         // chance an operation is a cancel
    double p_burst = 0.01;         // chance an operation starts a drain burst
    double p_invalid = 0.03;       // chance a submit carries an edge or invalid value
    double p_duplicate_id = 0.02;  // chance a submit reuses the id of a resting order
    double p_reuse_id = 0.04;      // chance a submit reuses the id of an order that left
    double p_noise = 0.2;          // chance the submitting agent is kNoiseAgent
    double p_aggressive = 0.25;    // chance a Limit price is on the crossing side
    double w_limit = 0.65;         // relative weights of the order types
    double w_ioc = 0.15;
    double w_market = 0.2;
    int agents = 3;                // trading agents 1..agents (plus kNoiseAgent)
    Qty small_qty_max = 10;        // typical order size is 1..small_qty_max
};

// ---------------------------------------------------------------------------------
// What is compared after every operation: one snapshot per book.
// ---------------------------------------------------------------------------------

inline constexpr std::array<std::size_t, 4> kDepthLevels{0, 1, 3, 1'000'000};

// The ids and agents the snapshot probes besides the whole book.
struct Probes {
    std::vector<AgentId> agents;  // bestExcluding is asked for each
    OrderId live_id;              // an id believed to be resting (find should succeed)
    OrderId dead_id;              // an id believed not to be resting
};

struct BookSnapshot {
    std::vector<RestingOrder> bids;
    std::vector<RestingOrder> asks;
    std::optional<Price> best_bid;
    std::optional<Price> best_ask;
    BestPrices best;
    std::vector<BestPrices> best_excluding;  // one per Probes::agents
    std::optional<Price> last_trade;
    double reference_price = 0.0;
    std::array<std::vector<LevelSummary>, 2 * kDepthLevels.size()> depth;  // side * 4 + k
    std::optional<RestingOrder> found_live;
    std::optional<RestingOrder> found_dead;
    std::size_t order_count = 0;
    std::string invariant;  // invariantViolation()
};

template <class Book>
[[nodiscard]] BookSnapshot takeSnapshot(const Book& book, const Probes& probes) {
    BookSnapshot s;
    s.bids = book.orders(Side::Buy);
    s.asks = book.orders(Side::Sell);
    s.best_bid = book.bestBid();
    s.best_ask = book.bestAsk();
    s.best = book.best();
    for (const AgentId agent : probes.agents) {
        s.best_excluding.push_back(book.bestExcluding(agent));
    }
    s.last_trade = book.lastTradePrice();
    s.reference_price = book.referencePrice();
    for (std::size_t k = 0; k < kDepthLevels.size(); ++k) {
        s.depth[k] = book.depth(Side::Buy, kDepthLevels[k]);
        s.depth[kDepthLevels.size() + k] = book.depth(Side::Sell, kDepthLevels[k]);
    }
    s.found_live = book.find(probes.live_id);
    s.found_dead = book.find(probes.dead_id);
    s.order_count = book.orderCount();
    s.invariant = book.invariantViolation();
    return s;
}

// "" if equal, else which field differs and both values.
[[nodiscard]] std::string compareSnapshots(const BookSnapshot& a, const BookSnapshot& b);

// ---------------------------------------------------------------------------------
// One stream: generator, model of the book, property checks, coverage.
// ---------------------------------------------------------------------------------

// The model is built only from the under-test book's own reports (trades, STP ids,
// resting_qty, cancel results) and the stream's own record of what it issued. Its
// checks are therefore consistency checks that do not use the reference book.
class FuzzStream {
public:
    explicit FuzzStream(std::uint64_t seed);

    [[nodiscard]] const StreamProfile& profile() const { return profile_; }
    [[nodiscard]] Price openingPrice() const { return profile_.opening_price; }

    // The next operation. Call observeSubmit/observeCancel with the result, then
    // probes(), then checkSnapshot() with a snapshot taken using those probes.
    [[nodiscard]] Operation next();

    // Property checks on one result; "" if all hold. They also advance the model.
    [[nodiscard]] std::string observeSubmit(const NewOrder& order, const SubmitResult& result);
    [[nodiscard]] std::string observeCancel(OrderId id, const std::optional<Qty>& result);

    [[nodiscard]] Probes probes();
    // Property checks on the book's whole state; "" if all hold.
    [[nodiscard]] std::string checkSnapshot(const BookSnapshot& snapshot);
    // End of stream: quantity conservation.
    [[nodiscard]] std::string finish(const BookSnapshot& snapshot) const;

    [[nodiscard]] const Coverage& coverage() const { return coverage_; }

private:
    // What the log says an id is. Resting = Live or PartlyFilled.
    enum class State : std::uint8_t { Live, PartlyFilled, Filled, StpCancelled, Cancelled, Gone };
    static constexpr std::size_t kStates = 6;

    struct Record {
        State state = State::Gone;
        AgentId agent;
        Side side = Side::Buy;
        Price price = 0;
        Qty original = 0;
        Qty remaining = 0;
        std::uint64_t arrival = 0;  // order in which orders came to rest
    };

    [[nodiscard]] static bool isResting(State state) {
        return state == State::Live || state == State::PartlyFilled;
    }
    // The record of a resting order with this id, or nullptr.
    [[nodiscard]] Record* findResting(std::uint64_t id);
    void setState(std::uint64_t id, Record record);
    void leaveBook(std::uint64_t id, State new_state);
    [[nodiscard]] std::optional<std::uint64_t> pick(State state);

    [[nodiscard]] std::int64_t range(std::int64_t lo, std::int64_t hi);
    [[nodiscard]] bool chance(double p) { return rng_.bernoulli(p); }
    [[nodiscard]] Price clampPrice(Price price) const;
    [[nodiscard]] Price bandPrice(Side side, bool aggressive);
    [[nodiscard]] Qty drawQty();
    [[nodiscard]] AgentId drawAgent();
    [[nodiscard]] std::uint64_t chooseId();

    [[nodiscard]] Operation makeSubmit();
    [[nodiscard]] Operation makeDrain();
    [[nodiscard]] Operation makeCancel();

    Rng rng_;
    StreamProfile profile_;

    std::unordered_map<std::uint64_t, Record> records_;
    std::array<std::vector<std::uint64_t>, kStates> buckets_;  // lazily validated
    std::array<std::size_t, 2> live_count_{0, 0};              // resting orders by side
    std::uint64_t next_id_ = 1;
    std::uint64_t next_arrival_ = 0;
    std::size_t burst_left_ = 0;
    Side burst_side_ = Side::Buy;

    // Quantity bookkeeping for conservation.
    Qty submitted_ = 0;
    Qty traded_ = 0;
    Qty dropped_ = 0;
    Qty stp_qty_ = 0;
    Qty cancelled_qty_ = 0;

    std::optional<Price> expected_last_trade_;

    // After an Ioc/Market order that dropped quantity, the opposite side must hold
    // nothing that order could have met.
    struct DropCheck {
        bool active = false;
        Side opposite_side = Side::Sell;
        std::optional<Price> bound;  // the order's limit; nullopt for Market
        bool is_buy = true;
    };
    DropCheck drop_check_;

    Probes current_probes_;
    Coverage coverage_;
};

// ---------------------------------------------------------------------------------
// The differential loop.
// ---------------------------------------------------------------------------------

struct FuzzOutcome {
    bool ok = true;
    std::string message;  // set on failure: seed, operation index, operation, both results
    std::size_t operations = 0;
    Coverage coverage;
};

template <class BookA, class BookB, class MakeA, class MakeB>
[[nodiscard]] FuzzOutcome runDifferential(std::uint64_t seed, std::size_t ops, MakeA&& makeA,
                                          MakeB&& makeB) {
    FuzzStream stream(seed);
    BookA a = makeA(stream.openingPrice());
    BookB b = makeB(stream.openingPrice());
    FuzzOutcome out;

    BookSnapshot last;
    for (std::size_t i = 0; i < ops; ++i) {
        const Operation op = stream.next();
        std::string failure;

        // Plain comparisons in the loop; the caller reports once, at the end.
        if (op.kind == Operation::Kind::Submit) {
            const SubmitResult ra = a.submit(op.order);
            const SubmitResult rb = b.submit(op.order);
            if (!(ra == rb)) {
                failure = "submit results differ\n  A: " + describe(ra) + "\n  B: " + describe(rb);
            } else {
                failure = stream.observeSubmit(op.order, ra);
            }
        } else {
            const std::optional<Qty> ra = a.cancel(op.cancel_id);
            const std::optional<Qty> rb = b.cancel(op.cancel_id);
            if (ra != rb) {
                failure = "cancel results differ\n  A: " + describe(ra) + "\n  B: " + describe(rb);
            } else {
                failure = stream.observeCancel(op.cancel_id, ra);
            }
        }

        if (failure.empty()) {
            const Probes probes = stream.probes();
            last = takeSnapshot(a, probes);
            failure = compareSnapshots(last, takeSnapshot(b, probes));
            if (failure.empty()) {
                failure = stream.checkSnapshot(last);
            }
        }
        if (!failure.empty()) {
            out.ok = false;
            out.message = "seed " + std::to_string(seed) + ", operation " + std::to_string(i) +
                          ": " + describe(op) + "\n" + failure;
            break;
        }
        ++out.operations;
    }
    if (out.ok) {
        const std::string failure = stream.finish(last);
        if (!failure.empty()) {
            out.ok = false;
            out.message = "seed " + std::to_string(seed) + ", end of stream\n" + failure;
        }
    }
    out.coverage = stream.coverage();
    return out;
}

// ---------------------------------------------------------------------------------
// Tiers: a fixed list of streams. Seeds run first_seed, first_seed + 1, ... in order.
// ---------------------------------------------------------------------------------

struct TierSegment {
    std::size_t streams;
    std::size_t ops;  // operations per stream
};
using Tier = std::vector<TierSegment>;

// 1,000 streams of 200 operations, then 50 streams of 2,000.
[[nodiscard]] Tier defaultTier();

inline constexpr std::uint64_t kDefaultFirstSeed = 1;
inline constexpr std::size_t kAllStreams = std::numeric_limits<std::size_t>::max();

struct TierOutcome {
    bool ok = true;
    std::size_t failing_stream = 0;  // index in the tier (0-based); seed = first_seed + index
    std::string message;
    std::size_t operations = 0;
    std::size_t streams_run = 0;
    Coverage coverage;
};

// Runs streams in order and stops at the first failure or after max_streams.
template <class BookA, class BookB, class MakeA, class MakeB>
[[nodiscard]] TierOutcome runTier(const Tier& tier, std::uint64_t first_seed,
                                  std::size_t max_streams, MakeA&& makeA, MakeB&& makeB) {
    TierOutcome out;
    std::size_t index = 0;
    for (const TierSegment& segment : tier) {
        for (std::size_t s = 0; s < segment.streams; ++s, ++index) {
            if (index >= max_streams) {
                return out;
            }
            const FuzzOutcome one = runDifferential<BookA, BookB>(
                first_seed + index, segment.ops, makeA, makeB);
            out.coverage += one.coverage;
            out.operations += one.operations;
            ++out.streams_run;
            if (!one.ok) {
                out.ok = false;
                out.failing_stream = index;
                out.message = one.message;
                return out;
            }
        }
    }
    return out;
}

}  // namespace equilibrium::fuzz
