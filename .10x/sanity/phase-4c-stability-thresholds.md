# Phase 4c stability test: limits, fixed before it runs

**Status:** in force, 2026-12-23. Committed before the test runs. ADR-011 s3 and advisor review 6 (B4). It asks one question: with a sigma half-life of 1e6 steps, does any price run away in the four 4c populations? No payoff is read or printed.

## Runs

Build: gcc-release, one clean commit, 10,000 steps. Configs: `configs/phase4c/{FF,N4,N2,N1}.json` as committed.

1. **Same strategy.** Every competitive-dealer seat plays strategy k, for each of the 12 (ADR-011 s1), on seeds 1,620-1,699: 12 x 4 x 80 = 3,840 runs. Seeds 1,600-1,619 are left out because the diagnostics used them.
2. **Learning.** One plumbing learn run per population, 50 episodes on seeds 1,950-1,999, eta = 0, `pnl_fund`, S = 1e6 (nothing clips), L = 1,001. It covers mixed profiles and every unilateral deviation: 5,000 engine runs. Mixes, payoffs and regrets are not written.

## Pass: all of these, in every run

| Id | Limit |
|---|---|
| ST-VIOL | `builder_violations` = 0 for every dealer |
| ST-EST | every estimator consistent |
| ST-GAP | largest abs(reference - fundamental) at most 1,000 ticks |
| ST-KAPPA (part 1 only) | `kappa_q95` at most 1.10 x s for every dealer |
| ST-LEARN (part 2 only) | exit code 0, 50 of 50 episodes, `diverged_runs` 0, no voided episode, no reproduce failure, integrity counts 0 |

- A missing or unreadable output, or a run that does not reach step 10,000, is a failure.
- A failure stops the phase and goes to the user. No other half-life or lever is tried, and no seed is dropped or replaced.

## Reported

- Per population and s: the largest gap, the largest `kappa_q95` / s, and the count of runs with a gap above 250 ticks.
- **At f = 1:** `raw_markout_mean_after_burnin` per dealer. A value above 20 ticks for any seed goes to the advisor before the pilot, because the loop through the floor estimate has no bound in the code. It does not fail the test.

## What a pass means

It covers 80 seeds, and the 48 cells share them, so they are not 3,840 independent runs. If no seed of 80 diverges in a cell, the 95% upper bound on that cell's divergence rate is about 3.7%. The runtime check in every mode stays on for that reason.
