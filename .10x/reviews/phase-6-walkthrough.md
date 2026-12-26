# Phase 6 walkthrough: the headline test, the sensitivity grid and the charts

Branch `phase-5`, on top of `master` at the Phase 4c merge. Decisions with dates and seeds are in `.10x/decisions.md`. All money is in ticks x shares per run of 10,000 steps.

## 1. The answer

**Does the learned adaptive maker earn more than the best fixed-spread maker? It depends on who else is quoting.** One run on 39,700 test seeds, never used before, seat 4 swapped between the two makers. Full report: `.10x/sanity/phase-6-headline-report.md`.

| Cell | The other three makers | Informed traders | Best fixed width | Adaptive earns | Fixed earns | Adaptive minus fixed, `pnl_fund` [98.75%] |
|---|---|---|---|---|---|---|
| A | fixed-spread, 16 | frequent | 14 | 103,209 | 30,987 | **+72,222** [69,935, 74,623] |
| B | fixed-spread, 20 | selective | 19 | 53,379 | 6,728 | **+46,651** [45,183, 48,149] |
| C | learned dealers | frequent | 64 | -4,640 | 4,440 | **-9,080** [-9,202, -8,956] |
| D | learned dealers | selective | 64 | 1,104 | 2,750 | **-1,646** [-1,721, -1,571] |

- **Against fixed-spread makers it earned more, in both markets.** Against learned dealers it earned less, in both markets; the selective one (D) failed its spread check once and passed one approved repeat.
- **In C and D the fixed maker hardly trades.** At 64 ticks it gets about 0.1% of the makers' volume. So the result there is that seat 4 would have earned more by quoting so wide that it rarely trades, not that a fixed spread is a better way to make markets.
- **Cell D's market failed its spread check on 200 seeds** and passed one repeat, approved by the user, on 1,000 fresh seeds. Every statement of D's result says so.
- 204 of 204 integrity items pass; no trigger, look-ahead statistic or hold fired; no diverged run.

## 2. What was built

| Part | Where | What it does |
|---|---|---|
| A second informed market | ADR-012, `phase6_light.py` | "Selective": informed traders wait for a gap of 12 ticks instead of 3. Chosen by a rule fixed first, then everything refitted: field 20, rival 19, the dealer's parameters, two learning runs |
| Seat swap against frozen dealers | `apps/runner/modes.cpp:474` | `--swap 4:<width>` puts a fixed-spread maker on a learned seat; the other dealers' draws stay the same |
| The rival | `phase6_baseline.py:252` | The best of 24 widths by mean edge E, on tuning seeds, separately in each cell |
| The headline test | `phase6_headline.py` | Refuses to run unless the plan is committed. Checks integrity and the too-good triggers (`:712`) before it shows any number. Wording comes from the 98.75% interval (`:799`) |
| Equilibrium check, selective market | `phase6_check.py:170` | 4c's checks 3 and 3b on the selective N = 4 run |
| The sensitivity grid | `phase6_grid.py:363` | 3 volatilities by 4 entry thresholds, nothing refitted |
| Charts | `charts.py` | The seven charts of the spec, one subcommand each |

## 3. Design choices

1. **The rival is tuned, and tuned again in each cell.** Beating a badly chosen fixed maker proves nothing. The 24-width grid replaced a coarser one that had understated the rival by about 2,500 in cell A and 3,100 in cell B.
2. **The headline is `pnl_fund`, not E.** E (edge at the trade) has the same expected value and is much more precise, but total PnL is what a maker earns. The fixed maker holds large inventories, so `pnl_fund` is noisy; that is why n is 39,700.
3. **n came from a power run** that printed standard deviations and nothing else.
4. **Four cells share one error rate** (98.75% each), and no cell is quoted without the others.
5. **Seat 4 was fixed before any mix was read.** In the frequent market it turned out to be the seat that loses money. It stayed.
6. **Test seeds were opened once, to one mode, and closed again** in the same commit as the reading.

## 4. The sensitivity grid

Seeds 3,900-4,099, 200 per arm and cell, run once on the second laptop on 2026-12-26 (analysis code fb3d08f, runner 19d4d6c). Report: `.10x/sanity/phase-6-grid-report.md`. Both makers are the ones fitted in cell (1, 3), against three fixed-spread makers at 16. **It is descriptive, says nothing about the learned field, and makes no claim about which maker is best in a cell.**

Adaptive minus fixed, in E, with 95% intervals:

| Volatility | Entry 3 | Entry 6 | Entry 9 | Entry 12 |
|---|---|---|---|---|
| x 0.5 | 12,895 [11,824, 13,975] | 11,410 [10,318, 12,511] | 12,040 [10,995, 13,082] | 13,065 [12,044, 14,098] |
| x 1 | 75,602 [71,406, 79,707] | 71,788 [67,477, 76,019] | 71,523 [67,126, 75,760] | 71,028 [66,715, 75,231] |
| x 2 | 320,659 [302,514, 338,908] | 322,807 [304,379, 341,100] | 320,779 [302,434, 339,291] | 320,070 [301,717, 338,386] |

- **The adaptive maker earned more in all 12 cells.** Every cell is a working market: ANCHOR, CAPSHARE and ST3 pass in all 24 arms, and no run diverged.
- **The gap is larger at higher volatility.** The intervals of the three rows do not overlap.
- **Within a row the four intervals overlap.** Both makers earn less at a higher entry threshold, by similar amounts: from entry 3 to 12 at volatility 1, the adaptive maker goes from 104,381 to 49,607 and the fixed one from 28,779 to -21,422.
- **At twice the volatility the fixed maker loses heavily** (-142,054 to -235,912 in E). E marks each trade at the true value of its own step, so this is trading at bad prices, not losses on inventory held. Its half-spread stays at 14 ticks while the true value moves about twice as far per step. The three makers at 16 lose too, 111,000 to 131,000 each. Separately, the fixed maker has no inventory control: its mean squared inventory is 0.8 to 1.0 million, against about 210 for the adaptive maker. That makes its `pnl_fund` noisy but does not enter E.
- **The gap at volatility 2 was treated as a suspected defect.** It is over four times the headline's too-good limit of 75,549, which applied to the headline only. Cell (1, 3), at 75,602, is also just above that limit; both its arms are inside the headline's release bands. Of the growth from volatility 1 to 2, 70 to 86% is the fixed maker's loss and the rest is the adaptive maker earning more (104,381 to 178,605 at entry 3). No leak or accounting defect was found: the dealer's inputs do not include the true value, and its inventory term is near 0. The accounting check ACCT, run afterwards on the summaries of all 24 arms, passes in all 4,800 runs. The grid did not recompute E from the trade files, which the headline did on 200 seeds per arm.
- **What the grid cannot say.** Seat 4 plays the learner's most-played strategy (join, s = 1, f = 1; 99.8% of its mix), not the full mix. Neither side is refitted, but they are not equally rigid. The dealer's skew uses a volatility all but fixed at its prior, so off volatility 1 it is wrong by design. Its profit floor does adapt during a run, and the fixed width never changes. Off volatility 1 the gap may reflect that adaptation, and the grid does not separate the two. The axes are not independent either: volatility changes how often informed traders act. A higher entry threshold means fewer informed trades, not less costly informed trading.
- **`pnl_fund` gives a larger gap than E in every cell,** and in six of 12 cells its interval lies above the E estimate. This was looked at after the run. The difference is the fixed maker's inventory term, whose expected value is 0. On these seeds it is negative in all 12 cells, and its 95% interval excludes 0 in seven. The cells share their seeds and so the random draws behind the true value (the terms correlate at 0.72 or more), so this is close to one unlucky draw and not 12. In cell (1, 3) five of the 200 seeds account for the whole negative mean: the term has a long left tail, which also makes these intervals unreliable at 200 seeds. In the headline's cell A, the same comparison, 2.5% of 198 separate blocks of 200 seeds have a mean at least this far from 0, and over all 39,700 seeds the term is +1,639, not distinguished from 0. Volatility 2 has no such large-sample check. This is why the grid is read in E.

### Predicted against observed

| Prediction (2026-12-26, before the run) | Observed | |
|---|---|---|
| "More" in every cell (85 to 97%) | 12 of 12 | right |
| 12 ranges (80% each) | 12 of 12 inside, but at volatility 0.5 all sit near the bottom and at 2 all near the top | inside, but badly centred. The ranges were too wide to say much, and the cells share seeds, so this is not 12 successes |
| Volatility 0.5: +40,000 to +45,000 | +11,410 to +13,065 | **too high by a factor of 3 to 4** |
| Volatility 2: +180,000 to +200,000 | +320,070 to +322,807 | **too low by a factor of 1.6 to 1.8** |
| The gap shrinks as the entry threshold rises (74,000 to 50,000 at volatility 1) | 75,602 to 71,028, intervals overlap | **wrong** |
| Fixed maker's mean E at volatility 0.5 above its (1, 3) value (85%) | only at entry 3: 37,885 against 28,779; 24,200, 16,496 and 11,314 at the others | **wrong** in three of four cells |
| Fixed maker's mean E negative at volatility 2 (85%) | all four | right |
| At least one cell at volatility 2 is labelled (60%) | none | **wrong** |
| No cell at volatility 0.5 or 1 is labelled (75%) | none | right |
| No integrity failure (95%); a diverged run at volatility 2 (25%) | none; none | right; did not happen |

**The reason given for the smaller gap at low volatility was only part of it.** I expected the fixed maker to lose less to informed traders. Its E did rise, but that is 9,106 of the change of 62,707 at entry 3 (15%), and 35%, 48% and 56% at entry 6, 9 and 12. The rest is the adaptive maker earning less.

## 5. Headline predictions

All four signs were right and all four estimates were inside their 80% ranges, D close to its edge. The trigger for a too-large edge in cell A had been given a 45% chance of firing and did not (73,885 against 75,549).

## 6. The charts

Twelve PNGs in `data/sim_results/phase6_charts` (gitignored), drawn from recorded runs:
- **From 4c's evaluation** (51,200-51,399): equity curves and inventory paths (FF and N4), spread over time, spread against number of dealers. **From 4c's learning runs:** regret curves.
- **From the headline test:** the seat-swap difference with its interval, and PnL histograms of cells A to D.

Two defects were fixed while drawing them, tests first: the histogram panels did not name their arm, and neither chart of cell D carried its failed check.

## 7. Limitations

- **One learning run per population.** Another learning seed could settle on other strategies. No interval here covers that.
- **"Learned field" means three frozen dealers from one run,** which do not react to the swap.
- **Not quoting is not in the learner's grid.** In C it would have earned 0 against the adaptive maker's -4,640. In D, whose market failed its spread check once and passed one approved repeat, it would have earned less than the adaptive maker's 1,104. What beats the adaptive maker in both cells is a quote so wide that it rarely trades.
- **Only seat 4 is compared,** and the result is about that seat's mix. It is not typical of its field: worst of four in 4c's evaluation, best of four in the selective check.
- **The two markets share learning episode seeds,** so they are not independent replications.
- **The frequent dealer's parameters** were measured with a focal maker at 10, not 14.
- **The frequent market's lag-20 informed trader** loses money on average.
- **n was set by cell A,** so in C and D an interval that excludes 0 does not mean a large gap.
- **Two informed markets do not make a trend.** The selective one was chosen for fewer informed shares; informed trading costs the other accounts more in it, not less.
- **The market is a model.** It has no fees, no latency and no queue position beyond price-time priority; informed traders know the true value.
- **The baseline was selected on E and the learner trained on `pnl_fund`.**

## 8. Five interview questions

1. **"Your adaptive maker wins by 72,000. Why should I believe it is not a bug?"** A too-large result was treated as a suspected leak in advance. The triggers and integrity items were computed before any number was shown. The inventory term must average 0 unless something sees the future. The adaptive maker's fills must on average lose to the true value measured from the mid, which would fail if it saw the current value. On the first 200 seeds the edge is recomputed from the trades, and fills are tested against later moves of the true value. All passed. Rough sizes were also predicted before the run.
2. **"Then why does it lose against learned dealers?"** Three dealers that follow the same rules compete away the margin: profit per share in the four-dealer market was 0.055 ticks in 4c. Seat 4 ended on a strategy that loses 4,640 per run there, and it cannot choose to stop quoting. The rival at 64 ticks almost does. That is the frequent market. In the selective one it makes money, 1,104 per run, but less than the 64-tick maker's 2,750; that market failed its spread check once and passed one approved repeat.
3. **"Why 39,700 seeds?"** The fixed maker holds large positions, so its PnL has a wide spread between runs. A separate power run measured the standard deviation of the paired difference (193,720 in cell A), and n follows from a 95% half-width of 2,000 plus a 10% margin. The two arms share a seed, so they face the same true-value path. Pairing keeps the comparison fair but hardly reduces the noise, which is almost all the fixed maker's inventory.
4. **"You repeated a failed check for cell D. Is that not fishing?"** The check failed because it was underpowered: a market with no drift would pass it only about half the time at 200 seeds. The repeat was one run, five times larger, on fresh seeds, with the same limits and a rule written first that a second failure drops the cell. It does raise the false-pass rate, to at most about 5%, so the failure is stated wherever D's result is. Only the failed market was repeated, and I already expected cell C to go against the adaptive maker.
5. **"What did the grid teach you that the headline did not?"** In these 12 cells the gap was much larger at higher volatility: about 12,000, 72,000 and 321,000 in E. Across the entry thresholds the intervals overlap, which does not prove the gaps are equal. I had predicted a clear fall with the threshold and did not see one: both makers earn less, by about the same amount. It does not show why, because the dealer's floor adapts and the fixed width cannot, and neither maker was refitted.
