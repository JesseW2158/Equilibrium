# Equilibrium: model, method and results

**Draft. Phase 6 is not finished, and every Phase 6 result is marked as pending.**

This document explains what the simulator models, how the experiments were run, and what Phases 4 and 5 found. For build instructions, see the [README](../README.md).

## The question

A market maker earns the spread from ordinary traders and loses money to traders who know more than it does. It also carries inventory whose value can move against it. The project asks whether a maker that learned how to quote earns more than a well-chosen fixed spread, when the other makers in the book stay the same.

Phase 6 answers that question and is pending. Phases 4 and 5 built and tested what it needs: a field of competing makers, a dealer with a usable rule, a learner, and a check on the prices the market produces.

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

- **Thresholds first.** Each gated check has a limit, a sample size and a seed block committed before the run. A gate gets one attempt. A failure stays on the record.
- **Separate seeds.** Tuning, learning and gate checks use separate seed blocks. Seeds from 1,000,000 up are reserved for the final test.
- **Paired comparisons.** To compare two strategies, the simulator puts each in the same seat, against the same other agents, on the same seeds.
- **Intervals.** They are 95% intervals from a percentile bootstrap over seeds with 10,000 resamples, unless the text says otherwise. Gated checks use one-sided bounds adjusted for the number of checks. The equilibrium checks in 4c must pass with both a Student-t bound and a bootstrap bound.
- **Predictions first.** Expectations were written down before each gated run in Phases 4b and 4c, and the wrong ones are listed below.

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

The later phases use three makers at 16 as the *fixed field*. It is a stable background and not an equilibrium.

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

**Pending. No Phase 6 result is stated here.**

The plan compares a frozen learned maker with the best of 24 fixed half-spreads. Both take the same seat, against the same field, on the same test seeds. The comparison runs in four settings.

| Field | Informed trading | Learned maker minus best fixed spread |
|---|---|---|
| Three fixed-spread makers | Frequent | Pending |
| Three fixed-spread makers | Selective | Pending |
| Three frozen learned dealers | Frequent | Pending |
| Three frozen learned dealers | Selective | Pending |

Selective informed traders wait for a mispricing of 12 ticks instead of 3. The main measure is profit marked to V, with 95% and 98.75% intervals. The four settings will be reported together, whatever their sign.

Also pending are the Sharpe ratio, the maximum drawdown, inventory and volume share of each maker, the charts, and the grid of volatility against informed activity.

## Limitations

### What the learning result does not show

- There is one learning run per population, so the spread of outcomes across learning seeds is unknown.
- The checks cover 12 strategies and one deviating dealer at a time.
- A strategy is fixed for a whole run. Collusion that works by reacting to a rival cannot appear, so its absence means nothing.
- Not quoting is not a strategy in the grid.
- Learners train on profit marked to the true V. A real dealer sees V only with noise and delay.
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

This draft does not rely on these sources for any claim. Each needs a check against the original before it is cited.

- Ho and Stoll (1981, 1983), for the effect of inventory on dealer quotes and for competition between dealers
- Cont (2001), for the list of stylized facts
- Moulin and Vial, for the coarse correlated equilibrium
- Hannan, for the no-regret property
- Cartea et al. (2022), for learning algorithms and tacit collusion between market makers. Only the abstract could be read.

## Where the evidence is

- [Design spec](../.10x/specs/2026-11-11-equilibrium-design.md) and [decision records](../.10x/adrs/)
- Phase reports for [4a](../.10x/reviews/phase-4a-walkthrough.md), [4b](../.10x/reviews/phase-4b-walkthrough.md), [4c](../.10x/reviews/phase-4c-walkthrough.md) and [5](../.10x/reviews/phase-5-walkthrough.md)
- Frozen thresholds and full result tables in [`.10x/sanity/`](../.10x/sanity/)
- [Citation check record](../.10x/reviews/citations-check.md)
