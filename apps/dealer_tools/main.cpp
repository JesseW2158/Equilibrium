#include <iostream>
#include <string_view>
#include <vector>

#include "measure.hpp"

int main(int argc, char** argv) {
    std::vector<std::string_view> args;
    for (int i = 1; i < argc; ++i) {
        args.emplace_back(argv[i]);
    }
    return equilibrium::dealer_tools::run(args, std::cout, std::cerr);
}
