#pragma once
// Random number streams and samplers. See ADR-004.
//
// Every sampler here is implemented by hand on top of std::mt19937_64, because
// the std:: distributions (and std::shuffle) are implementation-defined and give
// different numbers on MSVC and libstdc++. Determinism is guaranteed per platform;
// bit-identity across platforms is not (libm's exp, log and cos differ in the
// last bit between C libraries).

#include <cstddef>
#include <cstdint>
#include <random>
#include <ranges>
#include <span>
#include <utility>

namespace equilibrium {

// One independent stream per simulation component (ADR-004). Nothing draws from
// another component's stream, so changing one component's consumption never
// perturbs another's draws.
enum class Stream : std::uint64_t {
    Fundamental = 1,    // GBM shocks and regime switches
    Noise = 2,          // noise-flow orders
    // The two streams below are keyed by SEAT index (the 0-based position in
    // Config::seats), never by a count of traders of that type, so putting a
    // different agent in a seat never shifts another seat's draws (advisor item 11,
    // ADR-004). A seat that is not of that type simply never opens its stream.
    Informed = 3,       // index = seat index. Reserved: InformedTrader is
                        // deterministic and draws nothing (Phase 3); kept so a later
                        // randomised informed trader needs no new stream.
    Institutional = 4,  // index = seat index. InstitutionalTrader's parent-side coin.
    MakerOrder = 5,     // engine: per-step shuffle of maker seats
    Learner = 6,        // one per learning seat; index = seat; seeded from the
                        // learning run's seed, not an episode seed (ADR-005)
    ArrivalOrder = 7,   // engine: per-step shuffle of the fixed arrival slot list
    FrozenProfile = 8,  // drawProfile (ADR-011 s8): one draw per learning seat; index = seat;
                        // master = the run's own seed (pilot, evaluate, deviations)
    JointSample = 9,    // deviations --source joint: the episode drawn; index 0; master = the
                        // evaluation seed
};

// Seed for (master, stream, index). Pure and portable. Exactly:
//
//   G      = 0x9E3779B97F4A7C15
//   mix(z) = SplitMix64 finaliser:
//              z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9
//              z = (z ^ (z >> 27)) * 0x94D049BB133111EB
//              return z ^ (z >> 31)
//   h = mix(master + G)
//   h = mix(h + G + stream)
//   h = mix(h + G + index)          (all arithmetic modulo 2^64)
//
// mix is a bijection, so for a fixed master, seeds differ whenever only the
// stream or only the index differs, and for fixed (stream, index) they differ
// whenever the master differs. Other collisions have probability about 2^-64.
[[nodiscard]] std::uint64_t deriveSeed(std::uint64_t master, Stream stream,
                                       std::uint64_t index = 0) noexcept;

class Rng {
public:
    explicit Rng(std::uint64_t seed) noexcept;

    // Move-only, to prevent accidental copies: a copied generator would make
    // two components draw identical numbers. A moved-from Rng still holds the
    // old state, so using it after a move is a bug the type cannot catch.
    Rng(const Rng&) = delete;
    Rng& operator=(const Rng&) = delete;
    Rng(Rng&&) noexcept = default;
    Rng& operator=(Rng&&) noexcept = default;
    ~Rng() = default;

    // Generator for one stream of one run: Rng(deriveSeed(master, stream, index)).
    [[nodiscard]] static Rng forStream(std::uint64_t master, Stream stream,
                                       std::uint64_t index = 0) noexcept;

    // Raw 64-bit engine output.
    [[nodiscard]] std::uint64_t nextU64() noexcept;

    // Uniform on [0, 1): (nextU64() >> 11) * 2^-53.
    // Portable (no libm). Consumes exactly one engine output.
    [[nodiscard]] double uniform01() noexcept;

    // Uniform integer on [0, n), unbiased (rejection sampling). Precondition: n > 0.
    // Portable (no libm). Consumes one or more engine outputs.
    [[nodiscard]] std::uint64_t uniformInt(std::uint64_t n) noexcept;

    // True with probability p: uniform01() < p. Precondition: 0 <= p <= 1.
    // Consumes exactly one engine output.
    [[nodiscard]] bool bernoulli(double p) noexcept;

    // Standard normal, Box-Muller with u1 = 1 - uniform01() in (0, 1], so the
    // result is always finite. Consumes exactly two engine outputs and caches
    // nothing, so stream consumption per call is fixed.
    [[nodiscard]] double normal() noexcept;

    // Exponential with the given mean: -mean * log(1 - uniform01()).
    // Precondition: mean > 0. Consumes exactly one engine output. Finite, >= 0.
    [[nodiscard]] double exponential(double mean) noexcept;

    // exp(mu + sigma * normal()). Precondition: sigma >= 0. Consumes exactly two
    // engine outputs.
    [[nodiscard]] double lognormal(double mu, double sigma) noexcept;

    // Poisson(lambda), Knuth's multiplication method: O(lambda) uniforms per call.
    // Precondition: 0 <= lambda <= kMaxPoissonLambda (exp(-lambda) stays far from
    // underflow). lambda == 0 returns 0 and consumes one output.
    static constexpr double kMaxPoissonLambda = 100.0;
    [[nodiscard]] std::int64_t poisson(double lambda) noexcept;

    // Index i with probability weights[i] / sum(weights), by one uniform01() and
    // a linear scan of the cumulative sum. Preconditions: weights non-empty,
    // every weight finite and >= 0, sum > 0. Never returns an index whose weight
    // is 0. Consumes exactly one engine output.
    [[nodiscard]] std::size_t categorical(std::span<const double> weights) noexcept;

    // Fisher-Yates shuffle (Durstenfeld), drawing with uniformInt. Portable: the
    // same seed gives the same permutation on every platform. Accepts any
    // random-access range, e.g. a std::vector or std::array, by reference.
    template <std::ranges::random_access_range R>
    void shuffle(R&& items) {
        using Diff = std::ranges::range_difference_t<R>;
        const auto first = std::ranges::begin(items);
        const auto n = static_cast<std::uint64_t>(std::ranges::distance(items));
        for (std::uint64_t i = n; i > 1; --i) {
            const std::uint64_t j = uniformInt(i);
            using std::swap;
            swap(first[static_cast<Diff>(i - 1)], first[static_cast<Diff>(j)]);
        }
    }

private:
    std::mt19937_64 engine_;
};

}  // namespace equilibrium
