#pragma once
// Random number streams and samplers. See ADR-004.
//
// Every sampler here is implemented by hand on top of std::mt19937_64, because
// the std:: distributions (and std::shuffle) are implementation-defined and give
// different numbers on MSVC and libstdc++. Determinism is guaranteed per platform;
// bit-identity across platforms is not (libm differs in the last bit).

#include <cstddef>
#include <cstdint>
#include <random>
#include <span>
#include <utility>

namespace equilibrium {

// One independent stream per simulation component (ADR-004). Nothing draws from
// another component's stream, so changing one component's consumption never
// perturbs another's draws.
enum class Stream : std::uint64_t {
    Fundamental = 1,    // GBM shocks and regime switches
    Noise = 2,          // noise-flow orders
    Informed = 3,       // one per informed trader; index = trader instance
    Institutional = 4,  // institutional trader
    Ordering = 5,       // engine's per-step shuffles
    Learner = 6,        // one per learning seat; index = seat
};

// Seed for (master, stream, index), mixed with SplitMix64. Pure and portable:
// the same inputs give the same output on every platform. Distinct
// (stream, index) pairs under one master give distinct, decorrelated seeds.
[[nodiscard]] std::uint64_t deriveSeed(std::uint64_t master, Stream stream,
                                       std::uint64_t index = 0) noexcept;

class Rng {
public:
    explicit Rng(std::uint64_t seed) noexcept;

    // Generator for one stream of one run: Rng(deriveSeed(master, stream, index)).
    [[nodiscard]] static Rng forStream(std::uint64_t master, Stream stream,
                                       std::uint64_t index = 0) noexcept;

    // Raw 64-bit engine output.
    [[nodiscard]] std::uint64_t nextU64() noexcept;

    // Uniform on [0, 1): top 53 bits of one engine output times 2^-53.
    // Portable (no libm). Consumes exactly one engine output.
    [[nodiscard]] double uniform01() noexcept;

    // Uniform integer on [0, n), unbiased (rejection sampling). Precondition: n > 0.
    // Portable (no libm). Consumes one or more engine outputs.
    [[nodiscard]] std::uint64_t uniformInt(std::uint64_t n) noexcept;

    // True with probability p. Precondition: 0 <= p <= 1. Consumes one output.
    [[nodiscard]] bool bernoulli(double p) noexcept;

    // Standard normal, Box-Muller. Consumes exactly two engine outputs and caches
    // nothing, so stream consumption per call is fixed.
    [[nodiscard]] double normal() noexcept;

    // Exponential with the given mean, by inversion. Precondition: mean > 0.
    // Consumes exactly one engine output. Result is finite and >= 0.
    [[nodiscard]] double exponential(double mean) noexcept;

    // exp(mu + sigma * Z). Precondition: sigma >= 0. Consumes exactly two outputs.
    [[nodiscard]] double lognormal(double mu, double sigma) noexcept;

    // Poisson(lambda), Knuth's multiplication method: O(lambda) uniforms per call.
    // Precondition: 0 <= lambda <= kMaxPoissonLambda (exp(-lambda) stays far from
    // underflow). lambda == 0 returns 0 and consumes one output.
    static constexpr double kMaxPoissonLambda = 100.0;
    [[nodiscard]] std::int64_t poisson(double lambda) noexcept;

    // Fisher-Yates shuffle (Durstenfeld), drawing with uniformInt. Portable: the
    // same seed gives the same permutation on every platform.
    template <class T>
    void shuffle(std::span<T> items) {
        for (std::size_t i = items.size(); i > 1; --i) {
            const auto j = static_cast<std::size_t>(uniformInt(static_cast<std::uint64_t>(i)));
            using std::swap;
            swap(items[i - 1], items[j]);
        }
    }

private:
    std::mt19937_64 engine_;
};

}  // namespace equilibrium
