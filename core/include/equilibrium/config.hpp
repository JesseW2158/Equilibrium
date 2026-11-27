#pragma once
// Run configuration and its validation. See ADR-001 (overflow budget), ADR-002
// (market and noise parameters) and spec section 4.11.
//
// Plain structs with defaults. The core never parses text: JSON parsing lives
// in the separate equilibrium_io library. Later phases add sections (seats,
// agents, learner) through a reviewed header change.
//
// All values are per simulation step unless stated otherwise. Prices are in
// ticks (integers, ADR-001). Default values are provisional placeholders, to be
// settled at the Phase 2 and Phase 3 sanity gates; tests must not pin them.
// The informed and institutional defaults are NOT a tested population: they are the
// Phase 3 step-1 point, which failed every population item. The tested population is
// configs/phase3_f.json (path-B b01: max_participation 0.5, order_qty 10, inventory_cap
// 10,000, limit_offset_ticks 10; ADR-008, decisions.md 2026-11-26). It fails ST3-F (pooled
// 0.981) and is anchored only to 10,000 steps; there its informed seats are at the cap in 0%
// of steps (F) and one seat in 15.1% (P-on). D3's 50,000-step q95 (up to 19,067) came from
// earlier parameters (order_qty 20-50, cap <= 5,000, p = 1), not b01. A run longer than
// 10,000 steps must re-check anchoring and cap share.

#include <cstddef>
#include <cstdint>
#include <string>
#include <variant>
#include <vector>

#include "equilibrium/dealer/quote_params.hpp"

namespace equilibrium {

struct RunConfig {
    std::uint64_t seed = 1;       // master seed (ADR-004); any value allowed
    std::int64_t steps = 10'000;  // [1, 1'000'000]

    bool operator==(const RunConfig&) const = default;
};

struct MarketConfig {
    std::int64_t opening_price_ticks = 10'000;  // [100, 1'000'000]; reference price before
                                                // any trade, and V_0 = this value
    double drift_per_step = 0.0;          // mu; |mu| <= 0.01
    double sigma_quiet = 0.0002;          // log-return sd per step, quiet regime; (0, 0.1]
    double sigma_stressed = 0.0010;       // stressed regime; (0, 0.1], >= sigma_quiet
    double p_quiet_to_stressed = 0.001;   // per-step switch probability; [0, 1]
    double p_stressed_to_quiet = 0.01;    // [0, 1]
    // The run starts in the quiet regime.

    bool operator==(const MarketConfig&) const = default;
};

struct NoiseConfig {
    double arrival_rate = 2.0;         // Poisson mean orders per step; [0, Rng::kMaxPoissonLambda]
    double p_market = 0.3;             // probability an order is a market order; [0, 1]
    double offset_mean_ticks = 4.0;    // Exp mean of limit offset from reference; (0, 1000]
    double size_log_mu = 2.3;          // log-size location; [-10, 7] (exp(2.3) ~ 10 shares)
    double size_log_sigma = 0.5;       // log-size scale; [0, 2]
    std::int64_t max_order_qty = 1'000;  // size is clamped to [1, max_order_qty];
                                         // [1, 100'000]
    double lifetime_mean_steps = 30.0; // Exp mean of limit-order lifetime; [1, 1'000'000].
                                       // 30, not 20: Phase 2 exploration, seeds 1-300
                                       // (decisions.md, 2026-11-24)

    bool operator==(const NoiseConfig&) const = default;
};

// Spec 4.6: quotes a fixed half-spread around the best rival mid. Phase 2.
struct FixedSpreadMakerConfig {
    std::int64_t half_spread_ticks = 2;  // [1, 10'000]
    std::int64_t quote_qty = 10;         // shares per side; [1, kMaxOrderQty]

    bool operator==(const FixedSpreadMakerConfig&) const = default;
};

// Largest informed-trader lag, in steps. Bounds the market generator's history
// ring buffer (market.hpp). Decision: 10'000 (a 10'000-step lag is already a stale
// signal at the default horizon). Alternative considered: tie it to run.steps only.
inline constexpr std::int64_t kMaxLagSteps = 10'000;

// Spec 4.6, Phase 3. Trades only on a signal s = the fundamental seen through its own
// lagged FundamentalOracle, against the reference price r = BookView::referencePrice().
// Deterministic: draws no random numbers. Acts in its arrival slot.
//   s - r > entry:  buy  with an IOC limit at floor(s - entry);
//   r - s > entry:  sell with an IOC limit at ceil(s + entry).
// (So no fill is ever at a price inside the entry threshold.) Size is
// min(order_qty, room under the cap): a buy has room cap - q, a sell cap + q, for
// inventory q, so inventory never leaves [-cap, cap]; no room means no order; then, if
// max_participation < 1, min with floor(p * D) (ADR-008).
//   |s - r| < exit and q != 0: unwind, an IOC toward zero of size min(order_qty, |q|)
//   (then, if max_participation < 1, min with floor(p * D), ADR-008),
//   a sell (q > 0) at ceil(s - exit) or a buy (q < 0) at floor(s + exit): it never
//   sells below ceil(s - exit) nor buys above floor(s + exit).
// Otherwise (exit <= |s - r| <= entry) it does nothing. Entry and unwind never both
// apply, since exit < entry. An order whose price falls outside
// [kMinPriceTicks, kMaxPriceTicks] is not sent; the range is checked on the double
// before it is cast to Price (a huge or non-finite value never reaches the cast).
// The "inside the threshold" bound is non-strict: a buy may be priced exactly at
// s - entry (when s - entry is an integer), never above it.
// Participation limit (ADR-008), p = max_participation. At p = 1 the trader never reads
// depth and every order is exactly as above. At p < 1 every IOC (entry or unwind) has
// size min(q, floor(p * D)), where q is the size above and D is the total resting
// quantity on the opposite side at prices the IOC accepts (asks <= its limit for a buy,
// bids >= its limit for a sell), read from BookView::depth in act(); a size below 1
// means no order. p changes only the size, never the side or the limit price. Since
// floor(p * D) < D, such an IOC fills in full and leaves at least one share on the
// side it hits. floor(p * D) is computed in double; a p that is not a binary fraction
// (e.g. 0.29) can floor one share low.
// Its IOC orders fill or vanish in the step they are sent, so inventory tracked
// through onFill is exact at every act().
// Defaults here are not the tested population (see the note at the top of this file).
struct InformedTraderConfig {
    double entry_threshold_ticks = 3.0;  // (0, 10'000]
    double exit_threshold_ticks = 1.0;   // [0, entry); 0 means never unwind by threshold
    std::int64_t inventory_cap = 200;    // shares, [1, 1'000'000]; the upper bound is a chosen limit
    std::int64_t order_qty = 20;         // shares per step, [1, kMaxOrderQty]
    std::int64_t lag_steps = 0;          // [0, kMaxLagSteps], <= run.steps; 0 sees the
                                         // current V_t, k sees V_max(0, t-k). Used by the
                                         // engine to build this seat's FundamentalOracle;
                                         // the trader itself never reads it.
    double max_participation = 1.0;      // (0, 1]; 1 = no limit (ADR-008, above)

    bool operator==(const InformedTraderConfig&) const = default;
};

// Spec 4.6, Phase 3. TWAP parent orders sliced into IOC children. Acts in its
// arrival slot. Parent p occupies steps [a_p, a_p + duration_steps - 1]; the first
// has a_0 = gap_steps + 1 and a_{p+1} = a_p + duration_steps + gap_steps, so the first
// parent does not execute into the empty book at the start of the run and the schedule
// is fixed by this config alone. Decision: first parent at gap_steps + 1. Alternatives considered:
// step 1, or a start_step config key.
//   interval = duration_steps / slices (exact: duration_steps % slices == 0, so a
//   TWAP has equal gaps; a non-divisible duration is rejected rather than rounded). Slice j = 0 .. slices-1
//   is sent at step a_p + j * interval.
//   Parent side: one fair coin from the seat's Institutional stream at step a_p
//   (true = buy). One draw per parent, on a schedule fixed by this config alone,
//   never by the book (ADR-003, ADR-004).
//   Scheduled cumulative target after slice j: floor(parent_qty * (j + 1) / slices),
//   so the last is parent_qty. Child size = target_j - filled so far, so an unfilled
//   remainder rolls into the next slice; a child of size 0 is not sent.
//   Reference price r = BookView::referencePrice() at the child's act: a buy child is
//   an IOC at floor(r + limit_offset_ticks), a sell child an IOC at
//   ceil(r - limit_offset_ticks). A price outside [kMinPriceTicks, kMaxPriceTicks] means
//   no child that step (the remainder rolls on); the range is checked on the double
//   before the cast to Price.
//   At the end of step a_p + duration_steps - 1 the parent closes; its shortfall
//   parent_qty - filled is recorded (agent.hpp ParentRecord). Quantity still unfilled
//   at close is abandoned, not carried into the next parent.
// Defaults here are not the tested population (see the note at the top of this file).
struct InstitutionalTraderConfig {
    std::int64_t parent_qty = 500;       // shares per parent, [1, kMaxOrderQty] (so every
                                         // child is a valid order size)
    std::int64_t duration_steps = 100;   // [1, 100'000]
    std::int64_t slices = 10;            // [1, duration_steps]; duration_steps % slices == 0
    std::int64_t gap_steps = 400;        // idle steps between one parent's close and the
                                         // next's first step; [0, 1'000'000]
    double limit_offset_ticks = 2.0;     // [0, 1'000]; larger crosses the spread more often

    bool operator==(const InstitutionalTraderConfig&) const = default;
};

// Phase 4b (ADR-010 s2, s4, s7). The competitive dealer: quotes around the best rival (the
// mid of bestExcludingSelf, or a fallback chain when a side is empty), shifted by the
// order-flow term beta * OFI and the inventory skew kappa * q, never inside the
// adverse-selection floor w = max(f * a, 0.5). Posts one bid and one ask of quote_qty
// shares every step after cancelling its own orders; never takes liquidity; draws no
// random numbers. Acts in the maker phase. JSON keys are the field names below.
//   kappa = skew_multiplier * gamma * sigma^2 * horizon_steps   (q in lots of quote_qty)
//   w     = max(floor_multiplier * a, 0.5)
// PLACEHOLDER VALUES: gamma, beta_ticks, sigma_prior_ticks and a_prior_ticks (0, 0, 1, 0)
// are placeholders. The measurement step on the dealer-free arms (ADR-010 s4, seeds
// 1,000-1,199) sets them by rule, never by the dealer's PnL; a config that runs the dealer
// must carry the measured values.
struct CompetitiveDealerConfig {
    std::int64_t quote_qty = 10;             // shares per side; [1, kMaxOrderQty]
    Placement placement = Placement::Join;   // improve, join or behind the best rival
    double skew_multiplier = 1.0;            // s; [0, 100]
    double floor_multiplier = 1.0;           // f; [0, 100]
    double gamma = 0.0;                      // risk-aversion coefficient; [0, 1e6]
    double beta_ticks = 0.0;                 // OFI coefficient, ticks per unit of OFI;
                                             // [-1e4, 1e4]
    std::int64_t horizon_steps = 10;         // h: markout and holding horizon;
                                             // [1, kMaxLagSteps]
    std::int64_t ofi_window_steps = 10;      // W; [1, kMaxLagSteps]
    double sigma_prior_ticks = 1.0;          // (0, 1e4]; the volatility EWMA starts here
    double sigma_half_life_steps = 100.0;    // [1, 1e6]
    double a_prior_ticks = 0.0;              // [-1e4, 1e4]: the raw measured mean; the EWMA
                                             // starts here and a = max(0, EWMA) after
    double a_volume_memory_shares = 1000.0;  // N; [1, 1e9]
    double default_markup_ticks = 1.0;       // [0, 1e4]; extra width on a side with no rival
    std::int64_t inventory_limit_shares = 1000;  // [1, 1e9]; a safety bound

    bool operator==(const CompetitiveDealerConfig&) const = default;
};

// One seat of the run (ADR-003): the agent type that sits in it and its
// parameters. The alternative held is the type. Later phases add alternatives
// through a reviewed header change.
// JSON: an object with a "type" key ("fixed_spread_maker", "informed_trader",
// "institutional_trader", "competitive_dealer") plus that type's keys.
using SeatConfig = std::variant<FixedSpreadMakerConfig, InformedTraderConfig,
                                InstitutionalTraderConfig, CompetitiveDealerConfig>;

inline constexpr std::size_t kMaxSeats = 64;

struct Config {
    RunConfig run;
    MarketConfig market;
    NoiseConfig noise;
    // Seat i gets AgentId{i + 1}; AgentId 0 is the noise account. [0, kMaxSeats]
    // entries; empty means a noise-only market.
    std::vector<SeatConfig> seats;

    // Exact, member-wise (doubles compared with ==); used for round-trip tests.
    bool operator==(const Config&) const = default;
};

// One problem with a configuration. `field` is the dotted JSON path of the
// offending value, e.g. "noise.p_market" or "seats[2].quote_qty" ("" for
// whole-document problems).
struct ConfigError {
    std::string field;
    std::string message;

    bool operator==(const ConfigError&) const = default;
};

// Checks every value against the ranges documented above, plus cross-field
// rules:
//  - market.sigma_stressed >= market.sigma_quiet
//  - for every informed seat: exit_threshold_ticks < entry_threshold_ticks, and
//    lag_steps <= run.steps (a lag longer than the run is meaningless; reported at
//    "seats[i].exit_threshold_ticks" and "seats[i].lag_steps")
//  - for every institutional seat: duration_steps % slices == 0 (reported at
//    "seats[i].slices")
//  - 4 * sigma_stressed * sqrt(run.steps) + |drift_per_step| * run.steps <= ln(10)
//    (a four-sigma path moves V by about a factor of ten at most over the run;
//    with GBM's -sigma^2/2 drift term the downside bound is ln(10) + 0.17, a
//    factor of about 11.8. V stays far from 0 and from the integer price
//    range; reported against
//    field "market.sigma_stressed").
// A cross-field rule is checked only when every value it uses passed its own
// range check, so one bad value is reported once.
// Rejects NaN and infinity for every double. Returns all problems found, in
// field declaration order, cross-field rules last; an empty vector means the
// config is valid. Never throws.
[[nodiscard]] std::vector<ConfigError> validate(const Config& config);

}  // namespace equilibrium
