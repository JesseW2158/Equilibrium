#pragma once
// Run configuration and its validation. See ADR-002 (market and noise
// parameters) and spec section 4.11.
//
// Plain structs with defaults. The core never parses text: JSON parsing lives
// in the separate equilibrium_io library. Later phases add sections (seats,
// agents, learner) through a reviewed header change.
//
// All values are per simulation step unless stated otherwise. Prices are in
// ticks (integers, ADR-001).

#include <cstdint>
#include <string>
#include <vector>

namespace equilibrium {

struct RunConfig {
    std::uint64_t seed = 1;     // master seed (ADR-004); any value allowed
    std::int64_t steps = 10'000;  // 1 .. 10'000'000
};

struct MarketConfig {
    std::int64_t opening_price_ticks = 10'000;  // 1 .. 1'000'000; reference price before any
                                                // trade, and V_0 = this value
    double drift_per_step = 0.0;          // mu; |mu| <= 0.01
    double sigma_quiet = 0.0002;          // log-return sd per step, quiet regime; (0, 0.1]
    double sigma_stressed = 0.0010;       // stressed regime; (0, 0.1], >= sigma_quiet
    double p_quiet_to_stressed = 0.001;   // per-step switch probability; [0, 1]
    double p_stressed_to_quiet = 0.01;    // [0, 1]
};

struct NoiseConfig {
    double arrival_rate = 2.0;         // Poisson mean orders per step; [0, Rng::kMaxPoissonLambda]
    double p_market = 0.3;             // probability an order is a market order; [0, 1]
    double offset_mean_ticks = 4.0;    // Exp mean of limit offset from reference; (0, 1000]
    double size_log_mu = 2.3;          // log-size location; [-10, 10] (exp(2.3) ~ 10 shares)
    double size_log_sigma = 0.5;       // log-size scale; [0, 3]
    double lifetime_mean_steps = 20.0; // Exp mean of limit-order lifetime; [1, 1'000'000]
};

struct Config {
    RunConfig run;
    MarketConfig market;
    NoiseConfig noise;
};

// One problem with a configuration. `field` is the dotted JSON path of the
// offending value, e.g. "noise.p_market" ("" for whole-document problems).
struct ConfigError {
    std::string field;
    std::string message;
};

// Checks every value against the ranges documented above, plus cross-field
// rules (sigma_stressed >= sigma_quiet). Rejects NaN and infinity for every
// double. Returns all problems found, in field declaration order; an empty
// vector means the config is valid. Never throws.
[[nodiscard]] std::vector<ConfigError> validate(const Config& config);

}  // namespace equilibrium
