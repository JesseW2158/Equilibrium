# Phase 8a walkthrough: the demo's module, worker and data

Branch `phase-8a-wasm`, on top of master 97bb301. Decision record: ADR-013. The page itself is 8b, in the portfolio repo, and is not started.

## 1. The answer

**The simulator runs in WebAssembly, and a fixed-seed run gives the same per-agent summary every time.** The summary equals a committed file exactly: twice in one instance and once in a fresh one, for one seed in each of the four markets. No header in `core/` or `io/` changed.

This phase makes no new claim about who earns more. The headline test and the grid were not rerun, and no test seed was used.

## 2. What was built

| Part | Where | What it does |
|---|---|---|
| Frozen data | `web/scripts/build-data.mjs`, `web/data/strategies.json` | Copies the four headline markets' configs and learned mixes, unchanged, with their caveats. `--check` fails if the file differs from its sources |
| Data to config | `web/bindings/src/demo_data.cpp:202` | `resolveRun`: checks market, volatility and seed, then draws each learned seat's strategy with the evaluation's own `drawProfile` and `profileConfigs` |
| Snapshot | `web/bindings/src/live_session.cpp` | Runs the engine in pieces; gives the book's top levels with the followed agent's share, the last trades and every account |
| JSON in and out | `web/bindings/src/demo_api.cpp:113` | Load, start, advance, follow, `runMarket` (`:192`) |
| Exports | `web/bindings/src/bindings.cpp:28` | Five C functions; the only file that is Emscripten-only |
| Worker host | `web/wrapper/src/host.ts:95` | Play, pause, step, follow, batch, cancel. Attaches the caveats (`:251`, `:282`) |
| Page's side | `web/wrapper/src/client.ts` | `DemoClient`: typed promises, snapshot and death listeners |
| Batch | `web/wrapper/src/host.ts:237` | "Run 200 markets": one seed per task, with progress and cancel |

`npm run dist` puts all the files 8b needs in `web/dist`.

## 3. Design choices

1. **All of it is in `web/`, and built natively too.** The logic runs under Catch2 on every compiler; only the thin export file needs Emscripten.
2. **JSON text across the boundary.** The configs are JSON already, so the browser uses the runner's own validation. At 30 frames a second a few kilobytes cost little.
3. **The four markets are the headline's cells A to D, unchanged.** The informed knob switches market, so each regime runs with the mixes learned in it. **The demo does not reproduce the headline comparison**, which swapped one seat on paired seeds.
4. **Caveats travel with every result.** The worker adds them to each start reply and batch, so the page cannot get a result without them. Each says that the market of cell D (`learned-selective`) failed its spread check on 200 seeds and passed one approved repeat on 1,000.
5. **Demo seeds are their own range,** 100,000 to 999,999 (approved by the user). The module refuses any other.
6. **The exact golden file holds for one compiler version, one set of flags and one source state.** CI moved from Emscripten 3.1.74 to 6.0.13 to match the local install.

## 4. Checks

| Check | Result |
|---|---|
| Native tests, GCC release and MSVC | 664 of 664 each (16 new test cases) |
| Wrapper tests, against a stand-in module | 39 of 39 |
| Module tests, against the real module under Node 24 | 6 of 6: golden, whole runs, live end = batch end, reply keys, client and host together, 75 bad inputs |
| Core smoke test under Emscripten 6.0.13 | 2,068 trades, as with 3.1.74 |
| Release check, once, seeds 100,000-100,199 | 0 halted and 0 diverged of 200, in all 12 combinations of market and volatility |
| CI | see `.10x/status.md` |

**Size:** `equilibrium.wasm` 444 KB (176 KB gzipped), loader 9 KB, data 21.5 KB (2.8 KB gzipped).
**Speed on this laptop under Node:** 51 to 72 ms per market, so **"run 200 markets" takes about 10 to 14 seconds.** The page needs its progress bar.

**Reviews:** the advisor approved with five small findings; the final reviewer found one real bug (a `start` that could not be sent silenced the live view for good) and small items. All are fixed, except that a small JSON helper stays duplicated, because sharing it would need an `io/` header change. Record: `.10x/reviews/phase-8a-advisor-reviews.md`.

## 5. Limits

- **Nothing has run in a browser yet.** The host and client ran with the real module, but under Node.
- **The `halted` status of a live run has no test.** No config was found that forces an account overflow.
- 0 of 200 only bounds the rate of diverged runs below about 1.5%. A visitor can meet one, and it is flagged.
- A visitor sees different seats side by side in one market. That is not evidence for or against the headline.

## 6. Notes for 8b

- Serve `web/dist` as plain files. The worker takes its Content-Security-Policy from its own response, so that response needs `wasm-unsafe-eval` too. Check it in a browser test.
- Use a second worker for the batch, so that the live view keeps its frame rate.
- Draw the first seed at random (`randomDemoSeed`), and show every caveat in the reply.
- On `onDead`, create a new worker. The client has already ended the old one.
- Pass plain objects to the client. A framework's reactive proxy cannot be sent to a worker, and the command is rejected.
- Count the followed agent's fills from `agents[].fills`, not from the tape: it keeps 50 trades, and more can happen between two frames.
- Record the SHA-256 of the `.wasm` you copy. The release check ran on `915d2dbd...4d17`. Any other file must pass the golden test first.

## 7. Five interview questions

**1. How do you know the browser runs the same simulation as your results?**
It runs the same C++ source, the same configs and the same learned mixes; a test compares the data file with the committed ones. The batch path uses the evaluation's strategy draw, summary and divergence rule. I do not claim bit equality with the native build: `exp` and `log` differ between C libraries.

**2. Then what does "the same every time" mean?**
One WebAssembly build gives the same bits on every run. Its arithmetic is specified exactly, and the math functions are compiled into the module. The test compares whole summaries, with no tolerance.

**3. Why not use test seeds in the demo? They would match the report.**
The headline test was meant to be read once. A demo on those seeds would let anyone, me included, look at them again and pick. Training seeds would show the learner on data it had learned from. So the demo has its own range.

**4. Can the page see the hidden fundamental value?**
Yes, the viewer may, and the chart shows it. The agents may not. The snapshot is taken by the engine's log sink after each step, and nothing in it goes back to an agent.

**5. Why is the batch a loop in the worker and not one C++ call?**
One long call would block the worker for over ten seconds, with no progress and no way to cancel. With one seed per task, both come for free.
