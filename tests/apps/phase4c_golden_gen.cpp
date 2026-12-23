// Writes the golden files that python/tests/test_phase4c_golden.py reads. Not a test and not
// part of the CMake build: it is compiled by hand against an already built runner, when a
// writer format changes.
//
// It uses the C++ test's way (tests/apps/test_modes.cpp): learnRun() and runMode() with an
// injected seed manifest, so every file has the non-plumbing format on plumbing seeds only
// (1,600-1,602). The --mode learn command cannot do that: it insists on seed 60,000, and
// evaluate and deviations on the thresholds file and the reserved block. Nothing here reads
// .10x/.
//
// From the repository root, with build/gcc-release built (MinGW g++; -static, or the program
// does not start outside the compiler's own DLL path):
//   g++ -std=c++20 -O1 -static -Icore/include -Iio/include -Iapps/runner
//     -isystem build/gcc-release/_deps/nlohmann_json-src/include
//     tests/apps/phase4c_golden_gen.cpp -o <tmp>/golden_gen -Lbuild/gcc-release/apps/runner
//     -Lbuild/gcc-release/io -Lbuild/gcc-release/core -lrunner_modes -lrunner_cli
//     -lrunner_output -lequilibrium_io -lequilibrium_core
//   <tmp>/golden_gen configs/phase4c/N2.json python/tests/data/phase4c_golden
// The output directory must not exist. The command line goes on one line.
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

#include "cli.hpp"
#include "equilibrium_io/config_json.hpp"
#include "equilibrium_io/learn_json.hpp"
#include "modes.hpp"
#include "output.hpp"
#include "seed_manifest.hpp"

namespace er = equilibrium::runner;
namespace fs = std::filesystem;

namespace {

constexpr int kSteps = 40;
// Not a real commit: the golden files must not look like a build of the repository.
constexpr const char* kCommit = "1111111111111111111111111111111111111111";

std::string slurp(const fs::path& path) {
    std::ifstream in(path, std::ios::binary);
    std::ostringstream text;
    text << in.rdbuf();
    return text.str();
}

void spit(const fs::path& path, const std::string& text) {
    std::ofstream(path, std::ios::binary) << text;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 3 || fs::exists(argv[2])) {
        std::cerr << "usage: golden_gen <configs/phase4c/N2.json> <new output directory>\n";
        return 2;
    }
    const fs::path out(argv[2]);
    auto parsed = equilibrium::io::parseConfig(slurp(argv[1]));
    if (!parsed.config) {
        std::cerr << "cannot parse the config\n";
        return 2;
    }
    equilibrium::Config config = *parsed.config;
    config.run.steps = kSteps;
    fs::create_directories(out);
    const fs::path config_path = out / "config.json";
    spit(config_path, equilibrium::io::toJson(config));
    const fs::path thresholds = out / "golden-thresholds.txt";
    spit(thresholds, "a stand-in: the golden files are not an attempt\n");

    const auto manifest = er::parseSeedManifest(R"({
        "reserved": [[50000, 50999], [51000, 59999]], "test_from": 1000000,
        "modes": {"learn": [[1600, 1619]], "plumbing": [[1600, 1619]], "pilot": [],
                  "shadow": [], "evaluate": [[1600, 1619]], "deviations": [[1600, 1619]]}})");
    if (!manifest.manifest) {
        std::cerr << manifest.error << '\n';
        return 2;
    }
    const er::ModeContext context{*manifest.manifest, thresholds, kCommit, "golden",
                                  std::cout,          std::cerr};

    equilibrium::LearnConfig learn;
    learn.learning_seats = {4, 5};
    learn.learning_seed = 1;
    learn.first_episode_seed = 1600;
    learn.estimator = equilibrium::PayoffEstimator::PnlFund;
    learn.eta = 0.0;
    learn.scale = 1000000.0;
    const std::string learn_hash = er::hex16(er::fnv1a64(equilibrium::io::toJson(learn)));
    const fs::path learn_dir = out / "learn";
    if (er::learnRun(er::LearnRun{config, learn, 3, false, learn_dir, 1}, context) != 0) {
        return 1;
    }

    const std::string mixes = (learn_dir / "final.json").string();
    const std::string episodes = (learn_dir / "episodes.jsonl").string();
    const auto run = [&](std::vector<std::string> args) {
        args.insert(args.end(), {"--config", config_path.string(), "--expect-learn-hash",
                                 learn_hash});
        const std::vector<std::string_view> views(args.begin(), args.end());
        const auto command = er::parseArgs(views);
        if (!command.error.empty()) {
            std::cerr << command.error << '\n';
            return 2;
        }
        return er::runMode(command.options, context);
    };
    if (run({"--mode", "evaluate", "--mixes", mixes, "--seeds", "1600..1600", "--out",
             (out / "evaluate").string()}) != 0 ||
        run({"--mode", "deviations", "--source", "frozen", "--mixes", mixes, "--seeds",
             "1600..1600", "--out", (out / "frozen").string()}) != 0 ||
        run({"--mode", "deviations", "--source", "joint", "--episodes-file", episodes,
             "--seeds", "1600..1600", "--out", (out / "joint").string()}) != 0) {
        return 1;
    }
    return 0;
}
