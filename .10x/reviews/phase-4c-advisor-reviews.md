# Phase 4c advisor reviews

## Review 1 (Opus 5.5), 2026-12-17: ADR-011 draft 1

**Verdict: CHANGES REQUIRED** (7 blocking, 15 non-blocking). All applied in draft 2.

- Blocking: (1) fixed-field learning run missing; (2) the variance case for payoff on E is contradicted on the grid (D, s = 1: pnl_fund +-1.70k against E +-1.85k); (3) no per-dealer quote log for checks 4-6; (4) no frozen-mix evaluation interface; (5) checks 1, 3 and 6 must be defined now (check 1 cannot fail except by a bug; check 3's max is biased upward; check 6's benchmark is endogenous); (6) thresholds must precede the first learning run, plus gating, guards and order; (7) carry-forward (vi) dropped without being closed.
- Non-blocking: reuse QuoteParams; U1 numbers and framing (every-step 180,480; break-even lambda 9.4e-7; the s = 0 to 1 margin is off the grid); exact eta = 63,636 lambda and the regime caveat; episode assembly in core (RunOutcome, episodeConfigs, assemble); a reproduce failure stops the run; clipping rerun rule; pilot and plumbing compute no means; the rng.hpp Learner comment; check 2 cycling; check 4 definition; check 5 pairing; population re-check; drop the eta(b) learning run; REPRO adds D.json; smaller additions.
- Confirmed: E[H] = 0 per counterfactual and per within-seed difference; the eta arithmetic; a payoff that uses V does not breach the information boundary (the learner acts only between episodes).

## Advisor review 2 (draft 2), 2026-12-17

CHANGES REQUIRED: 4 blocking (B1 mechanical U3 rule; B2 order of steps and L fixed before the pilot; B3 check 4 cross-sectional concordance; B4 quote recorder composed with DealerSeatCollector) and 12 non-blocking (N1-N12). All applied in draft 3.

## Codex second opinion (codex-cli 0.178.0, read-only, plan inlined), 2026-12-17

- Round 1 (draft 3): REVISE. Training regret is not the CCE bound (raw vs scaled regret, 3b as the statistical claim); the regret guarantee misstated; Bonferroni zero-test cannot show small exploitability (tolerance delta, three-way reading); no evaluator for checks 3/3b (deviations mode); U3 numerical cases. Also clip rule, seed/stream isolation (Stream::FrozenProfile), quote observation time, check 6 wording, compute budget. Applied in draft 4.
- Round 2 (draft 4): REVISE. Coarse runner seed guard refused the evaluation blocks (one manifest, configs/seeds.json); two-stage pilot with an aggregator; s2 mean-zero sentence. P1: E >= 500, eta reporting, statistics tests, eligibility rules, recorder accuracy, mix normalization. Applied in draft 5.
- Round 3 (draft 5): REVISE. Zero-sd CIs; sd = sqrt of the U-statistic; feasible pooled-median fixture; check 3b baseline; rejected-order fixture. Applied in draft 6.
- Round 4 (draft 6): REVISE. Zero-variance rule must be inconclusive in both directions; structural identity by exact QuoteParams equality only. Applied in draft 7.
- Round 5 (draft 7): APPROVED.

## Advisor review 3 (draft 7), 2026-12-17

**Verdict: CHANGES REQUIRED** (4 blocking, 13 non-blocking). Applied in draft 8, except B3, which is pending the user.

- Blocking: (B1) `frozenConfig(..., override_seat_k)` replaced by two free functions in `learn/frozen.hpp`, `drawProfile` and `profileConfigs`, one path for the pilot, evaluate and deviations; (B2) plumbing has no runner mode: `--plumbing` added, with its learn-mode output restriction, and s3's first_episode_seed rule limited to non-plumbing runs; (B3) decisions.md U3 wording differs from s2, pending the user (not applied in the ADR); (B4) the void block 51,400-51,599 is absent from `configs/seeds.json` until a void is declared, so the 51,399/51,400 adjacency tests are removed.
- Non-blocking (applied): status line; s2 pilot/aggregator split and the s7 gating wording (checks 3 and 4-6 from frozen mixes, 3b from the joint distribution of play); Learner Rng created once per run and advanced across episodes, with a test; `Stream::JointSample = 9` replaces kJointSampleIndex; amendment pointers (ADR-004, ADR-005) and foot notes in ADR-004, ADR-005 and ADR-006; manifest as the single definition (reserved, test_from, shadow.cpp as third reader, compiled-in path, SHA-256 in run_meta.json); runner guard wording; thresholds file checked by Python for being committed, by the runner for existing, with its SHA-256 recorded; infinities and opposite-infinity medians dropped (one sd 0 stops the aggregator); the ordinary (n-1) sample sd replaces the U-statistic; check 3 structural identity wording; the --threads hardware rule dropped; quotes.csv by evaluate only, hashes via --expect-config-hash and --expect-learn-hash, clip.json written first.

## Advisor review 4 (Opus 5.6; draft 8 plus the 2026-12-22 edits; also the 4c header review), 2026-12-22

**Verdict: CHANGES REQUIRED** (5 blocking, 13 non-blocking). All applied in draft 9. The s8 headers are approved for implementation with B1 and B2 in the ADR.

- Blocking: (B1) `learn_json.hpp` was missing from s8 (parser, canonical text for the learn hash), and `validateLearn`'s rules were not stated; (B2) `RunOutcome` needs `operator==`, `SummaryAccumulator` needs `consistent()` (moving the edge would have dropped the runner's release-build index check), and `apply()` contradicted s3 on a reproduce failure; (B3) the pilot could not be configured (learn.json requires the S and estimator that the pilot determines), and `pilot_select` did not check its inputs; (B4) frozen mixes were not tied to their population, so the wrong mixes could have been run on the reserved block, and `clip.json` lacked `max_abs_u`; (B5) the evaluation analysis would have run for the first time on the reserved block, plumbing evaluate had no input, and the void and crash rules were undefined.
- Non-blocking, applied: shadow manifest intervals; `dealer_tools measure` not used in 4c; FNV-1a in the runner instead of a hand-written SHA-256; first_episode_seed refused unless 60,000; the reproduce check also in the pilot and deviations; both timing blocks named; the even-count median; the interrupted-run rule; structural identity by index; dealer diagnostics checked in evaluate only; Threads linked to the runner only; foot notes in ADR-007, 009 and 010; `operator==` on `EpisodeResult`.
- Not applied: the pointer in spec 4.11 (a spec change goes through the user).
- Confirmed by reading the code: the edge can be reproduced bit for bit from `StepSnapshot`; `learn/` needs no new guard rule; stream values 8 and 9 are free; the manifest is feasible for its three readers; U3's text in decisions.md matches s2.
- Suspicion, not verified: the evaluation workload is about 35,000 engine runs, against 50,000 for learning at E = 500, so its timing matters.

**Confirmation of draft 9 (same day):** one blocking sentence remained: a discarded S attempt passes the config-hash and completeness checks, so evaluate and deviations must require `--expect-learn-hash`. Applied with three wording items; APPROVED, ADR-011 Accepted. The user then approved listing the new modes (`pilot`, `evaluate`, `deviations`) in spec 4.11; done.

## Advisor review 5 (Opus 5.6): thresholds draft 1, 2026-12-22

**Verdict: CHANGES REQUIRED** (8 blocking, 10 non-blocking), all applied in draft 2. No further round needed.

- Confirmed: the largest individual one-sided upper bound is valid for the population maximum; t is the right choice, at a cost in skewness; one absolute delta is defensible; the gated family is right.
- Blocking: (B1) ADR-011 s7 checks 3 and 3b amended to match; (B2) a disagreement between the t and bootstrap bounds reads "inconclusive"; (B3) a vacuity check, D_i; (B4) LOOK's unit and outcome; (B5) the late-defect rule and what a simulation fix repeats; (B6) crash rule against missing-seed rule; (B7) the release line for the void block; (B8) payoff, window, spread and eligibility definitions.
- Pending: the user confirms delta = 5,000.

## Advisor review 6 (Opus 5.6): the sigma feedback defect, 2026-12-23

**Verdict: CHANGES REQUIRED.** The diagnosis is right; option A (half-life 1e6 for every dealer in FF, N = 4, 2, 1) is the right choice, not yet ready to adopt.

- Rejected: a cap on sigma (a free parameter, a capped run sits at the cap, and the new key changes 4b's config hashes); a series without the dealer's own quotes (noise orders are priced off the reference, so the loop stays); dropping s = 4 or N = 1 and 2 (the cause stays); excluding diverged runs (selection on the outcome).
- (B1) The user decides, before any config changes.
- (B2) Divergence visible in every mode: `RunOutcome` gains `max_ref_gap`, `builder_violations` and `estimators_consistent`; `EpisodeResult` gains `diverged_runs`; `apply()` does nothing when it is non-zero; the count goes to pilot.json, clip.json, plumbing.json and the deviations output, and into `pilot_select`. Diverged: a builder violation, an inconsistent estimator, or a gap above 1,000 ticks. Tests first.
- (B3) Learn and pilot stop at the first diverged run with a distinct non-zero exit code; evaluate and deviations finish, exit non-zero, and the whole attempt is void. Never void only the episode.
- (B4) Stability test before the pilot, thresholds committed first: 12 strategies x 4 populations on seeds 1,620-1,699, and a 50-episode plumbing learn run per population on 1,950-1,999. Zero builder violations, estimators consistent, gap at most 1,000 ticks in every run; `kappa_q95` at most 1.10 x s (same-strategy part). A raw markout above 20 ticks at f = 1 goes to the advisor. On failure, stop and go to the user.
- (B5) New hashes, plumbing inputs and distinctness rerun on the same seeds 1,400-1,499 (the q = 0 rows must match the first run exactly); dated notes in ADR-007, 010 and 011.
- (B6) Record every lever tried; do not describe the dealer as 4b's; do not revisit 1e6 after a payoff is seen.
- Costs of A: the skew no longer responds to volatility; 4b's D against B10 does not carry over; Phase 6 must decide its volatility grid separately; 1e6 steps holds the estimate only for short runs (the prior keeps 99.3% of the weight at step 10,000).
- Not measured: the loop through `a` at f = 1, which has no bound in the code.

## Advisor review 7 (Opus 5.6): the evaluation analysis and the stability module, 2026-12-23

**Verdict: CHANGES REQUIRED** (7 blocking, 7 non-blocking), by reading only, on commit 7a4a20f. The core statistics are right (t and bootstrap bounds, multiplicity, zero variance, structural zeros, Ho-Stoll, the CHECK5 window, LOOK, both triggers, checks 1 and 2).

- (B1) The CCE claim must need both CCE items to pass **and** discriminate; a pass that uniform play would also get supports no claim.
- (B2) A held attempt writes and prints the integrity section only; the gated numbers need an explicit release that cites the advisor's decision.
- (B3) The analysis commit is enforced: `python/` clean and equal to the named commit's `python/` (not HEAD, which moves when predictions are committed).
- (B4) E, one estimator for all populations, and the seat layout of each population are checked; without that, swapped FF and N1 inputs would have been read.
- (B5) Three damaged-file paths that crashed or slipped through.
- (B6) The stability test runs only on the committed, generated configs. **Applied before the test runs**, with the `UNREADABLE` part of B5.
- (B7) CHECK6-SPREAD's `a` is the V-based adverse component on the dealers' window fills (ADR-007, ADR-010 s11, s7 check 6 here), not the dealers' raw estimate. In 4b they were 1.89 and 3.48, so the raw one would have set the benchmark about 3.2 ticks too high and hidden a supra-competitive spread. Raw `a` stays in the detail.
- Rulings confirmed: any rejected order is an integrity failure; a halted learning episode voids the attempt (s3 now says so); trigger (a) on the whole-run edge, (b) and LOOK on all fills; LOOK two-sided at 1 - 0.05/4; a trigger leaves the verdict unchanged; one clean commit across learning, evaluate and deviations for attempt 1.
- Rehearsal alone does not test the attempt path: `min_eligible` scales with the block, golden files from the C++ runner are read in a test, and the `learning` subcommand must succeed on all four real learning runs before anything runs on 51,200.
- B1 to B5, B7 and the test list are applied before the final thresholds file names the analysis commit.

## Review 8 (2026-12-23): confirmation of the review 7 fixes, thresholds draft 4, and concentrated play
- **Round 1, 07d3c55 and draft 4: code approved; documents changed.** B1-B5, B7 and rulings h, j, k applied correctly; `--held-run` kept. Blocking, all applied: two meanings of "inconclusive" in the draft; an S reset was not covered; the status line; the four learn files did not exist. The regret bound in decisions.md was twice too large.
- **Round 2, ruling on check 3b under concentrated play** (raised by the orchestrator): the rule is sound and adds no error probability. Corrections applied: B = max(S, largest abs(u) of the run), and the trained payoff only. The defect is in no other gated item. Known limit: with one or two draws of another strategy the t bound can under-cover a rare gain close to B.
- **Round 3, d79cb89: approved, no blocking items.** `reading_without_the_rule` is a report field and does not affect the status.

## Review of the result (2026-12-24), commit d25f0b5

Verdict: the PASS stands; changes required to the text only, three blocking, all applied. (1) "None did" was false: regrets of other strategies did return above 0 early, and the fixed-field learner's final strategy won that way. (2) The spread form of check 6, which reads above the benchmark, had been left out. (3) "Both paid there" was too general. Checked by the reviewer: the learner's arithmetic by hand for three episodes, training regrets against attempt gains, exchangeable seats, and LOOK's shared seeds. For Phase 6: keep seat 4; tell the user that cell C compares the one N = 4 seat that loses money, and show both arms' own means in its sentence.
