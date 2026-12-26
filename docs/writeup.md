# Equilibrium: model, method and results

This document explains what the simulator models, how the experiments were run, and what they found. The main result is in [Phase 6](#phase-6-the-headline-test). For build instructions, see the [README](../README.md).

## The question

A market maker earns the spread from ordinary traders and loses money to traders who know more than it does. It also carries inventory whose value can move against it. The project asks whether a maker that learned how to quote earns more than a well-chosen fixed spread, when the other makers in the book stay the same.

Phase 6 answers that question. The learned maker earned more when the other makers used a fixed spread, and less when they were learned dealers too. One of the two markets behind the second result failed a check once and passed one approved repeat. Phases 4 and 5 built and tested what Phase 6 needs: a field of competing makers, a dealer with a usable rule, a learner, and a check on the prices the market produces.

## The model

### Prices and time

Prices are whole ticks, and quantities are whole shares. A run has 10,000 steps and opens at 10,000 ticks. The engine alone submits and cancels orders. Agents return requests. After every step the engine checks that cash and inventory sum to the same totals as before.

The fundamental value V is a geometric Brownian motion with two volatility states. Volatility per step is 0.0002 in the quiet state and 0.001 in the stressed state. The chance of a switch is 0.001 per step into stress and 0.01 per step out of it, so the market is stressed for about one step in eleven.

The reference price is the mid when both sides of the book have orders. Otherwise it is the last trade price, or the opening price if nothing has traded.

### Traders

- **Noise traders** arrive at random, 2 orders per step on average. 30% are market orders. The others are limit orders placed a random distance from the reference price, 4 ticks on average before rounding. Noise traders never use V.
- **Three informed traders** see V with delays of 0, 5 and 20 steps. Each trades when a quote is at least 3 ticks better than the value it sees. Each takes at most half of the depth it would accept. No other agent can read V, and a build-time check on the include files guards that rule.
- **One institutional trader** splits orders of 500 shares into 10 slices over 100 steps.
- **Market makers** quote 10 shares on each side. Their order of action is reshuffled every step, so no seat has a standing advantage.

### The competitive dealer

The dealer uses only public data and its own inventory. It builds its quotes in four steps.

1. **Fair price.** It takes the mid without its own quotes and adds an order-flow term. The term is 6.514 ticks times the imbalance between buying and selling over the last 10 steps.
2. **Inventory shift.** It subtracts `s × γ × σ² × h × q`, where q is its inventory, σ² its estimate of price variance, h a horizon of 10 steps, γ a constant and s the strength of the shift. A dealer that holds a lot of stock therefore quotes lower.
3. **Placement.** It improves on the best rival price, joins it, or quotes behind it, and moves that quote by the shift.
4. **Floor.** It keeps each quote at least `max(f × a, 0.5)` ticks from its shifted fair price. Here a is its estimate of adverse selection, which is the average move of the price against the resting side over the 10 steps after a trade.

Bids round down and asks round up, and the dealer never crosses the book. It stops quoting a side that would take its inventory past 1,000 shares.

The shift has the form of the reservation price in Avellaneda and Stoikov (2008, eq. 8), with their remaining time T - t replaced by the fixed horizon h. Their model has a single optimising agent whose orders fill at a rate that falls with the distance from the mid. This model has several dealers in one book, so it borrows the form of the shift and not their optimal spread.

## The method

### Rules fixed before each result

- **Thresholds first.** Each gated check has a limit, a sample size and a seed block committed before the run. A gate gets one attempt. A failure stays on the record. One market check in Phase 6 was repeated once, with approval, and its failure is shown with the result.
- **Separate seeds.** Tuning, learning and gate checks use separate seed blocks. Seeds from 1,000,000 up are reserved for the final test. Phase 6 used 1,000,000 to 1,039,699 once.
- **Paired comparisons.** To compare two strategies, the simulator puts each in the same seat, against the same other agents, on the same seeds.
- **Intervals.** They are 95% intervals from a percentile bootstrap over seeds with 10,000 resamples, unless the text says otherwise. Gated checks use one-sided bounds adjusted for the number of checks. The equilibrium checks in 4c must pass with both a Student-t bound and a bootstrap bound. The four headline comparisons in Phase 6 share one error rate, so each has a 98.75% interval.
- **Predictions first.** Expectations were written down before each gated run in Phases 4b and 4c, and before the headline test and the sensitivity grid in Phase 6. The wrong ones are listed below.

### Profit

Profit is marked to V, because the makers' own quotes move the mid. It splits into two parts. *Edge* is what each trade earned against V at the moment of the trade. The rest is the change in the value of inventory, which has an expected value of zero for an agent that cannot foresee V. Edge is far less noisy, so both appear below.

### The learner

The learner chooses among 12 strategies: three placements, two shift strengths (s = 1 or 4) and two floors (f = 0 or 1). It keeps one strategy for a whole run, which is one episode.

It uses unconditional regret matching, the procedure in section 4(c) of Hart and Mas-Colell (2000). The regret of a strategy is how much more the learner would have earned by always playing it. The learner picks each strategy with probability proportional to its positive regret. Their Theorem B shows that a player who follows the procedure does, in the long run, no worse than its best single strategy in hindsight, whatever the others do.

If every player has no regret in this sense, the joint play approaches the set of coarse correlated equilibria. That follows from the definition. In such an equilibrium, no player gains by committing in advance to one fixed strategy. It is a weaker condition than Nash equilibrium.

The learner needs the payoff of strategies it did not play. The simulator produces them. Each episode runs the played profile, then replays the same seed once for each strategy of each learning seat. With N learners that is 1 + 12N runs per episode. Each learning run has 40,000 episodes on seeds 60,000 to 99,999. The learner's average mix over the run is then frozen and tested on other seeds.

Counterfactual regret minimisation (Zinkevich et al., 2007) is later work that applies regret matching at each decision point of a sequential game. This project has one decision per episode and does not use it.

## Phase 4a: fixed-spread makers

**Gate: failed on two checks.** Four fixed-spread makers shared the book, on 200 seeds.

- **The tuned field can be exploited.** Tuning on a grid of 11 widths chose a half-spread of 16 ticks for every maker. A maker that quotes 10 against three makers at 16 gains 28,038 [25,625, 30,207] tick-shares of edge per run. This failure was predicted. No single width on the grid is a best response to itself, because the makers undercut each other and then retreat.
- **The tightest maker was not picked off the most per share.** It got the most fills, as expected. It also lost the least per share, although the design spec expected it to lose the most. In total it still lost the most.
- **Seat order has no detectable effect.** Volume shares were about 0.25 for each seat.

The reproducibility check for this phase ran after the attempt instead of before it. The record lists that as a process failure.

The later phases use three makers at 16 as the *fixed field* in the frequent market. It is a stable background and not an equilibrium.

## Phase 4b: the dealer's rule

**Gate: failed on one of three checks.** The dealer played one fixed strategy (join, s = 1, f = 1) without learning, on 200 seeds.

| Check | Estimate | One-sided bound | Limit | Result |
|---|---|---|---|---|
| Inventory shift reduces mean squared inventory, against the same dealer without it | -198,208 shares² | -173,890 | below 0 | Passed |
| The dealer holds less inventory than the best fixed-spread maker from 4a | -271,428 shares² | -215,600 | below 0 | Passed |
| The adverse-selection estimate is near zero without informed traders | 2.240 ticks | 2.273 | at most 0.25 | **Failed** |

The third check matters for how to read the dealer. Its floor was meant to rise with information in the order flow. Most of the estimate remains when nobody is informed, so the floor mainly measures how this book moves after a trade. A later, unplanned measurement found 1.434 ticks in a market without a dealer.

In a reported comparison that was not gated, the dealer earned 71,340 [67,137, 75,549] more edge per run than the fixed-spread maker at 10. The gap was large enough to trigger a check for leaked information, and the check found none. This dealer did not learn, so the comparison says nothing about learning.

## Phase 4c: the learners

**Gate: passed on the first attempt,** on 200 seeds.

### Two changes before learning

Both were made before any learning run, and both matter when you read the result.

1. **The volatility estimate was almost frozen.** In rehearsal it fed on the dealers' own quotes, and prices ran away to between 10 million and 1 billion ticks in 99 of 120 runs of one setup. A much longer memory fixed that. The inventory shift therefore no longer reacts to volatility, and the comparisons in 4b do not carry over.
2. **One equilibrium check was extended.** A learner that settles on one strategy would have been read as "inconclusive", because every sampled profile is the same. The new rule bounds the possible gain from the exact share of other play.

### What the learners chose

Every learner played one strategy in at least 99.77% of its 40,000 episodes. The ranges are 1.96 standard errors over 200 seeds.

| Population | Seat | Strategy | Profit per run |
|---|---|---|---|
| Fixed field, one learner | 4 | join, s = 1, f = 1 | 102,926 ± 1,839 |
| One learner alone | 4 | behind, s = 1, f = 1 | 79,556 ± 1,273 |
| Two learners | 4 | behind, s = 4, f = 1 | 36,003 ± 1,005 |
| Two learners | 5 | join, s = 1, f = 1 | 43,679 ± 893 |
| Four learners | 4 | behind, s = 1, f = 1 | -4,802 ± 861 |
| Four learners | 5 | behind, s = 4, f = 1 | 2,520 ± 381 |
| Four learners | 6 | behind, s = 4, f = 0 | 5,649 ± 452 |
| Four learners | 7 | behind, s = 4, f = 1 | 2,375 ± 336 |

The chart shows each learner's average regret per episode. FF is the fixed field with one learner, and N1, N2 and N4 are one, two and four learners. The straight lines on the right mean that the total regret no longer changed, because the learner had settled on one strategy. Low regret in training is not evidence of an equilibrium. The next section tests that on other seeds.

![Average regret per episode for each of the eight learners, on logarithmic axes. All eight fall to below 2 tick-shares after 40,000 episodes.](figures/regret.png)

### Can a dealer do better by switching?

| Check | Result (98.75% bound) | Limit |
|---|---|---|
| Gain from switching, learner in the fixed field | at most 77 | 5,000 |
| Gain from switching, four learners | at most 277 | 5,000 |
| Gain from switching, two learners | at most 40 | 5,000 |
| Rank correlation of inventory with posted price, four learners | -0.645, at most -0.642 | below 0 |

The claim these checks support is limited. The joint play is an approximate coarse correlated equilibrium of the 12-strategy game, at a tolerance of 5,000 tick-shares per run, for one learning run. It is not a Nash equilibrium, and it says nothing about strategies outside the grid.

Two facts qualify the pass. The checks for two and four learners pass only through the extended rule. Without it they read "inconclusive", which counts as a failure. The tolerance is also as large as the payoffs with four learners, although the measured bounds are far below it.

### Competition between learning dealers

This part is reported and not gated. Each row is one learning run.

| Learning dealers | Mean quoted spread (ticks) | Profit per share (ticks) |
|---|---|---|
| 1 | 12.82 | 2.28 |
| 2 | 10.09 | 1.12 |
| 4 | 8.07 | 0.055 [0.038, 0.073] |

![Mean quoted spread of the dealers with one, two and four learning dealers: 12.82, 10.09 and 8.07 ticks.](figures/spread_n.png)

With four dealers, profit per share is below the competitive benchmark of half a tick. The quoted spread points the other way. It is 3.72 [3.68, 3.76] ticks above the benchmark built from the dealers' measured adverse selection. Profit per share was named the primary measure before any run, because quotes that never trade also count in the quoted spread.

A dealer cannot choose to stop quoting. A dealer that loses money stays in and pulls the pooled profit down.

### Predictions that were wrong

- Every learner would put at least 90% of its play on the weak inventory shift. Four of eight settled on the strong one.
- With four learners, quoting behind the best rival would take less than 5% of play. It took almost all of it.
- Profit per share with four learners would be above half a tick. It was 0.055.

All learners stopped switching early, at episode 125 of 40,000 at the latest. Identical dealers ended on different strategies. The first few episodes probably decide which dealer ends where, but one learning run per population cannot show that.

## Phase 5: does the price look like a market price?

This phase is descriptive. It has no gate and no correction for the number of statistics. It reuses the 4c runs, from step 1,001 on. V is the control, because its statistics can be worked out by hand. The measured values for V agree with those formulas. For example, its excess kurtosis at 1, 10 and 100 steps is 14.1, 13.6 and 9.7, against 14.1, 13.6 and 10.1 in theory.

The table shows the market with four learning dealers. Excess kurtosis measures fat tails and is 0 for a normal distribution. Volatility clustering is the autocorrelation of squared returns. The rows for a single volatility state use each run's own mean and variance.

| Statistic | Price | V | Reading |
|---|---|---|---|
| Excess kurtosis, 1 step, quiet state | 12.9 [8.6, 18.5] | 0 | Larger than V's |
| Excess kurtosis, 1 step, stressed state | 6.8 [4.8, 9.6] | 0 | Larger than V's |
| Volatility clustering, lag 1, quiet state | 0.180 [0.153, 0.214] | 0 | Larger than V's |
| Volatility clustering, lag 1, stressed state | 0.114 [0.056, 0.259] | 0 | Larger than V's |
| Excess kurtosis, 100 steps, both states | 9.98 [9.19, 10.8] | 9.73 | Not distinguished from V's |
| Volatility clustering, lag 100, both states | 0.017 [0.010, 0.031] | 0.101 | Smaller than V's |
| Autocorrelation of price returns, lag 1 | 0.480 [0.473, 0.487] | 0.003 | Larger than V's |
| Autocorrelation of trade-price returns, lag 1 | -0.289 [-0.293, -0.286] | not applicable | Negative, as expected |

- **Trading adds structure at short horizons.** Within one volatility state V has neither fat tails nor clustering, and the price has both. The analysis does not identify the cause.
- **At 100 steps the fat tails cannot be told apart from V's.** The project calls them inherited from V. That does not show that trading adds nothing.
- **Clustering fades too fast.** At lags 10, 50 and 100 the price has less of it than V.
- **Price returns are predictable from one step to the next.** The autocorrelation of 0.48 is 0.18 in the fixed field, 0.17 with two learners and -0.03 with one. The price may be following V with a delay, or the dealers may be following each other. Neither explanation was tested.
- **Trade prices bounce between bid and ask.** Roll (1984) derives a negative covariance of successive price changes from that bounce, equal to minus the square of half the spread, when no new information arrives. Glosten and Milgrom (1985, p. 83) show that a spread caused only by adverse selection does not produce it. The negative value here is therefore not evidence of adverse selection.

The unconditional one-step kurtosis is 48.8, and it should not be quoted alone. One seed of 200 supplies 35% of its fourth moment.

The optional comparison with SPY was not run.

## Phase 6: the headline test

The test puts a frozen learned maker and a fixed-spread maker in the same seat (seat 4), against the same three makers, on the same seeds. It ran once, on 39,700 test seeds that nothing else had used. The measure is profit marked to V.

### The setup

- **Two markets.** In the *frequent* market, used in all phases above, informed traders act on a mispricing of 3 ticks. In the *selective* market they wait for 12 ticks. The makers were tuned again and the learners trained again for the selective market.
- **Two fields.** The other three makers are either fixed-spread makers (half-spread 16 in the frequent market and 20 in the selective one) or frozen learned dealers from the four-learner run of that market. In the selective market every learner settled on quoting behind the best rival with f = 1.
- **A tuned rival.** The fixed-spread maker uses the best of 24 half-spreads, from 1 to 64 ticks. It was chosen on separate seeds for each of the four settings, by its mean edge.
- **The number of seeds** came from a separate run that printed standard deviations and no means. The largest one, in setting A, sets the number for all four.

The selective market was picked because informed traders trade fewer shares in it. It was a fifth candidate, added after the first four failed the selection rule, and it was first called "informed-light". That name was wrong. The cost was measured only after the choice: informed trading there costs the other accounts about 25% more in total, mostly because the slowest informed trader stops losing money. The name changed after the first tuning results for fixed-spread makers in that market had been read, and before any learned payoff or strategy was. Two markets show whether the result holds twice. They do not show a trend.

### The answer

| | Other three makers | Informed trading | Fixed half-spread | Learned maker earns | Fixed maker earns | Learned minus fixed [98.75%] |
|---|---|---|---|---|---|---|
| A | Fixed spread | Frequent | 14 | 103,209 | 30,987 | **+72,222** [69,935, 74,623] |
| B | Fixed spread | Selective | 19 | 53,379 | 6,728 | **+46,651** [45,183, 48,149] |
| C | Learned dealers | Frequent | 64 | -4,640 | 4,440 | **-9,080** [-9,202, -8,956] |
| D | Learned dealers | Selective | 64 | 1,104 | 2,750 | **-1,646** [-1,721, -1,571] |

![Difference in profit between the learned maker and the best fixed spread in settings A to D, with 98.75% intervals. It is positive in A and B and negative in C and D.](figures/seat_swap.png)

*In this chart, "adaptive" is the learned maker, and "field" means the other three makers.*

**Against fixed-spread makers, the learned maker earned more than the best fixed spread in both markets. Against learned dealers, it earned less in both markets.** The market in D failed its spread check once and passed one approved repeat, as described below.

### Reading the losses in C and D

In the frequent market, little profit is left when four dealers follow the same rules. In 4c, profit per share in that field was 0.055 ticks. It was not measured in the selective market. In C, seat 4 ended on a strategy that loses 4,640 per run, and it has no option to stop quoting. Not quoting would have earned 0.

The winning rival in both settings quotes 64 ticks from the mid, the widest value tried. It gets about 0.1% of the makers' volume. In tuning, mean edge against the learned dealers kept rising with width, up to that limit. So the losses show that the seat does better by almost staying out of the market. They do not show that a fixed spread is a better way to make markets. In D, whose market failed its spread check once and passed one approved repeat, not quoting would have earned less than the learned maker's 1,104. There the very wide quote beats the learned maker and staying out does not.

A win for a fixed spread does not contradict the equilibrium check in 4c. That check covers 12 strategies, and a 64-tick quote is not one of them.

### The failed check in setting D

Before the test, each market had to show a stable spread. The 95% interval for the change from the early to the late part of a run, as a log ratio, had to stay inside -0.05 to 0.05. The selective market with four learned dealers failed on 200 seeds, with -0.025 [-0.062, 0.013]. Every other check passed.

The interval was too wide for the limit. A market with no drift at all would pass at that sample size only about half the time. This was worked out after the failure and should have been computed before the check. One repeat was approved, on 1,000 new seeds with the same limits, and a second failure would have dropped the setting. Only the market that failed was repeated. The repeat gave 0.010 [-0.007, 0.027] and passed. Two looks raise the chance of a false pass from 2.5% to at most about 5%.

### Risk and volume

These numbers are for seat 4 and are descriptive. The Sharpe ratio is the mean of the final profit over seeds divided by its standard deviation, and is not annualised. Drawdown is the largest fall in profit within a run, averaged over seeds. The [headline report](../.10x/sanity/phase-6-headline-report.md) gives a 95% interval for each value and each difference.

| | Maker | Sharpe ratio | Maximum drawdown | Mean squared inventory (shares²) | Share of makers' volume |
|---|---|---|---|---|---|
| A | Learned | 7.82 | 3,511 | 200 | 86.0% |
| A | Fixed, 14 | 0.17 | 180,077 | 237,420 | 62.9% |
| B | Learned | 6.64 | 3,680 | 171 | 87.1% |
| B | Fixed, 19 | 0.06 | 116,308 | 94,809 | 55.9% |
| C | Learned | -0.73 | 9,633 | 135 | 21.0% |
| C | Fixed, 64 | 0.62 | 6,401 | 367 | 0.10% |
| D | Learned | 0.479 | 2,895 | 30 | 27.2% |
| D | Fixed, 64 | 0.479 | 5,266 | 238 | 0.13% |

The fixed-spread maker does not manage its inventory. In A and B it holds large positions, and most of its risk comes from them. In C the learned maker is worse on both risk measures, with a Sharpe ratio of -0.73 against 0.62 and a deeper drawdown. In D the two Sharpe ratios cannot be told apart: the difference is -0.0004 [-0.016, 0.015]. The market in D is the one that failed its spread check once and passed the repeat.

The histograms show the final profit of seat 4 on each test seed, in setting A and then in setting C. The learned maker is in the upper panel of each and is labelled "competitive dealer". The two charts have different scales.

![Final profit per seed in setting A. The learned maker's profit is concentrated around a mean of 103,209. The fixed maker's is spread widely around a mean of 30,987, with a long left tail.](figures/pnl_hist_A.png)

![Final profit per seed in setting C. The learned maker's mean is -4,640 and the fixed maker's is 4,440.](figures/pnl_hist_C.png)

### Is the large gap a bug?

A result that looks too good was treated as a possible leak of V. The checks and their limits were set before the run and computed before any result was shown. In setting A the limit was a gap of 75,549 in edge, and the measured gap was 73,885, so the check did not fire, by a small margin. Two descriptive comparisons outside that check are just above the limit: the same test against a fixed maker at 10 (75,719) and the matching grid cell (75,602). All 204 integrity checks passed, and no run diverged.

### The sensitivity grid

The grid repeats setting A's comparison at three levels of volatility and four entry thresholds for informed traders, with 200 seeds each. It is descriptive. Nothing was refitted, and it says nothing about a field of learned dealers. Seat 4 plays the learner's most common strategy (join, s = 1, f = 1), which it used in 99.8% of its episodes.

The table shows edge, learned minus fixed, with 95% intervals.

| Volatility | Entry at 3 ticks | 6 ticks | 9 ticks | 12 ticks |
|---|---|---|---|---|
| × 0.5 | 12,895 [11,824, 13,975] | 11,410 [10,318, 12,511] | 12,040 [10,995, 13,082] | 13,065 [12,044, 14,098] |
| × 1 | 75,602 [71,406, 79,707] | 71,788 [67,477, 76,019] | 71,523 [67,126, 75,760] | 71,028 [66,715, 75,231] |
| × 2 | 320,659 [302,514, 338,908] | 322,807 [304,379, 341,100] | 320,779 [302,434, 339,291] | 320,070 [301,717, 338,386] |

- **The learned maker earned more in all 12 cells,** and the gap is larger at higher volatility.
- **The entry threshold makes no visible difference to the gap.** Within a row the intervals overlap, which does not prove that the gaps are equal. Both makers earn less when the threshold is higher.
- **At double volatility most of the growth in the gap is the fixed maker's loss.** Its edge is between -142,054 and -235,912 per run. Its half-spread stays at 14 ticks while V moves about twice as far per step, which is a likely reason, but the grid does not test it.
- **The comparison is not even at other volatilities.** The dealer's inventory shift uses a volatility that is almost fixed, so at half and double volatility it is wrong by design. Its floor does adapt during a run, and the fixed spread cannot. The grid does not separate these effects.
- **The gap at double volatility is over four times the limit used for setting A.** It was examined as a possible defect, and none was found.

The grid is read in edge because the fixed maker's inventory makes total profit very noisy at 200 seeds. Total profit shows a larger gap in every cell.

### Predictions that were wrong

All four headline signs were predicted correctly, and all four values fell inside their 80% ranges. Wrong predictions from tuning the selective market are in [its record](../.10x/sanity/phase-6-light-tuning.md). The grid's predictions were worse than the headline's:

- The gap at half volatility would be 40,000 to 45,000. It was about 12,000.
- The gap at double volatility would be 180,000 to 200,000. It was about 321,000.
- The gap would shrink as the entry threshold rises. The intervals overlap.
- At half volatility the fixed maker's edge would be above its value in the market it was tuned in (normal volatility, entry at 3 ticks: 28,779). That held only at the 3-tick threshold.
- At least one cell at double volatility would fail a market check. None did.

## Limitations

### What the learning result does not show

- There is one learning run per population, so the spread of outcomes across learning seeds is unknown. No interval in this document covers it.
- Phase 6 compares seat 4 only. The seat was fixed before any learned strategy was read, and it is not typical. It earned the least of the four in 4c's evaluation and the most of the four in the selective market's check.
- In settings C and D the other three dealers are frozen, and they learned against a dealer in seat 4. They do not react to the fixed-spread maker that replaces it. Each dealer draws its strategy independently, and the equilibrium check on joint play does not cover that.
- The same equilibrium check on the selective market supports the claim at a tolerance of 5,000, with a possible gain of at most 858. The joint check passes only through the extended rule and reads "inconclusive" without it. The dealers there earn only between -2,485 and 1,096, so at that scale it says little.
- The two markets used the same random seeds for learning, so they are not independent replications.
- The number of seeds was set by setting A. In C and D even a small gap has an interval that excludes 0.
- The rival was chosen on edge, while the learner trained on total profit.
- The dealer's parameters for the frequent market were measured with a fixed-spread maker at 10 in the book, and not at 14, the rival used in Phase 6.
- In the frequent market the slowest informed trader loses money on average.
- The checks cover 12 strategies and one deviating dealer at a time.
- A strategy is fixed for a whole run. Collusion that works by reacting to a rival cannot appear, so its absence means nothing.
- Not quoting is not a strategy in the grid.
- Learners train on profit marked to the true V. The dealer's quotes never use V, but a real dealer could not be scored this way either, because it sees V only with noise and delay.
- Learners train without an inventory penalty. With the penalty from 4b, the reading with one learner turns against the claim, and the reading with four becomes inconclusive.

### What is weak in the dealer and the market

- The adverse-selection estimate is mostly mechanical, as 4b showed.
- The volatility estimate is almost frozen, so the inventory shift does not react to volatility.
- The fixed field is not an equilibrium. A result against it depends on that field.
- The price stays near V only with three informed traders, and that was checked only to 10,000 steps. One informed trader is not enough.
- The Phase 3 gate failed one item. Both sides of the book were quoted on 98.12% of steps, against a limit of 99%. With one learning dealer the share is 98.1%.
- A maker that acts later in a step sees the quotes of those that acted earlier. The reshuffle makes that fair on average and does not remove it.

### What the simulator leaves out

- There is one asset, no latency and no fees.
- Nothing is calibrated to real data, so the numbers do not predict real profits.
- Results are not promised to be bit-identical across compilers and platforms.

## Related work

**Adverse selection.** Glosten and Milgrom (1985, Proposition 1) show that a spread appears even when the market maker is risk-neutral, has no costs and makes no expected profit, as long as some traders may know more. That is why a dealer here cannot quote at zero distance without losing money to the informed traders.

**Pricing algorithms.** Calvano et al. (2020) find that Q-learning algorithms in a repeated pricing game learn to charge more than the competitive price. The algorithms support those prices by punishing deviations for a limited time. That mechanism needs strategies that react to past prices, which the strategies here do not.

**Algorithmic market makers.** Colliard, Foucault and Lovo (2026) let Q-learning market makers compete in a Glosten and Milgrom setting. Prices settle above the competitive level. The authors rule out punishment, because their algorithms cannot condition on past trading, and attribute the markup to noisy feedback about undercutting. In their working paper, the markup shrinks as more algorithms compete. The table for 1, 2 and 4 dealers above moves in the same direction, but the two models differ too much for that to count as a replication.

**Learning in dealer markets.** Cont and Xiong (2024) model dealers as players in a stochastic differential game with a deep reinforcement learning algorithm. Their simulated spreads settle above the Nash level without any sharing of information, which they call tacit collusion. Their definition of collusion is a Pareto optimum of the game, so it is not the same test as the per-share benchmark used here.

## References

Each entry was checked against the text of the paper for the claim made above. The last column names the version that was read.

| Reference | Version read |
|---|---|
| Avellaneda, M. and Stoikov, S. (2008). High-frequency trading in a limit order book. *Quantitative Finance* 8(3), 217-224. [doi:10.1080/14697680701381228](https://doi.org/10.1080/14697680701381228) | Published |
| Calvano, E., Calzolari, G., Denicolò, V. and Pastorello, S. (2020). Artificial intelligence, algorithmic pricing, and collusion. *American Economic Review* 110(10), 3267-3297. [doi:10.1257/aer.20190623](https://doi.org/10.1257/aer.20190623) | Accepted manuscript |
| Colliard, J.-E., Foucault, T. and Lovo, S. (2026). Algorithmic pricing and liquidity in securities markets. *Review of Financial Studies*, hhag010. [doi:10.1093/rfs/hhag010](https://doi.org/10.1093/rfs/hhag010) | Working paper of March 2025, and part of the published version. The effect of more algorithms was checked in the working paper only. |
| Cont, R. and Xiong, W. (2024). Dynamics of market making algorithms in dealer markets: Learning and tacit collusion. *Mathematical Finance* 34(2), 467-521. [doi:10.1111/mafi.12401](https://doi.org/10.1111/mafi.12401) | Published |
| Glosten, L. R. and Milgrom, P. R. (1985). Bid, ask and transaction prices in a specialist market with heterogeneously informed traders. *Journal of Financial Economics* 14(1), 71-100. [doi:10.1016/0304-405X(85)90044-3](https://doi.org/10.1016/0304-405X%2885%2990044-3) | Published |
| Hart, S. and Mas-Colell, A. (2000). A simple adaptive procedure leading to correlated equilibrium. *Econometrica* 68(5), 1127-1150. [doi:10.1111/1468-0262.00153](https://doi.org/10.1111/1468-0262.00153) | Published |
| Roll, R. (1984). A simple implicit measure of the effective bid-ask spread in an efficient market. *Journal of Finance* 39(4), 1127-1139. [doi:10.1111/j.1540-6261.1984.tb03897.x](https://doi.org/10.1111/j.1540-6261.1984.tb03897.x) | Published |
| Zinkevich, M., Johanson, M., Bowling, M. and Piccione, C. (2007). Regret minimization in games with incomplete information. *Advances in Neural Information Processing Systems* 20. | Proceedings |

### Citations still to be checked

This document does not rely on these sources for any claim. Each needs a check against the original before it is cited.

- Ho and Stoll (1981, 1983), for the effect of inventory on dealer quotes and for competition between dealers
- Cont (2001), for the list of stylized facts
- Moulin and Vial, for the coarse correlated equilibrium
- Hannan, for the no-regret property
- Cartea et al. (2022), for learning algorithms and tacit collusion between market makers. Only the abstract could be read.

## Where the evidence is

- [Design spec](../.10x/specs/2026-11-11-equilibrium-design.md) and [decision records](../.10x/adrs/)
- Phase reports for [4a](../.10x/reviews/phase-4a-walkthrough.md), [4b](../.10x/reviews/phase-4b-walkthrough.md), [4c](../.10x/reviews/phase-4c-walkthrough.md), [5](../.10x/reviews/phase-5-walkthrough.md) and [6](../.10x/reviews/phase-6-walkthrough.md)
- The [headline report](../.10x/sanity/phase-6-headline-report.md) and the [grid report](../.10x/sanity/phase-6-grid-report.md)
- Frozen thresholds and full result tables in [`.10x/sanity/`](../.10x/sanity/)
- [Citation check record](../.10x/reviews/citations-check.md)
