#include <catch2/catch_test_macros.hpp>

#include <array>
#include <string>
#include <string_view>

#include "cli.hpp"

using equilibrium::runner::CliParseResult;
using equilibrium::runner::parseArgs;
using equilibrium::runner::usageText;

namespace {
template <std::size_t N>
CliParseResult parse(const std::array<std::string_view, N>& args) {
    return parseArgs(args);
}
}  // namespace

TEST_CASE("parseArgs accepts --help", "[cli]") {
    const auto r = parse(std::array<std::string_view, 1>{"--help"});
    CHECK(r.error.empty());
    CHECK(r.options.help);
    CHECK_FALSE(r.options.version);
}

TEST_CASE("parseArgs accepts -h", "[cli]") {
    const auto r = parse(std::array<std::string_view, 1>{"-h"});
    CHECK(r.error.empty());
    CHECK(r.options.help);
    CHECK_FALSE(r.options.version);
}

TEST_CASE("parseArgs accepts --version", "[cli]") {
    const auto r = parse(std::array<std::string_view, 1>{"--version"});
    CHECK(r.error.empty());
    CHECK(r.options.version);
    CHECK_FALSE(r.options.help);
}

TEST_CASE("parseArgs rejects an unknown flag and names it", "[cli]") {
    const auto r = parse(std::array<std::string_view, 1>{"--bogus"});
    CHECK_FALSE(r.error.empty());
    CHECK(r.error.find("--bogus") != std::string::npos);
    CHECK_FALSE(r.options.help);
    CHECK_FALSE(r.options.version);
}

TEST_CASE("parseArgs treats no arguments as an error pointing to --help", "[cli]") {
    const auto r = parseArgs(std::span<const std::string_view>{});
    CHECK_FALSE(r.error.empty());
    CHECK(r.error.find("--help") != std::string::npos);
}

TEST_CASE("usageText documents the files of a full run, parents.csv with its columns", "[cli]") {
    const std::string text = usageText();
    CHECK(text.find("parents.csv") != std::string::npos);
    for (const char* column : {"unfilled_qty", "filled_notional", "arrival_reference"}) {
        INFO("column " << column);
        CHECK(text.find(column) != std::string::npos);
    }
}

TEST_CASE("parseArgs rejects a known flag followed by an unknown one", "[cli]") {
    const auto r = parse(std::array<std::string_view, 2>{"--version", "--nope"});
    CHECK_FALSE(r.error.empty());
    CHECK(r.error.find("--nope") != std::string::npos);
}

TEST_CASE("usageText starts with Usage: runner and lists the working options", "[cli]") {
    const std::string text = usageText();
    CHECK(text.rfind("Usage: runner", 0) == 0);
    CHECK(text.find("--help") != std::string::npos);
    CHECK(text.find("--version") != std::string::npos);
    CHECK(text.find("--config <path>") != std::string::npos);
}

TEST_CASE("parseArgs accepts --config with a path", "[cli]") {
    const auto r = parse(std::array<std::string_view, 2>{"--config", "some/file.json"});
    CHECK(r.error.empty());
    REQUIRE(r.options.config_path.has_value());
    CHECK(*r.options.config_path == "some/file.json");
    CHECK_FALSE(r.options.help);
    CHECK_FALSE(r.options.version);
}

TEST_CASE("parseArgs leaves config_path empty when --config is absent", "[cli]") {
    const auto r = parse(std::array<std::string_view, 1>{"--version"});
    CHECK_FALSE(r.options.config_path.has_value());
}

TEST_CASE("parseArgs rejects --config with no value", "[cli]") {
    const auto r = parse(std::array<std::string_view, 1>{"--config"});
    CHECK_FALSE(r.error.empty());
    CHECK(r.error.find("--config") != std::string::npos);
    CHECK_FALSE(r.options.config_path.has_value());
}

TEST_CASE("parseArgs rejects --config given twice", "[cli]") {
    const auto r =
        parse(std::array<std::string_view, 4>{"--config", "a.json", "--config", "b.json"});
    CHECK_FALSE(r.error.empty());
    CHECK(r.error.find("--config") != std::string::npos);
    CHECK_FALSE(r.options.config_path.has_value());
}

TEST_CASE("parseArgs accepts --config together with --help", "[cli]") {
    const auto r = parse(std::array<std::string_view, 3>{"--config", "x", "--help"});
    CHECK(r.error.empty());
    CHECK(r.options.help);
    REQUIRE(r.options.config_path.has_value());
    CHECK(*r.options.config_path == "x");
}

TEST_CASE("parseArgs takes the token after --config as its value, even if flag-like", "[cli]") {
    const auto r = parse(std::array<std::string_view, 2>{"--config", "--help"});
    CHECK(r.error.empty());
    CHECK_FALSE(r.options.help);
    REQUIRE(r.options.config_path.has_value());
    CHECK(*r.options.config_path == "--help");
}

// ---- run mode flags (T8b) ----

namespace {
template <typename... Args>
CliParseResult parseList(Args... args) {
    const std::array<std::string_view, sizeof...(Args)> list{std::string_view(args)...};
    return parseArgs(list);
}

void checkErrorNames(const CliParseResult& r, const char* flag) {
    CHECK_FALSE(r.error.empty());
    CHECK(r.error.find(flag) != std::string::npos);
}
}  // namespace

TEST_CASE("parseArgs accepts every run flag", "[cli]") {
    const auto r = parseList("--config", "c.json", "--out", "dir", "--seed", "42", "--steps",
                             "200", "--log", "summary");
    CHECK(r.error.empty());
    REQUIRE(r.options.out_dir.has_value());
    CHECK(*r.options.out_dir == "dir");
    REQUIRE(r.options.seed.has_value());
    CHECK(*r.options.seed == 42U);
    CHECK_FALSE(r.options.seeds.has_value());
    REQUIRE(r.options.steps.has_value());
    CHECK(*r.options.steps == 200);
    REQUIRE(r.options.log.has_value());
    CHECK(*r.options.log == equilibrium::runner::LogMode::Summary);
}

TEST_CASE("parseArgs accepts --seeds as an inclusive range", "[cli]") {
    const auto r = parseList("--config", "c.json", "--out", "dir", "--seeds", "5..9");
    CHECK(r.error.empty());
    REQUIRE(r.options.seeds.has_value());
    CHECK(r.options.seeds->first == 5U);
    CHECK(r.options.seeds->last == 9U);
    CHECK_FALSE(r.options.seed.has_value());
}

TEST_CASE("parseArgs accepts a one-element range and the largest allowed range", "[cli]") {
    const auto one = parseList("--config", "c", "--out", "d", "--seeds", "7..7");
    CHECK(one.error.empty());
    const auto big = parseList("--config", "c", "--out", "d", "--seeds", "1..100000");
    CHECK(big.error.empty());
    const auto huge = parseList("--config", "c", "--out", "d", "--seeds", "1..100001");
    checkErrorNames(huge, "--seeds");
}

TEST_CASE("parseArgs accepts --log full and leaves log unset by default", "[cli]") {
    const auto full = parseList("--config", "c", "--out", "d", "--log", "full");
    CHECK(full.error.empty());
    REQUIRE(full.options.log.has_value());
    CHECK(*full.options.log == equilibrium::runner::LogMode::Full);
    const auto none = parseList("--config", "c", "--out", "d");
    CHECK(none.error.empty());
    CHECK_FALSE(none.options.log.has_value());
}

TEST_CASE("parseArgs accepts the largest uint64 seed", "[cli]") {
    const auto r = parseList("--config", "c", "--out", "d", "--seed", "18446744073709551615");
    CHECK(r.error.empty());
    REQUIRE(r.options.seed.has_value());
    CHECK(*r.options.seed == 18446744073709551615ULL);
}

TEST_CASE("parseArgs rejects a missing value for each run flag", "[cli]") {
    checkErrorNames(parseList("--config", "c", "--out"), "--out");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--seed"), "--seed");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--seeds"), "--seeds");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--steps"), "--steps");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--log"), "--log");
}

TEST_CASE("parseArgs rejects malformed numbers and names the flag", "[cli]") {
    for (const char* bad : {"", "abc", "12x", " 5", "5 ", "-3", "+3", "0x10", "1.5",
                            "18446744073709551616"}) {
        INFO("value '" << bad << "'");
        checkErrorNames(parseList("--config", "c", "--out", "d", "--seed", bad), "--seed");
    }
    for (const char* bad : {"", "abc", "12x", "-3", "+3", "9223372036854775808"}) {
        INFO("value '" << bad << "'");
        checkErrorNames(parseList("--config", "c", "--out", "d", "--steps", bad), "--steps");
    }
}

TEST_CASE("parseArgs takes --steps up to the int64 maximum, the range is validate's job", "[cli]") {
    const auto zero = parseList("--config", "c", "--out", "d", "--steps", "0");
    CHECK(zero.error.empty());
    REQUIRE(zero.options.steps.has_value());
    CHECK(*zero.options.steps == 0);
    const auto big = parseList("--config", "c", "--out", "d", "--steps", "9223372036854775807");
    CHECK(big.error.empty());
}

TEST_CASE("parseArgs rejects malformed --seeds ranges", "[cli]") {
    for (const char* bad : {"5", "5..", "..9", "..", "9..5", "a..b", "5...9", "5.9", "-1..4",
                            "1..-4", "5-9", "5..9..11",
                            "18446744073709551615..18446744073709551616"}) {
        INFO("value '" << bad << "'");
        checkErrorNames(parseList("--config", "c", "--out", "d", "--seeds", bad), "--seeds");
    }
}

TEST_CASE("parseArgs rejects an unknown --log value", "[cli]") {
    for (const char* bad : {"verbose", "", "FULL", "Summary"}) {
        INFO("value '" << bad << "'");
        checkErrorNames(parseList("--config", "c", "--out", "d", "--log", bad), "--log");
    }
}

TEST_CASE("parseArgs rejects --seed together with --seeds", "[cli]") {
    const auto r = parseList("--config", "c", "--out", "d", "--seed", "1", "--seeds", "1..3");
    CHECK_FALSE(r.error.empty());
    CHECK(r.error.find("--seed") != std::string::npos);
    CHECK(r.error.find("--seeds") != std::string::npos);
    const auto reversed =
        parseList("--config", "c", "--out", "d", "--seeds", "1..3", "--seed", "1");
    CHECK_FALSE(reversed.error.empty());
}

TEST_CASE("parseArgs rejects run flags without --out", "[cli]") {
    for (const char* flag : {"--seed", "--seeds", "--steps", "--log"}) {
        const char* value = std::string_view(flag) == "--seeds" ? "1..2"
                            : std::string_view(flag) == "--log" ? "full"
                                                                : "5";
        INFO("flag " << flag);
        const auto r = parseList("--config", "c.json", flag, value);
        checkErrorNames(r, flag);
        CHECK(r.error.find("requires --out") != std::string::npos);
    }
}

TEST_CASE("parseArgs rejects --out without --config", "[cli]") {
    const auto r = parseList("--out", "dir");
    checkErrorNames(r, "--out");
    CHECK(r.error.find("--config") != std::string::npos);
}

TEST_CASE("parseArgs rejects a repeated run flag", "[cli]") {
    checkErrorNames(parseList("--config", "c", "--out", "a", "--out", "b"), "--out");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--seed", "1", "--seed", "2"),
                    "--seed");
    checkErrorNames(
        parseList("--config", "c", "--out", "d", "--seeds", "1..2", "--seeds", "3..4"), "--seeds");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--steps", "1", "--steps", "2"),
                    "--steps");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--log", "full", "--log", "full"),
                    "--log");
}

TEST_CASE("parseArgs does not know --seats or --mode yet", "[cli]") {
    checkErrorNames(parseList("--config", "c", "--out", "d", "--seats", "x"), "--seats");
    checkErrorNames(parseList("--config", "c", "--out", "d", "--mode", "x"), "--mode");
}

TEST_CASE("parseArgs leaves the run options empty when only --config is given", "[cli]") {
    const auto r = parseList("--config", "c.json");
    CHECK(r.error.empty());
    CHECK_FALSE(r.options.out_dir.has_value());
    CHECK_FALSE(r.options.seed.has_value());
    CHECK_FALSE(r.options.seeds.has_value());
    CHECK_FALSE(r.options.steps.has_value());
    CHECK_FALSE(r.options.log.has_value());
}

TEST_CASE("usageText lists the run flags", "[cli]") {
    const std::string text = usageText();
    for (const char* flag : {"--out <dir>", "--seed <n>", "--seeds <a>..<b>", "--steps <n>",
                             "--log full|summary"}) {
        INFO("flag " << flag);
        CHECK(text.find(flag) != std::string::npos);
    }
}
