#pragma once
// Command-line parsing for the runner. Pure: no I/O, so it is unit-testable.
// Accepts --help/-h, --version and --config <path>; later phases add the rest.

#include <optional>
#include <span>
#include <string>
#include <string_view>

namespace equilibrium::runner {

struct CliOptions {
    bool help = false;
    bool version = false;
    std::optional<std::string> config_path;  // --config <path>
};

struct CliParseResult {
    CliOptions options;
    std::string error;  // empty on success
};

// args excludes argv[0]. Any unknown argument, or no arguments at all, is an error.
[[nodiscard]] CliParseResult parseArgs(std::span<const std::string_view> args);

[[nodiscard]] std::string usageText();

}  // namespace equilibrium::runner
