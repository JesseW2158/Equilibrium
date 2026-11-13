#include <fstream>
#include <iostream>
#include <iterator>
#include <span>
#include <string>
#include <string_view>
#include <vector>

#include "cli.hpp"
#include "equilibrium_io/config_json.hpp"

#ifndef EQUILIBRIUM_VERSION
#error "EQUILIBRIUM_VERSION must be defined by the build"
#endif

namespace {

// Loads, validates and prints a config. Returns the process exit code.
int runConfig(const std::string& path) {
    std::ifstream in(path, std::ios::binary);
    if (!in) {
        std::cerr << "runner: cannot open config file: " << path << '\n';
        return 2;
    }
    const std::string text{std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
    if (in.bad()) {
        std::cerr << "runner: error reading config file: " << path << '\n';
        return 2;
    }

    const auto parsed = equilibrium::io::parseConfig(text);
    if (!parsed.errors.empty() || !parsed.config.has_value()) {
        for (const auto& error : parsed.errors) {
            std::cerr << "config error: " << error.field << ": " << error.message << '\n';
        }
        return 2;
    }
    std::cout << equilibrium::io::toJson(*parsed.config) << '\n';
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    using namespace equilibrium::runner;

    std::vector<std::string_view> args;
    for (int i = 1; i < argc; ++i) {
        args.emplace_back(argv[i]);
    }

    const CliParseResult parsed = parseArgs(args);
    if (!parsed.error.empty()) {
        std::cerr << "runner: " << parsed.error << "\nsee runner --help\n";
        return 2;
    }
    if (parsed.options.help) {
        std::cout << usageText();
        return 0;
    }
    if (parsed.options.version) {
        std::cout << "equilibrium runner " << EQUILIBRIUM_VERSION << '\n';
        return 0;
    }
    if (parsed.options.config_path.has_value()) {
        return runConfig(*parsed.options.config_path);
    }
    return 0;
}
