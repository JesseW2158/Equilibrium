# Advisor reviews: Phase 5 definitions and ADR-012

Advisor: Opus 5.6. Nothing under `data/` was opened, and no 4c payoff, mix or regret had been read by anyone.

## Review 1 (2026-12-23), draft 1 of both: CHANGES REQUIRED
- **Phase 5, blocking, all applied.** K-100 could never be reported (90 returns, 100 required; also found by the implementer). The mean of per-seed kurtosis is biased differently at each scale, so part of "falls with scale" would have been the estimator: moments are now pooled first. V alone gives all three facts, in closed form, so they are called inherited by default. "Comes from trading" was not licensed, and "beyond V" would have filed a clearly negative difference under "not shown": three-way wording now. Within-regime statistics are the main evidence.
- **ADR-012, blocking, all applied.** Two candidates had been run in Phase 3 and this was not disclosed. "Lighter" was undefined. The comparator is T, not F, and T passes ST3. ANCHOR alone passes a uniformly loose price. "Light" does not mean easier for a maker. Anchoring must be re-checked after the makers change. The learned field's baseline tuning was missing, in the heavy regime too. The reason for keeping pnl_fund was wrong.

## Review 2 (2026-12-23), draft 2 of both
- **Phase 5:** pool by observation, not by seed; "had time to absorb a switch" was asserted, so a 100-step sensitivity row was added; own-mean check for the strategy-profile confound. Applied as worded.
- **ADR-012:** the level condition against inert traders was nearly automatic (the known bad case passes it), so it is now a bound against T of ln 2; step 8 got its comparators and its consequence, and the fixed field is re-checked before learning. Applied as worded.
- Neither file needs another review before it is committed.

## Orchestrator's addition after review 2 (2026-12-23), before any data was read; not reviewed by the advisor
- Phase 5: the implementer pointed out that seeds with different variances also raise W-K, which had no check, and that "disagree" had no rule. Added: W-K-1 with each seed's own variance; the rule that a within-regime row is called clustering or fat tails inside a run only if its own-seed version is also above 0 and larger than V's; the same warning for the unconditional rows; and the note that a pure delay gives a W-VC of about 0.

## ADR-012, review 3: the edge rule's stop (2026-12-24)

Asked after step 1's result. Verdict: changes required; keep L5 but rename it, accept the stop, amend ADR-012 before any run. **The user decided on 2026-12-24: keep it as "selective", with every change below.** Applied in dea3742.

- L5 is a valid second market but is not light in cost. The orchestrator repeated the reviewer's 10-seed check on all 200 seeds; the table is in .10x/sanity/phase-6-light-tuning.md.
- If the user keeps L5: rename the regimes (proposed: "frequent" and "selective"); amend the spec's "informed-light" and ADR-006; accept w* = 20; run the focal maker at 17, 18, 19 and 64 against three at 20 on 2,200-2,399, once, and take the largest mean E, an edge winner included; use the base widths plus 17, 18, 19, 24, 32, 48 and 64 in step 7 in both regimes, with the same reading of an edge winner; report C and E by seat in step 1b without gating on them.
- May claim: whether the headline holds in two different informed markets. May not claim: a trend in informed intensity.
- If L5 fails step 1b, drop the second regime. No further candidate.
- Rejected: selecting again on cost. The trader levers all raise it, so it would mean changing V's volatility after maker results were seen.

## Phase 6 headline plan, review 1 (2026-12-24)

Verdict on draft 1: changes required, 7 blocking and 7 non-blocking, all applied in draft 2. The main one: the target of 1,000 tick-shares would need about 128,000 seeds (4b's paired sd in `pnl_fund` is about 182,500), so the cap of 10,000 was certain to bind. The rest: the runner refuses test seeds in every mode, the too-good trigger could not be computed, a single diverged run could have deadlocked the void rule, and the plan did not say what "learned field" means if 4c's checks fail. The advisor asked for the user's yes on the grid, the target and cap, and the divergence rule.

## Headline tool, code review (2026-12-24), at 19d4d6c

Verdict: changes required, 2 blocking and 10 non-blocking; no re-review needed if applied as written. **Applied:** B1 (a builder violation alone holds the reading and does not void; `power` keeps the seed), B2 (outside plumbing `analyze` needs a committed `python/` and records its tree hash), N1 to N7 and N10, plus a `compare` subcommand for an interrupted run. **Left to do by hand:** compare n with `combine` when the test interval is committed, pin the interval in the manifest tests and remove it after the reading (N9), check disk space before the run (N8: 558 GB free on 2026-12-24). A builder violation and the `diverged_seeds` check have been tested only with a fake runner, because no plumbing seed diverged.

The advisor's review of 4c's result added: keep seat 4, and show both arms' own means in the cell sentence. Applied, tests first.

## Phase 5 result (2026-12-24), at 339911c

Verdict: the result stands, no rerun; six blocking text corrections, all applied as worded, except that the sentence comparing with liquid markets was deleted instead of cited. All numbers checked against the report. The 0.48 autocorrelation at N = 4 shows no sign of a defect; the reviewer corrected the orchestrator's guess at its cause. The non-blocking additions are in too. On ADR-012: seeds 3,700-3,899 are sound and delta stays at 5,000 for comparability only. Not applying findings 4 and 7 of the 4c final review: agreed.

## Phase 6 grid plan, review 1 (2026-12-24)

Verdict on draft 1: changes required, 5 blocking and 6 non-blocking, all text, all applied in draft 2; no re-review needed. The main ones: summary logs cannot produce the planned statistics; cell (1, 3) would preview headline cell A, so the grid runs after the headline; the dealer's profit floor does adapt to volatility; an integrity failure stops the whole grid; cells that stop being a working market are labelled.
