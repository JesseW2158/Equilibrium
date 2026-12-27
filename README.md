# Equilibrium

Equilibrium is a market-making simulator in C++20. Several competing market makers quote in one limit order book against noise traders, better-informed traders and a large institutional order. Some makers choose their quoting strategy with a regret-matching learner. A Python package analyses the logged output.

The project asks one question. If the other makers stay the same, does a maker that learned its strategy earn more than the best fixed-spread maker?

**It depends on who the other makers are.** Against makers with a fixed spread, the learned maker earned more. Against three other learned dealers, it earned less. Both hold in two different markets, one where informed traders trade often and one where they are selective. One of those four comparisons (D below) uses a market that failed a check once and passed one approved repeat.

## The main result

One seat was switched between the learned maker and the best of 24 fixed spreads, chosen beforehand on other seeds, with everything else unchanged. The test ran once, on 39,700 random seeds kept aside for it. Money is in tick-shares, which is price in ticks times quantity in shares. One run is 10,000 steps. The intervals are 98.75% because four comparisons share one 95% level.

| | The other three makers | Informed traders | Learned maker earns | Best fixed spread earns | Difference [98.75% interval] |
|---|---|---|---|---|---|
| A | Fixed spread | Frequent | 103,209 | 30,987 | **+72,222** [69,935, 74,623] |
| B | Fixed spread | Selective | 53,379 | 6,728 | **+46,651** [45,183, 48,149] |
| C | Learned dealers | Frequent | -4,640 | 4,440 | **-9,080** [-9,202, -8,956] |
| D | Learned dealers | Selective | 1,104 | 2,750 | **-1,646** [-1,721, -1,571] |

![Difference in profit between the learned maker and the best fixed spread in the four settings, with 98.75% intervals. It is positive in A and B and negative in C and D.](docs/figures/seat_swap.png)

*In the chart, "adaptive" is the learned maker, and "fixed field" and "learned field" are the other three makers.*

- **In C the learned maker loses money.** It would have earned more by not quoting at all.
- **In C and D the best fixed spread hardly trades.** It quotes 64 ticks from the mid and gets about 0.1% of the makers' volume. The result is that the seat does better by almost staying out, and not that a fixed spread is a better way to make markets.
- **The market in D failed its spread check once,** on 200 seeds, and passed one approved repeat on 1,000 new seeds.
- **Each population of learners was trained once,** and only one seat is compared. The intervals do not cover what another training run would give.

## How it works

- **The market.** Prices, quantities and cash are integers. A hidden fundamental value moves at random between quiet and stressed periods. Noise traders price their orders off the book and never see that value.
- **The informed traders.** They see the fundamental value, some of them with a delay, and trade when the quotes are far enough from it. A maker that quotes too tightly loses money to them.
- **The dealer.** It estimates a fair price from public data, shifts its quotes against its inventory, places them relative to its rivals' quotes, and can hold a minimum distance based on its measured trading losses.
- **The learner.** It picks one of 12 dealer strategies for each run. After each run, the simulator replays the same random seed once for every alternative strategy, so the learner compares simulated payoffs and not estimates.

## Other results

Ranges in brackets are 95% intervals.

| Question | Answer | Status |
|---|---|---|
| Does shifting quotes against inventory reduce inventory risk? | Yes. Mean squared inventory falls by 198,208 shares² against the same dealer without the shift. | Passed |
| Does the dealer's estimate of adverse selection measure only information? | No. It reads 2.24 ticks with no informed trader in the market, against a limit of 0.25. | **Failed** |
| After learning, can one dealer gain by switching to another of the 12 strategies? | Not by a meaningful amount. With four learners the possible gain is at most 277 tick-shares per run, against a tolerance of 5,000. | Passed, for one learning run |
| Does competition squeeze profit? | With 1, 2 and 4 learning dealers, profit per share is 2.28, 1.12 and 0.055 ticks. | Reported, one learning run each |
| Does the market price behave like a real one? | Partly. It has fat tails and volatility clustering that its fundamental value lacks, but clustering fades too fast at long lags. | Descriptive |
| Does the lead over a fixed spread depend on volatility? | It is larger when volatility is higher: about 12,000, 72,000 and 321,000 tick-shares of trading profit at half, normal and double volatility. This is against fixed-spread makers only, and neither side was refitted. | Descriptive |

Two of the three Phase 4 gates failed on checks whose limits were set in advance. The failures are reported as found. [The write-up](docs/writeup.md) gives the method, every failed check and the predictions that turned out wrong.

## Safeguards on the results

- Thresholds are written down and committed before a gated run.
- Seeds for tuning, learning, gate checks and the final test do not overlap.
- Two strategies are compared on the same seeds, so both face the same fundamental value and noise-trader draws.
- Parameters are never adjusted to make the learned maker win. A null or negative result is reported as it is.
- A test fails the build if the core library includes file I/O, threads or a random distribution from the standard library.

## Limitations

- **One learning run per population.** Identical dealers settled on different strategies. Another learning seed could give another outcome.
- **Only one seat is compared.** The seat was fixed before any learned strategy was read. It is not typical of the learned dealers: it was the worst of four in one check and the best of four in another.
- **The other learned dealers do not react.** They are frozen, so C and D measure the replacement of one seat and not a new equilibrium.
- **The learned result is narrow.** It covers 12 strategies, one deviating dealer at a time, and is not a Nash equilibrium. "Do not quote" is not one of the 12, and some dealers in a field of four lose money on average.
- **Learners are scored with the true fundamental value.** The dealer never sees it when quoting, but its training profit is marked to it. A real dealer has no such score.
- **Strategies are fixed within a run.** The simulator cannot show collusion that works by reacting to a rival.
- **Two of the dealer's estimates are weak.** The adverse-selection estimate is mostly mechanical, and the volatility estimate is almost frozen because the first version fed on the dealers' own quotes.
- **It is a model.** It has one asset and no latency, and nothing is calibrated to real market data.

The [full list of limitations](docs/writeup.md#limitations) is in the write-up.

## Build and run

You need CMake, Ninja and a C++20 compiler. The Python package needs [uv](https://docs.astral.sh/uv/).

```sh
# Linux, or MinGW g++ on Windows
cmake --preset gcc
cmake --build --preset gcc
ctest --preset gcc

# Windows with MSVC
scripts\msvc.cmd cmake --preset msvc
scripts\msvc.cmd cmake --build --preset msvc
scripts\msvc.cmd ctest --preset msvc

# One simulation. The output directory must be new or empty.
build/gcc/apps/runner/runner --config configs/phase3_f.json --seed 1 --out data/sim_results/example

# Analysis package
cd python
uv sync
uv run pytest
```

`runner --help` lists the learning and evaluation modes.

## Find your way around

`core/` holds the simulator and the learner. `apps/runner/` is the command-line program, `python/` the analysis, `web/` the WebAssembly bindings for the demo, and `configs/` the exact configurations behind each result. Decision records, frozen thresholds and phase reports are in `.10x/`.

## Status

The simulator, the learner and the analysis are done. The simulator also runs in the browser: [watch a market live](https://jesse-h-wang.vercel.app/play/equilibrium/). The demo is watch-only. Its WebAssembly module and worker are in `web/`.

CI builds and tests every push with GCC, Clang with sanitizers, MSVC, WebAssembly and Python. The WebAssembly job runs a smoke test and the demo module's own tests, not the full test suite.

## License

[MIT](LICENSE)
