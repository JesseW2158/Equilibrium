#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <functional>
#include <limits>
#include <string>
#include <vector>

#include "equilibrium/config.hpp"
#include "equilibrium/rng.hpp"

using equilibrium::Config;
using equilibrium::ConfigError;
using equilibrium::validate;

namespace {

int countAt(const std::vector<ConfigError>& errors, const std::string& path) {
    return static_cast<int>(std::count_if(
        errors.begin(), errors.end(), [&](const ConfigError& e) { return e.field == path; }));
}

std::vector<std::string> fieldsOf(const std::vector<ConfigError>& errors) {
    std::vector<std::string> fields;
    for (const auto& e : errors) {
        fields.push_back(e.field);
    }
    return fields;
}

constexpr double kInf = std::numeric_limits<double>::infinity();
constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();

double above(double x) { return std::nextafter(x, kInf); }
double below(double x) { return std::nextafter(x, -kInf); }

using Setter = std::function<void(Config&, double)>;

// One bounded double field. `prep` makes the rest of the config consistent for
// the cross-field rules when the field is set at a bound.
struct DoubleField {
    std::string path;
    double lo;
    double hi;
    bool lo_inclusive;
    bool hi_inclusive;
    Setter set;
    std::function<void(Config&, double)> prep;
};

void noPrep(Config&, double) {}

std::vector<DoubleField> doubleFields() {
    using equilibrium::Rng;
    // sigma_stressed at its bounds also trips the cross-field rules unless the
    // quiet sigma matches and the run is short.
    const auto stressedPrep = [](Config& c, double v) {
        c.market.sigma_quiet = v;
        c.run.steps = 1;
    };
    return {
        {"market.drift_per_step", -0.01, 0.01, true, true,
         [](Config& c, double v) { c.market.drift_per_step = v; }, noPrep},
        {"market.sigma_quiet", 0.0, 0.1, false, true,
         [](Config& c, double v) { c.market.sigma_quiet = v; }, noPrep},
        {"market.sigma_stressed", 0.0, 0.1, false, true,
         [](Config& c, double v) { c.market.sigma_stressed = v; }, stressedPrep},
        {"market.p_quiet_to_stressed", 0.0, 1.0, true, true,
         [](Config& c, double v) { c.market.p_quiet_to_stressed = v; }, noPrep},
        {"market.p_stressed_to_quiet", 0.0, 1.0, true, true,
         [](Config& c, double v) { c.market.p_stressed_to_quiet = v; }, noPrep},
        {"noise.arrival_rate", 0.0, Rng::kMaxPoissonLambda, true, true,
         [](Config& c, double v) { c.noise.arrival_rate = v; }, noPrep},
        {"noise.p_market", 0.0, 1.0, true, true,
         [](Config& c, double v) { c.noise.p_market = v; }, noPrep},
        {"noise.offset_mean_ticks", 0.0, 1000.0, false, true,
         [](Config& c, double v) { c.noise.offset_mean_ticks = v; }, noPrep},
        {"noise.size_log_mu", -10.0, 7.0, true, true,
         [](Config& c, double v) { c.noise.size_log_mu = v; }, noPrep},
        {"noise.size_log_sigma", 0.0, 2.0, true, true,
         [](Config& c, double v) { c.noise.size_log_sigma = v; }, noPrep},
        {"noise.lifetime_mean_steps", 1.0, 1'000'000.0, true, true,
         [](Config& c, double v) { c.noise.lifetime_mean_steps = v; }, noPrep},
    };
}

struct IntField {
    std::string path;
    std::int64_t lo;
    std::int64_t hi;
    std::function<void(Config&, std::int64_t)> set;
};

std::vector<IntField> intFields() {
    return {
        {"run.steps", 1, 1'000'000, [](Config& c, std::int64_t v) { c.run.steps = v; }},
        {"market.opening_price_ticks", 100, 1'000'000,
         [](Config& c, std::int64_t v) { c.market.opening_price_ticks = v; }},
        {"noise.max_order_qty", 1, 100'000,
         [](Config& c, std::int64_t v) { c.noise.max_order_qty = v; }},
    };
}

}  // namespace

TEST_CASE("the default config is valid", "[config]") {
    CHECK(validate(Config{}).empty());
}

TEST_CASE("any seed is allowed", "[config]") {
    Config c;
    for (const std::uint64_t seed : {std::uint64_t{0}, std::uint64_t{1},
                                     std::numeric_limits<std::uint64_t>::max()}) {
        c.run.seed = seed;
        CHECK(validate(c).empty());
    }
}

TEST_CASE("double fields: values just inside each bound pass", "[config]") {
    for (const auto& f : doubleFields()) {
        const double inside_lo = f.lo_inclusive ? f.lo : above(f.lo);
        const double inside_hi = f.hi_inclusive ? f.hi : below(f.hi);
        for (const double v : {inside_lo, inside_hi}) {
            INFO("field " << f.path << " value " << v);
            Config c;
            f.prep(c, v);
            f.set(c, v);
            CHECK(countAt(validate(c), f.path) == 0);
        }
    }
}

TEST_CASE("double fields: values just outside each bound fail with that path", "[config]") {
    for (const auto& f : doubleFields()) {
        const double outside_lo = f.lo_inclusive ? below(f.lo) : f.lo;
        const double outside_hi = f.hi_inclusive ? above(f.hi) : f.hi;
        for (const double v : {outside_lo, outside_hi}) {
            INFO("field " << f.path << " value " << v);
            Config c;
            f.set(c, v);
            const auto errors = validate(c);
            CHECK(countAt(errors, f.path) == 1);
            CHECK(errors.size() == 1);
        }
    }
}

TEST_CASE("double fields: NaN and infinity are rejected", "[config]") {
    for (const auto& f : doubleFields()) {
        for (const double v : {kNaN, kInf, -kInf}) {
            INFO("field " << f.path << " value " << v);
            Config c;
            f.set(c, v);
            const auto errors = validate(c);
            CHECK(countAt(errors, f.path) == 1);
            CHECK(errors.size() == 1);
        }
    }
}

TEST_CASE("integer fields: bounds are inclusive", "[config]") {
    for (const auto& f : intFields()) {
        for (const std::int64_t v : {f.lo, f.hi}) {
            INFO("field " << f.path << " value " << v);
            Config c;
            f.set(c, v);
            CHECK(countAt(validate(c), f.path) == 0);
        }
        for (const std::int64_t v : {f.lo - 1, f.hi + 1, std::int64_t{-5},
                                     std::numeric_limits<std::int64_t>::min(),
                                     std::numeric_limits<std::int64_t>::max()}) {
            if (v >= f.lo && v <= f.hi) {
                continue;
            }
            INFO("field " << f.path << " value " << v);
            Config c;
            f.set(c, v);
            const auto errors = validate(c);
            CHECK(countAt(errors, f.path) == 1);
            CHECK(errors.size() == 1);
        }
    }
}

TEST_CASE("an error message names the bad value and the allowed range", "[config]") {
    Config c;
    c.run.steps = -5;
    const auto errors = validate(c);
    REQUIRE(errors.size() == 1);
    CHECK(errors[0].field == "run.steps");
    CHECK(errors[0].message.find("-5") != std::string::npos);
    CHECK(errors[0].message.find("1000000") != std::string::npos);

    Config d;
    d.noise.p_market = 1.5;
    const auto derrors = validate(d);
    REQUIRE(derrors.size() == 1);
    CHECK(derrors[0].field == "noise.p_market");
    CHECK(derrors[0].message.find("1.5") != std::string::npos);
}

TEST_CASE("cross-field: sigma_stressed must be at least sigma_quiet", "[config]") {
    Config c;
    c.market.sigma_quiet = 0.002;
    c.market.sigma_stressed = 0.001;
    auto errors = validate(c);
    REQUIRE(errors.size() == 1);
    CHECK(errors[0].field == "market.sigma_stressed");

    c.market.sigma_stressed = 0.002;  // equal is allowed
    CHECK(validate(c).empty());
}

TEST_CASE("cross-field: a four-sigma path stays within a factor of ten", "[config]") {
    // 4 * 0.001 * sqrt(steps) <= ln(10) holds up to steps ~ 331'370.
    Config c;
    c.market.sigma_quiet = 0.001;
    c.market.sigma_stressed = 0.001;
    c.run.steps = 331'000;
    CHECK(validate(c).empty());

    c.run.steps = 332'000;
    auto errors = validate(c);
    REQUIRE(errors.size() == 1);
    CHECK(errors[0].field == "market.sigma_stressed");

    // The drift term counts too: 4 * 0.0002 * sqrt(n) + 0.01 * n <= ln(10).
    Config d;
    d.market.sigma_quiet = 0.0002;
    d.market.sigma_stressed = 0.0002;
    d.market.drift_per_step = -0.01;  // absolute value is used
    d.run.steps = 220;
    CHECK(validate(d).empty());
    d.run.steps = 230;
    errors = validate(d);
    REQUIRE(errors.size() == 1);
    CHECK(errors[0].field == "market.sigma_stressed");
}

TEST_CASE("several bad fields are all reported in declaration order, cross-field last",
          "[config]") {
    Config c;
    c.run.steps = 0;
    c.market.opening_price_ticks = 5;
    c.market.drift_per_step = 0.5;
    c.market.p_quiet_to_stressed = 2.0;
    c.noise.arrival_rate = -1.0;
    c.noise.max_order_qty = 0;
    c.noise.lifetime_mean_steps = 0.0;
    const std::vector<std::string> expected = {
        "run.steps",
        "market.opening_price_ticks",
        "market.drift_per_step",
        "market.p_quiet_to_stressed",
        "noise.arrival_rate",
        "noise.max_order_qty",
        "noise.lifetime_mean_steps",
    };
    CHECK(fieldsOf(validate(c)) == expected);
}

TEST_CASE("cross-field errors come after field errors", "[config]") {
    Config c;
    c.run.steps = 1'000'000;  // valid on its own; trips the bounded-path rule
    c.noise.lifetime_mean_steps = 0.5;
    const std::vector<std::string> expected = {
        "noise.lifetime_mean_steps",
        "market.sigma_stressed",
    };
    CHECK(fieldsOf(validate(c)) == expected);

    Config d;
    d.market.sigma_quiet = 0.05;
    d.market.sigma_stressed = 0.01;  // below sigma_quiet; and 4*0.01*100 > ln 10
    d.noise.size_log_sigma = 3.0;
    const auto errors = validate(d);
    REQUIRE(errors.size() == 3);
    CHECK(errors[0].field == "noise.size_log_sigma");
    CHECK(errors[1].field == "market.sigma_stressed");
    CHECK(errors[2].field == "market.sigma_stressed");
}

TEST_CASE("cross-field rules are skipped when an input they use is itself invalid", "[config]") {
    Config c;
    c.market.sigma_stressed = kNaN;
    CHECK(validate(c).size() == 1);

    Config d;
    d.run.steps = -5;  // sqrt of a negative would be NaN
    CHECK(validate(d).size() == 1);
}
