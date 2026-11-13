#include "cli.hpp"

#include <string>

namespace equilibrium::runner {

CliParseResult parseArgs(std::span<const std::string_view> args) {
    CliParseResult result;
    if (args.empty()) {
        result.error = "no arguments given; see --help";
        return result;
    }
    for (const std::string_view arg : args) {
        if (arg == "--help" || arg == "-h") {
            result.options.help = true;
        } else if (arg == "--version") {
            result.options.version = true;
        } else {
            result.options = CliOptions{};
            result.error = "unknown argument: " + std::string(arg);
            return result;
        }
    }
    return result;
}

std::string usageText() {
    return "Usage: runner [options]\n"
           "\n"
           "Options:\n"
           "  -h, --help     Show this help and exit.\n"
           "  --version      Print the version and exit.\n";
}

}  // namespace equilibrium::runner
