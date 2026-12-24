# ADR-011: The regret-matching learner in Phase 4c: grid, payoff, episodes, evaluation, interfaces

**Status:** Accepted (draft 9, 2026-12-22). Drafts 4-7 apply the Codex second-opinion rounds 1-4; Codex round 5 APPROVED draft 7. Advisor review 1 (draft 1) and review 2 (draft 2), Opus 5.5: CHANGES REQUIRED each time; every item applied here (record `.10x/reviews/phase-4c-advisor-reviews.md`). The user decided U1-U3 on 2026-12-17 (decisions.md): U1 (a), U2 four runs, U3 the pilot rule. Advisor review 3 (draft 7): CHANGES REQUIRED, applied in draft 8 (B3, decisions.md U3 wording differed from s2, was then pending the user). On 2026-12-22 the user approved the s2 wording of U3 (B3 closed, decisions.md), and the rule that pilot mode refuses `--plumbing` was added to s8 and s9. Advisor review 4 (Opus 5.6, 2026-12-22): CHANGES REQUIRED, 5 blocking (interfaces, pilot and mix provenance, rehearsal of the evaluation analysis), all applied in draft 9; the s8 headers are approved for implementation with them. The advisor re-read draft 9 and approved it with one more fix (`--expect-learn-hash` required), applied.
**Date:** 2026-12-17
**Spec:** sections 4.8, 4.9, Phase 4c; ADR-003, ADR-004, ADR-005, ADR-006, ADR-007, ADR-009, ADR-010

## Context

Phase 4b froze the competitive dealer (ADR-010) and failed A-NULL: with no informed trading the dealer's `a` is about 2.24 ticks (1.43 in a dealer-free field), so a floor `w = f a` is mostly not adverse selection. The user chose option E on 2026-12-17 (decisions.md): the 4c floor axis is f in {0, 1}.

No learner code exists. Phase 4c builds `RegretLearner` (ADR-005), the counterfactual episode loop, frozen-mix evaluation, `--mode learn` and `--mode evaluate`, and the checks of spec 4.9. ADR-005 left `lambda` (so `eta`), the scale `S` and its pilot, and the measured cost to 4c. ADR-006 leaves the re-tune of the focal baseline on `u` (carry-forward ii) and which checks run on seeds disjoint from learning. The handoff leaves carry-forward (vi).

## Decision

### 1. The strategy grid (amends ADR-007's grid and ADR-010 s4)

- 12 strategies: placement {Improve, Join, Behind} x s {1, 4} x f {0, 1}, each a `QuoteParams` (`dealer/quote_params.hpp`; no new strategy type).
- Index `k = 4 * p + 2 * si + fi`, p = 0, 1, 2 for Improve, Join, Behind; si = 0, 1 for s = 1, 4; fi = 0, 1 for f = 0, 1. Fixed here; every output uses it.
- f = 0 gives `w = 0.5` (no-cross only). f = 1 is ADR-007 as frozen in 4b. `CompetitiveDealerConfig::floor_multiplier` already accepts 0.
- Every other dealer value is 4b's frozen D config (handoff item 1), except `sigma_half_life_steps` = 1e6 instead of 100, in all four populations (user, 2026-12-23; the sigma feedback defect in decisions.md). With no fixed-spread maker, an estimate of 100 steps' memory follows a mid that the dealer's own quotes move, and the price can run away. Over 10,000 steps the estimate stays close to its prior, so the skew does not respond to volatility: this is not 4b's dealer, and 4b's results are not quoted for it.
- **Distinctness, before any learning run:** ADR-010 s4's 10% rule on all 12 (pairs differing only in f; pairs differing only in placement or only in s, at f = 0 and at f = 1). Shadow tool on B10, focal seat 4, seeds 1,400-1,499, 10,000 steps. A failing pair flags the grid "not fully distinct" and goes to the user; nothing is changed to make it pass. If any pair is a behavioural duplicate, the duplicate effectively starts with extra probability mass under the uniform initial mix; that is reported with the result. The shadow tool gains f = 0 as a candidate; `phase4b_distinct` takes the candidate set as a parameter (no copy of its logic).

### 2. Payoff

- `u_i = P_i - eta * mean_t(q_i,t^2)`, where `P_i` is either `pnl_fund_T` (ADR-005 as written) or the edge `E_i` (ADR-009 s6). **Which one is decision U3, settled by a rule fixed here and applied to the pilot (s5).**
- *Why either is valid:* `pnl_fund_T = E + H` with E[H] = 0 for any strategy (ADR-009): V is a martingale and every counterfactual's `q_{t-1}` is fixed before `V_t`, so each profile's payoff, and each within-seed difference between two counterfactuals, has the same expectation on E as on `pnl_fund_T`. Edge and PnlFund therefore define the same expected unscaled payoff game. Their realized regrets, clipped payoffs and learning trajectories can differ (a maximum over deviations is not unbiased, and clipping is not linear). Check 1 describes realized training performance; check 3b assesses an approximate CCE of the expected game.
- *Variance:* H dominates for seats that do not skew (4b D0 pnl_fund CI +-20.8k against E +-2.0k; B10 +-25.5k against +-3.0k), but not at 4b's on-grid point D (s = 1: +-1.70k against +-1.85k). The gain on the grid is not established.
- **Rule (U3, decided):** after U1 fixes eta and before any learning run, each pilot (s5) computes, for each learner i and each unordered pair k < k' (66 pairs), the sample sd across its 100 seeds of the within-seed difference u_i(k) - u_i(k') under each estimator, at that run's eta. The statistic is the median, over every (pilot, learner, pair) of population F's four pilots, of log(sd_Edge / sd_PnlFund). If it is below 0, Edge is used for every learning run of the population; otherwise PnlFund (ADR-005 as written; a tie goes to it). (The pool holds 66 x (1 + 4 + 2 + 1) = 528 pairs; the median of an even count is the mean of the two middle values.) Numerical cases, fixed now: the log-ratio is computed as log(sd_Edge) - log(sd_PnlFund), never as a ratio; a pair with both sds 0 is a tie (log-ratio 0; a behavioural duplicate, also reported by the distinctness run); a pair with exactly one sd 0 stops the aggregator as a defect and goes to the user; if S would be 0 or non-finite, the aggregator also stops and goes to the user before any learning run. S (s5) is then computed from the selected estimator's u. Each pilot writes the sds; the aggregator (s5 b) writes the statistic; neither writes a mean of any payoff or difference. The choice is recorded in decisions.md before the first learning run and never revisited. Both estimators' per-evaluation values are written (`EpisodeResult::u_other`, s8) and reported, with the frozen-mix evaluations, but the unselected one never triggers a rerun or a change. Stated limitation: the sds are measured at uniform profiles, not at the concentrated mixes of late learning; that costs efficiency only, not validity.
- The edge moves into the core (ADR-009 s1 anticipated this), with the runner's summation order kept (E per trade in execution order, H per step; never E = pnl_fund - H), so `summary.csv` stays byte-identical: `AgentSummary` gains `edge_fund` and `inventory_fund`, computed in `SummaryAccumulator`. No constructor change is needed (q_0 = 0, so H's first term is 0 whatever V_0 is); the header change is the two fields, private members, and `[[nodiscard]] bool consistent() const noexcept` on `SummaryAccumulator`, which keeps the runner's release-build check on account indices (an out-of-range index sets it false instead of being undefined behaviour; `writeSummaryRows` still refuses when it is false; the tests move with it). The runner's `EdgeAccumulator` is removed in favour of it.
- **Scaled payoff:** `u_hat = clamp(u / S, -1, 1)`, clips counted by sign over every evaluation (ADR-005).
- **`eta = (lambda / 2) * sigma_V^2 * T`** (ADR-005). For population F, `sigma_V^2` is the stationary per-step variance of V in ticks at the opening price: 10,000^2 x (pi_q sigma_quiet^2 + pi_s sigma_stressed^2), pi_s = p_qs / (p_qs + p_sq) = 1/11, so 12.727 ticks^2. At T = 10,000, **eta = 63,636 x lambda** (12.727 x 10,000 / 2). The stationary mix is used; the start in the quiet regime changes the run average by under 1%. The penalty assumes q is unrelated to the regime; stressed steps carry 25 times the variance, so a dealer holding more inventory in stress is under-penalised. Stated, not corrected. **lambda is decision U1.**
- **Information boundary (ADR-003):** the payoff uses V, through `pnl_fund_T` or `edge_fund`. The learner is an outer loop that acts only between episodes; nothing reaches any agent's `act()`. ADR-005's payoff already used V. The consequence, stated in the writeup: the learner learns from a signal a real dealer would observe only with delay and noise.

### 3. Episodes and seeds (amends ADR-005's "episode e uses seed e" and the ADR-006 note of 2026-11-26, "the e-th training seed outside both reserved ranges")

- Episode e (e = 0, 1, ...) uses seed `first_episode_seed + e`, with `first_episode_seed` = 60,000 for every non-plumbing learning run (a plumbing learn run may use 1,950-1,999; s8); the runner refuses any other value in a non-plumbing learn run. 60,000-99,999 is training (ADR-006), outside both reserved ranges and disjoint from the 1,000-49,999 pool, so every 4c check run on the pool or on reserved seeds is disjoint from learning. At most 40,000 episodes.
- Each learning seat's Rng is `Rng::forStream(L, Stream::Learner, seat index)`, created once per learning run and advanced across episodes (ADR-005), not rebuilt per episode. Each episode every learning seat samples k_i from its mix with it; the played profile is run; then, for each learner i and each k, the profile with seat i at k and the others as played: 1 + 12N runs in a fixed order (`episodeConfigs`, s8). The run with k = played_i must reproduce the played run exactly: the whole `RunOutcome` (status, stats, every summary).
- **A reproduce failure stops the learning run** (checked at runtime in every build, not by assert). It is a determinism defect, found and fixed before any rerun from episode 0. The pilot and deviations apply the same comparison (entry (i, played_i) against entry [0]) and report the count.
- **An interrupted learning run** (crash, power, kill) is rerun whole from episode 0 with the same L, S, E, estimator and build; the partial directory is kept and reported. It is not a second attempt.
- **A halted run (LedgerOverflow) voids the episode for every learner:** no update, counted, reported. Any non-zero count is a bug hunt before results are read, and a halted learning episode voids the evaluation attempt that uses the run.
- **A diverged run** (amended 2026-12-23, advisor review 6) is one with a builder violation, an inconsistent estimator or accumulator, or a largest |reference price - fundamental| above 1,000 ticks (or not finite) at any step. The limit is for populations with informed traders, as all four are; without them the price is not tied to V. Undiverged 4b and 4c runs stay below 200.
  - **Learn and pilot** stop at the first episode or seed with a diverged run, with exit code 4. The episode is left out, nothing is learned from it, `complete` stays false, and the pilot writes no `pilot.json`. The partial directory is kept.
  - **Evaluate and deviations** finish, then exit with code 4; the attempt is void.
  - An episode is never voided for divergence and no seed is dropped, because that would select on the outcome.
  - After a stop the user decides. L does not change, and a change to the dealer applies to all four populations and repeats everything from distinctness on.
  - **Stability test** before the pilot, with its limits committed before it runs (`.10x/sanity/phase-4c-stability-thresholds.md`).
- **Integrity counts over every run of a learning run:** `maker_marketable`, `rejected_orders`, `rejected_cancels` (each expected 0), and CONS-T (final inventories and cash each sum to 0). Any non-zero count is a bug hunt before results are read.
- 10,000 steps per episode (the anchored horizon, ADR-009 s8). Every estimator resets per episode (each run builds new agents).
- **E (the number of episodes)** is fixed from the plumbing timing (learning on 1,950-1,999, evaluation on 1,600-1,699), recorded before the first learning run, never extended after any regret is seen. The four runs cost (1 + 12) + (1 + 48) + (1 + 24) + (1 + 12) = 100 engine runs per episode index, 10,000 steps each. The plumbing timing measures all four populations and the evaluation workload (checks 3 and 3b, summary-only deviations; full logs only for the profiles that checks 4-6 read). The rule from timing to E is: the user states a wall-clock budget after seeing the timing and before any learning run, and E is the largest multiple of 500 that fits it at the measured throughput, at most 40,000, the same E for all four runs. If the budget cannot cover E = 500 plus the evaluation workload, nothing is learned and the user decides. No extra learning seed L is run in 4c (U2: four runs).
- One learning seed L per learning run, fixed and recorded with lambda before the pilot. A run is never repeated with another L; every run made is reported. L draws on `Stream::Learner` only; the pilot and frozen-mix evaluation draw on separate streams (`Stream::FrozenProfile`, `Stream::JointSample`; s8), so no value of L can reuse an evaluation draw.

### 4. Learning runs (spec Phase 4c, 4.9; ADR-006)

1. **Fixed-field run (first):** population F's traders, three fixed-spread makers at 16 and one learning competitive dealer at seat 4 (4b's D layout, with s1's half-life). Its environment is stationary, so it is the end-to-end test of the loop: the average mix should concentrate on a best response. Its frozen mix is Phase 6's fixed-field adaptive maker (ADR-006).
2. **All-learners runs:** F's traders plus N learning competitive dealers, traders first (ADR-009 s3), N = 4 (main), then 2 and 1 (check 5).
- Payoff setting per run: U1. Frozen mixes are also scored at eta(lambda = gamma / quote_qty) on the evaluation seeds (no learning), reported only.
- The informed-light regime's learning runs, if Phase 6 needs them, are decided with that population before Phase 6.

### 5. The pilot for S and U3

- On seeds 1,500-1,599, at each run's population and eta: per seed, a profile from `drawProfile` with uniform mixes, and its 1 + 12N configs from `profileConfigs`, run with `runSummaries`. One pilot per learning run.
- S = 2 x max |u| over the pilot, under the estimator selected by the s2 rule. Recorded before learning.
- **Two stages.** (a) Each pilot (`--mode pilot`, s8) writes its provenance (seeds, steps, learning seats, eta, config hash, git commit; halt, integrity and reproduce-failure counts) and, under both estimators: for each learner and pair k < k', the within-seed difference sd, the ordinary (n-1) sample sd (the mean is used internally but never written, logged or returned; blindness comes from what is written), and the signed extrema max u and min u over its evaluations. It writes no estimator choice and no S. (b) After all four pilots, one aggregator (`python -m equilibrium_analysis.pilot_select`, reading the four pilot files) computes the pooled median of s2, selects the estimator, and writes `pilot_select.json`: the statistic, its counts (pairs, ties), the estimator, and S per learning run = 2 x max |u| of that run's pilot under the selected estimator. The mean of any payoff or difference is never written, logged or returned by either stage. Because the choice is never revisited, the aggregator first checks its inputs and stops, writing nothing, unless: there are exactly four files, whose config hashes are the four expected ones (fixed field, N = 4, 2, 1; passed as arguments and recorded in decisions.md before the first pilot); each holds exactly seeds 1,500-1,599 at 10,000 steps; eta and the git commit are the same in all four and no commit is `-dirty`; and every halt, integrity and reproduce-failure count is 0. Each refusal has a test. Tests: the output keys of both stages; a fixture where three of the four pilots favour PnlFund but the pooled median selects Edge (fixed field 66 pairs at log-ratio +1, N = 4 264 pairs at -2, N = 2 132 at +1, N = 1 66 at +1: pooled median -0.5), which catches majority voting and medians of pilot medians; both sds 0 (a tie); exactly one sd 0 (the aggregator stops); S = 0 or non-finite (the aggregator stops). A plumbing learn run (`--plumbing`, s8) writes wall time, integrity counts and the sampled profiles, never u, u_other, mixes or regrets; plumbing evaluate and deviations runs write their normal files, and the analysis rehearsal on them reports no check statistic (s7, Rehearsal).
- Clip rate: clipped evaluations over 12N per non-voided episode (one evaluation per (learner, k); the duplicate played runs are not counted again). If more than 0.1% of a learning run's evaluations clip (read from `clip.json`, s8), S is reset once to 2 x max |u| over the pilot and that run's evaluations (`max_abs_u` in the same file, so neither the mixes nor the payoffs are opened), and the learning run is rerun from episode 0 with the same L and seeds before any result is read. This amends ADR-005 (clip rule: S reset from the pilot plus the discarded run, instead of redoing the pilot). The reset uses the discarded run's payoff range, which is information from its episodes; only S changes, and the mix is invariant to S except through clipping. The discarded attempt's metadata (S, clip counts, episodes reached) is kept and reported. A second breach stops the run and goes to the user. Halt and integrity counts apply to pilot and evaluation runs as to learning runs.

### 6. Carry-forward items

- **(ii):** once eta is fixed, the focal fixed-spread baseline is re-tuned on `u = P - eta * mean_sq_inventory` by recomputation from 4a's tuning data (701-900), no new seeds, recorded (ADR-006 note). U1 gives eta = 0, so this is 4b's baseline unchanged. That baseline was selected on the edge E (ADR-009 s4); if U3 selects PnlFund for the learner, the baseline's selection criterion (E) is stated beside every comparison.
- **(i), (iii), (v), (vii):** stated with every result as in 4b; (v) is covered by the population re-check (s7). **(iv), "whether 4c needs a corrected floor", is closed by option E** (decisions.md 2026-12-17).
- **(vi) is closed.** Check 6's benchmark is the V-based adverse component (ADR-007 note, ADR-010 s11), not a fixed-spread width, so the extended 4a grid is not run. 4a's diagonal maximum stays reported as censored context.

### 7. The checks (numbers in `.10x/sanity/phase-4c-thresholds.md`, committed alone before the first learning run)

Definitions are fixed here; thresholds, CIs and n in the thresholds file.

1. **Regret** (learning episodes). Two quantities, both reported against e: (i) the algorithm's scaled regret, `max(0, max_k R_k) / e_ok` in u_hat units, where e_ok counts non-voided episodes; (ii) the raw realized regret, the same statistic recomputed from the stored unscaled payoff matrices in u units. Correctness of the implementation is established by the deterministic tests (s9), not by this trajectory. The trajectory is compared with the expectation bound for regret matching with increments in [-2, 2], E[max_k R_k^+ / T] <= 2 sqrt(12 / T), reported, not gated (a single trajectory can exceed an expectation bound; average regret need not fall monotonically). After an S reset (s5) the bound is labelled a reference curve only: the replacement S depends on the discarded trajectory. The content is the size of epsilon: raw epsilon in u units, beside the range of that learner's 12 mean counterfactual payoffs over the second half of the episodes; when that range is below 1e-9 x S the ratio is reported as undefined, never as small. The in-sample claim is restricted to the 12-strategy game on the training episodes; the statistical claim about an epsilon-CCE of the expected game is check 3b, on seeds disjoint from learning.
2. **Stability** (learning episodes): the L1 distance between each learner's average mix at e and at e/2. Also reported, to tell convergence from cycling: a last-iterate window diagnostic (the mean of the mixes in force over the last 10% of episodes against the previous 10%), the path of the last-iterate mix, and the empirical frequencies of played actions beside `averageMix`.
3. **Exploitability** (evaluation seeds; the fixed field and N = 4, 2, 1): per seed, the profile is drawn once from the frozen mixes (`drawProfile`), and seat i is run at each of the 12 k through `profileConfigs`; the draws are keyed by seat, so the other seats are held by construction. Per k, the paired per-seed difference d_k = u_i(k) - sum_j sigma_i(j) u_i(j). Exploitability is max_k mean(d_k) (the maximum outside the average: the deviator does not know the seed), reported as an upward-biased point estimate. One-sided bounds for every mean(d_k): upper bounds at the item's level without Bonferroni, lower bounds with Bonferroni over the 12 x N (seat, k) pairs of the population. *(Amended 2026-12-22, advisor review 5, before any 4c run; it replaces simultaneous two-sided CIs. The largest individual upper bound is already a valid upper bound for max_k E[d_k], since it fails only if the bound of the true maximiser fails; a lower bound needs the correction because any one of them can trigger "against".)* Read against a tolerance delta in u units, stated in the thresholds file before the first learning run: epsilon_upper = max(0, max upper bound); all upper bounds <= delta is evidence of an approximate equilibrium; any lower bound > delta is evidence against; otherwise inconclusive (a pass by lack of power is not a pass). Whether any CI lies entirely above 0 is reported as a separate diagnostic. Primary: u at eta = 0 (U1). Secondary, reported only: eta(b) = 63.4. A d_k with zero sample sd is inconclusive in both directions (a zero sample sd does not show zero variance: a rare large gain or loss can be missed on every seed) unless its payoff difference is structurally zero. d_k is structurally 0 only when k is the evaluated seat's sole positive-probability strategy (check 3) or the only strategy it played in non-voided episodes (check 3b), strategies being compared by index k (the 12 `QuoteParams` are distinct by construction); empirical quote agreement, including the distinctness run, does not establish it. A structurally identical deviation has gain 0 exactly. Otherwise a zero-sample-variance d_k prevents a "supports" verdict and cannot by itself establish "against"; another deviation with a valid simultaneous lower bound above delta still can. Check 3b has one exception, stated there. Tests: constant positive observations, constant zero observations, structural identity, and "against" established by another valid deviation. Tests on fixed arrays: the weighted baseline sum_j sigma_i(j) u_i(j), the maximum taken outside the mean, and each of the three outcomes (supports, against, inconclusive). An approximate-Nash diagnostic for independent frozen marginals, labelled as such: freezing each seat at its own average destroys the correlation in joint play that check 1's claim is about.
3b. **Out-of-sample CCE gain** (evaluation seeds; N = 4, 2): the same paired d_k, but the profile on each seed is drawn from the empirical joint distribution of play (a played profile sampled uniformly from the learning run's episodes.jsonl, with a recorded sampling stream), not from independent marginals, and d_k = u_i(k) - u_i(played profile). This is check 1's object on seeds disjoint from learning, and the basis of the quantitative CCE claim. Voided episodes are not sampled. The same bounds and delta reading as check 3. The multiplicity family across populations, checks 3 and 3b, and payoff variants is stated in the thresholds file.
    - **Concentrated play (added 2026-12-23, before any learning run).** If a seat's sampled strategy is k on every evaluation seed, and k is not its only strategy in the non-voided episodes, d_k is 0 on every seed because the sample never drew the others. Its mean over the joint distribution is at most 2 B (1 - p_k) in absolute value. p_k is the exact share of non-voided episodes in which the seat played k, and B is the larger of the run's S and the largest |u| of any learner in the run's non-voided episodes. This assumes only that no expected payoff exceeds B in absolute value. Both upper bounds (t and bootstrap) are set to that number and the lower bound to its negative, so the pair can never establish "against". The rule applies to the payoff the learner trained on, at eta = 0. The reported variants keep the zero-variance rule. The report marks the pair "concentrated" with 1 - p_k, B and the bound, and the item also gives its reading without this rule. Reason: a learner that settles on one strategy would otherwise fail through sampling alone. The change can only turn "inconclusive" into "supports". Known limit: with only one or two draws of another strategy the t bound applies, and it can under-cover a rare gain close to B.
4. **Ho-Stoll** (evaluation seeds, frozen mixes, N = 4 and N = 2, from `quotes.csv`). Cross-sectional within a step, never pooled across steps (price levels and inventories both drift with V). For each step and side on which at least two dealers post, each pair of posting dealers is concordant if their order by inventory before the act agrees with their order by posted price on that side, discordant if it is reversed, and tied otherwise. Per seed, gamma_side = (C - D) / (C + D) over all such pairs and steps (Goodman-Kruskal gamma), with its tie rate and C + D reported; a seed with C + D = 0 is excluded and counted; the minimum number of eligible seeds is stated in the thresholds file. The seed is the unit, with a CI across seeds. Prediction: gamma < 0 on both sides. The quotes compared are those resting at the end of the maker phase, before arrivals; they equal the submitted quotes whenever rejected_orders and maker_marketable are 0 (integrity items), which the analysis checks per seed. Reported beside it, in the spec's form: the share of qualifying steps in which the dealer with the largest inventory holds the best ask among dealers (credit 1/m when m dealers tie there), against 1/n_posting, and likewise the shortest dealer and the best bid. Eligibility, fixed now: a step qualifies on a side only if at least two dealers post on that side; a dealer with no order on a side is not posting on that side; when several dealers tie for the largest (or smallest) inventory, each tied dealer holding the best price gets credit 1/(m x t) for t tied extremes, and a step where all posting dealers have equal inventory does not qualify. With s in {1, 4} the shift moves quotes against inventory by construction, so the check tests whether that survives placement, the floor, post-only and rival interaction.
5. **Competitive limit** (evaluation seeds, frozen mixes from N = 1, 2, 4): the dealers' mean quoted spread (from `quotes.csv`) and net profit per share, m_0 = s(V_t - p) on their fills, as N goes 1, 2, 4. A seed on which the dealers have no fill has no m_0; it is excluded and counted, and a per-seed difference across N uses only seeds with fills at both N. Learning runs across N are not paired; the evaluations are: N = 1, 2, 4 run on the same seeds share the fundamental, noise and trader streams, so differences are taken per seed (valid whatever the MakerOrder shuffle length; the pairing is looser).
6. **Realized per-share edge above the competitive benchmark** (evaluation seeds, frozen mixes, N = 4). Primary statistic: the dealers' pooled per-share edge against V on their own fills, m_0 = s(V_t - p) = s(c_t - p) + s(V_t - c_t) (ADR-009 s6). On those fills "spread above 2a + 1 tick" is "m_0 above 0.5 tick", so the test is the CI of m_0 against 0.5. The 0.5-tick threshold is fixed; the adverse component it is compared with is measured on the fills and varies with which trades execute. The equivalence holds for the fill-weighted effective spread and adverse component on the dealers' own fills, not for the quoted spread; the adverse component is itself endogenous (a different policy executes different trades). Any reading about market power or collusion is qualified accordingly. Equal expected totals under Edge and PnlFund do not make per-share ratios equal when executed quantity is random; m_0 is computed from fills, independently of the payoff estimator. m_0 is a ratio of sums within each seed (qty-weighted over the dealers' fills); the seed is the unit across seeds. Reported beside it, in the spec's form: the dealers' mean quoted spread against 2a + 1, with the endogeneity stated (adverse selection per share rises with depth: 4a's H, -4.83 to -21.26 per share from w = 1 to 8). Residual bias, stated now: the only non-zero floor is f = 1, at the dealer's a (3.48 in 4b's D, against a V-based adverse part of 1.89), so weight on f = 1 widens quotes because the grid is coarse. The mass on f = 1, and on join and behind (price-matching rules), is reported with the result. Strategies are chosen per episode and cannot condition on rivals' history, so "collusion" here means a supra-competitive outcome, not a punishment scheme.

**Also reported:** ANCHOR, CAPSHARE and ST3 (Phase 3 definitions) in each frozen population (fixed field, N = 1, 2, 4); adding or removing makers changes the population (ADR-009 s8).

**Gating and seeds.** Checks 3 and 4-6 and the population items run once on the reserved block 51,200-51,399 (n = 200), from frozen mixes, and check 3b from the joint distribution of play, after every learning run has finished; a void rerun takes 51,400-51,599, which the manifest lacks until a void is declared (Guards). Which of checks 1-6 are gated is stated in the thresholds file. Plumbing for the evaluation pipeline uses pool seeds 1,600-1,699, in plumbing mode (`--plumbing`, s8).

**Rehearsal.** The evaluation analysis must not run for the first time on the reserved block. Plumbing evaluate and deviations read committed synthetic inputs in the real file formats (`configs/phase4c/plumbing/`: uniform mixes for each population, and an `episodes.jsonl` with at least one voided episode), marked `"synthetic": true`. Plumbing mode refuses inputs without the mark and every other mode refuses inputs with it, so learned mixes can never be previewed on pool seeds. The whole analysis of checks 3-6 and the population items runs end to end on those outputs and prints and writes only completion, integrity counts and timings, never a statistic. A failure path voids or fails an item; it never crashes the analysis (4b's process rule).

**Void and crash rules.** The thresholds file also fixes, before the first learning run: the void conditions; whether a void in one population or mode voids all of them; how a missing seed is treated; and the crash rule (a job that dies is rerun whole with the same build and inputs if none of its output was read; otherwise it is a void).

**Guards: one manifest.** `configs/seeds.json` is the single definition: for each mode (learn, plumbing, pilot, shadow, evaluate, deviations), the closed intervals of seeds it may use. It also carries `reserved` and `test_from`: `seeds.py` derives RESERVED and TEST_FROM from it, and `apps/dealer_tools/shadow.cpp` (which hardcodes 1200-1299 and 1900-1999 near lines 322-327) reads the manifest's shadow intervals, the third reader. `dealer_tools measure` keeps its own 4b guard (measure.cpp) and is not used in 4c. The attempt block 51,200-51,399 is allowed only in evaluate and deviations, and only once the thresholds file is committed: Python checks that the file is committed; the runner checks only that it exists and records its FNV-1a 64 hash in run_meta.json (the runner's existing hash; Python records SHA-256 of the same file with `hashlib`). The void block 51,400-51,599 is absent from `configs/seeds.json` until a void is declared; adding it is a separate commit recorded in decisions.md with the void reason (ADR-006). Learn: 60,000-99,999; plumbing: 1,950-1,999 and 1,600-1,699; pilot: 1,500-1,599; shadow: 1,400-1,499 for the 4c distinctness run, plus 1,200-1,299 (4b's distinctness, for its reruns) and 1,900-1,949 (shadow plumbing; the tests that use 1,999 move). The 4c distinctness analysis requires exactly 1,400-1,499. 1,300-1,399 is held; test seeds (1,000,000 and up) and 50,500-50,999 are in no interval. Both `seeds.py` and the C++ runner (apps layer, which may read files; the core never does) load this one file (the runner finds it through a source-directory path compiled in, not a flag, and records its FNV-1a 64 hash in run_meta.json for 4c modes) and check that the whole requested interval, first + count - 1 computed with overflow checks, lies inside one allowed interval of the requested mode. Tests in both languages: acceptance at both ends of every interval, refusal one past each end, refusal of an interval that crosses a boundary, refusal of overflow.

**Order:** U1-U3 decided; lambda (so eta) and each learning run's L recorded in decisions.md; distinctness (1,400-1,499); pilot (1,500-1,599) per learning run, which fixes S and the estimator by the s2 rule; plumbing timing (learning on 1,950-1,999, evaluation on 1,600-1,699), which fixes E; E, S and the estimator recorded; thresholds file; predictions with their premises; REPRO; fixed-field run; N = 4, 2, 1; analysis code committed, tested, rehearsed on plumbing and advisor-reviewed (it may come earlier, never later); evaluation on the reserved block.

### 8. Interfaces (public headers; reviewed with this ADR)

New, `core/include/equilibrium/learn/` (standard library only; the dependency guard covers it; `learn/` is not on the agents/ or dealer/ include allowlist, so no agent can include it):

```cpp
// strategy_grid.hpp
inline constexpr std::size_t kNumStrategies = 12;
[[nodiscard]] QuoteParams strategyAt(std::size_t k);  // k < kNumStrategies; index rule of s1
[[nodiscard]] CompetitiveDealerConfig withStrategy(CompetitiveDealerConfig base, const QuoteParams& p);

// regret_learner.hpp  (unconditional regret matching, Hart and Mas-Colell 2000 s4(c))
class RegretLearner {
public:
    explicit RegretLearner(std::size_t num_actions);       // >= 1
    [[nodiscard]] std::size_t numActions() const noexcept;
    [[nodiscard]] std::vector<double> mix() const;          // prop. to max(R, 0); uniform if none > 0
    [[nodiscard]] std::size_t sample(Rng& rng) const;       // rng.categorical(mix()), one draw
    // payoffs.size() == numActions(), all finite; played < numActions().
    // R[k] += payoffs[k] - payoffs[played]; the mix in force before the update enters the average.
    void update(std::span<const double> payoffs, std::size_t played);
    [[nodiscard]] std::span<const double> cumulativeRegret() const noexcept;
    [[nodiscard]] std::vector<double> averageMix() const;   // time average of mixes; uniform before any update
    [[nodiscard]] std::vector<double> playedFrequencies() const;  // empirical; uniform before any update
    [[nodiscard]] double averageRegret() const;             // max(0, max_k R_k) / updates(); 0 before any
    [[nodiscard]] std::int64_t updates() const noexcept;
};

// payoff.hpp
enum class PayoffEstimator : std::uint8_t { PnlFund, Edge };   // U3
struct ClipCounts { std::int64_t evaluations = 0, clipped_high = 0, clipped_low = 0; };
[[nodiscard]] double payoff(const AgentSummary& seat, PayoffEstimator estimator, double eta);
[[nodiscard]] double scaledPayoff(double u, double scale, ClipCounts& counts);  // clamp(u / S, -1, 1)

// run.hpp
struct RunOutcome {
    EngineStatus status = EngineStatus::Running;
    EngineStats stats;
    std::vector<AgentSummary> summaries;   // id order, noise first: seat i is summaries[i + 1]
    bool operator==(const RunOutcome&) const = default;   // the reproduce check (s3)
};
[[nodiscard]] RunOutcome runSummaries(const Config& config);   // to config.run.steps

// learning_session.hpp
struct LearnConfig {
    std::vector<std::size_t> learning_seats;  // indices into Config::seats; each a CompetitiveDealerConfig
    std::uint64_t learning_seed = 0;          // L; required key
    std::uint64_t first_episode_seed = 60'000;
    PayoffEstimator estimator = PayoffEstimator::PnlFund;  // ADR-005 default; required key in learn.json
    double eta = 0.0;                         // >= 0; required key
    double scale = 0.0;                       // S > 0; required key (0 fails validateLearn)
    bool operator==(const LearnConfig&) const = default;
};
// Empty iff: validate(base) is empty; learning_seats is non-empty, strictly increasing, in range, and
// each names a CompetitiveDealerConfig seat; eta is finite and >= 0; scale is finite and > 0.
[[nodiscard]] std::vector<ConfigError> validateLearn(const Config& base, const LearnConfig& config);
struct EpisodeResult {
    std::uint64_t episode_seed = 0;
    std::vector<std::size_t> played;          // one k per learner
    std::vector<std::vector<double>> u;       // [learner][k], unscaled, selected estimator
    std::vector<std::vector<double>> u_other; // [learner][k], the unselected estimator (reported only)
    bool halted = false;                      // any run halted: no update
    bool played_reproduced = true;            // whole RunOutcome equal (status, stats, every summary)
    EngineStats integrity;                    // summed over the episode's runs
    bool conserved = true;                    // CONS-T on every run
    bool operator==(const EpisodeResult&) const = default;
};
class LearningSession {   // move-only (it owns the learners' Rngs)
public:
    LearningSession(Config base, LearnConfig config);       // precondition: validateLearn() is empty
    [[nodiscard]] std::uint64_t episodeSeed(std::int64_t e) const noexcept;
    [[nodiscard]] std::vector<std::size_t> sampleProfile(); // one draw per learner, own stream
    // The 1 + 12N configs of an episode, in a fixed order: the played profile, then learner-major,
    // k-minor. Calls profileConfigs (frozen.hpp).
    [[nodiscard]] std::vector<Config> episodeConfigs(std::span<const std::size_t> profile,
                                                     std::uint64_t seed) const;
    // runs[j] is the outcome of episodeConfigs(...)[j]. Handles a halt before the first snapshot
    // (empty summaries): the episode is halted.
    [[nodiscard]] EpisodeResult assemble(std::uint64_t seed, std::span<const std::size_t> profile,
                                         std::span<const RunOutcome> runs) const;
    // Scaled update; skipped if halted (a voided episode still consumes its seed and profile draws).
    // Does nothing if halted or !played_reproduced, in every build; the runner stops the run on
    // !played_reproduced (s3).
    void apply(const EpisodeResult& result);
    [[nodiscard]] const RegretLearner& learner(std::size_t i) const;
    [[nodiscard]] const ClipCounts& clips() const noexcept;
    [[nodiscard]] std::int64_t voidedEpisodes() const noexcept;
};

// frozen.hpp  (the pilot, evaluate, deviations, checks 3-6, Phase 6, the demo; LearningSession::episodeConfigs)
// Each learning seat's k is drawn once per seed by Rng::forStream(seed, Stream::FrozenProfile, seat)
// .categorical(mix), so one seat's draw does not depend on another seat's mix, and the other seats are
// held in a deviation by construction (no override). Returns one k per learning seat.
// Preconditions: mixes[j] belongs to learning_seats[j], has kNumStrategies entries, all finite and
// >= 0, sum > 0; each mix is normalized once on load (runner) and the same probabilities are used for
// sampling and for check 3's weighted baseline sum_j sigma_i(j) u_i(j). (Check 3b subtracts the
// sampled joint profile's realized payoff u_i(a) instead; a fixture where the two baselines differ
// tests it.)
[[nodiscard]] std::vector<std::size_t> drawProfile(std::span<const std::size_t> learning_seats,
                                                   std::span<const std::vector<double>> mixes,
                                                   std::uint64_t seed);
// The 1 + 12N configs of a profile, played profile first, then learner-major, k-minor: base with
// run.seed = seed and each learning seat's QuoteParams replaced. profile[j] < kNumStrategies is the k
// of learning_seats[j] (a Config::seats index); entry (learner i, k) is the played profile with seat i
// at k. The pilot, evaluate ([0] only), deviations --source frozen (drawProfile, then profileConfigs)
// and --source joint (the sampled profile, then profileConfigs) all use this one path.
[[nodiscard]] std::vector<Config> profileConfigs(const Config& base,
                                                 std::span<const std::size_t> learning_seats,
                                                 std::span<const std::size_t> profile,
                                                 std::uint64_t seed);
```

`runSummaries` is reentrant: no static mutable state in the core (the `--threads` test covers it). It returns no dealer diagnostics beyond the divergence fields below, so `floor_violations` is checked in evaluate only.

**Divergence fields (added 2026-12-23, advisor review 6; header change approved by the orchestrator):**

```cpp
// run_summary.hpp, SummaryAccumulator: largest |reference_price - fundamental| over the snapshots
// accumulated; 0 before the first. A non-finite gap is returned as +infinity.
[[nodiscard]] double maxReferenceGap() const noexcept;

// agents/competitive_dealer.hpp, DealerDiagnostics: the four estimator flags together.
[[nodiscard]] bool estimatorsConsistent() const noexcept;

// learn/run.hpp
inline constexpr double kMaxReferenceGapTicks = 1000.0;
struct RunOutcome {  // new members, part of operator==
    double max_reference_gap = 0.0;
    std::int64_t builder_violations = 0;  // summed over the competitive-dealer seats
    bool consistent = true;               // every dealer's estimators, and the accumulator
};
[[nodiscard]] bool diverged(const RunOutcome& run) noexcept;  // the rule of s3

// learn/learning_session.hpp, EpisodeResult; apply() does nothing when it is not 0
std::int64_t diverged_runs = 0;
```

Outputs: `diverged_runs` in `clip.json`, `plumbing.json`, the `counts` of `pilot.json` and of the deviations `run_meta.json`, each line of `deviations.jsonl`, and the evaluate `run_meta.json`. A stopped pilot writes only `run_meta.json`, with `counts` and `complete` false. The stop message names the seed, the run's index, the gap and the violations, never a payoff. The plain run mode's files do not change by a byte. The evaluation analysis also recomputes the gap from `market.csv`.

New, `io/include/equilibrium_io/learn_json.hpp`:

```cpp
struct LearnParseResult {
    std::optional<LearnConfig> config;   // engaged iff errors is empty
    std::vector<ConfigError> errors;
};
// Same rules as parseConfig (unknown key, wrong type; never throws). Required keys: learning_seats,
// learning_seed, estimator ("pnl_fund" | "edge"), eta, scale. first_episode_seed is optional.
// validateLearn(base, ...) runs once the structure is right.
[[nodiscard]] LearnParseResult parseLearnConfig(std::string_view json_text, const Config& base);
[[nodiscard]] std::string toJson(const LearnConfig& config);   // canonical; the learn hash is over this
```

Changed: `run_summary.hpp` (`AgentSummary` gains `edge_fund`, `inventory_fund`, and `SummaryAccumulator` gains `consistent()`; s2). `rng.hpp` (amends ADR-004, streams): a new stream `FrozenProfile = 8` (index = seat; master = the run's own seed), used by `drawProfile` (the pilot, evaluate and deviations), and a new stream `JointSample = 9` (index 0; master = the evaluation seed), used by `deviations --source joint`; `Stream::Learner` stays the learning run's L only.

**Runner** (`apps/runner`, not a public header, reviewed here):
- `--mode learn --config <base> --learn <learn.json> --episodes <E> --out <dir> --threads <n>`: a parallel map over `episodeConfigs` (threads in apps only; results go to indexed slots, so output does not depend on n), then `assemble` and `apply`. Output: `clip.json` (clip rate and counts, `max_abs_u`, voided episodes, reproduce failures, summed integrity counts and `conserved`; written first, so the s5 rerun decision and the integrity clearance are made without opening mixes, payoffs or regrets), `episodes.jsonl` (seed, profile, u matrix, u_other matrix, mixes, clips, integrity, voided flag), `final.json` (average mixes, played frequencies, cumulative regrets, clip counts, voided episodes, reproduce failures), `run_meta.json` (git commit, config and learn hashes, L, the seed manifest's hash). **Provenance:** `final.json` and a header line at the top of `episodes.jsonl` carry `learning_seats`, the base config hash, the learn hash, L, S, the estimator, the requested number of episodes and the git commit; `final.json` also carries `complete` (written true only after the last episode), and an `episodes.jsonl` is complete when it holds as many episode lines as its header requests. `learn.json` is parsed in `equilibrium_io`.
- `--mode pilot --config <base> --learning-seats <i,j,..> --eta <x> --seeds 1500..1599 --out <dir> --threads <n>`: the s5 pilot; writes only what s5 allows. It takes no learn.json, because S and the estimator are what it determines. It refuses `--plumbing`: the pilot already runs on its own pool seeds (1,500-1,599) and has one permitted output, so a plumbing pilot would only be a second, undefined output path.
- `--plumbing` (accepted by learn, evaluate and deviations; refused by pilot) checks seeds against the manifest's plumbing intervals instead of the mode's own; in learn mode it permits first_episode_seed in 1,950-1,999. A plumbing learn run writes wall time, integrity counts and the sampled profiles, never u, u_other, mixes or regrets. Plumbing evaluate and deviations runs read only the committed synthetic inputs and write their normal files; the analysis rehearsal on them reports no check statistic (s7, Rehearsal).
- `--mode evaluate --mixes <final.json>`: runs `drawProfile` then `profileConfigs` per seed and uses entry [0] only, with the usual log modes. It is the only mode that writes `quotes.csv`.
- `--mode deviations --source frozen|joint --mixes <final.json> | --episodes-file <episodes.jsonl>`: checks 3 and 3b. Per seed it builds the base profile (`drawProfile` from the frozen mixes, or a played profile sampled uniformly from the non-voided episodes with `Rng::forStream(seed, Stream::JointSample, 0)`), then runs the `profileConfigs` of that profile, which hold the others at every unilateral (seat, k) deviation, summary log only. It writes per seed: the base profile, the source episode index (joint), the seat ids, and every paired payoff under both estimators and at eta(b).
- **Evaluate and deviations take the learning seats from the mixes or episodes file.** They refuse, before any engine run, if its config hash differs from `--config`, if it is incomplete, or if its synthetic mark does not match the mode (s7), and record the input file's hash in run_meta.json. Outside plumbing mode, `--expect-learn-hash` is required and must equal the learn hash in the input file; the accepted learn hash of each learning run is recorded in decisions.md before evaluation. The config hash stops the fixed-field mixes from being run on the N = 1 config (both have one learner); the learn hash, which covers S, stops a discarded S attempt from being used.
- `--threads` uses `Threads::Threads`, linked to the runner only.
- Validation in every mode: duplicate or out-of-range learner seats and non-finite or negative weights are refused; the config and learn hashes are checked through `--expect-config-hash` and `--expect-learn-hash`, as `dealer_tools` does; an existing output directory is never overwritten. Every seeded 4c mode checks its seeds against `configs/seeds.json` (s7 Guards) itself, so a direct call to a 4c mode cannot use seeds outside its intervals; the plain run mode stays unguarded as in 4a-4b, and every reserved run is recorded in decisions.md. The runner records the thresholds file's FNV-1a 64 hash in run_meta.json for evaluate and deviations.
- **Quote log:** a recording decorator for each competitive-dealer seat, built through the engine's `SeatFactory` as the 4b shadow tool is, forwards `act()` and `onFill()` unchanged and records the posted bid and ask (or none) per step. It is written as `quotes.csv` (`step,agent,bid,ask,inventory_before_act`) by `--mode evaluate` (and plumbing evaluate) only, in `--log full`. No core header change. The collector and the recorder are composed in one SeatFactory: makeSeats builds the seats, `DealerSeatCollector` takes each CompetitiveDealer pointer from the unwrapped seat, and only then is the seat wrapped (the collector's `static_cast` must never see a wrapper). The recorder forwards act(), onFill() and drainParentRecords() (as `dealer_tools` ShadowMaker does), tracks inventory_before_act from the fills it forwards, and records the action's limit orders as the posted bid and ask. Accuracy, beyond neutrality: a runner test compares the recorded quotes with the dealer's resting orders read from the book at the end of the maker phase, on valid fixtures with a cancel-and-replace and a one-sided quote, where the two must be equal. A rejected order is a negative fixture: the recorder cannot see a rejection, so the test checks that it raises rejected_orders and so invalidates the seed for checks 4-6. The byte-for-byte test runs `configs/phase4b/D.json` with `--log full`, including run_meta.json's dealers key.

### 9. Tests (written first, seen to fail)

- RegretLearner on matrix games, against known answers: converges to the best action on a fixed payoff vector (spec 4.8); matching pennies and rock-paper-scissors in self-play (average mix to uniform, average regret to 0, at tolerances and episode counts stated in the test); prisoner's dilemma (mix to the dominant action); a strictly dominated action's weight goes to 0. Plus: uniform before any regret is positive; invariance of the mix under a positive rescaling of payoffs; exact regret arithmetic on hand cases; averageMix is the mean of the mixes in force.
- `parseLearnConfig`: round trip through `toJson`, each missing required key, unknown key, wrong type, and each `validateLearn` rule.
- Dependency guard: one self-test fixture each for an agents/ and a dealer/ file that includes `equilibrium/learn/...`, both refused.
- strategyAt covers the 12 strategies once each, in the index order of s1.
- Payoff (both estimators) and clip counts on hand cases; `edge_fund + inventory_fund = final_pnl_fund` within ADR-009 s1's tolerance, and sums over accounts are 0 (moved from the runner's tests).
- LearningSession: episodeConfigs order and contents; assemble maps seat i to summaries[i + 1]; the reproduce check fails on a perturbed run, and `apply` then changes nothing in a release build; a halted run voids the episode; integrity counts sum; determinism (same L and seeds, bit-identical); learner streams keyed by seat index; with fixed mixes, successive `sampleProfile()` calls use successive draws (the Rng is advanced, not rebuilt).
- drawProfile: one draw per seat per seed, independent of the other seats' mixes; same seed, same profile. profileConfigs: the ordering (played profile first, then learner-major, k-minor), and entry (i, k) is the played profile with seat i at k.
- Runner: `--plumbing` seeds and its learn-mode output restriction; `--mode pilot --plumbing` is refused with nothing written; output independent of `--threads`; the quote decorator is byte-for-byte neutral; `episodes.jsonl` carries `u_other`; evaluate and deviations refuse a config-hash mismatch, an incomplete input (a truncated last line counts as incomplete, not a crash), a synthetic mark that does not match the mode, and a missing or different `--expect-learn-hash`, tested with a complete input that differs only in S; `clip.json` carries `max_abs_u` and the integrity fields; a non-plumbing learn run refuses a first_episode_seed other than 60,000; refusals by the shared `configs/seeds.json` manifest (as in s7 Guards) and of an existing output directory.
- Deviations mode: joint sampling preserves correlation (a joint distribution supported only on profiles (0, 0) and (1, 1) never yields (0, 1) or (1, 0)); voided episodes are never sampled; the opponents' profile is identical across every unilateral deviation of a seed; both estimators and eta(b) are written.
- **REPRO:** `summary.csv`, `market.csv`, `agents.csv`, `trades.csv`, `parents.csv` byte-identical, and `run_meta.json` identical key by key excluding git_commit, at seeds 1-10 for `configs/phase3_f.json`, `configs/phase4a/T.json`, `configs/phase4a/TC_10.json` and `configs/phase4b/D.json`, against 6fd9e51.

## Decisions of the user (2026-12-17: U1 (a), U2 as below, U3 the pilot rule)

- **U1, lambda.** 4b's magnitudes, for the s = 0 to s = 1 margin, which is not on the 4c grid (s in {1, 4}), and for one dealer in the fixed field: D0 minus D in E was 10,771, and in `mean_sq_inventory` (every step, as the payoff uses it) 180,480 shares^2. The break-even is eta = 0.060, so lambda about 9.4e-7. The s = 1 to s = 4 margin is unmeasured. These numbers were read after 4b's result and frame the options only.
  - (a) lambda = 0, so eta = 0: the learner maximises PnL.
  - (b) lambda = gamma / quote_qty = 9.96e-4 per tick-share, eta = 63.4. gamma's value is ADR-010's convention (kappa = 1 tick per lot at the sigma prior), not a measured preference. On the skew margin the penalty difference (63.4 x 180,480, about 11.4M) is about 1,000 times the edge cost (10,771): the learner would mostly minimise inventory, and checks 5 and 6 would say little about competition.
  - (c) another rule, stated before any run.
  - **Recommendation: (a).** It makes the learner's objective, the baseline's tuning objective and Phase 6's headline the same quantity, the like-for-like comparison ADR-006 asks for; spec checks 5 and 6 are about competitive spreads and zero profit, which are PnL concepts. Frozen mixes are also scored at eta(b), reported only. This recommendation was made after 4b's numbers were seen, and is recorded as such.
- **U2, learning runs.** The fixed-field run, then N = 4, 2, 1 at the U1 setting: 4 runs.
- **U3, payoff estimator.** The pilot rule in the wording of s2 (the pooled median of log(sd_Edge) - log(sd_PnlFund) over every (pilot, learner, pair) of population F; no means read), approved by the user on 2026-12-22; both estimators reported. Alternative: `pnl_fund_T` as ADR-005 wrote it.

## Consequences

- The learner's choice set includes "no floor", so whether the floor pays is learned, not assumed. The grid is coarse in f, a stated bias of check 6.
- The edge is in the core; `summary.csv` is unchanged.
- The cost is (1 + 12N) x E engine runs of 10,000 steps per learning run, measured on plumbing seeds before E is set. (The played profile is run N + 1 times; dropping the duplicates would save 4 of 49 runs, about 8%, at N = 4 and lose the reproduce check, so they stay.)
- Checks 1 and 2 are conditional on one learning seed L (ADR-006 limitation).

## Alternatives considered

- Learning loop in Python driving the runner per run: 49 process launches per episode, and the spec puts the learner in the core.
- Episode assembly in the runner: the seat-to-id mapping, the reproduce check and the halt rule would go untested in core.
- Episode seeds 1, 2, ... (ADR-005 as written): collide with every exploration seed used so far.
- A separate learning run at eta(b): predicted to say little; replaced by scoring the frozen mixes at eta(b).
- The extended fixed-spread grid for check 6 (carry-forward vi): the benchmark is V-based, so not needed.
- Conditional (internal) regret matching: kept in reserve (ADR-005).
