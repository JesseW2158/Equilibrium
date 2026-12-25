# Equilibrium

Equilibrium is a market-making simulator in C++20. Several competing market makers quote in one limit order book against noise traders, better-informed traders and a large institutional order. Some makers choose their quoting strategy with a regret-matching learner. A Python package analyses the logged output.

The project asks one question. If the other makers stay fixed, does a maker that learned its strategy earn more than the best fixed-spread maker?

**That answer is pending.** The headline test (Phase 6) has not finished, and this page states none of its numbers. The results below come from Phases 4 and 5.

## Results so far

Money is in tick-shares, which is price in ticks times quantity in shares. One run is 10,000 steps. Ranges in brackets are 95% intervals.

| Question | Answer | Status |
|---|---|---|
| Does shifting quotes against inventory reduce inventory risk? | Yes. Mean squared inventory falls by 198,208 shares² against the same dealer without the shift. | Passed |
| Does the dealer's estimate of adverse selection measure only information? | No. It reads 2.24 ticks with no informed trader in the market, against a limit of 0.25. | **Failed** |
| After learning, can one dealer gain by switching to another of the 12 strategies? | Not by a meaningful amount. With four learners the possible gain is at most 277 tick-shares per run, against a tolerance of 5,000. | Passed, for one learning run |
| Does competition squeeze profit? | With 1, 2 and 4 learning dealers, profit per share is 2.28, 1.12 and 0.055 ticks. | Reported, one learning run each |
| Does the market price behave like a real one? | Partly. It has fat tails and volatility clustering that its fundamental value lacks, but clustering fades too fast at long lags. | Descriptive |
| Does the learned maker beat the best fixed-spread maker? | **Pending (Phase 6)** | Pending |

Two of the three Phase 4 gates failed on checks whose limits were set in advance. The failures are reported as found. [The write-up](docs/writeup.md) gives the method, every failed check and the predictions that turned out wrong.

## How it works

- **The market.** Prices, quantities and cash are integers. A hidden fundamental value moves at random between quiet and stressed periods. Noise traders price their orders off the book and never see that value.
- **The informed traders.** They see the fundamental value, some of them with a delay, and trade when the quotes are far enough from it. A maker that quotes too tightly loses money to them.
- **The dealer.** It estimates a fair price from public data, shifts its quotes against its inventory, places them relative to its rivals' quotes, and can hold a minimum distance based on its measured trading losses.
- **The learner.** It picks one of 12 dealer strategies for each run. After each run, the simulator replays the same random seed once for every alternative strategy, so the learner compares simulated payoffs and not estimates.

## Safeguards on the results

- Thresholds are written down and committed before a gated run.
- Seeds for tuning, learning, gate checks and the final test do not overlap.
- Two strategies are compared on the same seeds, which removes most of the shared noise.
- Parameters are never adjusted to make the learned maker win. A null or negative result is reported as it is.
- A test fails the build if the core library includes file I/O, threads or a random distribution from the standard library.

## Limitations

- **One learning run per population.** Identical dealers settled on different strategies. Another learning seed could give another outcome.
- **The learned result is narrow.** It covers 12 strategies, one deviating dealer at a time, and is not a Nash equilibrium. "Do not quote" is not one of the 12, and one of the four dealers loses money on average.
- **Learners train on the true fundamental value.** A real dealer sees that value only with noise and delay.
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

`core/` holds the simulator and the learner. `apps/runner/` is the command-line program, `python/` the analysis, and `configs/` the exact configurations behind each result. Decision records, frozen thresholds and phase reports are in `.10x/`.

## Status

Phases 0 to 5 are done. Phase 6, the headline comparison, is in progress and all its results are pending. The README and write-up are drafts, and the planned watch-only browser demo is not built.

CI is set up for GCC, Clang with sanitizers, MSVC, WebAssembly and Python. It last passed on code at commit `3724fca`. GitHub has refused every job since `6a6ab2f` because of an account limit, so later commits have local test runs only.

## License

[MIT](LICENSE)
