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
