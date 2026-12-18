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
using equilibrium::InformedTraderConfig;
using equilibrium::InstitutionalTraderConfig;
using equilibrium::kMaxLagSteps;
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

// ---- Phase 3 seats: informed and institutional traders -----------------------------

namespace {

// Every field set explicitly; no test depends on the defaults.
InformedTraderConfig informed(double entry, double exit, std::int64_t cap, std::int64_t qty,
                              std::int64_t lag) {
    InformedTraderConfig c;
    c.entry_threshold_ticks = entry;
    c.exit_threshold_ticks = exit;
    c.inventory_cap = cap;
    c.order_qty = qty;
    c.lag_steps = lag;
    return c;
}

InstitutionalTraderConfig institutional(std::int64_t parent, std::int64_t duration,
                                        std::int64_t slices, std::int64_t gap, double offset) {
    InstitutionalTraderConfig c;
    c.parent_qty = parent;
    c.duration_steps = duration;
    c.slices = slices;
    c.gap_steps = gap;
    c.limit_offset_ticks = offset;
    return c;
}

// baseConfig() with a maker in seat 0, an informed seat in seat 1 and an institutional
// seat in seat 2, all valid; the run (2000 steps) is long enough for the lag.
Config traderConfig() {
    Config c = baseConfig();
    c.seats = {FixedSpreadMakerConfig{5, 25}, informed(4.0, 1.0, 300, 15, 7),
               institutional(600, 120, 12, 300, 1.5)};
    REQUIRE(validate(c).empty());
    return c;
}

InformedTraderConfig& informedAt(Config& c, std::size_t i) {
    return std::get<InformedTraderConfig>(c.seats.at(i));
}

InstitutionalTraderConfig& institutionalAt(Config& c, std::size_t i) {
    return std::get<InstitutionalTraderConfig>(c.seats.at(i));
}

}  // namespace

TEST_CASE("trader seats: valid informed and institutional seats are accepted", "[config]") {
    CHECK(validate(traderConfig()).empty());
}

TEST_CASE("informed seat: entry_threshold_ticks is above 0 and at most 10000",
          "[config]") {
    for (const double v : {above(0.0), 1.0, 10'000.0}) {
        INFO("value " << v);
        Config c = traderConfig();
        informedAt(c, 1).entry_threshold_ticks = v;
        informedAt(c, 1).exit_threshold_ticks = 0.0;  // keep exit < entry
        CHECK(validate(c).empty());
    }
    for (const double v : {0.0, below(0.0), above(10'000.0), kNaN, kInf, -kInf}) {
        INFO("value " << v);
        Config c = traderConfig();
        informedAt(c, 1).entry_threshold_ticks = v;
        informedAt(c, 1).exit_threshold_ticks = 0.0;
        const auto errors = validate(c);
        REQUIRE(errors.size() == 1);
        CHECK(errors[0].field == "seats[1].entry_threshold_ticks");
    }
}

TEST_CASE("informed seat: exit_threshold_ticks is 0 to 10000, NaN and infinity rejected",
          "[config]") {
    for (const double v : {0.0, above(0.0), 3.5}) {
        INFO("value " << v);
        Config c = traderConfig();
        informedAt(c, 1).exit_threshold_ticks = v;
        CHECK(validate(c).empty());
    }
    for (const double v : {below(0.0), -1.0, above(10'000.0), kNaN, kInf, -kInf}) {
        INFO("value " << v);
        Config c = traderConfig();
        informedAt(c, 1).exit_threshold_ticks = v;
        const auto errors = validate(c);
        REQUIRE(errors.size() == 1);  // its own range error only, never also exit >= entry
        CHECK(errors[0].field == "seats[1].exit_threshold_ticks");
    }
}

TEST_CASE("informed seat: integer fields, bounds are inclusive", "[config]") {
    struct F {
        const char* key;
        std::int64_t lo;
        std::int64_t hi;
        std::function<void(InformedTraderConfig&, std::int64_t)> set;
    };
    const std::vector<F> fields = {
        {"inventory_cap", 1, 1'000'000,
         [](InformedTraderConfig& s, std::int64_t v) { s.inventory_cap = v; }},
        {"order_qty", kMinOrderQty, kMaxOrderQty,
         [](InformedTraderConfig& s, std::int64_t v) { s.order_qty = v; }},
        {"lag_steps", 0, kMaxLagSteps,
         [](InformedTraderConfig& s, std::int64_t v) { s.lag_steps = v; }},
    };
    for (const auto& f : fields) {
        const std::string path = std::string("seats[1].") + f.key;
        for (const std::int64_t v : {f.lo, f.hi}) {
            INFO("field " << path << " value " << v);
            // lag_steps = kMaxLagSteps needs a run at least that long (and a tame path).
            Config c = crossFieldConfig(10'000, 0.0, 0.0001, 0.0001);
            c.seats = {FixedSpreadMakerConfig{5, 25}, informed(4.0, 1.0, 300, 15, 7)};
            f.set(informedAt(c, 1), v);
            CHECK(validate(c).empty());
        }
        for (const std::int64_t v : {f.lo - 1, f.hi + 1, std::int64_t{-5},
                                     std::numeric_limits<std::int64_t>::min(),
                                     std::numeric_limits<std::int64_t>::max()}) {
            if (v >= f.lo && v <= f.hi) {
                continue;
            }
            INFO("field " << path << " value " << v);
            Config c = traderConfig();
            f.set(informedAt(c, 1), v);
            const auto errors = validate(c);
            REQUIRE(errors.size() == 1);
            CHECK(errors[0].field == path);
            CHECK(errors[0].message.find(std::to_string(v)) != std::string::npos);
        }
    }
}

TEST_CASE("informed seat: max_participation is in (0, 1], NaN and infinity rejected",
          "[config]") {
    for (const double v : {above(0.0), 0.25, 0.5, below(1.0), 1.0}) {
        INFO("value " << v);
        Config c = traderConfig();
        informedAt(c, 1).max_participation = v;
        CHECK(validate(c).empty());
    }
    for (const double v : {0.0, below(0.0), -0.5, above(1.0), 2.0, kNaN, kInf, -kInf}) {
        INFO("value " << v);
        Config c = traderConfig();
        informedAt(c, 1).max_participation = v;
        const auto errors = validate(c);
        REQUIRE(errors.size() == 1);
        CHECK(errors[0].field == "seats[1].max_participation");
    }
}

TEST_CASE("informed seat: exit must be below entry, reported at exit_threshold_ticks",
          "[config]") {
    Config c = traderConfig();
    informedAt(c, 1).entry_threshold_ticks = 4.0;
    informedAt(c, 1).exit_threshold_ticks = below(4.0);
    CHECK(validate(c).empty());

    for (const double exit : {4.0, above(4.0), 5.0}) {
        INFO("exit " << exit);
        informedAt(c, 1).exit_threshold_ticks = exit;
        const auto errors = validate(c);
        REQUIRE(errors.size() == 1);
        CHECK(errors[0].field == "seats[1].exit_threshold_ticks");
    }

    // exit = 0 is allowed ("never unwind by threshold").
    informedAt(c, 1).exit_threshold_ticks = 0.0;
    CHECK(validate(c).empty());
}

TEST_CASE("informed seat: a bad entry is reported once, not again as exit >= entry",
          "[config]") {
    for (const double entry : {kNaN, -2.0}) {
        Config c = traderConfig();
        informedAt(c, 1).entry_threshold_ticks = entry;
        informedAt(c, 1).exit_threshold_ticks = 1.0;
        const auto errors = validate(c);
        REQUIRE(errors.size() == 1);
        CHECK(errors[0].field == "seats[1].entry_threshold_ticks");
    }
}

TEST_CASE("informed seat: lag_steps may not exceed run.steps", "[config]") {
    Config c = traderConfig();  // run.steps = 2000
    informedAt(c, 1).lag_steps = 2'000;
    CHECK(validate(c).empty());
    informedAt(c, 1).lag_steps = 2'001;
    auto errors = validate(c);
    REQUIRE(errors.size() == 1);
    CHECK(errors[0].field == "seats[1].lag_steps");
    CHECK(errors[0].message.find("2001") != std::string::npos);
    CHECK(errors[0].message.find("2000") != std::string::npos);

    // An invalid run.steps is reported once, at its own path.
    c = traderConfig();
    c.run.steps = 0;
    errors = validate(c);
    REQUIRE(errors.size() == 1);
    CHECK(errors[0].field == "run.steps");

    // So is an invalid lag.
    c = traderConfig();
    informedAt(c, 1).lag_steps = -1;
    errors = validate(c);
    REQUIRE(errors.size() == 1);
    CHECK(errors[0].field == "seats[1].lag_steps");
}

TEST_CASE("institutional seat: limit_offset_ticks in [0, 1000]", "[config]") {
    for (const double v : {0.0, 0.25, 1000.0}) {
        INFO("value " << v);
        Config c = traderConfig();
        institutionalAt(c, 2).limit_offset_ticks = v;
        CHECK(validate(c).empty());
    }
    for (const double v : {below(0.0), above(1000.0), kNaN, kInf, -kInf}) {
        INFO("value " << v);
        Config c = traderConfig();
        institutionalAt(c, 2).limit_offset_ticks = v;
        const auto errors = validate(c);
        REQUIRE(errors.size() == 1);
        CHECK(errors[0].field == "seats[2].limit_offset_ticks");
    }
}

TEST_CASE("institutional seat: integer fields, bounds are inclusive", "[config]") {
    struct F {
        const char* key;
        std::int64_t lo;
        std::int64_t hi;
        std::function<void(InstitutionalTraderConfig&, std::int64_t)> set;
        std::function<void(InstitutionalTraderConfig&)> prep;
    };
    // duration_steps at its bounds needs slices to stay a divisor of it: slices = 1.
    const std::vector<F> fields = {
        {"parent_qty", kMinOrderQty, kMaxOrderQty,
         [](InstitutionalTraderConfig& s, std::int64_t v) { s.parent_qty = v; },
         [](InstitutionalTraderConfig&) {}},
        {"duration_steps", 1, 100'000,
         [](InstitutionalTraderConfig& s, std::int64_t v) { s.duration_steps = v; },
         [](InstitutionalTraderConfig& s) { s.slices = 1; }},
        {"gap_steps", 0, 1'000'000,
         [](InstitutionalTraderConfig& s, std::int64_t v) { s.gap_steps = v; },
         [](InstitutionalTraderConfig&) {}},
    };
    for (const auto& f : fields) {
        const std::string path = std::string("seats[2].") + f.key;
        for (const std::int64_t v : {f.lo, f.hi}) {
            INFO("field " << path << " value " << v);
            Config c = traderConfig();
            f.prep(institutionalAt(c, 2));
            f.set(institutionalAt(c, 2), v);
            CHECK(validate(c).empty());
        }
        for (const std::int64_t v : {f.lo - 1, f.hi + 1, std::int64_t{-5},
                                     std::numeric_limits<std::int64_t>::min(),
                                     std::numeric_limits<std::int64_t>::max()}) {
            if (v >= f.lo && v <= f.hi) {
                continue;
            }
            INFO("field " << path << " value " << v);
            Config c = traderConfig();
            f.prep(institutionalAt(c, 2));  // slices = 1 never errors on its own
            f.set(institutionalAt(c, 2), v);
            const auto errors = validate(c);
            REQUIRE(errors.size() == 1);
            CHECK(errors[0].field == path);
            CHECK(errors[0].message.find(std::to_string(v)) != std::string::npos);
        }
    }
}

TEST_CASE("institutional seat: slices in [1, duration_steps] and a divisor of it", "[config]") {
    Config c = traderConfig();  // duration 120
    for (const std::int64_t slices : {std::int64_t{1}, std::int64_t{12}, std::int64_t{120}}) {
        institutionalAt(c, 2).slices = slices;
        CHECK(validate(c).empty());
    }
    for (const std::int64_t slices : {std::int64_t{0}, std::int64_t{-3}, std::int64_t{121}}) {
        institutionalAt(c, 2).slices = slices;
        const auto errors = validate(c);
        REQUIRE(errors.size() == 1);
        CHECK(errors[0].field == "seats[2].slices");
    }
    // In range but not a divisor: the cross-field rule, at slices.
    institutionalAt(c, 2).slices = 7;
    const auto errors = validate(c);
    REQUIRE(errors.size() == 1);
    CHECK(errors[0].field == "seats[2].slices");
    CHECK(errors[0].message.find("120") != std::string::npos);

    // A bad duration is reported once at its own path, and the divisibility rule does
    // not run on it.
    Config d = traderConfig();
    institutionalAt(d, 2).duration_steps = 0;
    institutionalAt(d, 2).slices = 1;
    const auto derrors = validate(d);
    REQUIRE(derrors.size() == 1);
    CHECK(derrors[0].field == "seats[2].duration_steps");
}

TEST_CASE("trader seats: cross-field rules sit between the sigma and the path rule",
          "[config]") {
    // sigma_stressed below sigma_quiet and a path far beyond ln(10): two market errors.
    Config c = crossFieldConfig(10'000, 0.0, 0.05, 0.01);
    c.noise.size_log_sigma = 3.0;
    c.seats = {informed(4.0, 4.0, 300, 15, 7), institutional(600, 120, 7, 300, 1.5),
               informed(4.0, 1.0, 0, 15, 7)};
    const std::vector<std::string> expected = {
        "noise.size_log_sigma",
        "seats[2].inventory_cap",
        "market.sigma_stressed",        // sigma_stressed < sigma_quiet
        "seats[0].exit_threshold_ticks",
        "seats[1].slices",
        "market.sigma_stressed",        // bounded path
    };
    CHECK(fieldsOf(validate(c)) == expected);
}

TEST_CASE("trader seat errors use the seat's own index among mixed seats", "[config]") {
    Config c = traderConfig();
    c.seats.push_back(informed(4.0, 1.0, 300, 15, 7));
    c.seats.push_back(institutional(600, 120, 12, 300, 1.5));
    informedAt(c, 3).order_qty = 0;
    institutionalAt(c, 4).parent_qty = kMaxOrderQty + 1;
    const std::vector<std::string> expected = {"seats[3].order_qty", "seats[4].parent_qty"};
    CHECK(fieldsOf(validate(c)) == expected);
}

// ---- Phase 4b seat: the competitive dealer (ADR-010 s7) -----------------------------

namespace {

using equilibrium::CompetitiveDealerConfig;
using equilibrium::Placement;

// Every field set explicitly to a non-default value; no test depends on the defaults.
CompetitiveDealerConfig dealer() {
    CompetitiveDealerConfig c;
    c.quote_qty = 12;
    c.placement = Placement::Behind;
    c.skew_multiplier = 4.0;
    c.floor_multiplier = 2.0;
    c.gamma = 0.25;
    c.beta_ticks = -1.5;
    c.horizon_steps = 8;
    c.ofi_window_steps = 6;
    c.sigma_prior_ticks = 1.5;
    c.sigma_half_life_steps = 50.0;
    c.a_prior_ticks = 0.75;
    c.a_volume_memory_shares = 500.0;
    c.default_markup_ticks = 2.0;
    c.inventory_limit_shares = 800;
    return c;
}

// baseConfig() with a maker in seat 0 and a dealer in seat 1.
Config dealerSeatConfig() {
    Config c = baseConfig();
    c.seats = {FixedSpreadMakerConfig{5, 25}, dealer()};
    REQUIRE(validate(c).empty());
    return c;
}

CompetitiveDealerConfig& dealerAt(Config& c, std::size_t i) {
    return std::get<CompetitiveDealerConfig>(c.seats.at(i));
}

struct DealerDoubleField {
    std::string key;
    double lo;
    double hi;
    bool lo_inclusive;
    bool hi_inclusive;
    std::function<void(CompetitiveDealerConfig&, double)> set;
};

std::vector<DealerDoubleField> dealerDoubleFields() {
    return {
        {"skew_multiplier", 0.0, 100.0, true, true,
         [](CompetitiveDealerConfig& s, double v) { s.skew_multiplier = v; }},
        {"floor_multiplier", 0.0, 100.0, true, true,
         [](CompetitiveDealerConfig& s, double v) { s.floor_multiplier = v; }},
        {"gamma", 0.0, 1e6, true, true, [](CompetitiveDealerConfig& s, double v) { s.gamma = v; }},
        {"beta_ticks", -1e4, 1e4, true, true,
         [](CompetitiveDealerConfig& s, double v) { s.beta_ticks = v; }},
        {"sigma_prior_ticks", 0.0, 1e4, false, true,
         [](CompetitiveDealerConfig& s, double v) { s.sigma_prior_ticks = v; }},
        {"sigma_half_life_steps", 1.0, 1e6, true, true,
         [](CompetitiveDealerConfig& s, double v) { s.sigma_half_life_steps = v; }},
        {"a_prior_ticks", -1e4, 1e4, true, true,
         [](CompetitiveDealerConfig& s, double v) { s.a_prior_ticks = v; }},
        {"a_volume_memory_shares", 1.0, 1e9, true, true,
         [](CompetitiveDealerConfig& s, double v) { s.a_volume_memory_shares = v; }},
        {"default_markup_ticks", 0.0, 1e4, true, true,
         [](CompetitiveDealerConfig& s, double v) { s.default_markup_ticks = v; }},
    };
}

}  // namespace

TEST_CASE("dealer seat: the default dealer, and an explicit one, are valid", "[config]") {
    Config c = baseConfig();
    c.seats = {CompetitiveDealerConfig{}};
    CHECK(validate(c).empty());
    CHECK(validate(dealerSeatConfig()).empty());
}

TEST_CASE("dealer seat: double fields, bounds and the seat's path", "[config]") {
    for (const auto& f : dealerDoubleFields()) {
        const std::string path = "seats[1]." + f.key;
        const double inside_lo = f.lo_inclusive ? f.lo : above(f.lo);
        const double inside_hi = f.hi_inclusive ? f.hi : below(f.hi);
        for (const double v : {inside_lo, inside_hi}) {
            INFO("field " << path << " value " << v);
            Config c = dealerSeatConfig();
            f.set(dealerAt(c, 1), v);
            CHECK(validate(c).empty());
        }
        const double outside_lo = f.lo_inclusive ? below(f.lo) : f.lo;
        const double outside_hi = f.hi_inclusive ? above(f.hi) : f.hi;
        for (const double v : {outside_lo, outside_hi, kNaN, kInf, -kInf}) {
            INFO("field " << path << " value " << v);
            Config c = dealerSeatConfig();
            f.set(dealerAt(c, 1), v);
            const auto errors = validate(c);
            REQUIRE(errors.size() == 1);
            CHECK(errors[0].field == path);
        }
    }
}

TEST_CASE("dealer seat: integer fields, bounds are inclusive", "[config]") {
    struct IntCase {
        std::string key;
        std::int64_t lo;
        std::int64_t hi;
        std::function<void(CompetitiveDealerConfig&, std::int64_t)> set;
    };
    const std::vector<IntCase> cases = {
        {"quote_qty", kMinOrderQty, kMaxOrderQty,
         [](CompetitiveDealerConfig& s, std::int64_t v) { s.quote_qty = v; }},
        {"horizon_steps", 1, kMaxLagSteps,
         [](CompetitiveDealerConfig& s, std::int64_t v) { s.horizon_steps = v; }},
        {"ofi_window_steps", 1, kMaxLagSteps,
         [](CompetitiveDealerConfig& s, std::int64_t v) { s.ofi_window_steps = v; }},
        {"inventory_limit_shares", 1, 1'000'000'000,
         [](CompetitiveDealerConfig& s, std::int64_t v) { s.inventory_limit_shares = v; }},
    };
    for (const auto& f : cases) {
        const std::string path = "seats[1]." + f.key;
        for (const std::int64_t v : {f.lo, f.hi}) {
            INFO("field " << path << " value " << v);
            Config c = dealerSeatConfig();
            f.set(dealerAt(c, 1), v);
            CHECK(validate(c).empty());
        }
        for (const std::int64_t v : {f.lo - 1, f.hi + 1, std::int64_t{-5},
                                     std::numeric_limits<std::int64_t>::min(),
                                     std::numeric_limits<std::int64_t>::max()}) {
            INFO("field " << path << " value " << v);
            Config c = dealerSeatConfig();
            f.set(dealerAt(c, 1), v);
            const auto errors = validate(c);
            REQUIRE(errors.size() == 1);
            CHECK(errors[0].field == path);
        }
    }
}

TEST_CASE("dealer seat: a placement outside the enum is an error at its path", "[config]") {
    Config c = dealerSeatConfig();
    dealerAt(c, 1).placement = static_cast<Placement>(7);
    const auto errors = validate(c);
    REQUIRE(errors.size() == 1);
    CHECK(errors[0].field == "seats[1].placement");
    for (const Placement p : {Placement::Improve, Placement::Join, Placement::Behind}) {
        dealerAt(c, 1).placement = p;
        CHECK(validate(c).empty());
    }
}

TEST_CASE("dealer seat: errors use the seat's own index and keep declaration order",
          "[config]") {
    Config c = baseConfig();
    c.seats = {dealer(), FixedSpreadMakerConfig{5, 25}, dealer()};
    dealerAt(c, 2).inventory_limit_shares = 0;
    dealerAt(c, 2).quote_qty = 0;
    dealerAt(c, 0).gamma = -1.0;
    const std::vector<std::string> expected = {"seats[0].gamma", "seats[2].quote_qty",
                                               "seats[2].inventory_limit_shares"};
    CHECK(fieldsOf(validate(c)) == expected);
}
