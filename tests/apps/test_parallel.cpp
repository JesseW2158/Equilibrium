// The parallel map of the 4c modes (ADR-011 s8).
#include <catch2/catch_test_macros.hpp>

#include <atomic>
#include <cstddef>
#include <stdexcept>
#include <string>
#include <vector>

#include "../core/learn_test_config.hpp"
#include "parallel.hpp"

namespace er = equilibrium::runner;

TEST_CASE("parallelFor calls every index exactly once for any thread count", "[parallel]") {
    for (const unsigned threads : {0U, 1U, 3U, 16U}) {
        INFO("threads " << threads);
        std::vector<std::atomic<int>> calls(100);
        er::parallelFor(calls.size(), threads, [&](std::size_t i) { ++calls[i]; });
        for (const auto& count : calls) {
            CHECK(count.load() == 1);
        }
    }
    er::parallelFor(0, 4, [](std::size_t) { FAIL("no index to call"); });
}

TEST_CASE("parallelFor rethrows the exception of a worker after all threads finish",
          "[parallel]") {
    for (const unsigned threads : {1U, 4U}) {
        INFO("threads " << threads);
        std::string message;
        try {
            er::parallelFor(50, threads, [](std::size_t i) {
                if (i == 7) {
                    throw std::runtime_error("worker 7 failed");
                }
            });
        } catch (const std::runtime_error& e) {
            message = e.what();
        }
        CHECK(message == "worker 7 failed");
    }
}

TEST_CASE("runAll gives runSummaries of each config in its slot for any thread count",
          "[parallel]") {
    std::vector<equilibrium::Config> configs;
    std::vector<equilibrium::RunOutcome> expected;
    for (std::uint64_t seed = 1; seed <= 6; ++seed) {
        configs.push_back(equilibrium::learn_test::base(seed, 30));
        expected.push_back(equilibrium::runSummaries(configs.back()));
    }
    REQUIRE_FALSE(expected[0] == expected[1]);
    CHECK(er::runAll(configs, 1) == expected);
    CHECK(er::runAll(configs, 4) == expected);
}
