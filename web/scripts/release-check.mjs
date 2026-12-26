// The release check of ADR-013 item 4: every market at every volatility on 200 demo seeds.
// Prints counts of halted and diverged runs and nothing else, by design: it says nothing about
// who earns more. Exit 0 if every count is 0, else 1.
//
//   node web/scripts/release-check.mjs
import { dataText, loadModule } from './load-module.mjs';

const FIRST_SEED = 100_000;
const RUNS = 200;

const api = await loadModule();
const loaded = api.load(dataText);
if (loaded.errors) throw new Error(JSON.stringify(loaded.errors));

let clean = true;
for (const { id, volatilities } of JSON.parse(dataText).markets) {
  for (const volatility of volatilities) {
    let halted = 0;
    let diverged = 0;
    const started = performance.now();
    for (let i = 0; i < RUNS; ++i) {
      const run = api.run_market(JSON.stringify({ market: id, volatility, seed: FIRST_SEED + i }));
      if (run.errors) throw new Error(JSON.stringify(run.errors));
      if (run.halted) ++halted;
      if (run.diverged) ++diverged;
    }
    const ms = ((performance.now() - started) / RUNS).toFixed(0);
    console.log(`${id} volatility ${volatility}: ${RUNS} runs, ${halted} halted, ${diverged} diverged (${ms} ms per run)`);
    clean &&= halted === 0 && diverged === 0;
  }
}
process.exitCode = clean ? 0 : 1;
