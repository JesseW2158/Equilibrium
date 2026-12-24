# Phase 6, light regime: refit of the makers (ADR-012 Decision 2, steps 1, 1b and 2)

## Before the runs (2026-12-24)

- **Rules:** unchanged. Step 1 is ADR-009 s4 (same grid, estimator E, edge rule), step 1b is ADR-012 Decision 1's conditions 1 to 4, step 2 is ADR-010 s4. Each runs once.
- **Runner:** `C:/eqb/l4c`, built from 8a7e053, the build of the 4c learning runs. No core, io or apps change since.
- **Seeds:** step 1 on 2,200-2,399, step 1b on 3,300-3,499, step 2 on 2,400-2,599.
- **Known when the predictions were written:** the heavy tuning result (w* = 16, best response 10, g(16) = 27,914) and the light selection table. No maker number from the light regime has been read, and no payoff, mix or regret from 4c.

**Predictions, step 1**
- w* is 12 or 16 (about 65%); narrower than 12 about 20%; 20 or wider, so that the edge rule fires, about 15%. Fewer informed trades mean less adverse selection, which favours narrower quotes, but the price is also 1.3 times further from V, which works the other way.
- The best response to w* is narrower than w* (about 80%), as in the heavy regime.
- No width is an equilibrium: g(w*) > 0 with every width rejected (about 85%).

**Prediction, step 1b:** passes conditions 1 to 4 (about 80%). If w* = 16, the config is L5's own and this is a repeat on new seeds.

## Step 1 result (2026-12-24, 15:52): the edge rule's stop condition fires

Base grid 24,200 runs, N = 1 profile 2,200, extension (whole 14 x 14 matrix, same seeds, once) 39,200. No refused or failed run. Raw output: `data/sim_results/phase4a_tune_light/` (gitignored).

- **Base grid:** w* = 20, best response 16, so the rule asks for the extension.
- **Extended grid:** w* = 20, g(20) = 5,984, best response **48**. No width is an equilibrium. ADR-009 s4: "If w* or a best response to w* is then 48, Phase 4a stops and the result goes to the user."
- Best response 48 to the field at 20: mean E 2,195 on about 76 shares a run. That is close to not quoting. At w' = 16 mean E is 41; at 20 it is -3,788 [-5,126, -2,535].
- **Steps 1b and 2 are not run.**

| Config, 200 seeds | Heavy | Light |
|---|---|---|
| (16, 16): mean E of the first maker | -1,398 | -16,969 |
| (10, 16): mean E of the first maker | 26,516 | -31,201 |
| (16, 16): shares traded by the three informed traders | 66,017 | 34,980 |
| (16, 16): their summed mean E | 449,061 | 563,326 |
| (16, 16): their E per share, ticks | 6.8 | 16.1 |

Heavy numbers are 4a's tuning runs on seeds 701-900.

**Reading: the light regime trades less but takes more.** At a 12-tick entry threshold the informed traders skip the small mispricings and trade only the large ones, and the price drifts further from V because they correct it less. Each share is about 2.4 times as costly to whoever is on the other side, and the informed traders' total edge is 25% higher than in the heavy market, not lower. Decision 1 selected on informed **shares**; it never measured what informed trading costs the other side. That gap is in the design (mine), not in the tuning code.

**Predictions:** w* of 12 or 16 (65%), wrong. Best response narrower than w* (80%), wrong on the extended grid. No equilibrium width (85%), right.
