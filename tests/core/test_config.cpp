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
#include "equilibrium/types.hpp"

using equilibrium::Config;
using equilibrium::ConfigError;
using equilibrium::FixedSpreadMakerConfig;
using equilibrium::kMaxOrderQty;
using equilibrium::kMaxSeats;
using equilibrium::kMinOrderQty;
using equilibrium::SeatConfig;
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

// A valid config in which EVERY field is set explicitly to a non-default value.
// The defaults are provisional placeholders (config.hpp, ADR-002), so no test
// below depends on what they are, except "the default config is valid", which is
// a property of whatever they are.
Config baseConfig() {
    Config c;
    c.run.seed = 424'242;
    c.run.steps = 2'000;
    c.market.opening_price_ticks = 25'000;
    c.market.drift_per_step = 0.0005;
    c.market.sigma_quiet = 0.0003;
    c.market.sigma_stressed = 0.0007;
    c.market.p_quiet_to_stressed = 0.02;
    c.market.p_stressed_to_quiet = 0.05;
    c.noise.arrival_rate = 3.0;
    c.noise.p_market = 0.25;
    c.noise.offset_mean_ticks = 6.5;
    c.noise.size_log_mu = 1.5;
    c.noise.size_log_sigma = 0.75;
    c.noise.max_order_qty = 500;
    c.noise.lifetime_mean_steps = 40.0;
    c.seats = {FixedSpreadMakerConfig{5, 25}, FixedSpreadMakerConfig{9, 60}};
    return c;
}

// baseConfig() with the four inputs of the cross-field rules set explicitly.
Config crossFieldConfig(std::int64_t steps, double drift, double sigma_quiet,
                        double sigma_stressed) {
    Config c = baseConfig();
    c.run.steps = steps;
    c.market.drift_per_step = drift;
    c.market.sigma_quiet = sigma_quiet;
    c.market.sigma_stressed = sigma_stressed;
    return c;
}

double above(double x) { return std::nextafter(x, kInf); }
double below(double x) { return std::nextafter(x, -kInf); }

using Setter = std::function<void(Config&, double)>;

// One bounded double field. `prep` makes the rest of the config consistent for
// the cross-field rules when the field is set at a bound (applied to a
// baseConfig(), before the field itself is set).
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
    // A field at its upper bound can trip the cross-field rules (sigma_stressed
    // >= sigma_quiet; the bounded-path rule) unless the run is one step long and
    // sigma_stressed is at least sigma_quiet.
    const auto shortRun = [](Config& c, double) { c.run.steps = 1; };
    const auto quietPrep = [](Config& c, double v) {
        c.run.steps = 1;
        c.market.sigma_stressed = std::max(c.market.sigma_stressed, v);
    };
    const auto stressedPrep = [](Config& c, double v) {
        c.run.steps = 1;
        c.market.sigma_quiet = std::min(c.market.sigma_quiet, v);
    };
    return {
        {"market.drift_per_step", -0.01, 0.01, true, true,
         [](Config& c, double v) { c.market.drift_per_step = v; }, shortRun},
        {"market.sigma_quiet", 0.0, 0.1, false, true,
         [](Config& c, double v) { c.market.sigma_quiet = v; }, quietPrep},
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
    std::function<void(Config&, std::int64_t)> prep;  // as DoubleField::prep
};

std::vector<IntField> intFields() {
    return {
        // steps up to 1'000'000 trips the bounded-path rule unless the volatility
        // and drift are small: 4 * 0.0001 * sqrt(1'000'000) = 0.4 <= ln 10.
        {"run.steps", 1, 1'000'000, [](Config& c, std::int64_t v) { c.run.steps = v; },
         [](Config& c, std::int64_t) {
             c.market.drift_per_step = 0.0;
             c.market.sigma_quiet = 0.0001;
             c.market.sigma_stressed = 0.0001;
         }},
        {"market.opening_price_ticks", 100, 1'000'000,
         [](Config& c, std::int64_t v) { c.market.opening_price_ticks = v; },
         [](Config&, std::int64_t) {}},
        {"noise.max_order_qty", 1, 100'000,
         [](Config& c, std::int64_t v) { c.noise.max_order_qty = v; },
         [](Config&, std::int64_t) {}},
    };
}

struct SeatField {
    std::string key;
    std::int64_t lo;
    std::int64_t hi;
    std::function<void(FixedSpreadMakerConfig&, std::int64_t)> set;
};

std::vector<SeatField> seatFields() {
    return {
        {"half_spread_ticks", 1, 10'000,
         [](FixedSpreadMakerConfig& s, std::int64_t v) { s.half_spread_ticks = v; }},
        {"quote_qty", kMinOrderQty, kMaxOrderQty,
         [](FixedSpreadMakerConfig& s, std::int64_t v) { s.quote_qty = v; }},
    };
}

// Sets one field of the seat at `index` (which must hold a FixedSpreadMakerConfig).
void setSeatField(Config& c, std::size_t index, const SeatField& f, std::int64_t v) {
    auto* seat = std::get_if<FixedSpreadMakerConfig>(&c.seats.at(index));
    REQUIRE(seat != nullptr);
    f.set(*seat, v);
}

}  // namespace

TEST_CASE("the default config is valid", "[config]") {
    CHECK(validate(Config{}).empty());
}

TEST_CASE("any seed is allowed", "[config]") {
    Config c = baseConfig();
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
            Config c = baseConfig();
            f.prep(c, v);
            f.set(c, v);
            CHECK(validate(c).empty());
        }
    }
}

TEST_CASE("double fields: values just outside each bound fail with that path", "[config]") {
    for (const auto& f : doubleFields()) {
        const double outside_lo = f.lo_inclusive ? below(f.lo) : f.lo;
        const double outside_hi = f.hi_inclusive ? above(f.hi) : f.hi;
        for (const double v : {outside_lo, outside_hi}) {
            INFO("field " << f.path << " value " << v);
            Config c = baseConfig();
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
            Config c = baseConfig();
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
            Config c = baseConfig();
            f.prep(c, v);
            f.set(c, v);
            CHECK(validate(c).empty());
        }
        for (const std::int64_t v : {f.lo - 1, f.hi + 1, std::int64_t{-5},
                                     std::numeric_limits<std::int64_t>::min(),
                                     std::numeric_limits<std::int64_t>::max()}) {
            if (v >= f.lo && v <= f.hi) {
                continue;
            }
            INFO("field " << f.path << " value " << v);
            Config c = baseConfig();
            f.set(c, v);
            const auto errors = validate(c);
            CHECK(countAt(errors, f.path) == 1);
            CHECK(errors.size() == 1);
        }
    }
}

TEST_CASE("an error message names the bad value and the allowed range", "[config]") {
    Config c = baseConfig();
    c.run.steps = -5;
    const auto errors = validate(c);
    REQUIRE(errors.size() == 1);
    CHECK(errors[0].field == "run.steps");
    CHECK(errors[0].message.find("-5") != std::string::npos);
    CHECK(errors[0].message.find("1000000") != std::string::npos);

    Config d = baseConfig();
    d.noise.p_market = 1.5;
    const auto derrors = validate(d);
    REQUIRE(derrors.size() == 1);
    CHECK(derrors[0].field == "noise.p_market");
    CHECK(derrors[0].message.find("1.5") != std::string::npos);
}

TEST_CASE("cross-field: sigma_stressed must be at least sigma_quiet", "[config]") {
    // Every input of both rules is set here; 4 * 0.002 * sqrt(100) = 0.08 <= ln 10.
    Config c = crossFieldConfig(100, 0.0, 0.002, 0.001);
    auto errors = validate(c);
    REQUIRE(errors.size() == 1);
    CHECK(errors[0].field == "market.sigma_stressed");

    c.market.sigma_stressed = 0.002;  // equal is allowed
    CHECK(validate(c).empty());
}

TEST_CASE("cross-field: a four-sigma path stays within a factor of ten", "[config]") {
    // 4 * 0.001 * sqrt(steps) <= ln(10) holds up to steps ~ 331'370.
    Config c = crossFieldConfig(331'000, 0.0, 0.001, 0.001);
    CHECK(validate(c).empty());

    c.run.steps = 332'000;
    auto errors = validate(c);
    REQUIRE(errors.size() == 1);
    CHECK(errors[0].field == "market.sigma_stressed");

    // The drift term counts too: 4 * 0.0002 * sqrt(n) + 0.01 * n <= ln(10).
    Config d = crossFieldConfig(220, -0.01, 0.0002, 0.0002);  // |drift| is used
    CHECK(validate(d).empty());
    d.run.steps = 230;
    errors = validate(d);
    REQUIRE(errors.size() == 1);
    CHECK(errors[0].field == "market.sigma_stressed");

    // A positive drift of the same size gives the same answer.
    Config e = crossFieldConfig(230, 0.01, 0.0002, 0.0002);
    CHECK(validate(e).size() == 1);
}

TEST_CASE("several bad fields are all reported in declaration order, cross-field last",
          "[config]") {
    Config c = baseConfig();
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
    // steps = 1'000'000 is valid on its own; with sigma_stressed = 0.001 it trips
    // the bounded-path rule (4 * 0.001 * 1000 = 4 > ln 10).
    Config c = crossFieldConfig(1'000'000, 0.0, 0.001, 0.001);
    c.noise.lifetime_mean_steps = 0.5;
    const std::vector<std::string> expected = {
        "noise.lifetime_mean_steps",
        "market.sigma_stressed",
    };
    CHECK(fieldsOf(validate(c)) == expected);

    // sigma_stressed below sigma_quiet, and 4 * 0.01 * sqrt(10'000) = 4 > ln 10.
    Config d = crossFieldConfig(10'000, 0.0, 0.05, 0.01);
    d.noise.size_log_sigma = 3.0;
    const auto errors = validate(d);
    REQUIRE(errors.size() == 3);
    CHECK(errors[0].field == "noise.size_log_sigma");
    CHECK(errors[1].field == "market.sigma_stressed");
    CHECK(errors[2].field == "market.sigma_stressed");
}

TEST_CASE("cross-field rules are skipped when an input they use is itself invalid", "[config]") {
    Config c = baseConfig();
    c.market.sigma_stressed = kNaN;
    CHECK(validate(c).size() == 1);

    Config d = baseConfig();
    d.run.steps = -5;  // sqrt of a negative would be NaN
    CHECK(validate(d).size() == 1);

    // An invalid sigma_quiet likewise: only its own range error is reported.
    Config e = crossFieldConfig(100, 0.0, 0.5, 0.001);
    const auto errors = validate(e);
    REQUIRE(errors.size() == 1);
    CHECK(errors[0].field == "market.sigma_quiet");
}

TEST_CASE("seats: no seats, and a valid seat, are accepted", "[config]") {
    Config c = baseConfig();
    c.seats.clear();
    CHECK(validate(c).empty());
    c.seats.push_back(FixedSpreadMakerConfig{1, kMinOrderQty});
    CHECK(validate(c).empty());
}

TEST_CASE("seat fields: bounds are inclusive and errors carry the seat's path", "[config]") {
    for (const auto& f : seatFields()) {
        for (const std::size_t index : {std::size_t{0}, std::size_t{1}}) {
            const std::string path = "seats[" + std::to_string(index) + "]." + f.key;
            for (const std::int64_t v : {f.lo, f.hi}) {
                INFO("field " << path << " value " << v);
                Config c = baseConfig();
                setSeatField(c, index, f, v);
                CHECK(validate(c).empty());
            }
            for (const std::int64_t v : {f.lo - 1, f.hi + 1, std::int64_t{-5}, std::int64_t{0},
                                         std::numeric_limits<std::int64_t>::min(),
                                         std::numeric_limits<std::int64_t>::max()}) {
                if (v >= f.lo && v <= f.hi) {
                    continue;
                }
                INFO("field " << path << " value " << v);
                Config c = baseConfig();
                setSeatField(c, index, f, v);
                const auto errors = validate(c);
                REQUIRE(errors.size() == 1);
                CHECK(errors[0].field == path);
                CHECK(errors[0].message.find(std::to_string(v)) != std::string::npos);
            }
        }
    }
}

TEST_CASE("seat errors use the seat's own index", "[config]") {
    Config c = baseConfig();
    c.seats.assign(4, FixedSpreadMakerConfig{3, 30});
    std::get<FixedSpreadMakerConfig>(c.seats[2]).quote_qty = kMaxOrderQty + 1;
    const std::vector<std::string> expected = {"seats[2].quote_qty"};
    CHECK(fieldsOf(validate(c)) == expected);
}

TEST_CASE("seats: kMaxSeats is allowed, one more is an error at \"seats\"", "[config]") {
    Config c = baseConfig();
    c.seats.assign(kMaxSeats, FixedSpreadMakerConfig{3, 30});
    CHECK(validate(c).empty());

    c.seats.push_back(FixedSpreadMakerConfig{3, 30});
    const auto errors = validate(c);
    REQUIRE(errors.size() == 1);
    CHECK(errors[0].field == "seats");
    CHECK(errors[0].message.find(std::to_string(kMaxSeats)) != std::string::npos);
    CHECK(errors[0].message.find(std::to_string(kMaxSeats + 1)) != std::string::npos);
}

TEST_CASE("seats: the count error comes before the errors of the seats themselves", "[config]") {
    Config c = baseConfig();
    c.seats.assign(kMaxSeats + 1, FixedSpreadMakerConfig{3, 30});
    std::get<FixedSpreadMakerConfig>(c.seats[kMaxSeats]).half_spread_ticks = 0;
    const std::vector<std::string> expected = {
        "seats",
        "seats[" + std::to_string(kMaxSeats) + "].half_spread_ticks",
    };
    CHECK(fieldsOf(validate(c)) == expected);
}

TEST_CASE("seat errors come after noise errors and before cross-field errors", "[config]") {
    // sigma_stressed below sigma_quiet, and 4 * 0.01 * sqrt(10'000) = 4 > ln 10:
    // two cross-field errors, both last.
    Config c = crossFieldConfig(10'000, 0.0, 0.05, 0.01);
    c.noise.size_log_sigma = 3.0;
    c.seats = {FixedSpreadMakerConfig{3, 30}, FixedSpreadMakerConfig{0, 0},
               FixedSpreadMakerConfig{3, -1}};
    const std::vector<std::string> expected = {
        "noise.size_log_sigma",
        "seats[1].half_spread_ticks",
        "seats[1].quote_qty",
        "seats[2].quote_qty",
        "market.sigma_stressed",
        "market.sigma_stressed",
    };
    CHECK(fieldsOf(validate(c)) == expected);
}
