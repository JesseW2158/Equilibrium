#include "equilibrium/market.hpp"

#include <catch2/catch_test_macros.hpp>

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <vector>

#include "equilibrium/config.hpp"
#include "equilibrium/fundamental_oracle.hpp"
#include "equilibrium/rng.hpp"

// Test policy (ADR-004, ADR-006). Seeds are small arbitrary integers fixed in the
// source before any run; none is in 1,000,000 and up (test seeds) or in 50,000-50,999
// (sanity checks), and none was re-picked after a run. Every statistical tolerance is
// 4 standard errors computed from theory (two-sided tail about 6e-5 under a correct
// generator), written before the test was first run. The tests that compare against a
// replica Rng pin the draw order and count exactly (==), which no moment test can.

using equilibrium::Config;
using equilibrium::FundamentalOracle;
using equilibrium::MarketConfig;
using equilibrium::MarketGenerator;
using equilibrium::Regime;
using equilibrium::Rng;

namespace {

constexpr double kSigmas = 4.0;

// The sigmas used by the moment tests: far apart (variance ratio 9), so a test that
// forces the stressed regime cannot pass with the quiet sigma, and small enough that
// validate() accepts the drifts below for 200,000 steps.
constexpr double kSigmaQuiet = 1e-4;
constexpr double kSigmaStressed = 3e-4;
// With these sigmas, 4 * 3e-4 * sqrt(2e5) = 0.537, and |mu| * 2e5 = 1.6 for |mu| = 8e-6,
// total 2.14 <= ln 10 = 2.303. 8e-6 is 36 standard errors of the quiet mean log return
// (1e-4 / sqrt(2e5) = 2.2e-7) and 12 of the stressed (6.7e-7).
constexpr double kDrift = 8e-6;

MarketConfig makeConfig(double mu, double p_qs, double p_sq) {
    MarketConfig c;
    c.opening_price_ticks = 10'000;
    c.drift_per_step = mu;
    c.sigma_quiet = kSigmaQuiet;
    c.sigma_stressed = kSigmaStressed;
    c.p_quiet_to_stressed = p_qs;
    c.p_stressed_to_quiet = p_sq;
    return c;
}

// The generator's precondition is a validated config; check it for the run length
// the test uses.
void requireValid(const MarketConfig& market, std::int64_t steps) {
    Config config;
    config.run.steps = steps;
    config.market = market;
    REQUIRE(equilibrium::validate(config).empty());
}

double sigmaOf(const MarketConfig& c, Regime r) {
    return r == Regime::Quiet ? c.sigma_quiet : c.sigma_stressed;
}

// Hand replay of the documented draws. The update is written in the same form as
// the implementation, (mu - s*s/2) + s*z, so the results agree to the last bit.
struct Replica {
    MarketConfig config;
    Rng rng;
    double value;
    Regime regime = Regime::Quiet;
    std::int64_t switches_to_stressed = 0;
    std::int64_t switches_to_quiet = 0;

    Replica(const MarketConfig& c, std::uint64_t seed)
        : config(c), rng(seed), value(static_cast<double>(c.opening_price_ticks)) {}

    void step() {
        const double u = rng.uniform01();
        const double p = regime == Regime::Quiet ? config.p_quiet_to_stressed
                                                 : config.p_stressed_to_quiet;
        if (u < p) {
            if (regime == Regime::Quiet) {
                regime = Regime::Stressed;
                ++switches_to_stressed;
            } else {
                regime = Regime::Quiet;
                ++switches_to_quiet;
            }
        }
        const double s = sigmaOf(config, regime);
        const double z = rng.normal();
        value = value * std::exp((config.drift_per_step - s * s / 2) + s * z);
    }
};

}  // namespace

TEST_CASE("MarketGenerator starts at the opening price, quiet, at step 0", "[market]") {
    MarketConfig c = makeConfig(0.0, 0.01, 0.1);
    c.opening_price_ticks = 12'345;
    MarketGenerator g(c, Rng(11), 0);
    CHECK(g.fundamental() == 12'345.0);
    CHECK(g.regime() == Regime::Quiet);
    CHECK(g.stepsTaken() == 0);
}

TEST_CASE("MarketGenerator::stepsTaken counts steps", "[market]") {
    MarketGenerator g(makeConfig(0.0, 0.01, 0.1), Rng(12), 0);
    for (std::int64_t i = 1; i <= 25; ++i) {
        g.step();
        CHECK(g.stepsTaken() == i);
    }
}

TEST_CASE("MarketGenerator draws exactly uniform01 then normal per step, bit for bit",
          "[market]") {
    // Switch probabilities differ (0.05 and 0.2) and so do the sigmas, so a swapped
    // draw order, a wrong sigma (before or after the switch) or a wrong probability
    // would change the path. The run must contain switches in both directions.
    const MarketConfig c = makeConfig(3e-6, 0.05, 0.2);
    requireValid(c, 1'000);
    constexpr std::uint64_t kSeed = 101;
    MarketGenerator g(c, Rng(kSeed), 0);
    Replica replica(c, kSeed);

    std::int64_t to_stressed = 0;
    std::int64_t to_quiet = 0;
    for (int i = 0; i < 1'000; ++i) {
        const Regime before = g.regime();
        g.step();
        replica.step();
        REQUIRE(g.fundamental() == replica.value);
        REQUIRE(g.regime() == replica.regime);
        if (before == Regime::Quiet && g.regime() == Regime::Stressed) ++to_stressed;
        if (before == Regime::Stressed && g.regime() == Regime::Quiet) ++to_quiet;
    }
    CHECK(to_stressed > 0);
    CHECK(to_quiet > 0);
    CHECK(to_stressed == replica.switches_to_stressed);
    CHECK(to_quiet == replica.switches_to_quiet);
}

TEST_CASE("MarketGenerator consumes three engine outputs per step in every state",
          "[market]") {
    // uniform01 is one output and normal two. Replay the same stream by raw outputs:
    // the u of step k is output 3k, and the normal's two uniforms are outputs 3k+1,
    // 3k+2. Running the generator and a replica that reads raw outputs checks the
    // count without relying on the sampler code.
    const MarketConfig c = makeConfig(0.0, 0.3, 0.3);
    constexpr std::uint64_t kSeed = 102;
    MarketGenerator g(c, Rng(kSeed), 0);
    Rng raw(kSeed);
    double value = static_cast<double>(c.opening_price_ticks);
    Regime regime = Regime::Quiet;
    constexpr double kTwoPi = 6.283185307179586476925286766559;
    for (int i = 0; i < 200; ++i) {
        const auto top53 = [&raw] {
            return static_cast<double>(raw.nextU64() >> 11) * 0x1.0p-53;
        };
        const double u = top53();
        const double p = regime == Regime::Quiet ? c.p_quiet_to_stressed : c.p_stressed_to_quiet;
        if (u < p) regime = regime == Regime::Quiet ? Regime::Stressed : Regime::Quiet;
        const double s = sigmaOf(c, regime);
        const double u1 = 1.0 - top53();
        const double u2 = top53();
        const double z = std::sqrt(-2.0 * std::log(u1)) * std::cos(kTwoPi * u2);
        value = value * std::exp((c.drift_per_step - s * s / 2) + s * z);
        g.step();
        // Same libm calls on the same inputs: equal up to the last bit of cos's
        // argument constant, so compare to a tight relative tolerance instead of ==.
        REQUIRE(std::abs(g.fundamental() - value) <= 1e-12 * value);
        REQUIRE(g.regime() == regime);
    }
}

TEST_CASE("MarketGenerator: same seed gives the same path, different seeds differ", "[market]") {
    const MarketConfig c = makeConfig(0.0, 0.01, 0.1);
    MarketGenerator a(c, Rng(13), 0);
    MarketGenerator b(c, Rng(13), 0);
    MarketGenerator other(c, Rng(14), 0);
    bool differs = false;
    for (int i = 0; i < 100; ++i) {
        a.step();
        b.step();
        other.step();
        REQUIRE(a.fundamental() == b.fundamental());
        REQUIRE(a.regime() == b.regime());
        if (a.fundamental() != other.fundamental()) differs = true;
    }
    CHECK(differs);
}

namespace {

// Mean and unbiased variance of the one-step log returns of a generator run for
// `n` steps, and the regime it was in at every step (checked to be `expected`).
struct LogReturnStats {
    double mean = 0.0;
    double variance = 0.0;
};

LogReturnStats logReturnStats(const MarketConfig& c, std::size_t n, std::uint64_t seed,
                              Regime expected) {
    MarketGenerator g(c, Rng(seed), 0);
    std::vector<double> r;
    r.reserve(n);
    for (std::size_t i = 0; i < n; ++i) {
        const double before = g.fundamental();
        g.step();
        REQUIRE(g.regime() == expected);
        r.push_back(std::log(g.fundamental() / before));
    }
    const double nd = static_cast<double>(n);
    double sum = 0.0;
    for (const double x : r) sum += x;
    LogReturnStats out;
    out.mean = sum / nd;
    double ss = 0.0;
    for (const double x : r) ss += (x - out.mean) * (x - out.mean);
    out.variance = ss / (nd - 1.0);
    return out;
}

// Checks the mean and variance of the log returns against mu - s^2/2 and s^2.
// SE(mean) = s / sqrt(n); SE(variance) = s^2 * sqrt(2 / (n - 1)) for normal returns.
// Tolerance 4 SE each. (The -s^2/2 term, 5e-9 or 4.5e-8 here, is far below one SE of
// the mean, so these checks pin mu and s, not that term; the replica test pins it.)
void checkLogReturns(double mu, double p_qs, double p_sq, Regime expected,
                     std::uint64_t seed) {
    constexpr std::size_t kN = 200'000;
    const MarketConfig c = makeConfig(mu, p_qs, p_sq);
    requireValid(c, static_cast<std::int64_t>(kN));
    const double s = sigmaOf(c, expected);
    const double nd = static_cast<double>(kN);
    const double expected_mean = mu - s * s / 2;
    const double se_mean = s / std::sqrt(nd);
    const double se_var = s * s * std::sqrt(2.0 / (nd - 1.0));

    const LogReturnStats got = logReturnStats(c, kN, seed, expected);
    CAPTURE(mu, s, got.mean, expected_mean, se_mean, got.variance, s * s, se_var);
    CHECK(std::abs(got.mean - expected_mean) <= kSigmas * se_mean);
    CHECK(std::abs(got.variance - s * s) <= kSigmas * se_var);
}

}  // namespace

TEST_CASE("GBM log returns, quiet regime, zero drift", "[market]") {
    checkLogReturns(0.0, 0.0, 0.0, Regime::Quiet, 21);
}

TEST_CASE("GBM log returns, quiet regime, positive drift", "[market]") {
    checkLogReturns(kDrift, 0.0, 0.0, Regime::Quiet, 22);
}

TEST_CASE("GBM log returns, stressed regime (forced), zero drift", "[market]") {
    // p_qs = 1, p_sq = 0: the first step switches to stressed, and the regime never
    // changes back, so every step uses sigma_stressed (the sigma of the regime
    // chosen in the same step).
    checkLogReturns(0.0, 1.0, 0.0, Regime::Stressed, 23);
}

TEST_CASE("GBM log returns, stressed regime (forced), negative drift", "[market]") {
    checkLogReturns(-kDrift, 1.0, 0.0, Regime::Stressed, 24);
}

TEST_CASE("Regime switch probabilities of 0 never switch and of 1 always switch", "[market]") {
    SECTION("p = 0 in both states") {
        MarketGenerator g(makeConfig(0.0, 0.0, 0.0), Rng(31), 0);
        for (int i = 0; i < 1'000; ++i) {
            g.step();
            REQUIRE(g.regime() == Regime::Quiet);
        }
    }
    SECTION("p_quiet_to_stressed = 1 and p_stressed_to_quiet = 0 is absorbing") {
        MarketGenerator g(makeConfig(0.0, 1.0, 0.0), Rng(32), 0);
        for (int i = 0; i < 1'000; ++i) {
            g.step();
            REQUIRE(g.regime() == Regime::Stressed);
        }
    }
    SECTION("p = 1 in both states alternates every step") {
        MarketGenerator g(makeConfig(0.0, 1.0, 1.0), Rng(33), 0);
        for (int i = 1; i <= 1'000; ++i) {
            g.step();
            REQUIRE(g.regime() == (i % 2 == 1 ? Regime::Stressed : Regime::Quiet));
        }
    }
    SECTION("p_quiet_to_stressed = 0 stays quiet even when p_stressed_to_quiet = 1") {
        MarketGenerator g(makeConfig(0.0, 0.0, 1.0), Rng(34), 0);
        for (int i = 0; i < 1'000; ++i) {
            g.step();
            REQUIRE(g.regime() == Regime::Quiet);
        }
    }
}

TEST_CASE("Regime switch rates and the long-run share of stressed time", "[market]") {
    constexpr double kPqs = 0.02;
    constexpr double kPsq = 0.1;
    constexpr std::size_t kN = 1'000'000;
    // 4 * 3e-4 * sqrt(1e6) = 1.2 <= ln 10, so this is a validated run length.
    const MarketConfig c = makeConfig(0.0, kPqs, kPsq);
    requireValid(c, static_cast<std::int64_t>(kN));

    MarketGenerator g(c, Rng(41), 0);
    std::int64_t quiet_steps = 0, quiet_switches = 0;
    std::int64_t stressed_steps = 0, stressed_switches = 0;
    std::int64_t stressed_after = 0;
    for (std::size_t i = 0; i < kN; ++i) {
        const Regime before = g.regime();
        g.step();
        const bool switched = g.regime() != before;
        if (before == Regime::Quiet) {
            ++quiet_steps;
            quiet_switches += switched ? 1 : 0;
        } else {
            ++stressed_steps;
            stressed_switches += switched ? 1 : 0;
        }
        if (g.regime() == Regime::Stressed) ++stressed_after;
    }

    // Given the state, each step's switch is an independent Bernoulli(p) (a fresh
    // uniform), so SE = sqrt(p (1 - p) / steps spent in that state); 4 SE.
    const double rate_q = static_cast<double>(quiet_switches) / static_cast<double>(quiet_steps);
    const double se_q = std::sqrt(kPqs * (1 - kPqs) / static_cast<double>(quiet_steps));
    CAPTURE(rate_q, kPqs, se_q, quiet_steps);
    CHECK(std::abs(rate_q - kPqs) <= kSigmas * se_q);

    const double rate_s =
        static_cast<double>(stressed_switches) / static_cast<double>(stressed_steps);
    const double se_s = std::sqrt(kPsq * (1 - kPsq) / static_cast<double>(stressed_steps));
    CAPTURE(rate_s, kPsq, se_s, stressed_steps);
    CHECK(std::abs(rate_s - kPsq) <= kSigmas * se_s);

    // The share of time stressed: stationary value pi = p_qs / (p_qs + p_sq). The
    // steps are correlated (a two-state chain with second eigenvalue
    // L = 1 - p_qs - p_sq), so the variance of the sample mean is inflated over the
    // iid value pi (1 - pi) / n by the factor (1 + L) / (1 - L). 4 SE of that.
    const double pi = kPqs / (kPqs + kPsq);
    const double lambda = 1.0 - kPqs - kPsq;
    const double nd = static_cast<double>(kN);
    const double se_pi = std::sqrt(pi * (1 - pi) * (1 + lambda) / (1 - lambda) / nd);
    const double share = static_cast<double>(stressed_after) / nd;
    CAPTURE(share, pi, se_pi);
    CHECK(std::abs(share - pi) <= kSigmas * se_pi);
}

TEST_CASE("FundamentalOracle reads the market's current value", "[market]") {
    MarketGenerator g(makeConfig(0.0, 0.05, 0.2), Rng(51), 0);
    const FundamentalOracle oracle(g, 0);
    CHECK(oracle.value() == g.fundamental());
    CHECK(oracle.value() == 10'000.0);
    double previous = oracle.value();
    bool moved = false;
    for (int i = 0; i < 50; ++i) {
        g.step();
        REQUIRE(oracle.value() == g.fundamental());
        if (oracle.value() != previous) moved = true;
        previous = oracle.value();
    }
    CHECK(moved);
}
