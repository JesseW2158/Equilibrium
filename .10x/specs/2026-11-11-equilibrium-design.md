# Equilibrium — Design Spec and Delivery Plan

**Date:** 2026-11-11 (revision 2)
**Status:** Approved by the user on 2026-11-11
**Source brief:** `Equilibrium.md`, the original brief, deleted by the user on 2026-11-11 and never committed; section 2 quotes every point it corrects. Where this spec and the brief disagree, this spec wins. Every disagreement is listed in section 2 with the reason.

**Revision 2.1 (2026-11-12):** sections 4.3 and 4.9 amended with the user's approval after the Phase 0 advisor review (ADR-002, ADR-005).

**Revision 2.2 (2026-11-13):** section 4.3 noise limit-price formula corrected to match ADR-002 (wording only).

**Revision 2 changes:** several competing market makers in one book instead of one maker per run; Avellaneda-Stoikov replaced by a competitive dealer model; the browser demo is watch-only; the learning informed trader moved to future work.

---

## 1. Goal

A single-asset market simulator in C++ with a real limit order book, exogenous noise flow, informed traders, a large institutional order, and several competing market makers. Some makers quote a fixed spread; the adaptive ones use a competitive dealer model (inventory skew, a spread floor set by measured adverse selection, placement relative to rival quotes) with a regret-matching learner choosing how aggressive to be. A Python layer analyses the logged output. A browser demo lets a visitor watch any agent in a live market.

**Done means:**

1. On held-out seeds (at least 200, disjoint from the seeds used for tuning and learning), a seat-swap comparison: the other makers held fixed, one seat switched between a *tuned* fixed-spread maker and the adaptive maker, paired by seed. Reported as mean difference in PnL, Sharpe and max drawdown with bootstrap 95% confidence intervals, in two informed-trading regimes: *frequent* (the normal market, entry threshold 3 ticks) and *selective* (entry threshold 12 ticks). (Amended 2026-12-24, user approval: this said "informed-heavy and informed-light"; ADR-012 says why.)
2. Average regret per episode falls roughly as 1/sqrt(T).
3. The equilibrium checks in section 4.9 are run and reported, whichever way they come out.
4. CI green on three compilers plus a WebAssembly build.
5. A README a recruiter can read in two minutes, with a real limitations section.
6. A watch-only demo live on the portfolio site at `/play/equilibrium/`, running the same C++ core in the browser.

A negative or null result in (1) or (3) is an acceptable outcome and gets reported as such. Tuning until the adaptive maker wins is not.

## 2. Corrections to the brief

These are defects or gaps in `Equilibrium.md`, ordered by how much damage they would do if built as written.

| # | Brief says | Problem | This spec |
|---|---|---|---|
| C1 | Naive MM quotes around mid; noise is "marketable" (sec 4) and "offset from mid" (Phase 2) | Nothing anchors the price. If only market makers rest orders, mid is the makers' own quotes. The two descriptions of noise contradict each other. | Noise both rests and hits (section 4.3). Fundamental value reaches the book only through the informed traders. |
| C2 | "Same random seed, naive vs your MM, a measurable gap" | One seed is n=1. Learning and evaluating on the same seeds is overfitting. | Many seeds, train/test split, paired differences with confidence intervals (section 6). |
| C3 | Naive MM with a fixed 5-tick half-spread is the baseline | An untuned baseline is a strawman. | Baseline is the best fixed half-spread found by grid search on the training seeds. |
| C4 | One market maker facing the flow alone; "game-theoretic", cites Zinkevich et al. (2007) | With one learner and fixed opponents, regret matching is a bandit that finds the best of 12 settings. No game is being solved. The algorithm described is Hart & Mas-Colell (2000); Zinkevich et al. is CFR, which builds on it. | Several makers compete in one book and, in Phase 4c, learn against each other. That is a game. Both papers cited for what they are. |
| C5 | Avellaneda-Stoikov quoting | A single-dealer model. It prices as if no rival quotes exist, so in a book with competitors its quotes sit behind the best price or undercut into losses, and its fill-rate parameter `k` means nothing when fills depend on rivals. | Competitive dealer model (section 4.7). A-S is cited as the single-dealer case, not built. |
| C6 | `std::map<double, std::deque<Order>>` | Floating-point keys split one price level into several. `deque` gives O(n) cancel from the middle. | Prices are integer ticks. Levels are `std::list<Order>` with an id-to-iterator index. |
| C7 | Unit test: "no negative inventory" | Wrong. A market maker is short about half the time. | Replaced by exact conservation: inventories sum to zero, cash sums to zero, every step. |
| C8 | Code block at the end of sec 4 runs noise before agents | Stale; contradicts the corrected order in the text above it. Passes `nullptr` and `*a` to the same parameter. | Text order is right; see section 4.5. The book takes no agent pointer at all. |
| C9 | "Regret-matching loop" with no feedback model | Regret matching needs the payoff of strategies that were *not* played. | Counterfactual replay from the same seed (section 4.8). |
| C10 | Informed trader with an inventory cap | Once capped it stops trading and the price detaches from fundamental value for good. | Entry threshold, exit rule that unwinds when mispricing closes, and the cap (section 4.6). Phase 3 finding (2026-11-25, decisions.md): the exit rule cannot bound inventory in this book. Every informed trade takes liquidity and its price impact is permanent (noise limit orders are priced off the reference price), so an unwind re-triggers entry; the inventory needed to keep the price near V grows like sqrt(t), and a cap only sets the horizon over which the price stays anchored. A second regime varies activity (order size, entry, number of seats), never the cap. |
| C11 | "IOC (fill-or-kill the marketable part)" | Mixes up two order types. | IOC only. No FOK. |
| C12 | Self-trade prevention for all agents | Noise flow is one ledger account standing in for many traders. | Self-trade prevention per agent id, noise account exempt. |
| C13 | "Log the seed for reproducibility" | `std::normal_distribution` and friends give different numbers on MSVC and libstdc++. | `std::mt19937_64` plus our own small samplers. Determinism guaranteed and tested per platform. Bit-identity across native platforms is *not* promised, because `exp`/`log` differ in the last bit between C libraries. |
| C14 | Repo root is `market-sim/` | The repo is already `Equilibrium`. | Layout sits at the repo root. |

## 3. Scope

**In:** the brief's Phases 0-7 as corrected above; several competing makers; the competitive dealer model; makers learning against each other; a watch-only browser demo (Phase 8).

**Future work, not planned:** a learning informed trader; a visitor taking over a maker's seat in the demo (the engine's seat design allows it later without rework).

**Out:** Avellaneda-Stoikov as a built agent, multiple assets, latency, queue-position models beyond FIFO, hidden or iceberg orders, a volume-participation slicer, multithreading (add only if a measured run is too slow), sweep infrastructure in C++. For the demo: any server or backend, accounts, a shared leaderboard, a desktop GUI.

## 4. Design

### 4.1 Units and types

- `Price` = `int64_t` ticks. `Qty` = `int64_t` shares. Cash = `int64_t` in tick-shares. All matching and accounting is exact integer arithmetic.
- The fundamental value is a `double` internally and never enters the book.
- `OrderId`, `AgentId` are distinct integer types. `AgentId 0` is the noise account.

### 4.2 Order book

- Bids: `std::map<Price, Level, std::greater<>>`. Asks: `std::map<Price, Level>`. `Level` = `std::list<Order>` plus a running size total.
- `std::unordered_map<OrderId, locator>` for cancel.
- Order types: GTC limit, IOC limit, market (IOC with no price bound).
- `submit()` returns the list of `Trade`s. The book knows nothing about agents, ledgers or the generator. This is the main seam: the book can be tested, fuzzed and reasoned about alone.
- Self-trade prevention: if an incoming order would match a resting order of the same agent, the resting order is cancelled and matching continues. Noise account exempt.
- `referencePrice()`: mid if both sides are present, else last trade price, else the configured opening price.
- `bestExcluding(agent)`: best bid and ask ignoring one agent's own orders. Every maker prices off this, never off a mid that contains its own quotes.

### 4.3 Market generator and noise flow

- Fundamental: GBM, `V_t = V_{t-1} * exp((mu - sigma^2/2) dt + sigma sqrt(dt) Z)`.
- Volatility: two states (quiet, stressed), with a fixed per-step switch probability for each direction (quiet to stressed, stressed to quiet), so stress can be rare and short. *(Amended 2026-11-12 with the user's approval; ADR-002.)*
- Noise flow each step: Poisson number of orders. Each is a market order with probability `p_market`, otherwise a limit order at `floor(referencePrice - offset)` for a buy and `ceil(referencePrice + offset)` for a sell, `offset ~ Exp(mean 3-5 ticks)`. *(Wording corrected 2026-11-13 to match ADR-002.)* Size lognormal. Each limit order gets a random lifetime and is cancelled when it expires, so depth stays stationary.
- Noise is priced off the book's reference price, never off the fundamental.
- All noise orders belong to ledger account 0: exact conservation, and a free "dumb money" PnL line.
- RNG: one master seed; separate streams for fundamental, noise, informed and institutional traders (each keyed by seat index), and within-step ordering. The fundamental path must be identical across runs that differ only in who sits in the maker seats. This is tested.

### 4.4 Information boundary

- Agents receive a `const BookView&`: depth, best bid/ask, `bestExcluding`, reference price, and the public trade tape (price, size, aggressor side; no agent ids).
- Agents return order and cancel *requests*. Only the engine calls `book.submit()`.
- Only `InformedTrader` is constructed with a `const FundamentalOracle&`. No other type in `agents/` may include that header.
- Makers cannot see each other's inventory or parameters. They see rivals only through the book.

### 4.5 Engine and ledger

The engine holds a list of **seats**. A run's configuration says which agent type sits in each seat. Research runs use a small fixed population (default: four maker seats, two or three informed traders, one institutional trader, plus the noise account).

Per step:

1. `market.step()` advances fundamental and regime.
2. Expired noise limit orders are cancelled.
3. Makers act, **in an order reshuffled every step** from the engine's own RNG stream: each cancels its quotes and posts new ones.
4. Noise, informed and institutional orders arrive, also in shuffled order, and match.
5. Each trade updates the engine's `Ledger` and is delivered to the agents involved via `onFill`.
6. `StepSink` snapshot.

- The per-step shuffle of makers is not cosmetic. Two makers posting the same price in the same step are separated only by time priority; a fixed order would hand one seat the front of the queue every step and silently decide the results.
- A maker later in the shuffle sees quotes posted earlier in the same step. That is a small information advantage that averages out across steps; it is stated in the limitations.
- `step()` is the engine's public unit of work; `run(n)` is a loop over it. The browser demo drives `step()` on a timer.
- Invariants asserted every step in tests and debug builds: inventories sum to 0; cash sums to 0; best bid < best ask; no resting order with zero remaining; level totals match their orders.
- PnL is logged two ways: marked to mid and marked to fundamental. Headline numbers use fundamental, because makers influence the mid they would otherwise be marked against.

### 4.6 Baseline agents

- **FixedSpreadMaker** (the brief's naive MM): fixed half-spread and size around `bestExcluding` mid (falling back to last trade, then its previous centre). Cancel and repost every step. The research population includes several at different widths; these are the "field".
- **InformedTrader:** trades only when `|signal - reference|` exceeds an entry threshold; unwinds when mispricing falls below an exit threshold; hard inventory cap. Each order takes at most a fraction `max_participation` of the opposite-side liquidity it would accept (ADR-008; default 1, which means no limit). With `max_participation` < 1 an order never empties the side it trades against. This caps each order against standing depth; it is not the out-of-scope volume-participation slicer. Several instances differ in threshold and in signal freshness: one sees the current fundamental, the others a value lagged by a configured number of steps.
- **InstitutionalTrader:** TWAP parent order sliced into IOC children. An unfilled remainder rolls into the next slice; final shortfall is logged.

### 4.7 Competitive dealer model (the adaptive maker)

Split as the brief says: `QuotePolicy` produces `QuoteParams`; `QuoteBuilder` turns params into orders. The learner selects over params, never over raw orders.

The quote is built from four pieces, each with a source and each testable alone:

1. **Value estimate.** `m = mid of bestExcluding(self) + beta * OFI`, where `OFI = (buy vol - sell vol) / total vol` over a rolling window of the public tape. This keeps the brief's order-flow skew.
2. **Inventory skew** (Ho & Stoll 1983, dealers competing on inventory). Reservation price `r = m - kappa * q`, `q` in lots of the quote size, `kappa = gamma * sigma^2 * h`, with `sigma` the maker's own rolling estimate of reference-price volatility in ticks and `h` a holding horizon in steps. A maker that is long quotes lower on both sides. *Phase 4c (user, 2026-12-23): the half-life of the `sigma` estimate is 1,000,000 steps, so `sigma` stays near its prior. A short memory lets the estimate feed on the maker's own quotes when no fixed-spread maker is present (ADR-011 s1).*
3. **Adverse-selection floor** (Glosten & Milgrom 1985). `a` = the average move of the reference price against the passive side over the `h` steps after a trade, measured from the public tape. Quoting tighter than `r +/- a` loses money on average, so that is the floor: `ask >= r + a`, `bid <= r - a`.
4. **Placement against rivals.** Relative to the best rival quote on each side: improve by one tick, join, or sit one tick behind. Then clamp to the floor in (3). With no rival quote on a side, quote `r +/- (a + default markup)`.

Quotes are rounded to ticks and never cross.

What the model predicts, and section 4.9 tests:

- The maker with the longest inventory tends to hold the best ask, the shortest the best bid (Ho-Stoll).
- As makers are added, the quoted spread falls toward `2a`, the adverse-selection cost, and profit per trade net of the post-trade move falls toward zero (Glosten-Milgrom's competitive limit, floored by the tick size).

### 4.8 Regret-matching learner

- Strategy grid: 3 placements (improve, join, behind) x 2 skew strengths x 2 floor multipliers = 12.
- `RegretLearner` lives in the C++ core and runs in-process.
- Each episode, each learning maker samples a strategy from its current mix. Its regrets are computed by counterfactual replay: the episode is re-run from the same seed with the other seats' choices held as played and this seat's choice varied over all 12. `regret[k] += payoff[k] - payoff[played]`. Next mix is proportional to positive cumulative regret (Hart & Mas-Colell 2000).
- Cost is `learners x 12` runs per episode. With four learners that is 48 short runs, still seconds in C++.
- Payoff: `pnl_fund_T - eta * mean(q_t^2)`, clipped and scaled to [0, 1]. Final form fixed in ADR-005.
- The learner is tested on its own against known matrix games before it touches the simulator.
- Learn on training seeds, freeze each maker's average strategy, evaluate on test seeds.

### 4.9 Competing learners and equilibrium checks (Phase 4c)

All maker seats run the competitive dealer model and learn at once. Checks, each a multi-seed statistic:

1. **Regret:** every learner's average regret falls. This is the evidence for equilibrium: when every player's average regret is at most epsilon, the empirical *joint* distribution of play is an epsilon-coarse correlated equilibrium. The claim is that, not Nash.
2. **Stability:** each learner's average strategy stops moving.
3. **Exploitability:** how much one seat could gain by best-responding to the others' frozen average strategies. Freezing each seat at its own average gives a product of marginals, which is not in general a coarse correlated equilibrium, so this is an approximate-Nash *diagnostic* with no convergence theorem behind it. It is reported as such. *(Checks 1 and 3 reworded 2026-11-12 with the user's approval; ADR-005.)*
4. **Ho-Stoll:** inventory rank against who holds the inside quote.
5. **Competitive limit:** quoted spread and net profit per trade as the number of makers goes 1, 2, 4.
6. **Collusion check:** does the learned spread sit above the competitive benchmark (`2a` plus one tick)? Learning agents settling on wide spreads without communicating is a known finding in the literature on algorithmic pricing; either answer here is worth reporting.

### 4.10 Logging and analysis

- Long format. `market.csv` (step, fundamental, regime, best bid, best ask, mid, spread, volume), `agents.csv` (step, agent, inventory, cash, pnl_mid, pnl_fund), `run_meta.json` (seed, config hash, git commit, seat assignment).
- `--log full` for single runs; `--log summary` writes one row per agent per episode for multi-seed batches.
- The core defines a `StepSink` interface and calls it once per step. The CSV writer is one sink and lives with the runner. The core itself does no file I/O.
- Python: `metrics.py` (Sharpe, max drawdown, Calmar, realised spread, post-trade markout, bootstrap CI) with pytest; `plots.py`; `run_analysis.py` regenerates every README figure with one command; the notebook is a thin view on top.
- Sweeps: Python calls the runner through `subprocess` over a small grid; each call runs many seeds in-process.

### 4.11 Build and tooling

- C++20, CMake with presets, static lib `equilibrium_core`, `runner` executable, Catch2 v3 and nlohmann/json through `FetchContent` pinned to tags.
- `equilibrium_core` depends on nothing but the standard library: no file I/O, no `<iostream>`, no `<filesystem>`, no threads, no JSON library. It takes a plain `Config` struct and validates it. JSON-to-`Config` parsing is a separate small library used by the runner.
- Warnings are errors (`/W4 /WX`; `-Wall -Wextra -Wpedantic -Werror`).
- Local compiler: MSVC (VS Build Tools 2026 is installed). CI matrix: Ubuntu GCC, Ubuntu Clang with ASan and UBSan, Windows MSVC, Emscripten (from Phase 2), plus the Python tests.
- Config is validated on load: unknown keys and out-of-range values are errors.
- Runner flags: `--config`, `--seed` or `--seeds a..b`, `--steps`, `--mode run|learn|pilot|evaluate|deviations`, `--out`, `--log full|summary`. *(`pilot`, `evaluate` and `deviations` added 2026-12-22 with the user's approval; ADR-011 section 8 defines the Phase 4c modes and their own flags.)* *(`--seats <spec>` dropped 2026-11-26 with the user's approval, ADR-009 section 2: seat lists come from configs generated by one tested Python function, and a seat swap is two configs that differ in one seat.)*
- Python through `uv`, `requires-python >= 3.12`, ruff and pytest.

### 4.12 Browser demo (Phase 8)

The portfolio site (`RevisedPortfolioWebsite`) is a static, prerendered Vite + React site on Vercel with no backend. The simulator therefore runs in the visitor's browser, compiled from the same C++ core to WebAssembly with Emscripten. A TypeScript port was rejected: two implementations drift, and "these are my agents" would stop being true. A hosted server was rejected: cost, an abuse surface, and nothing a static site needs.

**What the visitor does.** Watches one live market with the full population of agents. They pick any agent to follow: its quotes are highlighted on the order-book ladder, with its inventory, PnL and fills. The fundamental value is drawn on the price chart, so the visitor can see informed traders picking off stale quotes as it happens. Controls: play, pause, speed, new seed, and two or three market knobs (volatility, how active the informed traders are). A table ranks all agents by PnL.

**"Run 200 markets" button.** One market on one seed is the same n=1 problem as the brief's original success test, now on public display: on some seeds the adaptive maker loses while a recruiter watches. The button runs a batch in the background and shows the PnL distribution by agent type beside the live view. This is not decoration; it is what keeps the demo honest.

**How it fits the core.**

- The demo reads state through one flat `Snapshot` struct (top N levels with owner tags for the followed agent, recent tape, every agent's inventory, cash and PnL, the fundamental, step number).
- The adaptive makers in the browser use the frozen strategy mixes learned in Phase 4c, shipped as a small data file. The learner itself does not ship.
- The simulator runs in a Web Worker. Pause is required for accessibility, not optional.
- Nothing is hidden from the visitor, so there is nothing to protect from developer tools.

**Where the code lives.**

- Equilibrium repo: `web/` holds the Emscripten bindings and a small typed wrapper (worker plus API). CI builds `equilibrium.wasm` and its loader.
- Portfolio repo: the React page and all UI. The built WebAssembly is vendored into that repo by a sync script that records the Equilibrium version and a checksum. Vendoring rather than fetching at build time, because the Equilibrium repo is private until Phase 7 and the Vercel build should not need credentials.

**Constraints the portfolio site imposes** (found by reading that repo on 2026-11-11):

- Its Content-Security-Policy is `default-src 'self'` with no `script-src`. Browsers refuse to compile WebAssembly under that policy. The demo needs `script-src 'self' 'wasm-unsafe-eval'`, scoped to the `/play/equilibrium/` route in `vercel.json` rather than site-wide. *(Corrected in Phase 8b: a worker follows its own response's policy, so the exception is on `/engines/equilibrium/`; decisions.md 2026-12-26.)*
- Its build fails if the entry bundle exceeds 150 KB gzipped. The demo page must be a lazily loaded route, and the WebAssembly must load only after the visitor presses start.
- It prerenders every route. The demo page must render a static shell on the server and touch the worker only inside an effect.
- It runs Playwright with axe accessibility checks. Controls must be keyboard-operable, and the state shown on canvas needs a text equivalent.
- It already has the pattern to plug into: a `Demo` entry in `src/content/projects.ts` with a status and a `/play/<name>/` route, rendered by `DemoSlot`. The link text there is "Play it", which will need to read differently for a watch-only demo.
- No new charting library. Canvas 2D or SVG for the ladder and the price chart.

The page design itself (layout, controls, mobile) gets its own short design pass at the start of Phase 8, in the portfolio repo, under that repo's own process.

## 5. Who does what

| Role | Model | How it runs | Does | Does not |
|---|---|---|---|---|
| Orchestrator | Opus | Main session (`/model opus`) | Reads `.10x/status.md` and `handoff.md` at session start. Splits a phase into tasks. Briefs the driver. Runs the build and tests itself rather than trusting a report. Updates state files. Stops at every human gate. | Write feature code. Skip a gate. |
| Driver | Sonnet | Subagent `driver` (`.claude/agents/driver.md`, `model: sonnet`) | One task per dispatch, tests first. Returns a diff summary, the test output, and open doubts. | Change public headers or ADRs without sending the question back up. |
| Advisor | Fable | Subagent `advisor` (`.claude/agents/advisor.md`, `model: fable`, read-only tools) | Reviews and gives a verdict: approve, or a change list. | Edit files. |

**The advisor is called at four points only:**

1. Before a phase: review of that phase's public headers and ADR.
2. At phase exit: review of the diff against section 4 and the invariants.
3. Escalation: the driver fails the same task twice, or a sanity check fails and the orchestrator cannot explain it in one pass.
4. Any result that looks too good. An adaptive maker that wins by a wide margin is a leak or a bug until shown otherwise.

**Driver brief, every time:** goal; files it may touch; the interface it must meet; tests that must pass; exact build and test commands; what is out of bounds.

**Parallel drivers** only when file sets do not overlap (Python metrics alongside C++ agents). Otherwise serial.

**One orchestrator session per phase.** State files carry context between sessions. Phase 8 is split across two repos: the bindings in this repo, the page in the portfolio repo, each in its own session started in that repo.

**Human gate at the end of every phase.** The orchestrator writes `.10x/reviews/phase-N-walkthrough.md`: what was built, the key code paths with `file:line`, each design choice and its reason, the sanity-check numbers, and five interview questions with answers. Nothing moves to the next phase until the user approves.

**Process (lean 10x):** this spec, ADRs in `.10x/adrs/`, the append-only `.10x/decisions.md`, `status.md`, `handoff.md`, and phase walkthroughs in `.10x/reviews/`. DBA, Security and SRE are recorded once as not applicable (no database, no network input, no service).

## 6. Evaluation protocol

- Seeds: training set for baseline tuning and learning, disjoint test set of at least 200 for every reported number.
- **Seat swap.** The field (the other maker seats) is held fixed. One focal seat is switched between agents. Runs are paired by seed. Because makers are shuffled every step, seat position carries no advantage.
- Two fields are reported: fixed-spread makers at tuned widths, and learned competitive makers.
- Reported per regime: mean and bootstrap 95% CI of the paired difference in terminal PnL (marked to fundamental), across-seed Sharpe (mean PnL / std PnL over episodes), max drawdown, mean squared inventory, share of volume captured.
- Every sanity check in section 7 is a multi-seed statistic with a stated threshold, not a chart someone looks at.

## 7. Phases

Each phase ends with: tests green locally and on CI, advisor review, walkthrough written, user approval.

The arc is one idea per phase: adverse selection (3), competition (4a), a model for it (4b), learning and equilibrium (4c).

### Phase 0 — Skeleton and workflow

- ADR-001 integer ticks and book structure; ADR-002 noise model and price anchor; ADR-003 information boundary, seats and engine-owned ledger; ADR-004 RNG streams and determinism; ADR-005 learner feedback and payoff; ADR-006 evaluation protocol; ADR-007 competitive dealer model.
- `.claude/agents/driver.md`, `.claude/agents/advisor.md`, and a `CLAUDE.md` holding build commands and the hard rules (integer prices, only informed traders see the oracle, only the engine submits, the core depends on nothing but the standard library).
- CMake skeleton, presets, warnings, Catch2, JSON, `runner --help`.
- Config struct with validation; JSON parsing library. RNG streams and samplers with moment and determinism tests.
- `uv` project, ruff, pytest. `.gitignore` for `build/`, `data/sim_results/`, `.venv/`.
- CI workflow. Private GitHub repo created and first push, **after the user confirms**.
- Exit: build and `ctest` green on all three compilers; one advisor dispatch succeeds end to end (confirms the `fable` model setting works in agent frontmatter).

### Phase 1 — Order book

- Headers first (`types.hpp`, `order_book.hpp`), advisor review, then implementation.
- Tests: the four cases in the brief (named by the user on 2026-11-13: a buy below the best ask rests without matching; a buy at or above the best ask matches and decrements the resting order; an order larger than the best level walks to the next level; cancel removes the right order without disturbing others at the same price); priority across and within levels; partial fills; IOC remainder; market order into an empty book; cancel of an unknown id; cancel after a partial fill; self-trade prevention and the noise exemption; `bestExcluding`; book never crossed.
- **Differential fuzz test:** a random order stream fed to the real book and to a deliberately naive O(n^2) reference matcher; trades must match exactly. This one test is worth more than the rest combined.

### Phase 2 — Generator, ledger, engine, one fixed-spread maker, logger

- `MarketGenerator`, `FundamentalOracle`, noise flow, `Ledger`, seats, `Agent` and `BookView`, `FixedSpreadMaker`, `SimulationEngine`, `StepSink`, runner wiring. The engine supports any number of seats from the start; this phase exercises one.
- Python `metrics.py` with hand-computed test cases.
- Tests: GBM log-return mean and variance within tolerance; regime switch frequency; conservation and invariants every step; two runs with one seed give identical output; fundamental path unchanged when the seat assignment changes.
- Sanity, over at least 100 seeds: depth and spread are stationary; the maker's mean PnL is small and positive with no drift correlated to inventory.
- **WebAssembly CI job added here:** build the core with Emscripten and run a short simulation under Node.

### Phase 3 — Informed and institutional traders

- Tests: an informed trader never trades inside its threshold, respects its cap, unwinds; the lagged-signal variant sees exactly the configured lag; TWAP child sizes account for the full parent.
- Sanity: one fixed-spread maker against one informed trader, no noise, loses money with CI excluding zero. This isolates adverse selection before competition is added. `|mid - V|` is smaller with informed traders on than off.

### Phase 4a — Competing fixed-spread makers

- Several `FixedSpreadMaker` seats at different widths; per-step maker shuffle; `summary.csv` per agent.
- Tests: with two makers at the same price, each gets the front of the queue about half the time over many steps; conservation holds with many seats.
- Sanity: the tightest maker gets the most fills and the worst post-trade markout (the winner's curse); results do not depend on seat index. Tuned field widths chosen here on training seeds.

### Phase 4b — Competitive dealer model

- `QuotePolicy`, `QuoteBuilder`, volatility estimator, markout estimator, OFI, placement rule.
- Tests: reservation price falls as inventory rises; quotes never tighter than the floor; improve / join / behind land on the right tick relative to the best rival; no-rival fallback; never crosses; each piece matches hand-computed values.
- Sanity: seat swap against the tuned fixed-spread maker in the fixed field. Lower mean squared inventory expected; PnL difference reported whatever it is.

### Phase 4c — Learner and equilibrium

- `RegretLearner` tested alone: converges to the best action on a fixed payoff vector and to uniform play in rock-paper-scissors self-play.
- One learner in a fixed field first; then all maker seats learning.
- Replay test: replaying the played strategies reproduces the episode's payoffs exactly.
- The six checks of section 4.9.

### Phase 5 — Stylized facts

- Excess kurtosis, autocorrelation of squared returns, lag-1 autocorrelation of trade-price returns. Reported as found.
- Optional comparison to SPY one-minute data through a download script. Not in CI; vendor data is not committed.

### Phase 6 — Analysis

- Charts: equity curves by agent, inventory paths, spread over time, PnL histograms, regret curves, the seat-swap difference with its CI, spread against number of makers.
- Sensitivity grid: volatility multiplier x informed activity.

### Phase 7 — Packaging

- README in the brief's outline, limitations section, citations. `docs/writeup.md`.
- Every citation checked against the actual paper before it goes in, including the algorithmic-pricing references behind check 6 of section 4.9.
- Repo made public, **after the user confirms**.

### Phase 8 — Watch-only demo

- **8a, this repo:** `Snapshot`, Emscripten bindings, typed worker wrapper, frozen learned-strategy data file, batch entry point for "run 200 markets". Test: a fixed seed run in WebAssembly under Node gives the same per-agent summary every time.
- **8b, portfolio repo:** design pass for the page, then the lazy `/play/equilibrium/` route, the route-scoped CSP change, the sync script, the `Demo` entry set to `live`, Playwright and axe coverage. Nothing in that repo is touched, and nothing is deployed, **until the user confirms**.
- Exit: the demo runs on desktop and phone; site budgets and tests still pass; walkthrough written.

## 8. Risks

| Risk | Why it matters | Response |
|---|---|---|
| The adaptive maker does not beat a tuned fixed-spread maker | Most likely single outcome. Fixed-spread makers are hard to beat in simple worlds. | Decided in advance: report it. |
| A result that is too good | Usually an information leak or an accounting bug. | Advisor trigger 4; conservation invariants; the oracle include rule. |
| Many agents make failures hard to localize | With several makers, informed traders and a learner all interacting, a wrong number has many possible causes. | One idea per phase; each phase's sanity check must pass before the next agent type is added. |
| Results depend on the population chosen | "Adaptive beats fixed" may hold in one field and fail in another. | Two fields reported; the number of makers varied in check 5. Stated as a limitation, not hidden. |
| Learners do not converge | Several no-regret learners can cycle; the theory promises convergence of average play, not of the play itself. | Checks 1-3 measure average strategies. A cycle is reported as a cycle. |
| The user cannot defend agent-written code | The project exists to be defended in an interview. | Walkthrough and five questions at every gate. |
| Noise parameters make the book blow up or dry out | Every later result sits on a stationary book. | Phase 2 stationarity check is a gate. |
| Price detaches from fundamental | Kills the adverse-selection story. | Tracking-error check ANCHOR-F in Phase 3. Anchoring depends on the aggregate informed cap and the horizon, not on the exit rule (C10): config F (three informed seats) is anchored over 10,000 steps; one informed seat (P-on) is not (Phase 3 attempt 1, decisions.md 2026-11-26). Longer runs re-check it. |
| The demo swallows the project | A web page is a second product. Polish is unbounded. | Phase 8 comes last. Scope is fixed in section 4.12 and the "out" list. Watch-only, no backend. |
| The core drifts away from being browser-buildable | A stray `<filesystem>` or thread would mean rework in Phase 8. | Dependency-free core rule from Phase 0; WebAssembly CI job from Phase 2. |
| The demo shows the adaptive maker losing | One live seed is noisy. | The "run 200 markets" panel; no cherry-picked default seed. |
| Orchestrator context bloat | Long sessions lose earlier decisions. | One session per phase; state files. |

## 9. Open items

None blocking. Four confirmations are deliberately deferred to their phase: creating the private GitHub repo (Phase 0), making it public (Phase 7), the first change to the portfolio repo, and deploying the demo (both Phase 8).
