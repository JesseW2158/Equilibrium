# Selecting the informed-light market (ADR-012, Decision 1)

The rule is in ADR-012. This file holds what was expected before the run, and then the result.

## Before the run (2026-12-23)

- Runner build 8a7e053 (the build of 4c's learning runs). Arms T and L1 to L4, seeds 2,000-2,199, `python -m equilibrium_analysis.phase6_light run` then `analyze`. One run; it is repeated only after a crash, with the same seeds.
- Only a plumbing run on seeds 1,900-1,903 has been made. Its statistics were not read.
- Nothing else of these arms is known, except L3's and L4's trader parameters from Phase 3 with one maker (ADR-012, first section).

**Predictions, by the orchestrator, low confidence:**

| Candidate | 1 lighter (ratio at most 0.6) | 2 anchored | 3 level (at most 2x T) | 4 stationary |
|---|---|---|---|---|
| L1 | fails, ratio 0.65-0.85 | passes | passes | passes |
| L2 | close, ratio 0.45-0.7 | passes | passes | passes |
| L3 | fails, ratio 0.6-0.9 | passes | passes | passes |
| L4 | fails, ratio 0.6-0.9 | passes | passes | uncertain |

Most likely outcomes: L2 is selected (about half), or no candidate qualifies (about a third).

**A note on the report:** it prints informed shares and the informed share of volume, as the ADR asks. Together they give the market's total volume, which is close to what all four makers trade together. It is not a payoff and no condition uses it.
