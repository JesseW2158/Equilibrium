#include "equilibrium/noise_flow.hpp"

#include <catch2/catch_test_macros.hpp>

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <optional>
#include <vector>

#include "equilibrium/config.hpp"
#include "equilibrium/rng.hpp"
#include "equilibrium/types.hpp"

// Test policy (ADR-004, ADR-006). Seeds are small arbitrary integers fixed in the
// source before any run; none is in 1,000,000 and up (test seeds) or in 50,000-50,999
// (sanity checks), and none was re-picked after a run. Every statistical tolerance is
// 4 standard errors computed from theory (two-sided tail about 6e-5 under a correct
// generator), written before the test was first run. The tests that compare against a
// replica Rng pin the draw order and count exactly (==), which no moment test can.

using equilibrium::kMaxPriceTicks;
using equilibrium::kMinPriceTicks;
using equilibrium::noiseLifetimeSteps;
using equilibrium::noiseLimitPrice;
using equilibrium::noiseOrderQty;
using equilibrium::NoiseConfig;
using equilibrium::NoiseFlow;
using equilibrium::NoiseIntent;
using equilibrium::Price;
using equilibrium::Qty;
using equilibrium::Rng;
using equilibrium::Side;

namespace {

constexpr double kSigmas = 4.0;

// Every field set explicitly: the defaults are provisional and must not be pinned.
// p_market is not 1/2 and offset_mean_ticks is not lifetime_mean_steps, so swapping
// the side and market draws, or the offset and lifetime draws, changes the output.
NoiseConfig makeConfig() {
    NoiseConfig c;
    c.arrival_rate = 2.5;
    c.p_market = 0.3;
    c.offset_mean_ticks = 4.0;
    c.size_log_mu = 2.3;
    c.size_log_sigma = 0.5;
    c.max_order_qty = 1'000;
    c.lifetime_mean_steps = 20.0;
    return c;
}

// Hand replay of the documented draws for one step.
std::vector<NoiseIntent> replayStep(Rng& rng, const NoiseConfig& c) {
    std::vector<NoiseIntent> out;
    const std::int64_t count = rng.poisson(c.arrival_rate);
    for (std::int64_t i = 0; i < count; ++i) {
        NoiseIntent in;
        in.side = rng.bernoulli(0.5) ? Side::Buy : Side::Sell;
        in.market = rng.bernoulli(c.p_market);
        in.offset_ticks = rng.exponential(c.offset_mean_ticks);
        const double size = rng.lognormal(c.size_log_mu, c.size_log_sigma);
        in.qty = noiseOrderQty(size, c.max_order_qty);
        const double life = rng.exponential(c.lifetime_mean_steps);
        in.lifetime_steps = noiseLifetimeSteps(life);
        out.push_back(in);
    }
    return out;
}

// Runs a NoiseFlow and a replica side by side and requires identical output.
// Returns {steps with no orders, market orders seen, total orders}.
struct Coverage {
    int empty_steps = 0;
    std::int64_t market_orders = 0;
    std::int64_t orders = 0;
};

Coverage requireReplay(const NoiseConfig& c, std::uint64_t seed, int steps) {
    NoiseFlow flow(c, Rng(seed));
    Rng replica(seed);
    Coverage cov;
    for (int i = 0; i < steps; ++i) {
        const std::vector<NoiseIntent> got = flow.drawStep();
        const std::vector<NoiseIntent> want = replayStep(replica, c);
        REQUIRE(got == want);
        if (got.empty()) ++cov.empty_steps;
        for (const NoiseIntent& in : got) {
            if (in.market) ++cov.market_orders;
        }
        cov.orders += static_cast<std::int64_t>(got.size());
    }
    return cov;
}

}  // namespace

TEST_CASE("NoiseFlow draws poisson then five variates per order, bit for bit", "[noise]") {
    const NoiseConfig c = makeConfig();
    const Coverage cov = requireReplay(c, 201, 5'000);
    // The replay must have covered the cases the brief names, or it pins less than
    // it claims: steps with no order, and Market orders (which still draw an offset
    // and a lifetime).
    CHECK(cov.empty_steps > 0);
    CHECK(cov.market_orders > 0);
    CHECK(cov.orders > 0);
}

TEST_CASE("NoiseFlow replay holds for other configurations", "[noise]") {
    SECTION("all market orders") {
        NoiseConfig c = makeConfig();
        c.p_market = 1.0;
        const Coverage cov = requireReplay(c, 202, 1'000);
        CHECK(cov.market_orders == cov.orders);
    }
    SECTION("no market orders") {
        NoiseConfig c = makeConfig();
        c.p_market = 0.0;
        const Coverage cov = requireReplay(c, 203, 1'000);
        CHECK(cov.market_orders == 0);
    }
    SECTION("high arrival rate, small order cap, short mean lifetime") {
        NoiseConfig c = makeConfig();
        c.arrival_rate = 50.0;
        c.max_order_qty = 7;
        c.lifetime_mean_steps = 1.0;
        c.offset_mean_ticks = 0.5;
        const Coverage cov = requireReplay(c, 204, 200);
        CHECK(cov.orders > 0);
    }
    SECTION("arrival rate 0") {
        NoiseConfig c = makeConfig();
        c.arrival_rate = 0.0;
        const Coverage cov = requireReplay(c, 205, 200);
        CHECK(cov.orders == 0);
        CHECK(cov.empty_steps == 200);
    }
}

TEST_CASE("NoiseFlow with arrival_rate 0 returns empty steps", "[noise]") {
    NoiseConfig c = makeConfig();
    c.arrival_rate = 0.0;
    NoiseFlow flow(c, Rng(206));
    for (int i = 0; i < 100; ++i) {
        REQUIRE(flow.drawStep().empty());
    }
}

TEST_CASE("NoiseFlow draws the same variates whether an order is Market or Limit", "[noise]") {
    // Common random numbers (ADR-004): p_market = 0 and p_market = 1 consume the same
    // random numbers, so everything but the market flag is identical. In particular a
    // Market order carries the offset and lifetime it drew (they are not skipped).
    NoiseConfig limit_only = makeConfig();
    limit_only.p_market = 0.0;
    NoiseConfig market_only = makeConfig();
    market_only.p_market = 1.0;
    NoiseFlow a(limit_only, Rng(207));
    NoiseFlow b(market_only, Rng(207));
    std::int64_t compared = 0;
    for (int i = 0; i < 2'000; ++i) {
        const std::vector<NoiseIntent> la = a.drawStep();
        const std::vector<NoiseIntent> mb = b.drawStep();
        REQUIRE(la.size() == mb.size());
        for (std::size_t k = 0; k < la.size(); ++k) {
            REQUIRE_FALSE(la[k].market);
            REQUIRE(mb[k].market);
            REQUIRE(la[k].side == mb[k].side);
            REQUIRE(la[k].offset_ticks == mb[k].offset_ticks);
            REQUIRE(la[k].qty == mb[k].qty);
            REQUIRE(la[k].lifetime_steps == mb[k].lifetime_steps);
            ++compared;
        }
    }
    CHECK(compared > 1'000);
}

TEST_CASE("NoiseFlow: same seed gives the same orders, different seeds differ", "[noise]") {
    const NoiseConfig c = makeConfig();
    NoiseFlow a(c, Rng(208));
    NoiseFlow b(c, Rng(208));
    NoiseFlow other(c, Rng(209));
    bool differs = false;
    for (int i = 0; i < 100; ++i) {
        const std::vector<NoiseIntent> va = a.drawStep();
        REQUIRE(va == b.drawStep());
        if (va != other.drawStep()) differs = true;
    }
    CHECK(differs);
}

TEST_CASE("NoiseFlow marginal distributions", "[noise]") {
    constexpr int kSteps = 100'000;
    NoiseConfig c = makeConfig();
    c.arrival_rate = 2.0;
    c.p_market = 0.3;
    c.offset_mean_ticks = 4.0;
    c.size_log_mu = 2.3;
    c.size_log_sigma = 0.5;
    c.max_order_qty = 1'000;
    c.lifetime_mean_steps = 20.0;
    NoiseFlow flow(c, Rng(210));

    std::int64_t orders = 0, buys = 0, markets = 0;
    std::int64_t qty_at_most_10 = 0;
    double offset_sum = 0.0, life_sum = 0.0;
    bool qty_in_range = true;
    bool offsets_ok = true;
    for (int i = 0; i < kSteps; ++i) {
        for (const NoiseIntent& in : flow.drawStep()) {
            ++orders;
            if (in.side == Side::Buy) ++buys;
            if (in.market) ++markets;
            if (in.qty < 1 || in.qty > c.max_order_qty) qty_in_range = false;
            if (in.qty <= 10) ++qty_at_most_10;
            if (!(in.offset_ticks >= 0.0) || !std::isfinite(in.offset_ticks)) offsets_ok = false;
            offset_sum += in.offset_ticks;
            life_sum += static_cast<double>(in.lifetime_steps);
        }
    }
    const double n = static_cast<double>(orders);
    CHECK(qty_in_range);
    CHECK(offsets_ok);

    // Order count per step is Poisson(lambda): mean lambda, variance lambda, so
    // SE of the mean over kSteps steps is sqrt(lambda / kSteps); 4 SE.
    {
        const double mean = n / kSteps;
        const double se = std::sqrt(c.arrival_rate / kSteps);
        CAPTURE(mean, c.arrival_rate, se);
        CHECK(std::abs(mean - c.arrival_rate) <= kSigmas * se);
    }
    // Share of buys: Bernoulli(1/2), SE = sqrt(1/4 / n); 4 SE.
    {
        const double share = static_cast<double>(buys) / n;
        const double se = std::sqrt(0.25 / n);
        CAPTURE(share, se, orders);
        CHECK(std::abs(share - 0.5) <= kSigmas * se);
    }
    // Share of market orders: Bernoulli(p_market); 4 SE.
    {
        const double share = static_cast<double>(markets) / n;
        const double se = std::sqrt(c.p_market * (1 - c.p_market) / n);
        CAPTURE(share, c.p_market, se);
        CHECK(std::abs(share - c.p_market) <= kSigmas * se);
    }
    // Offset ~ Exp(mean m): mean m, sd m, so SE of the mean is m / sqrt(n); 4 SE.
    {
        const double mean = offset_sum / n;
        const double se = c.offset_mean_ticks / std::sqrt(n);
        CAPTURE(mean, c.offset_mean_ticks, se);
        CHECK(std::abs(mean - c.offset_mean_ticks) <= kSigmas * se);
    }
    // Lifetime = max(1, ceil(Exp(mean m))). ceil(E) for E ~ Exp(mean m) is geometric
    // on {1, 2, ...} with success probability 1 - q, q = exp(-1/m) (P(ceil(E) > k) =
    // P(E > k) = q^k); the max(1, .) only changes E = 0, which has probability 0.
    // Exact mean 1 / (1 - q), exact variance q / (1 - q)^2; 4 SE of the sample mean.
    {
        const double q = std::exp(-1.0 / c.lifetime_mean_steps);
        const double expected = 1.0 / (1.0 - q);
        const double se = std::sqrt(q) / (1.0 - q) / std::sqrt(n);
        const double mean = life_sum / n;
        CAPTURE(mean, expected, se);
        CHECK(std::abs(mean - expected) <= kSigmas * se);
    }
    // Size: qty <= 10 iff round(raw) <= 10 iff raw < 10.5 (the cap and the floor of 1
    // do not matter at 10), and raw = exp(mu + sigma Z), so the probability is
    // Phi((ln 10.5 - mu) / sigma). Bernoulli; 4 SE.
    {
        const double x = (std::log(10.5) - c.size_log_mu) / c.size_log_sigma;
        const double p = 0.5 * std::erfc(-x / std::sqrt(2.0));
        const double share = static_cast<double>(qty_at_most_10) / n;
        const double se = std::sqrt(p * (1 - p) / n);
        CAPTURE(share, p, se);
        CHECK(std::abs(share - p) <= kSigmas * se);
    }
}

TEST_CASE("NoiseFlow clamps order sizes to [1, max_order_qty] at both ends", "[noise]") {
    // raw size median e^1 = 2.7 with sigma 1: P(round(raw) <= 1) and P(raw >= 2.5...)
    // are both large, so both clamps are exercised at max_order_qty = 3.
    NoiseConfig c = makeConfig();
    c.size_log_mu = 1.0;
    c.size_log_sigma = 1.0;
    c.max_order_qty = 3;
    NoiseFlow flow(c, Rng(211));
    std::int64_t ones = 0, threes = 0, total = 0;
    for (int i = 0; i < 2'000; ++i) {
        for (const NoiseIntent& in : flow.drawStep()) {
            REQUIRE(in.qty >= 1);
            REQUIRE(in.qty <= 3);
            if (in.qty == 1) ++ones;
            if (in.qty == 3) ++threes;
            ++total;
        }
    }
    CHECK(total > 1'000);
    CHECK(ones > 0);
    CHECK(threes > 0);
}

TEST_CASE("noiseLimitPrice rounds away from the touch", "[noise]") {
    // Buy: floor(reference - offset). Sell: ceil(reference + offset).
    CHECK(noiseLimitPrice(Side::Buy, 3.0, 100.0) == 97);
    CHECK(noiseLimitPrice(Side::Buy, 3.2, 100.0) == 96);  // floor(96.8)
    CHECK(noiseLimitPrice(Side::Buy, 0.5, 100.0) == 99);  // floor(99.5)
    CHECK(noiseLimitPrice(Side::Sell, 3.0, 100.0) == 103);
    CHECK(noiseLimitPrice(Side::Sell, 3.2, 100.0) == 104);  // ceil(103.2)
    CHECK(noiseLimitPrice(Side::Sell, 0.5, 100.0) == 101);  // ceil(100.5)

    // Half-tick reference.
    CHECK(noiseLimitPrice(Side::Buy, 2.0, 100.5) == 98);   // floor(98.5)
    CHECK(noiseLimitPrice(Side::Buy, 2.5, 100.5) == 98);   // 98 exactly
    CHECK(noiseLimitPrice(Side::Sell, 2.0, 100.5) == 103);  // ceil(102.5)
    CHECK(noiseLimitPrice(Side::Sell, 2.5, 100.5) == 103);  // 103 exactly
}

TEST_CASE("noiseLimitPrice with offset 0", "[noise]") {
    // At an integer reference a buy is priced AT the reference, not below it, and a
    // sell likewise; neither is ever on the wrong side of it.
    CHECK(noiseLimitPrice(Side::Buy, 0.0, 100.0) == 100);
    CHECK(noiseLimitPrice(Side::Sell, 0.0, 100.0) == 100);
    // At a half-tick reference it rounds away from the touch.
    CHECK(noiseLimitPrice(Side::Buy, 0.0, 100.5) == 100);
    CHECK(noiseLimitPrice(Side::Sell, 0.0, 100.5) == 101);
}

TEST_CASE("noiseLimitPrice at and beyond the price bounds", "[noise]") {
    static_assert(kMinPriceTicks == 1);
    static_assert(kMaxPriceTicks == 1'000'000'000);
    const double kMax = static_cast<double>(kMaxPriceTicks);

    // Exactly at the bounds: accepted.
    CHECK(noiseLimitPrice(Side::Buy, 0.0, 1.0) == 1);
    CHECK(noiseLimitPrice(Side::Buy, 0.5, 1.5) == 1);
    CHECK(noiseLimitPrice(Side::Buy, 4.0, 5.0) == 1);
    CHECK(noiseLimitPrice(Side::Sell, 0.0, kMax) == kMaxPriceTicks);
    CHECK(noiseLimitPrice(Side::Sell, 0.5, kMax - 0.5) == kMaxPriceTicks);
    CHECK(noiseLimitPrice(Side::Buy, 0.0, kMax + 0.5) == kMaxPriceTicks);  // floor(1e9+0.5)
    CHECK(noiseLimitPrice(Side::Sell, 0.0, 0.3) == 1);                      // ceil(0.3) = 1

    // Just outside: dropped.
    CHECK_FALSE(noiseLimitPrice(Side::Buy, 1e-4, 1.0).has_value());   // floor(0.9999) = 0
    CHECK_FALSE(noiseLimitPrice(Side::Buy, 0.0, 0.99).has_value());   // floor(0.99) = 0
    CHECK_FALSE(noiseLimitPrice(Side::Buy, 5.0, 5.0).has_value());    // 0
    CHECK_FALSE(noiseLimitPrice(Side::Sell, 1e-4, kMax).has_value());  // ceil(1e9+1e-4)
    CHECK_FALSE(noiseLimitPrice(Side::Sell, 0.0, kMax + 0.5).has_value());  // 1e9 + 1
    CHECK_FALSE(noiseLimitPrice(Side::Buy, 0.0, kMax + 1.5).has_value());   // floor = 1e9 + 1

    // A large offset that would go negative, or a huge reference, never reaches an
    // integer conversion.
    CHECK_FALSE(noiseLimitPrice(Side::Buy, 1000.0, 5.0).has_value());
    CHECK_FALSE(noiseLimitPrice(Side::Buy, 1e300, 5.0).has_value());
    CHECK_FALSE(noiseLimitPrice(Side::Sell, 1e300, 5.0).has_value());
    CHECK_FALSE(noiseLimitPrice(Side::Sell, 0.0, 1e300).has_value());
    CHECK_FALSE(noiseLimitPrice(Side::Buy, 0.0, 1e300).has_value());
    CHECK_FALSE(noiseLimitPrice(Side::Sell, 1.0, -5.0).has_value());  // ceil(-4)
    CHECK_FALSE(noiseLimitPrice(Side::Sell, 0.0, 2e9).has_value());
    // ref + offset overflows to infinity in double arithmetic.
    constexpr double kHuge = std::numeric_limits<double>::max();
    CHECK_FALSE(noiseLimitPrice(Side::Sell, kHuge, kHuge).has_value());
}

TEST_CASE("noiseOrderQty clamps to [1, max] and rounds half away from zero", "[noise]") {
    constexpr Qty kMax = 1'000;
    CHECK(noiseOrderQty(0.2, kMax) == 1);
    CHECK(noiseOrderQty(0.0, kMax) == 1);
    CHECK(noiseOrderQty(0.5, kMax) == 1);
    CHECK(noiseOrderQty(1.0, kMax) == 1);
    CHECK(noiseOrderQty(1.4, kMax) == 1);
    CHECK(noiseOrderQty(1.5, kMax) == 2);
    CHECK(noiseOrderQty(2.49, kMax) == 2);
    CHECK(noiseOrderQty(2.5, kMax) == 3);
    CHECK(noiseOrderQty(10.4, kMax) == 10);
    CHECK(noiseOrderQty(999.4, kMax) == 999);
    CHECK(noiseOrderQty(999.5, kMax) == 1'000);
    CHECK(noiseOrderQty(static_cast<double>(kMax), kMax) == kMax);
    CHECK(noiseOrderQty(static_cast<double>(kMax) + 0.4, kMax) == kMax);
    CHECK(noiseOrderQty(static_cast<double>(kMax) + 5.0, kMax) == kMax);
    CHECK(noiseOrderQty(1e300, kMax) == kMax);  // never converts an out-of-range double
    CHECK(noiseOrderQty(std::numeric_limits<double>::max(), kMax) == kMax);
    CHECK(noiseOrderQty(7.0, 1) == 1);  // a cap of 1 makes every size 1
    CHECK(noiseOrderQty(1e300, 1) == 1);
    CHECK(noiseOrderQty(1e300, equilibrium::kMaxOrderQty) == equilibrium::kMaxOrderQty);
}

TEST_CASE("noiseLifetimeSteps is max(1, ceil(raw))", "[noise]") {
    CHECK(noiseLifetimeSteps(0.0) == 1);
    CHECK(noiseLifetimeSteps(0.3) == 1);
    CHECK(noiseLifetimeSteps(1.0) == 1);
    CHECK(noiseLifetimeSteps(1.0001) == 2);
    CHECK(noiseLifetimeSteps(1.9999) == 2);
    CHECK(noiseLifetimeSteps(2.0) == 2);
    CHECK(noiseLifetimeSteps(7.0) == 7);
    CHECK(noiseLifetimeSteps(7.0001) == 8);
    CHECK(noiseLifetimeSteps(123.4) == 124);
    // A huge raw value is clamped before conversion (to a bound far above any run
    // length), never converted out of range.
    CHECK(noiseLifetimeSteps(1e300) >= 1'000'000'000'000);
    CHECK(noiseLifetimeSteps(std::numeric_limits<double>::max()) >= 1'000'000'000'000);
}
