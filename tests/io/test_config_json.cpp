#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <sstream>
#include <string>
#include <utility>
#include <variant>
#include <vector>

#include "equilibrium_io/config_json.hpp"

using equilibrium::Config;
using equilibrium::ConfigError;
using equilibrium::FixedSpreadMakerConfig;
using equilibrium::io::ConfigParseResult;
using equilibrium::io::parseConfig;
using equilibrium::io::toJson;

namespace {

bool hasError(const ConfigParseResult& r, const std::string& field) {
    return std::any_of(r.errors.begin(), r.errors.end(),
                       [&](const ConfigError& e) { return e.field == field; });
}

std::string readFixture(const std::string& name) {
    const std::filesystem::path path =
        std::filesystem::path(EQUILIBRIUM_TEST_FIXTURES_DIR) / "configs" / name;
    std::ifstream in(path, std::ios::binary);
    REQUIRE(in.good());
    std::stringstream buffer;
    buffer << in.rdbuf();
    std::string text = buffer.str();
    // A checkout with autocrlf may have turned the fixture's LF into CRLF.
    text.erase(std::remove(text.begin(), text.end(), '\r'), text.end());
    return text;
}

// A valid config in which EVERY field is set to a non-default value. The defaults
// are provisional placeholders (config.hpp, ADR-002) and no test may pin them, so
// goldens are built from this instead. It must match canonical_example.json.
Config exampleConfig() {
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
    c.seats = {FixedSpreadMakerConfig{7, 33}, FixedSpreadMakerConfig{13, 47}};
    return c;
}

std::vector<std::string> fieldsOf(const ConfigParseResult& r) {
    std::vector<std::string> fields;
    for (const auto& e : r.errors) {
        fields.push_back(e.field);
    }
    return fields;
}

std::string trimEnd(std::string s) {
    while (!s.empty() && (s.back() == '\n' || s.back() == '\r' || s.back() == ' ')) {
        s.pop_back();
    }
    return s;
}

}  // namespace

TEST_CASE("an empty object gives the default config", "[config_json]") {
    const auto r = parseConfig("{}");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    CHECK(*r.config == Config{});
}

TEST_CASE("a partial document changes only the fields it names", "[config_json]") {
    // The document also names the inputs of the cross-field rules, so that it is
    // valid whatever the (provisional) defaults of the other fields are.
    const auto r = parseConfig(R"({
        "run": {"steps": 5000},
        "market": {"drift_per_step": 0.0, "sigma_quiet": 0.0001, "sigma_stressed": 0.0002},
        "noise": {"p_market": 0.5}
    })");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    Config expected;
    expected.run.steps = 5000;
    expected.market.drift_per_step = 0.0;
    expected.market.sigma_quiet = 0.0001;
    expected.market.sigma_stressed = 0.0002;
    expected.noise.p_market = 0.5;
    CHECK(*r.config == expected);
}

TEST_CASE("every field can be set", "[config_json]") {
    const auto r = parseConfig(R"({
        "run": {"seed": 99, "steps": 123},
        "market": {"opening_price_ticks": 5000, "drift_per_step": 0.001,
                   "sigma_quiet": 0.0003, "sigma_stressed": 0.0004,
                   "p_quiet_to_stressed": 0.5, "p_stressed_to_quiet": 0.25},
        "noise": {"arrival_rate": 1.5, "p_market": 0.1, "offset_mean_ticks": 2.5,
                  "size_log_mu": 1.0, "size_log_sigma": 0.25, "max_order_qty": 77,
                  "lifetime_mean_steps": 9.5}
    })");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    Config e;
    e.run.seed = 99;
    e.run.steps = 123;
    e.market.opening_price_ticks = 5000;
    e.market.drift_per_step = 0.001;
    e.market.sigma_quiet = 0.0003;
    e.market.sigma_stressed = 0.0004;
    e.market.p_quiet_to_stressed = 0.5;
    e.market.p_stressed_to_quiet = 0.25;
    e.noise.arrival_rate = 1.5;
    e.noise.p_market = 0.1;
    e.noise.offset_mean_ticks = 2.5;
    e.noise.size_log_mu = 1.0;
    e.noise.size_log_sigma = 0.25;
    e.noise.max_order_qty = 77;
    e.noise.lifetime_mean_steps = 9.5;
    CHECK(*r.config == e);
}

TEST_CASE("an unknown section is an error naming it", "[config_json]") {
    const auto r = parseConfig(R"({"agents": {}})");
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].field == "agents");
}

TEST_CASE("an unknown key is an error naming its dotted path", "[config_json]") {
    const auto r = parseConfig(R"({"noise": {"arrival_rte": 2.0}})");
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].field == "noise.arrival_rte");
}

TEST_CASE("a string where a number is expected is a type error", "[config_json]") {
    const auto r = parseConfig(R"({"market": {"sigma_quiet": "0.1"}})");
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].field == "market.sigma_quiet");
}

TEST_CASE("booleans and null are type errors for numeric fields", "[config_json]") {
    const auto r = parseConfig(R"({"run": {"steps": true, "seed": null}})");
    CHECK_FALSE(r.config.has_value());
    CHECK(hasError(r, "run.steps"));
    CHECK(hasError(r, "run.seed"));
}

TEST_CASE("a floating-point literal for an integer field is a type error", "[config_json]") {
    const auto r = parseConfig(R"({"run": {"steps": 2.0}})");
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].field == "run.steps");

    const auto q = parseConfig(R"({"noise": {"max_order_qty": 1e3}})");
    CHECK_FALSE(q.config.has_value());
    CHECK(hasError(q, "noise.max_order_qty"));
}

TEST_CASE("an integer literal is accepted for a double field", "[config_json]") {
    const auto r = parseConfig(R"({"noise": {"arrival_rate": 2}})");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    CHECK(r.config->noise.arrival_rate == 2.0);
}

TEST_CASE("the seed accepts the full unsigned 64-bit range", "[config_json]") {
    const auto r = parseConfig(R"({"run": {"seed": 18446744073709551615}})");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    CHECK(r.config->run.seed == 18446744073709551615ULL);
}

TEST_CASE("a negative seed is a type error", "[config_json]") {
    const auto r = parseConfig(R"({"run": {"seed": -1}})");
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].field == "run.seed");
}

TEST_CASE("a seed too large for 64 bits is a type error", "[config_json]") {
    const auto r = parseConfig(R"({"run": {"seed": 18446744073709551616}})");
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].field == "run.seed");
}

TEST_CASE("a signed integer too large for int64 is a type error", "[config_json]") {
    const auto r = parseConfig(R"({"run": {"steps": 9223372036854775808}})");
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].field == "run.steps");
}

TEST_CASE("the int64 extremes parse and then fail the range check", "[config_json]") {
    const auto hi = parseConfig(R"({"run": {"steps": 9223372036854775807}})");
    CHECK_FALSE(hi.config.has_value());
    REQUIRE(hi.errors.size() == 1);
    CHECK(hi.errors[0].field == "run.steps");

    const auto lo = parseConfig(R"({"run": {"steps": -9223372036854775808}})");
    CHECK_FALSE(lo.config.has_value());
    REQUIRE(lo.errors.size() == 1);
    CHECK(lo.errors[0].field == "run.steps");
}

TEST_CASE("a negative step count is a range error from validate", "[config_json]") {
    const auto r = parseConfig(R"({"run": {"steps": -5}})");
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].field == "run.steps");
    CHECK(r.errors[0].message.find("-5") != std::string::npos);
}

TEST_CASE("a section that is not an object is an error", "[config_json]") {
    const auto r = parseConfig(R"({"run": 5, "market": [], "noise": "x"})");
    CHECK_FALSE(r.config.has_value());
    CHECK(r.errors.size() == 3);
    CHECK(hasError(r, "run"));
    CHECK(hasError(r, "market"));
    CHECK(hasError(r, "noise"));
}

TEST_CASE("a root that is not an object is an error", "[config_json]") {
    for (const char* text : {"[]", "[1, 2]", "5", "\"x\"", "null", "true"}) {
        INFO(text);
        const auto r = parseConfig(text);
        CHECK_FALSE(r.config.has_value());
        REQUIRE(r.errors.size() == 1);
        CHECK(r.errors[0].field.empty());
    }
}

TEST_CASE("malformed JSON is an error and does not throw", "[config_json]") {
    for (const char* text : {"", "{", "{\"run\": }", "{\"run\": {\"steps\": 1,}}", "nonsense",
                             "{} trailing"}) {
        INFO(text);
        const auto r = parseConfig(text);
        CHECK_FALSE(r.config.has_value());
        REQUIRE(r.errors.size() == 1);
        CHECK(r.errors[0].field.empty());
        CHECK_FALSE(r.errors[0].message.empty());
    }
}

TEST_CASE("several type and key problems are all reported", "[config_json]") {
    const auto r = parseConfig(R"({
        "run": {"seed": -1, "steps": 2.0, "colour": 1},
        "market": {"sigma_quiet": "a"},
        "bogus": {}
    })");
    CHECK_FALSE(r.config.has_value());
    CHECK(r.errors.size() == 5);
    CHECK(hasError(r, "run.seed"));
    CHECK(hasError(r, "run.steps"));
    CHECK(hasError(r, "run.colour"));
    CHECK(hasError(r, "market.sigma_quiet"));
    CHECK(hasError(r, "bogus"));
}

TEST_CASE("validate errors are appended when there are no type errors", "[config_json]") {
    const auto r = parseConfig(R"({
        "run": {"steps": 0},
        "market": {"p_quiet_to_stressed": 2},
        "noise": {"max_order_qty": 0}
    })");
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 3);
    CHECK(r.errors[0].field == "run.steps");
    CHECK(r.errors[1].field == "market.p_quiet_to_stressed");
    CHECK(r.errors[2].field == "noise.max_order_qty");
}

TEST_CASE("validate does not run when there are type errors", "[config_json]") {
    // steps = 0 would be a range error, but the type error elsewhere comes first.
    const auto r = parseConfig(R"({"run": {"steps": 0}, "noise": {"p_market": "x"}})");
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].field == "noise.p_market");
}

TEST_CASE("an unknown key and an out-of-range value report only the unknown key",
          "[config_json]") {
    // Structural errors come first: validate() runs only on a structurally clean
    // document, so steps = 0 (a range error) is not reported alongside the typo.
    const auto r = parseConfig(R"({"run": {"steps": 0}, "noise": {"arrival_rte": 2.0}})");
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].field == "noise.arrival_rte");
    CHECK(r.errors[0].message == "unknown key");

    // The same with an unknown section.
    const auto q = parseConfig(R"({"run": {"steps": 0}, "agents": {}})");
    CHECK_FALSE(q.config.has_value());
    REQUIRE(q.errors.size() == 1);
    CHECK(q.errors[0].field == "agents");
}

TEST_CASE("a number too large for a double is malformed JSON, not an exception",
          "[config_json]") {
    for (const char* text : {R"({"noise": {"arrival_rate": 1e999}})",
                             R"({"market": {"drift_per_step": -1e999}})"}) {
        INFO(text);
        ConfigParseResult r;
        REQUIRE_NOTHROW(r = parseConfig(text));
        CHECK_FALSE(r.config.has_value());
        REQUIRE(r.errors.size() == 1);
        CHECK(r.errors[0].field.empty());
        CHECK(r.errors[0].message == "malformed JSON");
    }
}

TEST_CASE("the cross-field rules apply to parsed documents", "[config_json]") {
    // steps is set too: 4 * 0.01 * sqrt(100) = 0.4 <= ln 10, so only the ordering
    // rule can fire.
    const auto r = parseConfig(R"({
        "run": {"steps": 100},
        "market": {"drift_per_step": 0.0, "sigma_quiet": 0.01, "sigma_stressed": 0.005}
    })");
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].field == "market.sigma_stressed");
}

TEST_CASE("config is engaged if and only if there are no errors", "[config_json]") {
    for (const char* text :
         {"{}", R"({"run": {"steps": 10}})", R"({"run": {"steps": 0}})", "[", R"({"x": 1})"}) {
        INFO(text);
        const auto r = parseConfig(text);
        CHECK(r.config.has_value() == r.errors.empty());
    }
}

TEST_CASE("duplicate keys: the last one wins", "[config_json]") {
    const auto r = parseConfig(R"({"run": {"steps": 10, "steps": 20}})");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    CHECK(r.config->run.steps == 20);
}

TEST_CASE("round trip: the default config", "[config_json]") {
    const Config c;
    const auto r = parseConfig(toJson(c));
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    CHECK(*r.config == c);
}

TEST_CASE("round trip: awkward but valid doubles", "[config_json]") {
    Config c;
    c.run.seed = 18446744073709551615ULL;
    c.run.steps = 10;
    c.market.opening_price_ticks = 123'457;
    c.market.drift_per_step = 1.0 / 300.0;
    c.market.sigma_quiet = 1e-300;
    c.market.sigma_stressed = 0.0002;
    c.market.p_quiet_to_stressed = 0.1;
    c.market.p_stressed_to_quiet = 1.0 / 3.0;
    c.noise.arrival_rate = 0.1;
    c.noise.p_market = 0.0002;
    c.noise.offset_mean_ticks = 1e-300;
    c.noise.size_log_mu = -1.0 / 3.0;
    c.noise.size_log_sigma = 2.0 / 3.0;
    c.noise.max_order_qty = 99'999;
    c.noise.lifetime_mean_steps = 1e6 / 3.0;
    REQUIRE(equilibrium::validate(c).empty());
    const auto r = parseConfig(toJson(c));
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    CHECK(*r.config == c);
}

TEST_CASE("round trip: zero, one and three seats", "[config_json]") {
    const std::vector<std::vector<equilibrium::SeatConfig>> cases = {
        {},
        {FixedSpreadMakerConfig{3, 12}},
        {FixedSpreadMakerConfig{1, 1}, FixedSpreadMakerConfig{10'000, 100'000},
         FixedSpreadMakerConfig{6, 77}},
    };
    for (const auto& seats : cases) {
        INFO("seats: " << seats.size());
        Config c = exampleConfig();
        c.seats = seats;
        REQUIRE(equilibrium::validate(c).empty());
        const auto r = parseConfig(toJson(c));
        CHECK(r.errors.empty());
        REQUIRE(r.config.has_value());
        CHECK(*r.config == c);
        CHECK(r.config->seats.size() == seats.size());
    }
}

TEST_CASE("toJson of an explicit config matches the golden fixture", "[config_json]") {
    // Every field is set to a non-default value, so this shows the section and key
    // order and the number formatting without pinning any default.
    CHECK(trimEnd(toJson(exampleConfig())) == trimEnd(readFixture("canonical_example.json")));
}

TEST_CASE("the golden fixture parses back to the explicit config", "[config_json]") {
    const auto r = parseConfig(readFixture("canonical_example.json"));
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    CHECK(*r.config == exampleConfig());
}

TEST_CASE("toJson is idempotent through parseConfig", "[config_json]") {
    const std::string once = toJson(exampleConfig());
    const auto r = parseConfig(once);
    REQUIRE(r.config.has_value());
    CHECK(toJson(*r.config) == once);
}

TEST_CASE("fixture files parse as expected", "[config_json]") {
    const auto valid = parseConfig(readFixture("valid_partial.json"));
    CHECK(valid.errors.empty());
    REQUIRE(valid.config.has_value());
    CHECK(valid.config->run.seed == 7);
    CHECK(valid.config->run.steps == 500);
    CHECK(valid.config->noise.arrival_rate == 3.0);
    // The fixture names the inputs of the cross-field rules so that it is valid
    // whatever the provisional defaults are; noise.p_market is left unset.
    CHECK(valid.config->market.sigma_stressed == 0.0004);
    CHECK(valid.config->noise.p_market == Config{}.noise.p_market);

    const auto invalid = parseConfig(readFixture("invalid_range.json"));
    CHECK_FALSE(invalid.config.has_value());
    REQUIRE(invalid.errors.size() == 1);
    CHECK(invalid.errors[0].field == "run.steps");
}

TEST_CASE("seats: one seat parses", "[config_json]") {
    const auto r = parseConfig(
        R"({"seats": [{"type": "fixed_spread_maker", "half_spread_ticks": 3, "quote_qty": 20}]})");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    Config expected;
    expected.seats = {FixedSpreadMakerConfig{3, 20}};
    CHECK(*r.config == expected);
}

TEST_CASE("seats: several seats parse in document order", "[config_json]") {
    const auto r = parseConfig(R"({"seats": [
        {"type": "fixed_spread_maker", "half_spread_ticks": 3, "quote_qty": 20},
        {"quote_qty": 5, "half_spread_ticks": 8, "type": "fixed_spread_maker"},
        {"type": "fixed_spread_maker", "half_spread_ticks": 4, "quote_qty": 9}
    ]})");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    Config expected;
    expected.seats = {FixedSpreadMakerConfig{3, 20}, FixedSpreadMakerConfig{8, 5},
                      FixedSpreadMakerConfig{4, 9}};
    CHECK(*r.config == expected);
}

TEST_CASE("seats: a missing key in a seat keeps its default", "[config_json]") {
    const auto r = parseConfig(R"({"seats": [
        {"type": "fixed_spread_maker", "half_spread_ticks": 11},
        {"type": "fixed_spread_maker", "quote_qty": 12},
        {"type": "fixed_spread_maker"}
    ]})");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    const FixedSpreadMakerConfig defaults;
    Config expected;
    expected.seats = {FixedSpreadMakerConfig{11, defaults.quote_qty},
                      FixedSpreadMakerConfig{defaults.half_spread_ticks, 12}, defaults};
    CHECK(*r.config == expected);
}

TEST_CASE("seats: an empty array, and a missing key, give no seats", "[config_json]") {
    const auto r = parseConfig(R"({"seats": []})");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    CHECK(r.config->seats.empty());

    const auto q = parseConfig("{}");
    REQUIRE(q.config.has_value());
    CHECK(q.config->seats.empty());
}

TEST_CASE("seats is a known top-level name", "[config_json]") {
    const auto r = parseConfig(R"({"seats": [], "agents": {}})");
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].field == "agents");
    CHECK(r.errors[0].message == "unknown section");
}

TEST_CASE("seats: a value that is not an array is an error at seats", "[config_json]") {
    for (const char* text : {R"({"seats": {}})", R"({"seats": 5})", R"({"seats": "x"})",
                             R"({"seats": null})", R"({"seats": true})"}) {
        INFO(text);
        const auto r = parseConfig(text);
        CHECK_FALSE(r.config.has_value());
        REQUIRE(r.errors.size() == 1);
        CHECK(r.errors[0].field == "seats");
        CHECK(r.errors[0].message.rfind("expected an array, got ", 0) == 0);
    }
    const auto r = parseConfig(R"({"seats": {}})");
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].message == "expected an array, got an object");
}

TEST_CASE("seats: an element that is not an object is an error at seats[i]", "[config_json]") {
    const auto r = parseConfig(R"({"seats": [
        {"type": "fixed_spread_maker"}, 5, "x", [], null
    ]})");
    CHECK_FALSE(r.config.has_value());
    const std::vector<std::string> expected = {"seats[1]", "seats[2]", "seats[3]", "seats[4]"};
    CHECK(fieldsOf(r) == expected);
    CHECK(r.errors[0].message == "expected an object, got an integer");
}

TEST_CASE("seats: a missing type is an error at seats[i].type", "[config_json]") {
    const auto r = parseConfig(R"({"seats": [
        {"type": "fixed_spread_maker"}, {"half_spread_ticks": 3}, {}
    ]})");
    CHECK_FALSE(r.config.has_value());
    const std::vector<std::string> expected = {"seats[1].type", "seats[2].type"};
    CHECK(fieldsOf(r) == expected);
}

TEST_CASE("seats: an unknown type is an error that names the known types", "[config_json]") {
    const auto r = parseConfig(R"({"seats": [{"type": "market_maker_9000"}]})");
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].field == "seats[0].type");
    CHECK(r.errors[0].message.find("market_maker_9000") != std::string::npos);
    CHECK(r.errors[0].message.find("fixed_spread_maker") != std::string::npos);

    // Names are exact: no case folding, no whitespace trimming.
    for (const char* text : {R"({"seats": [{"type": "Fixed_Spread_Maker"}]})",
                             R"({"seats": [{"type": " fixed_spread_maker"}]})",
                             R"({"seats": [{"type": ""}]})"}) {
        INFO(text);
        const auto q = parseConfig(text);
        REQUIRE(q.errors.size() == 1);
        CHECK(q.errors[0].field == "seats[0].type");
    }
}

TEST_CASE("seats: a type that is not a string is an error at seats[i].type", "[config_json]") {
    for (const char* text : {R"({"seats": [{"type": 5}]})", R"({"seats": [{"type": null}]})",
                             R"({"seats": [{"type": ["fixed_spread_maker"]}]})",
                             R"({"seats": [{"type": true}]})"}) {
        INFO(text);
        const auto r = parseConfig(text);
        CHECK_FALSE(r.config.has_value());
        REQUIRE(r.errors.size() == 1);
        CHECK(r.errors[0].field == "seats[0].type");
        CHECK(r.errors[0].message.rfind("expected a string, got ", 0) == 0);
    }
}

TEST_CASE("seats: an unknown key in a seat is an error at seats[i].<key>", "[config_json]") {
    const auto r = parseConfig(R"({"seats": [
        {"type": "fixed_spread_maker"},
        {"type": "fixed_spread_maker", "half_spread": 3}
    ]})");
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].field == "seats[1].half_spread");
    CHECK(r.errors[0].message == "unknown key");
}

TEST_CASE("seats: a wrong value type in a seat is an error at seats[i].<key>", "[config_json]") {
    const auto r = parseConfig(R"({"seats": [
        {"type": "fixed_spread_maker", "half_spread_ticks": 2.5},
        {"type": "fixed_spread_maker", "quote_qty": "10", "half_spread_ticks": 2},
        {"type": "fixed_spread_maker", "half_spread_ticks": 2.0, "quote_qty": null}
    ]})");
    CHECK_FALSE(r.config.has_value());
    const std::vector<std::string> expected = {"seats[0].half_spread_ticks", "seats[1].quote_qty",
                                               "seats[2].half_spread_ticks", "seats[2].quote_qty"};
    CHECK(fieldsOf(r) == expected);
    CHECK(r.errors[0].message == "expected an integer, got a floating-point number");
}

TEST_CASE("seats: errors of all seats are reported, after the sections", "[config_json]") {
    const auto r = parseConfig(R"({
        "seats": [{"type": "x"}, {"type": "fixed_spread_maker", "quote_qty": "a"}, 7],
        "bogus": 1,
        "noise": {"p_market": "x"}
    })");
    CHECK_FALSE(r.config.has_value());
    const std::vector<std::string> expected = {"noise.p_market", "seats[0].type",
                                               "seats[1].quote_qty", "seats[2]", "bogus"};
    CHECK(fieldsOf(r) == expected);
}

TEST_CASE("seats: range errors come from validate with the seat's path", "[config_json]") {
    const auto r = parseConfig(R"({
        "run": {"steps": 0},
        "seats": [
            {"type": "fixed_spread_maker", "half_spread_ticks": 0, "quote_qty": 100001},
            {"type": "fixed_spread_maker"}
        ]
    })");
    CHECK_FALSE(r.config.has_value());
    const std::vector<std::string> expected = {"run.steps", "seats[0].half_spread_ticks",
                                               "seats[0].quote_qty"};
    CHECK(fieldsOf(r) == expected);
}

TEST_CASE("seats: a structural error in a seat stops validate from running", "[config_json]") {
    const auto r = parseConfig(R"({
        "run": {"steps": 0},
        "seats": [{"type": "fixed_spread_maker", "half_spread_ticks": 0}, {"colour": 1}]
    })");
    CHECK_FALSE(r.config.has_value());
    const std::vector<std::string> expected = {"seats[1].type"};
    CHECK(fieldsOf(r) == expected);
}

TEST_CASE("seats: more than kMaxSeats seats is a validate error at seats", "[config_json]") {
    std::string text = R"({"seats": [)";
    for (std::size_t i = 0; i <= equilibrium::kMaxSeats; ++i) {
        text += (i == 0 ? "" : ",");
        text += R"({"type": "fixed_spread_maker"})";
    }
    text += "]}";
    const auto r = parseConfig(text);
    CHECK_FALSE(r.config.has_value());
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].field == "seats");
}

TEST_CASE("toJson always writes seats, after noise", "[config_json]") {
    const std::string empty = toJson(Config{});
    CHECK(empty.find("\"seats\": []") != std::string::npos);
    CHECK(empty.find("\"noise\"") < empty.find("\"seats\""));

    const std::string full = toJson(exampleConfig());
    CHECK(full.find("\"noise\"") < full.find("\"seats\""));
    // Each seat names its type first.
    const auto type_pos = full.find("\"type\": \"fixed_spread_maker\"");
    REQUIRE(type_pos != std::string::npos);
    CHECK(type_pos < full.find("\"half_spread_ticks\""));
}

// ---- Phase 3 seats: informed_trader and institutional_trader -----------------------

TEST_CASE("seats: an informed_trader parses, every key", "[config_json]") {
    const auto r = parseConfig(R"({"seats": [{"type": "informed_trader",
        "entry_threshold_ticks": 4.5, "exit_threshold_ticks": 1.25, "inventory_cap": 321,
        "order_qty": 17, "lag_steps": 9, "max_participation": 0.375}]})");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    REQUIRE(r.config->seats.size() == 1);
    const auto* seat = std::get_if<equilibrium::InformedTraderConfig>(&r.config->seats[0]);
    REQUIRE(seat != nullptr);
    CHECK(seat->entry_threshold_ticks == 4.5);
    CHECK(seat->exit_threshold_ticks == 1.25);
    CHECK(seat->inventory_cap == 321);
    CHECK(seat->order_qty == 17);
    CHECK(seat->lag_steps == 9);
    CHECK(seat->max_participation == 0.375);
}

TEST_CASE("seats: an informed_trader without max_participation reads 1.0, and toJson writes it",
          "[config_json]") {
    const auto r = parseConfig(R"({"seats": [{"type": "informed_trader", "order_qty": 5}]})");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    const auto* seat = std::get_if<equilibrium::InformedTraderConfig>(&r.config->seats.at(0));
    REQUIRE(seat != nullptr);
    CHECK(seat->max_participation == 1.0);
    const std::string text = toJson(*r.config);
    CHECK(text.find("\"max_participation\": 1.0") != std::string::npos);
    CHECK(text.find("\"lag_steps\": 0,") != std::string::npos);  // max_participation follows it
}

TEST_CASE("seats: max_participation of the wrong type, and out of range, are reported",
          "[config_json]") {
    const auto wrong = parseConfig(R"({"seats": [{"type": "informed_trader",
        "max_participation": "0.5"}]})");
    REQUIRE_FALSE(wrong.errors.empty());
    CHECK(wrong.errors[0].field == "seats[0].max_participation");
    const auto range = parseConfig(R"({"seats": [{"type": "informed_trader",
        "max_participation": 0}]})");
    REQUIRE_FALSE(range.errors.empty());
    CHECK(range.errors[0].field == "seats[0].max_participation");
}

TEST_CASE("seats: an institutional_trader parses, every key", "[config_json]") {
    const auto r = parseConfig(R"({"seats": [{"type": "institutional_trader",
        "parent_qty": 750, "duration_steps": 60, "slices": 12, "gap_steps": 33,
        "limit_offset_ticks": 0.75}]})");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    REQUIRE(r.config->seats.size() == 1);
    const auto* seat = std::get_if<equilibrium::InstitutionalTraderConfig>(&r.config->seats[0]);
    REQUIRE(seat != nullptr);
    CHECK(seat->parent_qty == 750);
    CHECK(seat->duration_steps == 60);
    CHECK(seat->slices == 12);
    CHECK(seat->gap_steps == 33);
    CHECK(seat->limit_offset_ticks == 0.75);
}

TEST_CASE("seats: a missing key in a trader seat keeps its default, integers are doubles",
          "[config_json]") {
    const auto r = parseConfig(R"({"seats": [
        {"type": "informed_trader", "entry_threshold_ticks": 5, "exit_threshold_ticks": 2},
        {"type": "institutional_trader", "limit_offset_ticks": 3}
    ]})");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    equilibrium::InformedTraderConfig informed;
    informed.entry_threshold_ticks = 5.0;
    informed.exit_threshold_ticks = 2.0;
    equilibrium::InstitutionalTraderConfig institutional;
    institutional.limit_offset_ticks = 3.0;
    Config expected;
    expected.seats = {informed, institutional};
    CHECK(*r.config == expected);
}

TEST_CASE("toJson: a trader seat names its type first, then its keys in struct order",
          "[config_json]") {
    Config c;
    equilibrium::InformedTraderConfig informed;
    informed.entry_threshold_ticks = 4.5;
    informed.exit_threshold_ticks = 1.25;
    informed.inventory_cap = 321;
    informed.order_qty = 17;
    informed.lag_steps = 9;
    informed.max_participation = 0.25;
    equilibrium::InstitutionalTraderConfig institutional;
    institutional.parent_qty = 750;
    institutional.duration_steps = 60;
    institutional.slices = 12;
    institutional.gap_steps = 33;
    institutional.limit_offset_ticks = 0.75;
    c.seats = {informed, institutional};

    const std::string text = toJson(c);
    const std::string expected_informed =
        "{\n"
        "      \"type\": \"informed_trader\",\n"
        "      \"entry_threshold_ticks\": 4.5,\n"
        "      \"exit_threshold_ticks\": 1.25,\n"
        "      \"inventory_cap\": 321,\n"
        "      \"order_qty\": 17,\n"
        "      \"lag_steps\": 9,\n"
        "      \"max_participation\": 0.25\n"
        "    }";
    const std::string expected_institutional =
        "{\n"
        "      \"type\": \"institutional_trader\",\n"
        "      \"parent_qty\": 750,\n"
        "      \"duration_steps\": 60,\n"
        "      \"slices\": 12,\n"
        "      \"gap_steps\": 33,\n"
        "      \"limit_offset_ticks\": 0.75\n"
        "    }";
    CHECK(text.find(expected_informed) != std::string::npos);
    CHECK(text.find(expected_institutional) != std::string::npos);
    CHECK(text.find(expected_informed) < text.find(expected_institutional));
}

TEST_CASE("round trip: a mix of all three seat types, awkward doubles", "[config_json]") {
    equilibrium::InformedTraderConfig informed;
    informed.entry_threshold_ticks = 0.1;
    informed.exit_threshold_ticks = 0.0;
    informed.inventory_cap = 1'000'000;
    informed.order_qty = 100'000;
    informed.lag_steps = 20;
    informed.max_participation = 0.29;
    equilibrium::InformedTraderConfig informed2;
    informed2.entry_threshold_ticks = 10'000.0;
    informed2.exit_threshold_ticks = 1.0 / 3.0;
    informed2.inventory_cap = 1;
    informed2.order_qty = 1;
    informed2.lag_steps = 0;
    informed2.max_participation = 1.0 / 3.0;
    equilibrium::InstitutionalTraderConfig institutional;
    institutional.parent_qty = 100'000;
    institutional.duration_steps = 100;
    institutional.slices = 10;
    institutional.gap_steps = 0;
    institutional.limit_offset_ticks = 1000.0;
    equilibrium::InstitutionalTraderConfig institutional2;
    institutional2.parent_qty = 1;
    institutional2.duration_steps = 1;
    institutional2.slices = 1;
    institutional2.gap_steps = 1'000'000;
    institutional2.limit_offset_ticks = 0.0;

    Config c = exampleConfig();
    c.seats = {FixedSpreadMakerConfig{3, 12}, informed, institutional, informed2, institutional2};
    REQUIRE(equilibrium::validate(c).empty());
    const auto r = parseConfig(toJson(c));
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    CHECK(*r.config == c);
    CHECK(toJson(*r.config) == toJson(c));
}

TEST_CASE("seats: unknown type error names all three known types", "[config_json]") {
    const auto r = parseConfig(R"({"seats": [{"type": "noise_trader"}]})");
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].message.find("fixed_spread_maker") != std::string::npos);
    CHECK(r.errors[0].message.find("informed_trader") != std::string::npos);
    CHECK(r.errors[0].message.find("institutional_trader") != std::string::npos);
}

TEST_CASE("seats: a key of another seat type is unknown in a trader seat", "[config_json]") {
    const auto r = parseConfig(R"({"seats": [
        {"type": "informed_trader", "quote_qty": 5},
        {"type": "institutional_trader", "lag_steps": 5},
        {"type": "fixed_spread_maker", "order_qty": 5}
    ]})");
    CHECK_FALSE(r.config.has_value());
    const std::vector<std::string> expected = {"seats[0].quote_qty", "seats[1].lag_steps",
                                               "seats[2].order_qty"};
    CHECK(fieldsOf(r) == expected);
    for (const auto& e : r.errors) {
        CHECK(e.message == "unknown key");
    }
}

TEST_CASE("seats: wrong value types in trader seats are errors at the key's path",
          "[config_json]") {
    const auto r = parseConfig(R"({"seats": [
        {"type": "informed_trader", "lag_steps": 2.5, "entry_threshold_ticks": "3"},
        {"type": "institutional_trader", "slices": null, "limit_offset_ticks": true}
    ]})");
    CHECK_FALSE(r.config.has_value());
    const std::vector<std::string> expected = {"seats[0].entry_threshold_ticks",
                                               "seats[0].lag_steps", "seats[1].slices",
                                               "seats[1].limit_offset_ticks"};
    CHECK(fieldsOf(r) == expected);
    CHECK(r.errors[0].message == "expected a number, got a string");
    CHECK(r.errors[1].message == "expected an integer, got a floating-point number");
}

TEST_CASE("seats: range and cross-field errors in trader seats come from validate",
          "[config_json]") {
    const auto r = parseConfig(R"({
        "run": {"steps": 100},
        "seats": [
            {"type": "fixed_spread_maker"},
            {"type": "informed_trader", "entry_threshold_ticks": 2.0, "exit_threshold_ticks": 2.0,
             "inventory_cap": 0, "lag_steps": 101},
            {"type": "institutional_trader", "duration_steps": 100, "slices": 30,
             "parent_qty": 0}
        ]
    })");
    CHECK_FALSE(r.config.has_value());
    const std::vector<std::string> expected = {
        "seats[1].inventory_cap", "seats[2].parent_qty",
        "seats[1].exit_threshold_ticks", "seats[1].lag_steps", "seats[2].slices"};
    CHECK(fieldsOf(r) == expected);
}

// ---- Phase 4b seat: the competitive dealer (ADR-010 s7) -----------------------------

namespace {

using equilibrium::CompetitiveDealerConfig;
using equilibrium::Placement;

CompetitiveDealerConfig dealerExample() {
    CompetitiveDealerConfig d;
    d.quote_qty = 12;
    d.placement = Placement::Behind;
    d.skew_multiplier = 4.0;
    d.floor_multiplier = 2.0;
    d.gamma = 0.25;
    d.beta_ticks = -1.5;
    d.horizon_steps = 8;
    d.ofi_window_steps = 6;
    d.sigma_prior_ticks = 1.5;
    d.sigma_half_life_steps = 50.0;
    d.a_prior_ticks = 0.75;
    d.a_volume_memory_shares = 500.0;
    d.default_markup_ticks = 2.0;
    d.inventory_limit_shares = 800;
    return d;
}

}  // namespace

TEST_CASE("seats: a competitive_dealer parses, every key", "[config_json]") {
    const auto r = parseConfig(R"({"seats": [{
        "type": "competitive_dealer", "quote_qty": 12, "placement": "behind",
        "skew_multiplier": 4, "floor_multiplier": 2.0, "gamma": 0.25, "beta_ticks": -1.5,
        "horizon_steps": 8, "ofi_window_steps": 6, "sigma_prior_ticks": 1.5,
        "sigma_half_life_steps": 50, "a_prior_ticks": 0.75, "a_volume_memory_shares": 500,
        "default_markup_ticks": 2, "inventory_limit_shares": 800}]})");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    REQUIRE(r.config->seats.size() == 1);
    CHECK(std::get<CompetitiveDealerConfig>(r.config->seats[0]) == dealerExample());
}

TEST_CASE("seats: a competitive_dealer with no keys is the default dealer, and every placement parses",
          "[config_json]") {
    const auto r = parseConfig(R"({"seats": [{"type": "competitive_dealer"}]})");
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    CHECK(std::get<CompetitiveDealerConfig>(r.config->seats.at(0)) == CompetitiveDealerConfig{});

    const std::vector<std::pair<std::string, Placement>> names = {
        {"improve", Placement::Improve}, {"join", Placement::Join}, {"behind", Placement::Behind}};
    for (const auto& [name, placement] : names) {
        const auto q = parseConfig(R"({"seats": [{"type": "competitive_dealer", "placement": ")" +
                                   name + R"("}]})");
        INFO(name);
        CHECK(q.errors.empty());
        REQUIRE(q.config.has_value());
        CHECK(std::get<CompetitiveDealerConfig>(q.config->seats.at(0)).placement == placement);
    }
}

TEST_CASE("seats: a bad placement is an error at seats[i].placement", "[config_json]") {
    for (const char* text :
         {R"({"seats": [{"type": "competitive_dealer", "placement": "inside"}]})",
          R"({"seats": [{"type": "competitive_dealer", "placement": "Join"}]})",
          R"({"seats": [{"type": "competitive_dealer", "placement": ""}]})",
          R"({"seats": [{"type": "competitive_dealer", "placement": 1}]})",
          R"({"seats": [{"type": "competitive_dealer", "placement": null}]})"}) {
        INFO(text);
        const auto r = parseConfig(text);
        CHECK_FALSE(r.config.has_value());
        REQUIRE(r.errors.size() == 1);
        CHECK(r.errors[0].field == "seats[0].placement");
    }
}

TEST_CASE("seats: competitive_dealer unknown keys, wrong types and range errors carry dotted paths",
          "[config_json]") {
    {
        const auto r = parseConfig(
            R"({"seats": [{"type": "competitive_dealer", "half_spread_ticks": 3}]})");
        CHECK_FALSE(r.config.has_value());
        REQUIRE(r.errors.size() == 1);
        CHECK(r.errors[0].field == "seats[0].half_spread_ticks");
        CHECK(r.errors[0].message == "unknown key");
    }
    {
        const auto r = parseConfig(
            R"({"seats": [{"type": "competitive_dealer", "gamma": "big", "quote_qty": 2.5}]})");
        CHECK_FALSE(r.config.has_value());
        CHECK(hasError(r, "seats[0].gamma"));
        CHECK(hasError(r, "seats[0].quote_qty"));
    }
    {
        const auto r = parseConfig(R"({"seats": [{"type": "fixed_spread_maker"},
            {"type": "competitive_dealer", "gamma": -1, "sigma_prior_ticks": 0,
             "inventory_limit_shares": 0}]})");
        CHECK_FALSE(r.config.has_value());
        const std::vector<std::string> expected = {"seats[1].gamma", "seats[1].sigma_prior_ticks",
                                                   "seats[1].inventory_limit_shares"};
        CHECK(fieldsOf(r) == expected);
    }
    // The unknown-type message names the new type too.
    const auto r = parseConfig(R"({"seats": [{"type": "noise_trader"}]})");
    REQUIRE(r.errors.size() == 1);
    CHECK(r.errors[0].message.find("competitive_dealer") != std::string::npos);
}

TEST_CASE("toJson: a competitive_dealer names its type first, placement as a string, keys in "
          "struct order",
          "[config_json]") {
    Config c;
    c.seats = {dealerExample()};
    const std::string expected =
        "{\n"
        "      \"type\": \"competitive_dealer\",\n"
        "      \"quote_qty\": 12,\n"
        "      \"placement\": \"behind\",\n"
        "      \"skew_multiplier\": 4.0,\n"
        "      \"floor_multiplier\": 2.0,\n"
        "      \"gamma\": 0.25,\n"
        "      \"beta_ticks\": -1.5,\n"
        "      \"horizon_steps\": 8,\n"
        "      \"ofi_window_steps\": 6,\n"
        "      \"sigma_prior_ticks\": 1.5,\n"
        "      \"sigma_half_life_steps\": 50.0,\n"
        "      \"a_prior_ticks\": 0.75,\n"
        "      \"a_volume_memory_shares\": 500.0,\n"
        "      \"default_markup_ticks\": 2.0,\n"
        "      \"inventory_limit_shares\": 800\n"
        "    }";
    CHECK(toJson(c).find(expected) != std::string::npos);
}

TEST_CASE("round trip: dealers of every placement beside the other seats, awkward doubles",
          "[config_json]") {
    Config c = exampleConfig();
    CompetitiveDealerConfig a = dealerExample();
    a.placement = Placement::Improve;
    a.gamma = 1.0 / 3.0;
    a.beta_ticks = -1e4;
    a.sigma_prior_ticks = 1e4;
    a.a_prior_ticks = 0.1;
    CompetitiveDealerConfig b = dealerExample();
    b.placement = Placement::Join;
    b.skew_multiplier = 0.0;
    b.floor_multiplier = 100.0;
    b.horizon_steps = 1;
    b.ofi_window_steps = 10'000;
    b.a_volume_memory_shares = 1.0;
    c.seats = {FixedSpreadMakerConfig{3, 12}, a, b, dealerExample()};
    REQUIRE(equilibrium::validate(c).empty());
    const auto r = parseConfig(toJson(c));
    CHECK(r.errors.empty());
    REQUIRE(r.config.has_value());
    CHECK(*r.config == c);
    CHECK(toJson(*r.config) == toJson(c));
}
