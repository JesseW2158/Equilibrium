# Phase 8b walkthrough: the demo page

**Date:** 2026-12-26. **Code:** `RevisedPortfolioWebsite`, merged to `main` in 7879962. **Simulator:** Equilibrium 775b828.

## 1. The answer

The page is built. At `/play/equilibrium/` a visitor watches one live market, follows any trader, and can run 200 markets beside it. The simulator runs in the visitor's browser from the same C++ core, with no server.

It is live at https://jesse-h-wang.vercel.app/play/equilibrium/. The page makes no new claim about who earns more. The headline test and the grid were not rerun, and no test seed was used.

## 2. What was built

Paths are in `RevisedPortfolioWebsite`.

| Part | Where | What it does |
|---|---|---|
| Page shell | `src/pages/EquilibriumPlay.tsx:15` | Prerendered words, a still and Start. Loads the demo only when asked |
| Live market | `src/play/useSession.ts:107`, `src/play/useSession.ts:139` | One `DemoClient`. The last request wins, and stale replies are dropped |
| Batch | `src/play/useBatch.ts:32` | A second worker, 200 markets on a fresh block of random demo seeds |
| Batch numbers | `src/play/batchStats.ts:38` | One value for each market and trader type. Halted and diverged markets are counted |
| Caveats | `src/play/Caveats.tsx:2` | Every caveat in the reply, in full |
| Chart | `src/play/drawMarket.ts:55` | Canvas 2D: the book as dots, price, true value, the followed trader's trades |
| Trader descriptions | `src/play/agents.ts:40` | Turns a frozen strategy into words |
| Copying | `scripts/sync-equilibrium.mjs:37` | Runs the golden test, copies the files, records the commit and checksums |
| Policy | `vercel.json:14` | Only the simulator's own files may compile WebAssembly |

## 3. Design choices

1. **The policy covers `/engines/equilibrium/`, not the page.** Spec 4.12 put `wasm-unsafe-eval` on the page's route. A worker follows the policy of its own response, so that would not have worked, and the page never compiles WebAssembly. Every page keeps the strict policy.
2. **Files are copied byte for byte and not bundled.** The checksum of what ships is the checksum of what was tested.
3. **Two workers.** A batch takes over ten seconds of computing, and the live market keeps playing through it.
4. **Caveats are shown twice,** under the live market and under each batch, because the two can have different settings.
5. **The card links to the page.** Spec 4.12 expected a `Demo` entry and `DemoSlot`, but Equilibrium has no case-study page on the site.
6. **A failed start clears the screen.** Otherwise the old market's numbers would stay under the new seed and settings (`src/play/useSession.ts:101`).

## 4. Checks

| Check | Result |
|---|---|
| `equilibrium.wasm` SHA-256 | `915d2dbd10aee109cfb9f815050743698981396cae3406762aa0da8ba8124d17`, built from master. The same file as the 8a release check |
| Golden test on that file, under Node | passed (module tests 6 of 6) |
| Golden results in Chromium, through the copied worker | match in all four markets (`e2e/equilibrium-engine.spec.ts:44`) |
| Content-Security-Policy in Chromium | no violation. A page that compiles WebAssembly itself is refused |
| Portfolio tests | 538 unit, 20 build-output, 106 end-to-end, axe included |
| Bundles, gzipped | entry 104.7 of 150 KB, demo 14.0 of 40 KB, simulator 183.1 of 250 KB |
| Frame time in Edge at 100 steps a second | median 8.3 ms, 95th percentile 8.5 ms (reported by the implementer, before the review fixes) |

**Final review:** no serious defects. It found three medium issues and three low ones. All are fixed, five in code or tests and one in a comment.

## 5. Limits

- **Tested in Chromium and Edge only.** Firefox, Safari, a real phone and a screen reader are untested.
- **Vercel's headers were checked by hand, once.** The automated tests use a local server that applies `vercel.json`. Checked on the preview and on the live site (portfolio merge 7879962): one policy on every page and file, `wasm-unsafe-eval` only under `/engines/equilibrium/`, `application/wasm`, 404 for missing URLs, and the `.wasm` SHA-256 915d2dbd...4d17. On the live site the learned, selective market and a 200-market batch ran in Chromium at desktop and phone size with no errors.
- A halted or diverged market was shown in unit tests, never met in a browser.
- The chart thins the followed trader's marks, and the legend says so.
- Following "Adaptive maker" and "Fixed-spread maker" side by side is not the headline comparison. The caveats say this.

## 6. Five interview questions

**1. Why does the page not need `wasm-unsafe-eval`?**
The page only starts a worker. The worker compiles the module, and a worker takes its policy from the response that delivered its script. So the exception sits on that one folder.

**2. How do you know the deployed simulator is the tested one?**
The sync script runs the golden test, then copies the files and records their SHA-256. A unit test fails if any copied file changes. A browser test runs the copied worker against the same golden results.

**3. What happens if a visitor changes a setting while the last change is still loading?**
Each start has a number. Only the reply to the newest one is used. The client also drops snapshots of the old market until the new one answers.

**4. The adaptive maker is on top in many live markets. Is that your result?**
No. That compares different seats in one market. The headline test put both makers in the same seat on 39,700 paired seeds. There the adaptive maker earned more against fixed-spread makers and less against learned dealers. One of the learned-dealer markets, the selective one, failed its spread check on 200 seeds and passed one approved repeat on 1,000.

**5. Why offer 200 markets and not only the live one?**
One seed is one draw. The batch shows how much the profits vary, and it keeps the halted and diverged markets in.
