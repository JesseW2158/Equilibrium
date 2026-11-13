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
}
