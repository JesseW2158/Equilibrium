#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <sstream>
#include <string>
#include <vector>

#include "equilibrium_io/config_json.hpp"

using equilibrium::Config;
using equilibrium::ConfigError;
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
        std::filesystem::path(__FILE__).parent_path().parent_path() / "fixtures" / "configs" / name;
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
    return c;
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
