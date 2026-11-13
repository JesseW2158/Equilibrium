#include "equilibrium/rng.hpp"

#include <catch2/catch_test_macros.hpp>

#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <span>
#include <type_traits>
#include <vector>

// Test policy (ADR-004, ADR-006): every seed here is fixed, so each test is
// deterministic on a given platform. Every statistical threshold is stated in
// advance, as 5 standard errors computed from the theoretical variance of the
// statistic (a two-sided tail of about 6e-7 under a correct sampler), or as the
// 99.99% critical value of a chi-square distribution. Nothing here was tuned.

using equilibrium::deriveSeed;
using equilibrium::Rng;
using equilibrium::Stream;

namespace {

// Unit-test seed: an arbitrary raw engine seed (a date), passed to Rng directly.
// It is not a simulation master seed, so ADR-006's training and test seed sets
// do not apply to it. Fixed before any test was run against it; never re-picked
// to make a test pass.
constexpr std::uint64_t kSeed = 20'261'112;

// Chi-square critical values at the 99.99% level (p = 1e-4 upper tail).
constexpr double kChi2Crit2Df = 18.4207;  // 3 categories
constexpr double kChi2Crit5Df = 25.7448;  // 6 categories
constexpr double kChi2Crit6Df = 27.8563;  // 7 categories

constexpr double kSigmas = 5.0;

struct Moments {
    double mean = 0.0;
    double var = 0.0;       // biased central moment m2
    double skew = 0.0;      // m3 / m2^1.5
    double ex_kurt = 0.0;   // m4 / m2^2 - 3
    bool all_finite = true;
};

template <typename F>
Moments sampleMoments(std::size_t n, F&& draw) {
    std::vector<double> xs;
    xs.reserve(n);
    Moments m;
    double sum = 0.0;
    for (std::size_t i = 0; i < n; ++i) {
        const double x = draw();
        if (!std::isfinite(x)) m.all_finite = false;
        xs.push_back(x);
        sum += x;
    }
    const double nd = static_cast<double>(n);
    m.mean = sum / nd;
    double m2 = 0.0;
    double m3 = 0.0;
    double m4 = 0.0;
    for (const double x : xs) {
        const double d = x - m.mean;
        const double d2 = d * d;
        m2 += d2;
        m3 += d2 * d;
        m4 += d2 * d2;
    }
    m2 /= nd;
    m3 /= nd;
    m4 /= nd;
    m.var = m2;
    m.skew = m3 / std::pow(m2, 1.5);
    m.ex_kurt = m4 / (m2 * m2) - 3.0;
    return m;
}

template <std::size_t K>
double chiSquare(const std::array<std::uint64_t, K>& observed,
                 const std::array<double, K>& probs, std::uint64_t n) {
    double chi2 = 0.0;
    for (std::size_t i = 0; i < K; ++i) {
        const double expected = probs[i] * static_cast<double>(n);
        const double d = static_cast<double>(observed[i]) - expected;
        chi2 += d * d / expected;
    }
    return chi2;
}

double pearson(const std::vector<double>& a, const std::vector<double>& b) {
    const double n = static_cast<double>(a.size());
    double ma = 0.0;
    double mb = 0.0;
    for (std::size_t i = 0; i < a.size(); ++i) {
        ma += a[i];
        mb += b[i];
    }
    ma /= n;
    mb /= n;
    double sab = 0.0;
    double saa = 0.0;
    double sbb = 0.0;
    for (std::size_t i = 0; i < a.size(); ++i) {
        sab += (a[i] - ma) * (b[i] - mb);
        saa += (a[i] - ma) * (a[i] - ma);
        sbb += (b[i] - mb) * (b[i] - mb);
    }
    return sab / std::sqrt(saa * sbb);
}

// Discards `count` raw outputs.
void advance(Rng& r, std::uint64_t count) {
    for (std::uint64_t i = 0; i < count; ++i) (void)r.nextU64();
}

}  // namespace

static_assert(!std::is_copy_constructible_v<Rng>);
static_assert(!std::is_copy_assignable_v<Rng>);
static_assert(std::is_nothrow_move_constructible_v<Rng>);

TEST_CASE("Rng conformance: mt19937_64 10000th output", "[rng]") {
    // The C++ standard requires the 10000th consecutive invocation of a
    // default-constructed mt19937_64 (seed 5489) to produce 9981545732273789042.
    Rng r(5489);
    std::uint64_t last = 0;
    for (int i = 0; i < 10000; ++i) last = r.nextU64();
    CHECK(last == 9981545732273789042ULL);
}

TEST_CASE("deriveSeed golden values", "[rng]") {
    // Expected values computed with an independent implementation (Python):
    //
    //   M = 0xFFFFFFFFFFFFFFFF; G = 0x9E3779B97F4A7C15
    //   def mix(z):
    //       z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & M
    //       z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & M
    //       return z ^ (z >> 31)
    //   def derive(m, s, i):
    //       h = mix((m + G) & M)
    //       h = mix((h + G + s) & M)
    //       return mix((h + G + i) & M)
    //   # stream numbers: Fundamental=1, Noise=2, Informed=3, ArrivalOrder=7
    //   derive(0, 1, 0), derive(1, 2, 0), derive(1, 3, 2), derive(2**64-1, 7, 5)
    CHECK(deriveSeed(0, Stream::Fundamental, 0) == 10705738211186751225ULL);
    CHECK(deriveSeed(1, Stream::Noise, 0) == 16613338946343043936ULL);
    CHECK(deriveSeed(1, Stream::Informed, 2) == 377993022479266884ULL);
    CHECK(deriveSeed(std::numeric_limits<std::uint64_t>::max(), Stream::ArrivalOrder, 5) ==
          11540759009340234058ULL);
}

TEST_CASE("portable samplers: golden vectors from kSeed", "[rng]") {
    // rng.hpp documents uniform01, uniformInt, categorical and shuffle as portable
    // and bit-exact. Without a pinned sequence, a different valid algorithm (Lemire's
    // multiply-shift for uniformInt, a reversed Fisher-Yates) would pass every
    // statistical test. Expected values come from an independent Python
    // implementation of mt19937_64 and of the documented algorithms (the engine is
    // checked against the standard's 10000th output, 9981545732273789042 for seed
    // 5489):
    //
    //   M = (1 << 64) - 1
    //   class MT64:  # w=64 n=312 m=156 r=31 a=0xB5026F5AA96619E9 u=29
    //                # d=0x5555555555555555 s=17 b=0x71D67FFFEDA60000 t=37
    //                # c=0xFFF7EEE000000000 l=43 f=6364136223846793005
    //       def __init__(self, seed):
    //           self.mt = [seed & M] + [0] * 311
    //           for i in range(1, 312):
    //               p = self.mt[i - 1]
    //               self.mt[i] = (6364136223846793005 * (p ^ (p >> 62)) + i) & M
    //           self.i = 312
    //       def next(self):
    //           if self.i >= 312:
    //               for k in range(312):
    //                   x = (self.mt[k] & 0xFFFFFFFF80000000) | (self.mt[(k + 1) % 312] & 0x7FFFFFFF)
    //                   xa = (x >> 1) ^ (0xB5026F5AA96619E9 if x & 1 else 0)
    //                   self.mt[k] = self.mt[(k + 156) % 312] ^ xa
    //               self.i = 0
    //           y = self.mt[self.i]; self.i += 1
    //           y ^= (y >> 29) & 0x5555555555555555
    //           y ^= (y << 17) & 0x71D67FFFEDA60000
    //           y ^= (y << 37) & 0xFFF7EEE000000000
    //           y ^= y >> 43
    //           return y & M
    //   def uniform01_int(g): return g.next() >> 11            # u * 2^53
    //   def uniform_int(g, n):
    //       threshold = ((1 << 64) - n) % n                    # 2^64 mod n
    //       r = g.next()
    //       while r < threshold: r = g.next()
    //       return r % n
    //   def categorical(g, w):
    //       total = 0.0
    //       for x in w: total += x
    //       target = (g.next() >> 11) * 2.0 ** -53 * total
    //       cum = 0.0; last = 0
    //       for i, x in enumerate(w):
    //           if x > 0.0:
    //               cum += x; last = i
    //               if target < cum: return i
    //       return last
    //   def shuffle(g, items):                                  # Durstenfeld
    //       items = list(items)
    //       for i in range(len(items), 1, -1):
    //           j = uniform_int(g, i)
    //           items[i - 1], items[j] = items[j], items[i - 1]
    //       return items
    //   SEED = 20261112
    //   g = MT64(5489); [g.next() for _ in range(10000)][-1]  # 9981545732273789042
    //   g = MT64(SEED); print([uniform01_int(g) for _ in range(5)])
    //   g = MT64(SEED); print([uniform_int(g, 10) for _ in range(10)])
    //   g = MT64(SEED); print([uniform_int(g, 2**63 + 1) for _ in range(5)])  # rejects ~half
    //   g = MT64(SEED); print(shuffle(g, range(10)))
    //   g = MT64(SEED); print([categorical(g, [1.0, 0.0, 3.0, 6.0]) for _ in range(10)])
    SECTION("uniform01 as integers u * 2^53") {
        const std::uint64_t expected[] = {979657201973900ULL, 2445259280265482ULL,
                                          4269894333638192ULL, 3313103261752313ULL,
                                          2442417675344791ULL};
        Rng r(kSeed);
        for (const std::uint64_t e : expected) {
            CHECK(static_cast<std::uint64_t>(r.uniform01() * 0x1.0p53) == e);
        }
    }

    SECTION("uniformInt(10)") {
        const std::uint64_t expected[] = {8, 1, 7, 5, 9, 9, 8, 3, 3, 4};
        Rng r(kSeed);
        for (const std::uint64_t e : expected) CHECK(r.uniformInt(10) == e);
    }

    SECTION("uniformInt(2^63 + 1) exercises the rejection loop") {
        const std::uint64_t expected[] = {4356846958811800770ULL, 4009959737522885330ULL,
                                          775495017818919381ULL, 370650530881638212ULL,
                                          4430958786063643253ULL};
        Rng r(kSeed);
        for (const std::uint64_t e : expected) CHECK(r.uniformInt((1ULL << 63) + 1) == e);
    }

    SECTION("shuffle of 0..9") {
        const std::array<int, 10> expected{6, 7, 0, 2, 4, 9, 3, 1, 5, 8};
        std::array<int, 10> items{};
        for (int i = 0; i < 10; ++i) items[static_cast<std::size_t>(i)] = i;
        Rng r(kSeed);
        r.shuffle(items);
        CHECK(items == expected);
    }

    SECTION("categorical({1, 0, 3, 6})") {
        const std::size_t expected[] = {2, 2, 3, 2, 2, 3, 3, 2, 2, 2};
        const std::array<double, 4> weights{1.0, 0.0, 3.0, 6.0};
        Rng r(kSeed);
        for (const std::size_t e : expected) CHECK(r.categorical(weights) == e);
    }
}

TEST_CASE("deriveSeed: each input matters", "[rng]") {
    const std::uint64_t base = deriveSeed(7, Stream::Informed, 3);
    CHECK(deriveSeed(7, Stream::Informed, 3) == base);  // pure
    CHECK(deriveSeed(8, Stream::Informed, 3) != base);  // master only
    CHECK(deriveSeed(7, Stream::Noise, 3) != base);     // stream only
    CHECK(deriveSeed(7, Stream::Informed, 4) != base);  // index only
    CHECK(deriveSeed(7, Stream::Informed) == deriveSeed(7, Stream::Informed, 0));  // default
}

TEST_CASE("uniform01", "[rng]") {
    constexpr std::size_t n = 1'000'000;
    Rng r(kSeed);
    Rng raw(kSeed);

    double sum = 0.0;
    double sum_sq = 0.0;
    bool in_range = true;
    bool formula = true;
    for (std::size_t i = 0; i < n; ++i) {
        const double u = r.uniform01();
        in_range = in_range && u >= 0.0 && u < 1.0;
        formula = formula && u == static_cast<double>(raw.nextU64() >> 11) * 0x1.0p-53;
        sum += u;
        sum_sq += u * u;
    }
    CHECK(in_range);
    CHECK(formula);

    const double nd = static_cast<double>(n);
    const double mean = sum / nd;
    const double var = sum_sq / nd - mean * mean;
    // Mean: se = sqrt((1/12)/n). Variance: var of the sample variance is
    // (mu4 - sigma^4)/n with mu4 = 1/80, sigma^2 = 1/12, so (1/180)/n.
    CHECK(std::abs(mean - 0.5) < kSigmas * std::sqrt((1.0 / 12.0) / nd));
    CHECK(std::abs(var - 1.0 / 12.0) < kSigmas * std::sqrt((1.0 / 180.0) / nd));
}

TEST_CASE("uniformInt", "[rng]") {
    SECTION("n = 1 is always 0") {
        Rng r(kSeed);
        for (int i = 0; i < 1000; ++i) REQUIRE(r.uniformInt(1) == 0);
    }

    SECTION("results are in range") {
        const std::uint64_t ns[] = {7, (1ULL << 32) + 1, (1ULL << 63) + 1};
        for (const std::uint64_t n : ns) {
            Rng r(kSeed);
            bool ok = true;
            for (int i = 0; i < 100'000; ++i) ok = ok && r.uniformInt(n) < n;
            CHECK(ok);
        }
    }

    SECTION("large n is unbiased: modulo bias would double the low third") {
        // n = 3 * 2^62 = 0.75 * 2^64. Plain `raw % n` maps raw values in
        // [0, 2^62) and [n, 2^64) both to [0, 2^62), so that third would get
        // probability 1/2 instead of 1/3. Binomial: se = sqrt(p (1 - p) / m).
        constexpr std::size_t m = 300'000;
        const std::uint64_t n = 3ULL << 62;
        Rng r(kSeed);
        std::size_t low = 0;
        for (std::size_t i = 0; i < m; ++i) {
            if (r.uniformInt(n) < (1ULL << 62)) ++low;
        }
        const double md = static_cast<double>(m);
        const double p = 1.0 / 3.0;
        CHECK(std::abs(static_cast<double>(low) / md - p) <
              kSigmas * std::sqrt(p * (1.0 - p) / md));
    }

    SECTION("chi-square for n = 7") {
        // 6 degrees of freedom; 99.99% critical value 27.8563.
        constexpr std::uint64_t m = 700'000;
        Rng r(kSeed);
        std::array<std::uint64_t, 7> counts{};
        for (std::uint64_t i = 0; i < m; ++i) ++counts[r.uniformInt(7)];
        std::array<double, 7> probs{};
        probs.fill(1.0 / 7.0);
        CHECK(chiSquare(counts, probs, m) < kChi2Crit6Df);
    }
}

TEST_CASE("bernoulli", "[rng]") {
    SECTION("p = 0 never true, p = 1 always true") {
        Rng r(kSeed);
        bool any_true = false;
        bool all_true = true;
        for (int i = 0; i < 100'000; ++i) {
            any_true = any_true || r.bernoulli(0.0);
            all_true = all_true && r.bernoulli(1.0);
        }
        CHECK_FALSE(any_true);
        CHECK(all_true);
    }

    SECTION("p = 0.3 rate") {
        // Binomial: se of the rate = sqrt(p (1 - p) / n).
        constexpr std::size_t n = 1'000'000;
        Rng r(kSeed);
        std::size_t hits = 0;
        for (std::size_t i = 0; i < n; ++i) {
            if (r.bernoulli(0.3)) ++hits;
        }
        const double nd = static_cast<double>(n);
        CHECK(std::abs(static_cast<double>(hits) / nd - 0.3) <
              kSigmas * std::sqrt(0.3 * 0.7 / nd));
    }
}

TEST_CASE("normal", "[rng]") {
    constexpr std::size_t n = 1'000'000;
    Rng r(kSeed);
    const Moments m = sampleMoments(n, [&] { return r.normal(); });
    const double nd = static_cast<double>(n);
    CHECK(m.all_finite);
    // Standard errors for a standard normal sample: mean 1/sqrt(n), variance
    // sqrt(2/n), skewness sqrt(6/n), excess kurtosis sqrt(24/n).
    CHECK(std::abs(m.mean) < kSigmas / std::sqrt(nd));
    CHECK(std::abs(m.var - 1.0) < kSigmas * std::sqrt(2.0 / nd));
    CHECK(std::abs(m.skew) < kSigmas * std::sqrt(6.0 / nd));
    CHECK(std::abs(m.ex_kurt) < kSigmas * std::sqrt(24.0 / nd));
}

TEST_CASE("exponential", "[rng]") {
    constexpr std::size_t n = 1'000'000;
    constexpr double mean = 4.0;
    Rng r(kSeed);
    bool non_negative = true;
    const Moments m = sampleMoments(n, [&] {
        const double x = r.exponential(mean);
        non_negative = non_negative && x >= 0.0;
        return x;
    });
    const double nd = static_cast<double>(n);
    CHECK(m.all_finite);
    CHECK(non_negative);
    // Mean: se = mean/sqrt(n). Variance (= mean^2 = 16): the fourth central
    // moment is 9 mean^4, so var of the sample variance is 8 mean^4 / n.
    CHECK(std::abs(m.mean - mean) < kSigmas * mean / std::sqrt(nd));
    CHECK(std::abs(m.var - mean * mean) <
          kSigmas * std::sqrt(8.0 * mean * mean * mean * mean / nd));
}

TEST_CASE("lognormal", "[rng]") {
    constexpr std::size_t n = 1'000'000;
    constexpr double mu = 0.5;
    constexpr double sigma = 0.8;
    Rng r(kSeed);
    // log of a lognormal draw is Normal(mu, sigma): mean se = sigma/sqrt(n),
    // variance se = sigma^2 sqrt(2/n).
    const Moments m = sampleMoments(n, [&] { return std::log(r.lognormal(mu, sigma)); });
    const double nd = static_cast<double>(n);
    CHECK(m.all_finite);
    CHECK(std::abs(m.mean - mu) < kSigmas * sigma / std::sqrt(nd));
    CHECK(std::abs(m.var - sigma * sigma) < kSigmas * sigma * sigma * std::sqrt(2.0 / nd));

    // sigma = 0 is the constant exp(mu).
    Rng r0(kSeed);
    CHECK(r0.lognormal(mu, 0.0) == std::exp(mu));
}

TEST_CASE("poisson", "[rng]") {
    SECTION("lambda = 0 is always 0") {
        Rng r(kSeed);
        bool all_zero = true;
        for (int i = 0; i < 10'000; ++i) all_zero = all_zero && r.poisson(0.0) == 0;
        CHECK(all_zero);
    }

    // Mean and variance both equal lambda. se(mean) = sqrt(lambda/n). The fourth
    // central moment of Poisson is lambda + 3 lambda^2, so var of the sample
    // variance is (lambda + 2 lambda^2)/n.
    for (const double lambda : {0.5, 2.0, 30.0, 100.0}) {
        DYNAMIC_SECTION("lambda = " << lambda) {
            constexpr std::size_t n = 100'000;
            Rng r(kSeed);
            bool non_negative = true;
            const Moments m = sampleMoments(n, [&] {
                const std::int64_t k = r.poisson(lambda);
                non_negative = non_negative && k >= 0;
                return static_cast<double>(k);
            });
            const double nd = static_cast<double>(n);
            CHECK(non_negative);
            CHECK(std::abs(m.mean - lambda) < kSigmas * std::sqrt(lambda / nd));
            CHECK(std::abs(m.var - lambda) <
                  kSigmas * std::sqrt((lambda + 2.0 * lambda * lambda) / nd));
        }
    }
}

TEST_CASE("categorical", "[rng]") {
    SECTION("frequencies match weights {1, 0, 3, 6}") {
        // Probabilities 0.1, 0, 0.3, 0.6. Three positive categories: 2 degrees
        // of freedom; 99.99% critical value 18.4207. Index 1 must never occur.
        constexpr std::uint64_t m = 500'000;
        const std::array<double, 4> weights{1.0, 0.0, 3.0, 6.0};
        Rng r(kSeed);
        std::array<std::uint64_t, 4> counts{};
        for (std::uint64_t i = 0; i < m; ++i) ++counts[r.categorical(weights)];
        CHECK(counts[1] == 0);
        const std::array<std::uint64_t, 3> obs{counts[0], counts[2], counts[3]};
        const std::array<double, 3> probs{0.1, 0.3, 0.6};
        CHECK(chiSquare(obs, probs, m) < kChi2Crit2Df);
    }

    SECTION("a single positive weight is always returned") {
        Rng r(kSeed);
        const std::array<double, 4> a{0.0, 0.0, 2.5, 0.0};
        const std::array<double, 3> b{5.0, 0.0, 0.0};
        const std::array<double, 3> c{0.0, 0.0, 1e-300};
        const std::array<double, 1> d{0.7};
        bool ok = true;
        for (int i = 0; i < 100'000; ++i) {
            ok = ok && r.categorical(a) == 2;
            ok = ok && r.categorical(b) == 0;
            ok = ok && r.categorical(c) == 2;
            ok = ok && r.categorical(d) == 0;
        }
        CHECK(ok);
    }

    SECTION("zero-weight indices are never returned, including trailing ones") {
        Rng r(kSeed);
        const std::array<double, 5> w{0.1, 0.2, 0.0, 0.3, 0.0};
        bool ok = true;
        for (int i = 0; i < 200'000; ++i) {
            const std::size_t k = r.categorical(w);
            ok = ok && w[k] > 0.0;
        }
        CHECK(ok);
    }
}

TEST_CASE("shuffle", "[rng]") {
    SECTION("result is a permutation, on vector, array and span") {
        Rng r(kSeed);
        std::vector<int> v(50);
        for (int i = 0; i < 50; ++i) v[static_cast<std::size_t>(i)] = i;
        r.shuffle(v);
        std::array<int, 50> seen{};
        for (const int x : v) ++seen[static_cast<std::size_t>(x)];
        bool perm = true;
        for (const int c : seen) perm = perm && c == 1;
        CHECK(perm);

        std::array<int, 10> a{};
        for (int i = 0; i < 10; ++i) a[static_cast<std::size_t>(i)] = i;
        r.shuffle(a);
        std::array<int, 10> seen_a{};
        for (const int x : a) ++seen_a[static_cast<std::size_t>(x)];
        bool perm_a = true;
        for (const int c : seen_a) perm_a = perm_a && c == 1;
        CHECK(perm_a);

        std::vector<int> backing{0, 1, 2, 3, 4, 5, 6, 7};
        r.shuffle(std::span<int>(backing).subspan(2, 5));
        CHECK(backing[0] == 0);  // outside the span: untouched
        CHECK(backing[1] == 1);
        CHECK(backing[7] == 7);
        std::array<int, 8> seen_s{};
        for (const int x : backing) ++seen_s[static_cast<std::size_t>(x)];
        bool perm_s = true;
        for (const int c : seen_s) perm_s = perm_s && c == 1;
        CHECK(perm_s);
    }

    SECTION("empty and single-element ranges are fine and consume nothing") {
        Rng r(kSeed);
        Rng ref(kSeed);
        std::vector<int> empty;
        std::array<int, 1> one{42};
        r.shuffle(empty);
        r.shuffle(one);
        CHECK(one[0] == 42);
        CHECK(r.nextU64() == ref.nextU64());
    }

    SECTION("all 6 permutations of 3 elements are equally likely") {
        // 5 degrees of freedom; 99.99% critical value 25.7448.
        constexpr std::uint64_t m = 600'000;
        Rng r(kSeed);
        std::array<std::uint64_t, 6> counts{};
        for (std::uint64_t i = 0; i < m; ++i) {
            std::array<int, 3> p{0, 1, 2};
            r.shuffle(p);
            // Lehmer-style index: distinct for each of the 6 permutations.
            const std::size_t idx = static_cast<std::size_t>(p[0] * 2 + (p[1] > p[2] ? 1 : 0));
            ++counts[idx];
        }
        for (const std::uint64_t c : counts) REQUIRE(c > 0);
        std::array<double, 6> probs{};
        probs.fill(1.0 / 6.0);
        CHECK(chiSquare(counts, probs, m) < kChi2Crit5Df);
    }

    SECTION("same seed gives the same permutation") {
        std::vector<int> identity(100);
        for (int i = 0; i < 100; ++i) identity[static_cast<std::size_t>(i)] = i;
        std::vector<int> a = identity;
        std::vector<int> b = identity;
        Rng r1(kSeed);
        Rng r2(kSeed);
        r1.shuffle(a);
        r2.shuffle(b);
        CHECK(a == b);
        CHECK(a != identity);
    }
}

TEST_CASE("fixed consumption counts", "[rng]") {
    constexpr std::uint64_t k = 1000;

    // After k calls of a sampler documented to consume `count` outputs, the
    // generator must be exactly k * count raw outputs along.
    auto check = [&](std::uint64_t count, auto&& call) {
        Rng r(kSeed);
        Rng ref(kSeed);
        for (std::uint64_t i = 0; i < k; ++i) call(r);
        advance(ref, k * count);
        return r.nextU64() == ref.nextU64();
    };

    CHECK(check(1, [](Rng& r) { (void)r.uniform01(); }));
    CHECK(check(1, [](Rng& r) { (void)r.bernoulli(0.5); }));
    CHECK(check(2, [](Rng& r) { (void)r.normal(); }));
    CHECK(check(1, [](Rng& r) { (void)r.exponential(3.0); }));
    CHECK(check(2, [](Rng& r) { (void)r.lognormal(0.1, 0.2); }));
    CHECK(check(1, [](Rng& r) {
        const std::array<double, 3> w{1.0, 0.0, 2.0};
        (void)r.categorical(w);
    }));
    CHECK(check(1, [](Rng& r) { (void)r.poisson(0.0); }));  // lambda == 0 consumes one
}

TEST_CASE("poisson consumes k + 1 raw outputs when it returns k", "[rng]") {
    // Knuth's method draws Poisson(lambda) + 1 uniforms, one engine output each.
    for (const double lambda : {0.5, 2.0, 30.0, 100.0}) {
        INFO("lambda " << lambda);
        Rng r(kSeed);
        Rng ref(kSeed);
        bool in_step = true;
        for (int i = 0; i < 1000; ++i) {
            const std::int64_t k = r.poisson(lambda);
            advance(ref, static_cast<std::uint64_t>(k) + 1);
            in_step = in_step && r.nextU64() == ref.nextU64();  // both move one further
        }
        CHECK(in_step);
    }
}

TEST_CASE("determinism", "[rng]") {
    Rng a(kSeed);
    Rng b(kSeed);
    const std::array<double, 3> w{1.0, 2.0, 3.0};
    bool same = true;
    for (int i = 0; i < 1000; ++i) {
        same = same && a.nextU64() == b.nextU64();
        same = same && a.uniform01() == b.uniform01();
        same = same && a.uniformInt(1000) == b.uniformInt(1000);
        same = same && a.bernoulli(0.4) == b.bernoulli(0.4);
        same = same && a.normal() == b.normal();
        same = same && a.exponential(2.0) == b.exponential(2.0);
        same = same && a.lognormal(0.0, 1.0) == b.lognormal(0.0, 1.0);
        same = same && a.poisson(5.0) == b.poisson(5.0);
        same = same && a.categorical(w) == b.categorical(w);
    }
    CHECK(same);

    Rng s = Rng::forStream(11, Stream::Informed, 2);
    Rng t(deriveSeed(11, Stream::Informed, 2));
    bool same_stream = true;
    for (int i = 0; i < 100; ++i) same_stream = same_stream && s.nextU64() == t.nextU64();
    CHECK(same_stream);
}

TEST_CASE("streams are independent", "[rng]") {
    constexpr std::size_t n = 100'000;
    constexpr std::uint64_t master = 424'242;
    // Pearson r of independent uniforms has se about 1/sqrt(n); bound 5/sqrt(n).
    const double bound = kSigmas / std::sqrt(static_cast<double>(n));

    auto draws = [&](Rng r) {
        std::vector<double> v;
        v.reserve(n);
        for (std::size_t i = 0; i < n; ++i) v.push_back(r.uniform01());
        return v;
    };

    const auto noise = draws(Rng::forStream(master, Stream::Noise));
    const auto fundamental = draws(Rng::forStream(master, Stream::Fundamental));
    const auto next_master = draws(Rng::forStream(master + 1, Stream::Noise));
    CHECK(std::abs(pearson(noise, fundamental)) < bound);
    CHECK(std::abs(pearson(noise, next_master)) < bound);
}
