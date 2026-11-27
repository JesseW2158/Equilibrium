#include "equilibrium/dealer/estimators.hpp"

#include <catch2/catch_approx.hpp>
#include <catch2/catch_test_macros.hpp>

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <span>
#include <vector>

#include "equilibrium/agent.hpp"
#include "equilibrium/types.hpp"

// The three Phase 4b estimators (ADR-010 s2, s4). Every expected value is worked out by
// hand in the comments. They work in double ticks and never produce a Price.

using equilibrium::AdverseSelectionEstimator;
using equilibrium::Observation;
using equilibrium::OrderFlowImbalance;
using equilibrium::PublicTrade;
using equilibrium::Qty;
using equilibrium::Side;
using equilibrium::VolatilityEstimator;

namespace {

PublicTrade trade(std::int64_t step, Qty qty, Side aggressor) {
    PublicTrade t;
    t.step = step;
    t.qty = qty;
    t.aggressor = aggressor;
    return t;
}

}  // namespace

TEST_CASE("OrderFlowImbalance is 0 with no trades and with no volume", "[estimators][ofi]") {
    OrderFlowImbalance ofi(5);
    CHECK(ofi.value(1) == 0.0);
    CHECK(ofi.value(100) == 0.0);
    ofi.add(trade(3, 0, Side::Buy));  // a zero-quantity trade adds no volume
    CHECK(ofi.value(4) == 0.0);
}

TEST_CASE("OrderFlowImbalance is the signed share of volume over the last W steps", "[estimators][ofi]") {
    OrderFlowImbalance ofi(3);
    ofi.add(trade(1, 10, Side::Buy));
    ofi.add(trade(2, 4, Side::Sell));
    ofi.add(trade(3, 2, Side::Buy));
    ofi.add(trade(4, 100, Side::Buy));
    // value(4): steps 1..3, buy 12, sell 4, (12 - 4) / 16 = 0.5. The 100 bought in step 4
    // is NOT in it.
    CHECK(ofi.value(4) == Catch::Approx(0.5).epsilon(1e-12));
    // value(3): steps 0..2, buy 10, sell 4, 6 / 14.
    CHECK(ofi.value(3) == Catch::Approx(6.0 / 14.0).epsilon(1e-12));
    // value(2): steps -1..1, buy 10 only, 1.
    CHECK(ofi.value(2) == Catch::Approx(1.0).epsilon(1e-12));
    // value(5): steps 2..4, buy 102, sell 4, 98 / 106.
    CHECK(ofi.value(5) == Catch::Approx(98.0 / 106.0).epsilon(1e-12));
}

TEST_CASE("A trade from step t never enters OFI value(t)", "[estimators][ofi]") {
    OrderFlowImbalance ofi(4);
    ofi.add(trade(7, 50, Side::Sell));
    CHECK(ofi.value(7) == 0.0);
    CHECK(ofi.value(8) == Catch::Approx(-1.0).epsilon(1e-12));
}

TEST_CASE("Steps with no trades count toward the OFI window", "[estimators][ofi]") {
    OrderFlowImbalance ofi(3);
    ofi.add(trade(3, 2, Side::Buy));
    ofi.add(trade(4, 100, Side::Sell));
    // value(6): steps 3..5, buy 2, sell 100, -98 / 102.
    CHECK(ofi.value(6) == Catch::Approx(-98.0 / 102.0).epsilon(1e-12));
    // value(7): steps 4..6 (step 3 has left, 5 and 6 are empty): only the sell, -1.
    CHECK(ofi.value(7) == Catch::Approx(-1.0).epsilon(1e-12));
    // value(8): steps 5..7, empty.
    CHECK(ofi.value(8) == 0.0);
}

TEST_CASE("VolatilityEstimator starts at its prior", "[estimators][vol]") {
    VolatilityEstimator vol(2.5, 100.0);
    CHECK(vol.sigma() == Catch::Approx(2.5).epsilon(1e-12));
}

TEST_CASE("VolatilityEstimator is an EWMA of squared differences", "[estimators][vol]") {
    // half-life 1: lambda = 0.5. prior 2 -> EWMA 4.
    VolatilityEstimator vol(2.0, 1.0);
    vol.update(1.0);  // 0.5 * 4 + 0.5 * 1 = 2.5
    CHECK(vol.sigma() == Catch::Approx(std::sqrt(2.5)).epsilon(1e-12));
    vol.update(-3.0);  // 0.5 * 2.5 + 0.5 * 9 = 5.75 (the sign does not matter)
    CHECK(vol.sigma() == Catch::Approx(std::sqrt(5.75)).epsilon(1e-12));
}

TEST_CASE("VolatilityEstimator: the prior weight halves after one half-life", "[estimators][vol]") {
    // half-life 2: lambda = 2^(-1/2), so two zero differences leave lambda^2 = 1/2 of the
    // prior variance: 0.5 * 4 = 2.
    VolatilityEstimator vol(2.0, 2.0);
    vol.update(0.0);
    vol.update(0.0);
    CHECK(vol.sigma() == Catch::Approx(std::sqrt(2.0)).epsilon(1e-12));
}

TEST_CASE("AdverseSelectionEstimator starts at its prior and a() truncates at 0", "[estimators][as]") {
    AdverseSelectionEstimator pos(10, 0.7, 1000.0);
    CHECK(pos.raw() == 0.7);
    CHECK(pos.a() == 0.7);
    AdverseSelectionEstimator neg(10, -0.4, 1000.0);
    CHECK(neg.raw() == -0.4);
    CHECK(neg.a() == 0.0);
    CHECK_FALSE(neg.burnInMean().has_value());
}

TEST_CASE("AdverseSelectionEstimator: one observation updates the EWMA by the volume weight",
          "[estimators][as]") {
    AdverseSelectionEstimator est(10, 0.0, 10.0);
    est.observe(Observation{1, 4.0, 1.0});  // weight 1 - 0.9 = 0.1: 0 + 0.1 * 4 = 0.4
    CHECK(est.raw() == Catch::Approx(0.4).epsilon(1e-12));
    est.observe(Observation{2, 2.0, 2.0});  // weight 1 - 0.81 = 0.19: 0.4 + 0.19 * 1.6 = 0.704
    CHECK(est.raw() == Catch::Approx(0.704).epsilon(1e-12));
}

TEST_CASE("AdverseSelectionEstimator: a negative prior gives a negative raw and a() of 0",
          "[estimators][as]") {
    AdverseSelectionEstimator est(10, -1.0, 10.0);
    est.observe(Observation{1, -3.0, 1.0});  // -1 + 0.1 * (-3 + 1) = -1.2
    CHECK(est.raw() == Catch::Approx(-1.2).epsilon(1e-12));
    CHECK(est.a() == 0.0);
    // A large positive observation drives raw above 0, where a() equals raw().
    est.observe(Observation{2, 100.0, 1000.0});  // weight 1 - 0.9^1000 = 1: raw -> 100
    CHECK(est.raw() == Catch::Approx(100.0).epsilon(1e-12));
    CHECK(est.a() == est.raw());
}

TEST_CASE("AdverseSelectionEstimator: updates of n1 and n2 shares equal one of n1 + n2",
          "[estimators][as]") {
    AdverseSelectionEstimator split(10, 0.3, 1000.0);
    AdverseSelectionEstimator merged(10, 0.3, 1000.0);
    split.observe(Observation{5, 2.5, 30.0});
    split.observe(Observation{5, 2.5, 70.0});
    merged.observe(Observation{5, 2.5, 100.0});
    CHECK(split.raw() == Catch::Approx(merged.raw()).epsilon(1e-12));
    // And with a different split and a small N, where the weights are large.
    AdverseSelectionEstimator split2(10, -0.2, 7.0);
    AdverseSelectionEstimator merged2(10, -0.2, 7.0);
    split2.observe(Observation{5, -1.5, 3.0});
    split2.observe(Observation{5, -1.5, 4.0});
    split2.observe(Observation{5, -1.5, 9.0});
    merged2.observe(Observation{5, -1.5, 16.0});
    CHECK(split2.raw() == Catch::Approx(merged2.raw()).epsilon(1e-12));
}

TEST_CASE("AdverseSelectionEstimator: the observation from step t is emitted when step t+h is fed",
          "[estimators][as]") {
    // h = 2. Step 1: buy 10, ref 100. Step 2: nothing, ref 101. Step 3: ref 104.
    AdverseSelectionEstimator est(2, 0.0, 1000.0);
    CHECK(est.feedStep(1, 10.0, 0.0, 100.0).empty());
    CHECK(est.feedStep(2, 0.0, 0.0, 101.0).empty());
    // Feeding step 3 = 1 + h resolves step 1: buy, value ref[3] - ref[1] = 4, shares 10.
    const std::span<const Observation> out = est.feedStep(3, 0.0, 0.0, 104.0);
    REQUIRE(out.size() == 1);
    CHECK(out[0].step == 1);
    CHECK(out[0].value == 4.0);
    CHECK(out[0].shares == 10.0);
    // Nothing is left to emit from step 1 afterwards.
    CHECK(est.feedStep(4, 0.0, 0.0, 104.0).empty());
}

TEST_CASE("AdverseSelectionEstimator: signs for buys and sells", "[estimators][as]") {
    // h = 1. Step 1: buy 3 and sell 7, ref 100. Step 2: ref 103.
    // buy: ref[2] - ref[1] = +3 (the price rose after buyers: the passive side lost).
    // sell: ref[1] - ref[2] = -3.
    AdverseSelectionEstimator est(1, 0.0, 1000.0);
    est.feedStep(1, 3.0, 7.0, 100.0);
    const std::span<const Observation> out = est.feedStep(2, 0.0, 0.0, 103.0);
    REQUIRE(out.size() == 2);
    CHECK(out[0].step == 1);
    CHECK(out[0].value == 3.0);
    CHECK(out[0].shares == 3.0);
    CHECK(out[1].step == 1);
    CHECK(out[1].value == -3.0);
    CHECK(out[1].shares == 7.0);
}

TEST_CASE("AdverseSelectionEstimator: a side with no volume emits nothing", "[estimators][as]") {
    AdverseSelectionEstimator est(1, 0.0, 1000.0);
    est.feedStep(1, 0.0, 5.0, 100.0);
    const std::span<const Observation> out = est.feedStep(2, 0.0, 0.0, 98.0);
    REQUIRE(out.size() == 1);
    CHECK(out[0].value == 2.0);  // sell: ref[1] - ref[2] = 100 - 98
    CHECK(out[0].shares == 5.0);
}

TEST_CASE("AdverseSelectionEstimator: feeding drives the EWMA through the same stream",
          "[estimators][as]") {
    AdverseSelectionEstimator est(1, 0.0, 10.0);
    est.feedStep(1, 1.0, 0.0, 100.0);
    est.feedStep(2, 0.0, 0.0, 104.0);  // buy, value 4, shares 1, weight 0.1: 0.4
    CHECK(est.raw() == Catch::Approx(0.4).epsilon(1e-12));
}

TEST_CASE("AdverseSelectionEstimator: the burn-in mean is volume-weighted over steps >= burn_in_from",
          "[estimators][as]") {
    // burn_in_from = 3. Observations at steps 2 (excluded), 3 and 4.
    AdverseSelectionEstimator est(1, 0.0, 1000.0, 3);
    est.observe(Observation{2, 100.0, 50.0});
    CHECK_FALSE(est.burnInMean().has_value());
    est.observe(Observation{3, 2.0, 10.0});
    est.observe(Observation{4, -1.0, 30.0});
    // (2 * 10 - 1 * 30) / 40 = -0.25
    REQUIRE(est.burnInMean().has_value());
    CHECK(*est.burnInMean() == Catch::Approx(-0.25).epsilon(1e-12));
    CHECK(est.burnInShares() == 40.0);
}

TEST_CASE("AdverseSelectionEstimator: the default burn-in is step 501", "[estimators][as]") {
    AdverseSelectionEstimator est(1, 0.0, 1000.0);
    est.observe(Observation{500, 9.0, 10.0});
    CHECK_FALSE(est.burnInMean().has_value());
    est.observe(Observation{501, 3.0, 10.0});
    REQUIRE(est.burnInMean().has_value());
    CHECK(*est.burnInMean() == Catch::Approx(3.0).epsilon(1e-12));
}

TEST_CASE("AdverseSelectionEstimator: the burn-in mean counts only emitted observations",
          "[estimators][as]") {
    // h = 2, burn_in_from = 1, steps 1..4 fed: emitted observations are from steps 1 and 2
    // only (3 and 4 would need ref[5] and ref[6]).
    AdverseSelectionEstimator est(2, 0.0, 1000.0, 1);
    est.feedStep(1, 1.0, 0.0, 10.0);
    est.feedStep(2, 1.0, 0.0, 11.0);
    est.feedStep(3, 1.0, 0.0, 12.0);  // emits step 1: 12 - 10 = 2, shares 1
    est.feedStep(4, 1.0, 0.0, 15.0);  // emits step 2: 15 - 11 = 4, shares 1
    REQUIRE(est.burnInMean().has_value());
    CHECK(*est.burnInMean() == Catch::Approx(3.0).epsilon(1e-12));
    CHECK(est.burnInShares() == 2.0);
}

// --- Contract violations, bounded memory, bad constructor arguments, non-finite input ---

namespace {
const double kNaN = std::numeric_limits<double>::quiet_NaN();
const double kInf = std::numeric_limits<double>::infinity();
}  // namespace

TEST_CASE("OrderFlowImbalance: a trade from an earlier step is a violation and is ignored",
          "[estimators][ofi][contract]") {
    OrderFlowImbalance ofi(5);
    CHECK(ofi.consistent());
    ofi.add(trade(5, 10, Side::Buy));
    ofi.add(trade(5, 10, Side::Buy));  // the same step is fine
    CHECK(ofi.consistent());
    ofi.add(trade(4, 1000, Side::Sell));  // earlier than the previous one
    CHECK_FALSE(ofi.consistent());
    CHECK(ofi.value(6) == Catch::Approx(1.0).epsilon(1e-12));  // the sell was ignored
    ofi.add(trade(6, 5, Side::Buy));  // the flag stays down, later input still works
    CHECK_FALSE(ofi.consistent());
    CHECK(ofi.value(7) == Catch::Approx(1.0).epsilon(1e-12));
}

TEST_CASE("OrderFlowImbalance: a negative quantity is a violation and is ignored",
          "[estimators][ofi][contract]") {
    OrderFlowImbalance ofi(5);
    ofi.add(trade(2, -7, Side::Sell));
    CHECK_FALSE(ofi.consistent());
    CHECK(ofi.value(3) == 0.0);
}

TEST_CASE("OrderFlowImbalance: a window below 1 is flagged and clamped to 1",
          "[estimators][ofi][contract]") {
    OrderFlowImbalance ofi(0);
    CHECK_FALSE(ofi.consistent());
    ofi.add(trade(3, 4, Side::Buy));
    ofi.add(trade(4, 6, Side::Sell));
    CHECK(ofi.value(5) == Catch::Approx(-1.0).epsilon(1e-12));  // window 1: step 4 only
}

TEST_CASE("OrderFlowImbalance keeps at most W+1 steps over a long run",
          "[estimators][ofi][contract]") {
    constexpr std::int64_t kWindow = 10;
    OrderFlowImbalance ofi(kWindow);
    std::size_t max_stored = 0;
    for (std::int64_t step = 1; step <= 100000; ++step) {
        CHECK(ofi.value(step) == (step == 1 ? 0.0 : 1.0));
        ofi.add(trade(step, 3, Side::Buy));
        if (ofi.storedSteps() > max_stored) {
            max_stored = ofi.storedSteps();
        }
    }
    CHECK(max_stored <= static_cast<std::size_t>(kWindow + 1));
    CHECK(ofi.consistent());
}

TEST_CASE("VolatilityEstimator: a non-finite difference is a violation and is ignored",
          "[estimators][vol][contract]") {
    VolatilityEstimator vol(2.0, 1.0);
    CHECK(vol.consistent());
    vol.update(kNaN);
    CHECK_FALSE(vol.consistent());
    CHECK(vol.sigma() == Catch::Approx(2.0).epsilon(1e-12));
    vol.update(kInf);
    vol.update(-kInf);
    CHECK(vol.sigma() == Catch::Approx(2.0).epsilon(1e-12));
    vol.update(1.0);  // later finite input still counts: 0.5 * 4 + 0.5 * 1
    CHECK(vol.sigma() == Catch::Approx(std::sqrt(2.5)).epsilon(1e-12));
}

TEST_CASE("VolatilityEstimator: bad constructor arguments are flagged and made safe",
          "[estimators][vol][contract]") {
    for (const double half_life : {0.0, -3.0, kNaN, kInf}) {
        VolatilityEstimator vol(2.0, half_life);
        CHECK_FALSE(vol.consistent());
        vol.update(1.0);
        CHECK(std::isfinite(vol.sigma()));
    }
    VolatilityEstimator bad_prior(kNaN, 10.0);
    CHECK_FALSE(bad_prior.consistent());
    CHECK(bad_prior.sigma() == 0.0);
    VolatilityEstimator negative_prior(-1.0, 10.0);
    CHECK_FALSE(negative_prior.consistent());
    CHECK(negative_prior.sigma() == 0.0);
}

TEST_CASE("AdverseSelectionEstimator: the first step fed must be 1, then each step last + 1",
          "[estimators][as][contract]") {
    AdverseSelectionEstimator est(1, 0.0, 1000.0);
    CHECK(est.consistent());
    CHECK(est.feedStep(2, 1.0, 0.0, 100.0).empty());  // the first step is not 1
    CHECK_FALSE(est.consistent());
    // The bad input was ignored: step 1 is still the next one expected.
    CHECK(est.feedStep(1, 1.0, 0.0, 100.0).empty());
    CHECK(est.feedStep(3, 0.0, 0.0, 120.0).empty());  // skips step 2: ignored
    CHECK(est.feedStep(1, 0.0, 0.0, 120.0).empty());  // repeats step 1: ignored
    const std::span<const Observation> out = est.feedStep(2, 0.0, 0.0, 103.0);
    REQUIRE(out.size() == 1);
    CHECK(out[0].step == 1);
    CHECK(out[0].value == 3.0);
    CHECK_FALSE(est.consistent());  // the flag never comes back up
}

TEST_CASE("AdverseSelectionEstimator: a correct run stays consistent", "[estimators][as][contract]") {
    AdverseSelectionEstimator est(2, 0.0, 1000.0);
    for (std::int64_t step = 1; step <= 20; ++step) {
        est.feedStep(step, 1.0, 1.0, static_cast<double>(step));
    }
    CHECK(est.consistent());
}

TEST_CASE("AdverseSelectionEstimator: non-finite or negative input is a violation and is ignored",
          "[estimators][as][contract]") {
    AdverseSelectionEstimator est(1, 0.5, 10.0, 1);
    est.feedStep(1, 1.0, 0.0, 100.0);
    CHECK(est.feedStep(2, kNaN, 0.0, 104.0).empty());
    CHECK_FALSE(est.consistent());
    CHECK(est.feedStep(2, 0.0, kInf, 104.0).empty());
    CHECK(est.feedStep(2, -1.0, 0.0, 104.0).empty());
    CHECK(est.feedStep(2, 0.0, 0.0, kNaN).empty());
    CHECK(est.feedStep(2, 0.0, 0.0, -kInf).empty());
    CHECK(est.raw() == 0.5);
    // Step 2 was never accepted, so a valid step 2 is still next and emits step 1.
    const std::span<const Observation> out = est.feedStep(2, 0.0, 0.0, 104.0);
    REQUIRE(out.size() == 1);
    CHECK(out[0].value == 4.0);
    CHECK(std::isfinite(est.raw()));
    est.observe(Observation{3, kNaN, 5.0});
    est.observe(Observation{3, 1.0, kInf});
    est.observe(Observation{3, 1.0, -2.0});
    CHECK(std::isfinite(est.raw()));
    CHECK(est.burnInShares() == 1.0);
}

TEST_CASE("AdverseSelectionEstimator: bad constructor arguments are flagged and made safe",
          "[estimators][as][contract]") {
    AdverseSelectionEstimator zero_h(0, 0.0, 1000.0);
    CHECK_FALSE(zero_h.consistent());
    zero_h.feedStep(1, 1.0, 0.0, 10.0);
    const std::span<const Observation> out = zero_h.feedStep(2, 0.0, 0.0, 12.0);
    REQUIRE(out.size() == 1);  // clamped to h = 1
    CHECK(out[0].value == 2.0);
    for (const double memory : {0.0, 0.5, -4.0, kNaN, kInf}) {
        AdverseSelectionEstimator est(1, 0.0, memory);
        CHECK_FALSE(est.consistent());
        est.observe(Observation{1, 3.0, 2.0});
        CHECK(std::isfinite(est.raw()));
    }
    AdverseSelectionEstimator bad_prior(1, kNaN, 10.0);
    CHECK_FALSE(bad_prior.consistent());
    CHECK(bad_prior.raw() == 0.0);
}

TEST_CASE("AdverseSelectionEstimator keeps at most h+1 pending steps over a long run",
          "[estimators][as][contract]") {
    constexpr std::int64_t kHorizon = 10;
    AdverseSelectionEstimator est(kHorizon, 0.0, 1000.0);
    std::size_t max_pending = 0;
    for (std::int64_t step = 1; step <= 100000; ++step) {
        est.feedStep(step, 1.0, 0.0, static_cast<double>(step));
        if (est.pendingSteps() > max_pending) {
            max_pending = est.pendingSteps();
        }
    }
    CHECK(max_pending <= static_cast<std::size_t>(kHorizon + 1));
    CHECK(est.consistent());
}
