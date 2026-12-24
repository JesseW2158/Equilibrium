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
