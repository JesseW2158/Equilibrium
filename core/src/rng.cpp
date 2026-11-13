#include "equilibrium/rng.hpp"

#include <cassert>
#include <cmath>
#include <numbers>

namespace equilibrium {

namespace {

constexpr std::uint64_t kGolden = 0x9E3779B97F4A7C15ULL;

// SplitMix64 finaliser. A bijection on 64-bit integers.
constexpr std::uint64_t mix(std::uint64_t z) noexcept {
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}

}  // namespace

std::uint64_t deriveSeed(std::uint64_t master, Stream stream, std::uint64_t index) noexcept {
    // Unsigned arithmetic wraps modulo 2^64, as the pinned formula requires.
    std::uint64_t h = mix(master + kGolden);
    h = mix(h + kGolden + static_cast<std::uint64_t>(stream));
    h = mix(h + kGolden + index);
    return h;
}

Rng::Rng(std::uint64_t seed) noexcept : engine_(seed) {}

Rng Rng::forStream(std::uint64_t master, Stream stream, std::uint64_t index) noexcept {
    return Rng(deriveSeed(master, stream, index));
}

std::uint64_t Rng::nextU64() noexcept {
    return engine_();
}

// The top 53 bits fit a double's significand exactly, and scaling by 2^-53 is
// exact, so the result is a uniform multiple of 2^-53 in [0, 1).
double Rng::uniform01() noexcept {
    return static_cast<double>(nextU64() >> 11) * 0x1.0p-53;
}

// Unbiased: 2^64 mod n raw values are rejected (those below `threshold`), so the
// accepted values [threshold, 2^64) number a multiple of n, and each residue
// modulo n is hit equally often. (-n % n) in unsigned arithmetic is 2^64 mod n.
std::uint64_t Rng::uniformInt(std::uint64_t n) noexcept {
    assert(n > 0);
    const std::uint64_t threshold = (0 - n) % n;
    std::uint64_t r = nextU64();
    while (r < threshold) r = nextU64();
    return r % n;
}

// P(uniform01() < p) = p, because uniform01() is uniform on [0, 1).
bool Rng::bernoulli(double p) noexcept {
    assert(p >= 0.0 && p <= 1.0);
    return uniform01() < p;
}

// Box-Muller: for independent u1, u2 uniform, sqrt(-2 ln u1) cos(2 pi u2) is
// standard normal. u1 = 1 - uniform01() lies in (0, 1], so log(u1) is finite.
double Rng::normal() noexcept {
    const double u1 = 1.0 - uniform01();
    const double u2 = uniform01();
    return std::sqrt(-2.0 * std::log(u1)) * std::cos(2.0 * std::numbers::pi * u2);
}

// Inversion: if U is uniform on [0, 1), -mean * ln(1 - U) has CDF 1 - exp(-x / mean).
double Rng::exponential(double mean) noexcept {
    assert(mean > 0.0);
    return -mean * std::log(1.0 - uniform01());
}

// If Z is standard normal, exp(mu + sigma Z) is lognormal by definition.
double Rng::lognormal(double mu, double sigma) noexcept {
    assert(sigma >= 0.0);
    return std::exp(mu + sigma * normal());
}

// Knuth: multiply uniforms until the product drops to exp(-lambda) or below. The
// number of uniforms needed is Poisson(lambda) + 1. lambda == 0 gives L = 1, and
// the first product is below 1 (or equal to it only when u rounds to 1, which
// uniform01() never returns), so it returns 0 after consuming one output.
std::int64_t Rng::poisson(double lambda) noexcept {
    assert(lambda >= 0.0 && lambda <= kMaxPoissonLambda);
    const double limit = std::exp(-lambda);
    std::int64_t k = 0;
    double p = 1.0;
    do {
        ++k;
        p *= uniform01();
    } while (p > limit);
    return k - 1;
}

// Inverse-CDF on the discrete distribution: pick the first index whose cumulative
// weight exceeds target = u * total, u uniform on [0, 1). A zero-weight index
// leaves the cumulative sum unchanged, so it cannot be the first to exceed target.
std::size_t Rng::categorical(std::span<const double> weights) noexcept {
    assert(!weights.empty());
    double total = 0.0;
    for (const double w : weights) {
        assert(std::isfinite(w) && w >= 0.0);
        total += w;
    }
    assert(total > 0.0);

    const double target = uniform01() * total;
    double cumulative = 0.0;
    std::size_t last_positive = 0;
    for (std::size_t i = 0; i < weights.size(); ++i) {
        if (weights[i] > 0.0) {
            cumulative += weights[i];
            last_positive = i;
            if (target < cumulative) return i;
        }
    }
    // Rounding can leave target == total (u close to 1); fall back to the last
    // index that has positive weight.
    return last_positive;
}

}  // namespace equilibrium
