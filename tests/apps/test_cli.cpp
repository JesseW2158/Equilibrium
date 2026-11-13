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
