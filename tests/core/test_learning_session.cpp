#include "equilibrium/learn/learning_session.hpp"

#include <catch2/catch_approx.hpp>
#include <catch2/catch_test_macros.hpp>

#include <cstddef>
#include <cstdint>
#include <limits>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

#include "diverge_fixture.hpp"
#include "equilibrium/learn/frozen.hpp"
#include "equilibrium/rng.hpp"
#include "learn_test_config.hpp"

// LearningSession and validateLearn (ADR-011 s3, s8). Fabricated RunOutcomes give expected
// values computed here from the run and account indices.

using equilibrium::Config;
using equilibrium::EngineStatus;
using equilibrium::EpisodeResult;
using equilibrium::LearnConfig;
using equilibrium::LearningSession;
using equilibrium::PayoffEstimator;
using equilibrium::Rng;
using equilibrium::RunOutcome;
using equilibrium::Stream;
namespace lt = equilibrium::learn_test;

namespace {

constexpr std::size_t kAccounts = 5;  // noise + 4 seats

LearnConfig learnConfig() {
    LearnConfig c;
    c.learning_seats = lt::kSeats;
    c.learning_seed = 99;
    c.first_episode_seed = 60'000;
    c.estimator = PayoffEstimator::Edge;
    c.eta = 2.0;
    c.scale = 100.0;
    return c;
}

double pnl(std::size_t run, std::size_t account) {
    return 1000.0 * static_cast<double>(run) + static_cast<double>(account);
}
double edge(std::size_t run, std::size_t account) {
    return 10.0 * static_cast<double>(run) + static_cast<double>(account);
}

RunOutcome fabricated(std::size_t run) {
    RunOutcome outcome;
    outcome.stats.trades = static_cast<std::int64_t>(run);
    outcome.summaries.resize(kAccounts);
    for (std::size_t s = 0; s < kAccounts; ++s) {
        outcome.summaries[s].agent = equilibrium::AgentId{static_cast<std::uint32_t>(s)};
        outcome.summaries[s].final_pnl_fund = pnl(run, s);
        outcome.summaries[s].edge_fund = edge(run, s);
        outcome.summaries[s].mean_sq_inventory = static_cast<double>(s);
    }
    return outcome;
}

// 25 runs, with the deviation that equals the played profile reproducing run 0.
std::vector<RunOutcome> fabricatedRuns(const std::vector<std::size_t>& played) {
    std::vector<RunOutcome> runs;
    for (std::size_t j = 0; j < 25; ++j) runs.push_back(fabricated(j));
    runs[1 + played[0]] = runs[0];
    runs[1 + 12 + played[1]] = runs[0];
    return runs;
}

std::vector<double> uniform12() { return std::vector<double>(12, 1.0); }

void checkUntouched(const LearningSession& session) {
    for (std::size_t i = 0; i < 2; ++i) {
        CHECK(session.learner(i).updates() == 0);
        for (const double r : session.learner(i).cumulativeRegret()) CHECK(r == 0.0);
    }
    CHECK(session.clips() == equilibrium::ClipCounts{});
}

}  // namespace

TEST_CASE("validateLearn accepts a valid config and reports each broken rule", "[learn]") {
    const Config base = lt::base();
    CHECK(equilibrium::validateLearn(base, learnConfig()).empty());

    auto fields = [&base](const LearnConfig& c) {
        std::vector<std::string> names;
        for (const auto& e : equilibrium::validateLearn(base, c)) names.push_back(e.field);
        return names;
    };
    const double inf = std::numeric_limits<double>::infinity();
    const double nan = std::numeric_limits<double>::quiet_NaN();

    LearnConfig c = learnConfig();
    c.learning_seats = {};
    CHECK(fields(c) == std::vector<std::string>{"learning_seats"});
    c.learning_seats = {3, 1};  // not strictly increasing
    CHECK(fields(c) == std::vector<std::string>{"learning_seats[1]"});
    c.learning_seats = {1, 1};
    CHECK(fields(c) == std::vector<std::string>{"learning_seats[1]"});
    c.learning_seats = {1, 4};  // out of range
    CHECK(fields(c) == std::vector<std::string>{"learning_seats[1]"});
    c.learning_seats = {0};  // a fixed-spread maker
    CHECK(fields(c) == std::vector<std::string>{"learning_seats[0]"});

    for (const double eta : {-1.0, inf, nan}) {
        c = learnConfig();
        c.eta = eta;
        CHECK(fields(c) == std::vector<std::string>{"eta"});
    }
    for (const double scale : {0.0, -5.0, inf, nan}) {
        c = learnConfig();
        c.scale = scale;
        CHECK(fields(c) == std::vector<std::string>{"scale"});
    }

    Config broken = base;
    broken.run.steps = 0;
    const auto errors = equilibrium::validateLearn(broken, learnConfig());
    REQUIRE_FALSE(errors.empty());
    CHECK(errors.front().field == "run.steps");
}

TEST_CASE("LearningSession is move-only and seeds episode e with first_episode_seed + e",
          "[learn]") {
    static_assert(!std::is_copy_constructible_v<LearningSession>);
    static_assert(!std::is_copy_assignable_v<LearningSession>);
    static_assert(std::is_move_constructible_v<LearningSession>);
    const LearningSession session(lt::base(), learnConfig());
    CHECK(session.episodeSeed(0) == 60'000);
    CHECK(session.episodeSeed(41) == 60'041);
    CHECK(session.voidedEpisodes() == 0);
}

TEST_CASE("LearningSession: episodeConfigs are the profileConfigs of the profile", "[learn]") {
    const Config base = lt::base();
    const LearningSession session(base, learnConfig());
    const std::vector<std::size_t> profile{2, 11};
    const auto configs = session.episodeConfigs(profile, 60'007);
    REQUIRE(configs.size() == 25);
    CHECK(configs == equilibrium::profileConfigs(base, lt::kSeats, profile, 60'007));
    CHECK(configs[0].run.seed == 60'007);
}

TEST_CASE("LearningSession: learner streams are keyed by seat index and advance", "[learn]") {
    LearningSession session(lt::base(), learnConfig());
    Rng first = Rng::forStream(99, Stream::Learner, 1);
    Rng second = Rng::forStream(99, Stream::Learner, 3);
    std::vector<std::vector<std::size_t>> drawn;
    for (int e = 0; e < 30; ++e) {
        const auto profile = session.sampleProfile();  // uniform mixes: nothing is applied
        REQUIRE(profile.size() == 2);
        CHECK(profile[0] == first.categorical(uniform12()));
        CHECK(profile[1] == second.categorical(uniform12()));
        drawn.push_back(profile);
    }
    CHECK(drawn[0] != drawn[1]);
}

TEST_CASE("LearningSession: assemble maps seat i to summaries[i + 1] under both estimators",
          "[learn]") {
    const LearningSession session(lt::base(), learnConfig());
    const std::vector<std::size_t> played{4, 7};
    const auto runs = fabricatedRuns(played);
    const EpisodeResult result = session.assemble(60'003, played, runs);
    CHECK(result.episode_seed == 60'003);
    CHECK(result.played == played);
    CHECK_FALSE(result.halted);
    CHECK(result.played_reproduced);
    CHECK(result.conserved);
    REQUIRE(result.u.size() == 2);
    REQUIRE(result.u_other.size() == 2);
    for (std::size_t i = 0; i < 2; ++i) {
        const std::size_t account = lt::kSeats[i] + 1;
        const double penalty = 2.0 * static_cast<double>(account);
        REQUIRE(result.u[i].size() == 12);
        REQUIRE(result.u_other[i].size() == 12);
        for (std::size_t k = 0; k < 12; ++k) {
            const std::size_t run = k == played[i] ? 0 : 1 + 12 * i + k;
            CHECK(result.u[i][k] == edge(run, account) - penalty);
            CHECK(result.u_other[i][k] == pnl(run, account) - penalty);
        }
    }
}

TEST_CASE("LearningSession: a run that does not reproduce the played run changes nothing",
          "[learn]") {
    const std::vector<std::size_t> played{4, 7};
    for (int variant = 0; variant < 3; ++variant) {
        LearningSession session(lt::base(), learnConfig());
        auto runs = fabricatedRuns(played);
        RunOutcome& repeat = runs[1 + 12 + played[1]];
        if (variant == 0) repeat.stats.trades += 1;
        if (variant == 1) repeat.summaries[0].final_pnl_mid += 1.0;  // not a learner's account
        if (variant == 2) repeat.summaries[4].fills += 1;
        const EpisodeResult result = session.assemble(60'000, played, runs);
        CHECK_FALSE(result.played_reproduced);
        CHECK_FALSE(result.halted);
        session.apply(result);
        checkUntouched(session);
        CHECK(session.voidedEpisodes() == 0);
    }
}

TEST_CASE("LearningSession: a halted run voids the episode for every learner", "[learn]") {
    const std::vector<std::size_t> played{4, 7};
    LearningSession session(lt::base(), learnConfig());

    auto runs = fabricatedRuns(played);
    runs[2].status = EngineStatus::LedgerOverflow;
    const EpisodeResult halted = session.assemble(60'000, played, runs);
    CHECK(halted.halted);
    session.apply(halted);
    checkUntouched(session);
    CHECK(session.voidedEpisodes() == 1);

    // A halt before the first snapshot leaves no summaries at all.
    runs = fabricatedRuns(played);
    runs[0].summaries.clear();
    runs[1 + played[0]] = runs[0];
    runs[1 + 12 + played[1]] = runs[0];
    const EpisodeResult empty = session.assemble(60'001, played, runs);
    CHECK(empty.halted);
    session.apply(empty);
    checkUntouched(session);
    CHECK(session.voidedEpisodes() == 2);
}

TEST_CASE("LearningSession: integrity counts sum over the runs and CONS-T is checked", "[learn]") {
    const std::vector<std::size_t> played{4, 7};
    const LearningSession session(lt::base(), learnConfig());
    auto runs = fabricatedRuns(played);
    for (std::size_t j = 0; j < runs.size(); ++j) {
        runs[j].stats = {};
        runs[j].stats.orders_submitted = 1;
        runs[j].stats.trades = 2;
        runs[j].stats.noise_orders = 3;
        runs[j].stats.noise_dropped_price = 4;
        runs[j].stats.noise_expired = 5;
        runs[j].stats.rejected_orders = 6;
        runs[j].stats.rejected_cancels = 7;
        runs[j].stats.maker_marketable = 8;
    }
    runs[3].summaries[1].final_inventory = 5;
    runs[3].summaries[2].final_inventory = -5;
    runs[3].summaries[1].final_cash = -40;
    runs[3].summaries[2].final_cash = 40;
    const EpisodeResult ok = session.assemble(60'000, played, runs);
    CHECK(ok.conserved);
    CHECK(ok.integrity.orders_submitted == 25);
    CHECK(ok.integrity.trades == 50);
    CHECK(ok.integrity.noise_orders == 75);
    CHECK(ok.integrity.noise_dropped_price == 100);
    CHECK(ok.integrity.noise_expired == 125);
    CHECK(ok.integrity.rejected_orders == 150);
    CHECK(ok.integrity.rejected_cancels == 175);
    CHECK(ok.integrity.maker_marketable == 200);

    runs[3].summaries[2].final_cash = 41;
    CHECK_FALSE(session.assemble(60'000, played, runs).conserved);
    runs[3].summaries[2].final_cash = 40;
    runs[3].summaries[2].final_inventory = -4;
    CHECK_FALSE(session.assemble(60'000, played, runs).conserved);
}

TEST_CASE("LearningSession: apply scales, clips and updates each learner", "[learn]") {
    LearnConfig config = learnConfig();
    config.scale = 4.0;
    LearningSession session(lt::base(), config);
    EpisodeResult result;
    result.played = {1, 2};
    result.u = {{8, 2, -8, 0, 1, 1, 1, 1, 1, 1, 1, 1}, {0, 0, 2, 4, 0, 0, 0, 0, 0, 0, 0, -6}};
    result.u_other = result.u;
    session.apply(result);

    // Scaled by 4: learner 0 = {1*, 0.5, -1*, 0, 0.25...}, two clips; learner 1 = {.., 0.5, 1,
    // .., -1*}, one clip (4 / 4 = 1 exactly is not a clip).
    CHECK(session.clips() == equilibrium::ClipCounts{24, 1, 2});
    const auto r0 = session.learner(0).cumulativeRegret();
    CHECK(r0[0] == 0.5);
    CHECK(r0[1] == 0.0);
    CHECK(r0[2] == -1.5);
    CHECK(r0[3] == -0.5);
    CHECK(r0[4] == -0.25);
    const auto r1 = session.learner(1).cumulativeRegret();
    CHECK(r1[0] == -0.5);
    CHECK(r1[2] == 0.0);
    CHECK(r1[3] == 0.5);
    CHECK(r1[11] == -1.5);
    CHECK(session.learner(0).updates() == 1);
    CHECK(session.learner(0).playedFrequencies()[1] == 1.0);
    CHECK(session.learner(1).playedFrequencies()[2] == 1.0);
}

TEST_CASE("LearningSession: real episodes reproduce, conserve and are deterministic", "[learn]") {
    auto play = [] {
        LearnConfig config = learnConfig();
        config.eta = 0.01;
        config.scale = 500.0;
        LearningSession session(lt::base(), config);
        std::vector<EpisodeResult> results;
        for (std::int64_t e = 0; e < 4; ++e) {
            const auto profile = session.sampleProfile();
            const std::uint64_t seed = session.episodeSeed(e);
            std::vector<RunOutcome> runs;
            for (const Config& c : session.episodeConfigs(profile, seed)) {
                runs.push_back(equilibrium::runSummaries(c));
            }
            results.push_back(session.assemble(seed, profile, runs));
            session.apply(results.back());
        }
        std::vector<double> regrets;
        for (std::size_t i = 0; i < 2; ++i) {
            const auto r = session.learner(i).cumulativeRegret();
            regrets.insert(regrets.end(), r.begin(), r.end());
        }
        return std::pair{results, regrets};
    };
    const auto a = play();
    const auto b = play();
    CHECK(a.first == b.first);
    CHECK(a.second == b.second);
    for (const EpisodeResult& r : a.first) {
        CHECK(r.played_reproduced);
        CHECK(r.conserved);
        CHECK_FALSE(r.halted);
        CHECK(r.integrity.maker_marketable == 0);
        CHECK(r.integrity.rejected_orders == 0);
        CHECK(r.integrity.rejected_cancels == 0);
        CHECK(r.integrity.trades > 0);
    }
}

TEST_CASE("LearningSession: diverged runs are counted over every run, also of a halted episode",
          "[learn][divergence]") {
    const std::vector<std::size_t> played{4, 7};
    LearningSession session(lt::base(), learnConfig());
    CHECK(session.assemble(60'000, played, fabricatedRuns(played)).diverged_runs == 0);

    auto runs = fabricatedRuns(played);
    runs[2].max_reference_gap = 1'000.5;
    runs[9].builder_violations = 3;
    runs[24].consistent = false;
    EpisodeResult result = session.assemble(60'000, played, runs);
    CHECK(result.diverged_runs == 3);
    CHECK(result.played_reproduced);
    session.apply(result);
    checkUntouched(session);
    CHECK(session.voidedEpisodes() == 0);

    // A halted run that also diverged: nothing at all, not even the voided count.
    runs[2].status = EngineStatus::LedgerOverflow;
    result = session.assemble(60'000, played, runs);
    CHECK(result.halted);
    CHECK(result.diverged_runs == 3);
    session.apply(result);
    checkUntouched(session);
    CHECK(session.voidedEpisodes() == 0);

    for (RunOutcome& run : runs) run.max_reference_gap = 2'000.0;
    CHECK(session.assemble(60'000, played, runs).diverged_runs == 25);
}

TEST_CASE("LearningSession: the reproduce check compares the divergence fields too",
          "[learn][divergence]") {
    const std::vector<std::size_t> played{4, 7};
    const LearningSession session(lt::base(), learnConfig());
    for (int variant = 0; variant < 3; ++variant) {
        auto runs = fabricatedRuns(played);
        RunOutcome& repeat = runs[1 + 12 + played[1]];
        if (variant == 0) repeat.max_reference_gap = 1.0;
        if (variant == 1) repeat.builder_violations = 1;
        if (variant == 2) repeat.consistent = false;
        CHECK_FALSE(session.assemble(60'000, played, runs).played_reproduced);
    }
}

TEST_CASE("LearningSession: a real diverging episode is counted and updates nothing",
          "[learn][divergence]") {
    namespace dt = equilibrium::diverge_test;
    LearnConfig config = learnConfig();
    config.learning_seats = {dt::kDealerSeat};
    config.scale = 500.0;
    LearningSession session(dt::base(), config);
    const auto play = [&session](std::uint64_t seed) {
        const std::vector<std::size_t> profile = session.sampleProfile();
        std::vector<RunOutcome> runs;
        std::int64_t expected = 0;
        for (const Config& c : session.episodeConfigs(profile, seed)) {
            runs.push_back(equilibrium::runSummaries(c));
            expected += equilibrium::diverged(runs.back()) ? 1 : 0;
        }
        const EpisodeResult result = session.assemble(seed, profile, runs);
        CHECK(result.diverged_runs == expected);
        CHECK(result.played_reproduced);
        return result;
    };

    const EpisodeResult quiet = play(dt::kQuietSeed);
    CHECK(quiet.diverged_runs == 0);

    const EpisodeResult diverging = play(dt::kSeed);
    CHECK(diverging.diverged_runs >= 2);  // strategies 7 and 10
    session.apply(diverging);
    CHECK(session.learner(0).updates() == 0);
    CHECK(session.clips() == equilibrium::ClipCounts{});
    CHECK(session.voidedEpisodes() == 0);
}
