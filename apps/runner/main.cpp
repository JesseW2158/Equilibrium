#include <iostream>
#include <span>
#include <string>
#include <string_view>
#include <vector>

#include "cli.hpp"

#ifndef EQUILIBRIUM_VERSION
#error "EQUILIBRIUM_VERSION must be defined by the build"
#endif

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
    return 0;
}
