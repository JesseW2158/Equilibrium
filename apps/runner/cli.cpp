#include "cli.hpp"

#include <cstddef>
#include <string>

namespace equilibrium::runner {

CliParseResult parseArgs(std::span<const std::string_view> args) {
    CliParseResult result;
    if (args.empty()) {
        result.error = "no arguments given; see --help";
        return result;
    }
    for (std::size_t i = 0; i < args.size(); ++i) {
        const std::string_view arg = args[i];
        if (arg == "--help" || arg == "-h") {
            result.options.help = true;
        } else if (arg == "--version") {
            result.options.version = true;
        } else if (arg == "--config") {
            if (result.options.config_path.has_value()) {
                result.options = CliOptions{};
                result.error = "--config given more than once";
                return result;
            }
            if (i + 1 >= args.size()) {
                result.options = CliOptions{};
                result.error = "--config requires a path";
                return result;
            }
            ++i;
            result.options.config_path = std::string(args[i]);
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
           "  -h, --help       Show this help and exit.\n"
           "  --version        Print the version and exit.\n"
           "  --config <path>  Load and validate a config file; print the resolved config as canonical JSON.\n";
}

}  // namespace equilibrium::runner
