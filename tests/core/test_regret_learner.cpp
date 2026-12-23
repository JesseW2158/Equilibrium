#include "equilibrium/learn/regret_learner.hpp"

#include <catch2/catch_approx.hpp>
#include <catch2/catch_test_macros.hpp>

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <vector>

#include "equilibrium/rng.hpp"

// Tolerances are fixed from theory before any run. Unconditional regret matching with
// per-step regret increments in [-2, 2] over n actions has E[max_k R_k^+ / T] <= 2 sqrt(n/T),
// so eps = 2 sqrt(n / T) is the tolerance on the average regret. An action that is worse than
// another by at least `gap` every step then has played frequency at most eps / gap. The
// average mix differs from the played frequencies by sampling noise of standard deviation at
// most 0.5 / sqrt(T); four of those is the slack on it.

using equilibrium::RegretLearner;
using equilibrium::Rng;

namespace {

double eps(std::size_t n, std::int64_t t) {
    return 2.0 * std::sqrt(static_cast<double>(n) / static_cast<double>(t));
}

double slack(std::int64_t t) { return 4.0 * 0.5 / std::sqrt(static_cast<double>(t)); }

}  // namespace

TEST_CASE("RegretLearner: a new learner is uniform with zero regret", "[learn]") {
    const RegretLearner learner(4);
    CHECK(learner.numActions() == 4);
    CHECK(learner.updates() == 0);
    CHECK(learner.averageRegret() == 0.0);
    CHECK(learner.mix() == std::vector<double>(4, 0.25));
    CHECK(learner.averageMix() == std::vector<double>(4, 0.25));
    CHECK(learner.playedFrequencies() == std::vector<double>(4, 0.25));
    REQUIRE(learner.cumulativeRegret().size() == 4);
    for (const double r : learner.cumulativeRegret()) CHECK(r == 0.0);
    CHECK(RegretLearner(1).mix() == std::vector<double>{1.0});
}

TEST_CASE("RegretLearner: exact regret arithmetic on a hand case", "[learn]") {
    RegretLearner learner(3);
    // Played 0: R += {1, 3, -2} - 1 = {0, 2, -3}; the mix in force was uniform.
    learner.update(std::vector<double>{1.0, 3.0, -2.0}, 0);
    CHECK(learner.cumulativeRegret()[0] == 0.0);
    CHECK(learner.cumulativeRegret()[1] == 2.0);
    CHECK(learner.cumulativeRegret()[2] == -3.0);
    CHECK(learner.mix() == std::vector<double>{0.0, 1.0, 0.0});
    CHECK(learner.averageRegret() == 2.0);
    // Played 1: R += {4, 0, 2} - 0 = {4, 2, -1}; the mix in force was {0, 1, 0}.
    learner.update(std::vector<double>{4.0, 0.0, 2.0}, 1);
    CHECK(learner.cumulativeRegret()[0] == 4.0);
    CHECK(learner.cumulativeRegret()[1] == 2.0);
    CHECK(learner.cumulativeRegret()[2] == -1.0);
    CHECK(learner.updates() == 2);
    CHECK(learner.mix()[0] == Catch::Approx(4.0 / 6.0));
    CHECK(learner.mix()[1] == Catch::Approx(2.0 / 6.0));
    CHECK(learner.mix()[2] == 0.0);
    CHECK(learner.averageRegret() == 2.0);
    // Average of the mixes in force: (uniform + {0, 1, 0}) / 2.
    const auto avg = learner.averageMix();
    CHECK(avg[0] == Catch::Approx(1.0 / 6.0));
    CHECK(avg[1] == Catch::Approx(4.0 / 6.0));
    CHECK(avg[2] == Catch::Approx(1.0 / 6.0));
    CHECK(learner.playedFrequencies() == std::vector<double>{0.5, 0.5, 0.0});
}

TEST_CASE("RegretLearner: the mix stays uniform while no regret is positive", "[learn]") {
    RegretLearner learner(3);
    for (int i = 0; i < 5; ++i) {
        learner.update(std::vector<double>{1.0, 0.0, -1.0}, 0);  // the best action is played
        CHECK(learner.mix() == std::vector<double>(3, 1.0 / 3.0));
    }
    CHECK(learner.averageRegret() == 0.0);
}

TEST_CASE("RegretLearner: the mix is invariant to a positive rescaling of payoffs", "[learn]") {
    RegretLearner a(3);
    RegretLearner b(3);
    Rng payoffs(11);
    Rng plays(12);
    for (int i = 0; i < 200; ++i) {
        std::vector<double> u{payoffs.uniform01(), payoffs.uniform01(), payoffs.uniform01()};
        const auto played = static_cast<std::size_t>(plays.uniformInt(3));
        a.update(u, played);
        for (double& x : u) x *= 3.7;
        b.update(u, played);
        for (std::size_t k = 0; k < 3; ++k) {
            CHECK(a.mix()[k] == Catch::Approx(b.mix()[k]).margin(1e-9));
        }
    }
}

TEST_CASE("RegretLearner: sample is one categorical draw from the current mix", "[learn]") {
    RegretLearner learner(3);
    learner.update(std::vector<double>{0.0, 1.0, 3.0}, 0);
    Rng used(5);
    Rng reference(5);
    const std::vector<double> mix{0.0, 0.25, 0.75};
    for (int i = 0; i < 50; ++i) {
        CHECK(learner.sample(used) == reference.categorical(mix));
    }
}

TEST_CASE("RegretLearner: converges to the best action of a fixed payoff vector", "[learn]") {
    constexpr std::int64_t kT = 10'000;
    constexpr double kGap = 0.3;  // best 0.5, second best 0.2
    const std::vector<double> u{0.1, 0.5, -0.3, 0.2};
    RegretLearner learner(4);
    Rng rng(1);
    for (std::int64_t t = 0; t < kT; ++t) learner.update(u, learner.sample(rng));
    CHECK(learner.averageRegret() <= eps(4, kT));
    CHECK(learner.playedFrequencies()[1] >= 1.0 - eps(4, kT) / kGap);
    CHECK(learner.averageMix()[1] >= 1.0 - eps(4, kT) / kGap - slack(kT));
    CHECK(learner.mix()[1] == 1.0);
}

TEST_CASE("RegretLearner: a strictly dominated action loses all weight", "[learn]") {
    constexpr std::int64_t kT = 100'000;
    RegretLearner learner(3);
    Rng rng(2);
    Rng payoffs(3);
    for (std::int64_t t = 0; t < kT; ++t) {
        const double x = payoffs.uniform01() - 0.5;
        const double y = payoffs.uniform01() - 0.5;
        learner.update(std::vector<double>{x, y, x - 0.5}, learner.sample(rng));
    }
    CHECK(learner.averageRegret() <= eps(3, kT));
    CHECK(learner.playedFrequencies()[2] <= eps(3, kT) / 0.5);
    CHECK(learner.averageMix()[2] <= eps(3, kT) / 0.5 + slack(kT));
    CHECK(learner.mix()[2] == 0.0);
}

TEST_CASE("RegretLearner: prisoner's dilemma self-play goes to the dominant action", "[learn]") {
    // Row's payoff u[own][other], C = 0, D = 1; D is better than C by at least 0.2.
    constexpr double u[2][2] = {{0.6, 0.0}, {1.0, 0.2}};
    constexpr std::int64_t kT = 100'000;
    RegretLearner a(2);
    RegretLearner b(2);
    Rng ra(4);
    Rng rb(5);
    for (std::int64_t t = 0; t < kT; ++t) {
        const std::size_t x = a.sample(ra);
        const std::size_t y = b.sample(rb);
        a.update(std::vector<double>{u[0][y], u[1][y]}, x);
        b.update(std::vector<double>{u[0][x], u[1][x]}, y);
    }
    for (const RegretLearner* learner : {&a, &b}) {
        CHECK(learner->averageRegret() <= eps(2, kT));
        CHECK(learner->playedFrequencies()[0] <= eps(2, kT) / 0.2);
        CHECK(learner->averageMix()[0] <= eps(2, kT) / 0.2 + slack(kT));
    }
}

TEST_CASE("RegretLearner: matching pennies self-play goes to the uniform mix", "[learn]") {
    // Value 0, so the two exploitabilities |2q - 1| + |2p - 1| <= eps_1 + eps_2 = 2 eps.
    constexpr std::int64_t kT = 100'000;
    RegretLearner a(2);
    RegretLearner b(2);
    Rng ra(6);
    Rng rb(7);
    for (std::int64_t t = 0; t < kT; ++t) {
        const std::size_t x = a.sample(ra);
        const std::size_t y = b.sample(rb);
        const double match_y = y == 0 ? 1.0 : -1.0;
        const double match_x = x == 0 ? 1.0 : -1.0;
        a.update(std::vector<double>{match_y, -match_y}, x);
        b.update(std::vector<double>{-match_x, match_x}, y);
    }
    for (const RegretLearner* learner : {&a, &b}) {
        CHECK(learner->averageRegret() <= eps(2, kT));
        CHECK(std::abs(learner->playedFrequencies()[0] - 0.5) <= eps(2, kT));
        CHECK(std::abs(learner->averageMix()[0] - 0.5) <= eps(2, kT) + slack(kT));
    }
}

TEST_CASE("RegretLearner: rock-paper-scissors self-play goes to the uniform mix", "[learn]") {
    // Value 0, so each exploitability is at most 2 eps, and |q_k - 1/3| <= that exploitability.
    constexpr std::int64_t kT = 100'000;
    auto payoffAgainst = [](std::size_t other) {
        std::vector<double> u(3, 0.0);
        u[(other + 1) % 3] = 1.0;
        u[(other + 2) % 3] = -1.0;
        return u;
    };
    RegretLearner a(3);
    RegretLearner b(3);
    Rng ra(8);
    Rng rb(9);
    for (std::int64_t t = 0; t < kT; ++t) {
        const std::size_t x = a.sample(ra);
        const std::size_t y = b.sample(rb);
        a.update(payoffAgainst(y), x);
        b.update(payoffAgainst(x), y);
    }
    for (const RegretLearner* learner : {&a, &b}) {
        CHECK(learner->averageRegret() <= eps(3, kT));
        for (std::size_t k = 0; k < 3; ++k) {
            CHECK(std::abs(learner->playedFrequencies()[k] - 1.0 / 3.0) <= 2.0 * eps(3, kT));
            CHECK(std::abs(learner->averageMix()[k] - 1.0 / 3.0) <= 2.0 * eps(3, kT) + slack(kT));
        }
    }
}
