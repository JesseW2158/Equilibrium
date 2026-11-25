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

#include <cstddef>
#include <cstdint>
#include <string>
#include <variant>
#include <vector>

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

// One seat of the run (ADR-003): the agent type that sits in it and its
// parameters. The alternative held is the type. Later phases add alternatives
// (informed, institutional, competitive maker) through a reviewed header change.
// JSON: an object with a "type" key ("fixed_spread_maker") plus that type's keys.
using SeatConfig = std::variant<FixedSpreadMakerConfig>;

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
