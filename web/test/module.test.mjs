// The built WebAssembly module under Node (Phase 8a's test in the spec): a fixed seed gives the
// same per-agent summary every time. The golden file is a test fixture on one seed per market,
// not a result. It holds for one Emscripten version, one set of flags and one source state
// (ADR-013 item 8); regenerate it with UPDATE_GOLDEN=1 and say why in the commit.
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import { test } from 'node:test';

import { dataText, loadModule, moduleFactory } from '../scripts/load-module.mjs';
import { DemoClient } from '../wrapper/src/client.ts';
import { createHost } from '../wrapper/src/host.ts';

const golden = new URL('golden_summary.json', import.meta.url);
const badInputs = JSON.parse(
  readFileSync(new URL('../../tests/fixtures/web/bad_inputs.json', import.meta.url), 'utf8'),
);
const SEED = 100_200;
const requests = JSON.parse(dataText).markets.map(({ id }) => ({
  market: id,
  volatility: 1,
  seed: SEED,
}));

const ready = async () => {
  const api = await loadModule();
  assert.equal(api.load(dataText).errors, undefined);
  return api;
};
const summaries = (api) => requests.map((r) => api.run_market(JSON.stringify(r)));

test('a fixed seed gives the committed summary, twice in one instance and in a fresh one', async () => {
  const api = await ready();
  const first = summaries(api);
  if (process.env.UPDATE_GOLDEN === '1') {
    writeFileSync(golden, `${JSON.stringify(first, null, 1)}\n`);
  }
  const expected = JSON.parse(readFileSync(golden, 'utf8'));
  assert.deepEqual(first, expected);
  assert.deepEqual(summaries(api), expected);
  assert.deepEqual(summaries(await ready()), expected);
});

test('every golden run is whole: not halted, not diverged, and the accounts sum to zero', () => {
  for (const run of JSON.parse(readFileSync(golden, 'utf8'))) {
    assert.equal(run.halted, false);
    assert.equal(run.diverged, false);
    const sum = (key) => run.agents.reduce((total, agent) => total + agent[key], 0);
    assert.equal(sum('final_inventory'), 0);
    assert.equal(sum('final_cash'), 0);
  }
});

test('the live view ends where the batch run of the same request ends', async () => {
  const api = await ready();
  for (const request of requests) {
    const { snapshot } = api.start(JSON.stringify({ ...request, followed: 5 }));
    assert.equal(snapshot.step, 0);
    api.advance(1);
    api.advance(332);
    api.follow(6);
    const end = api.advance(snapshot.total_steps);
    assert.equal(end.step, snapshot.total_steps);
    const run = api.run_market(JSON.stringify(request));
    assert.deepEqual(
      end.agents.map((a) => [a.agent, a.inventory, a.cash, a.pnl_mid, a.pnl_fund, a.volume, a.fills]),
      run.agents.map((a) => [
        a.agent,
        a.final_inventory,
        a.final_cash,
        a.final_pnl_mid,
        a.final_pnl_fund,
        a.volume,
        a.fills,
      ]),
    );
  }
});

// The replies must have exactly the keys protocol.ts declares.
test('the replies have the documented keys', async () => {
  const keys = (value) => Object.keys(value).sort();
  const api = await ready();
  const { agents, snapshot: empty } = api.start(JSON.stringify({ ...requests[0], followed: 5 }));
  assert.deepEqual(keys(api.start(JSON.stringify({ ...requests[0], followed: 5 }))), ['agents', 'snapshot']);
  assert.deepEqual([empty.bids, empty.asks, empty.tape], [[], [], []]);
  assert.deepEqual(agents[0], { agent: 0, type: 'noise' });
  assert.deepEqual(
    agents.map((a) => a.type),
    api.load(dataText).markets[0].agent_types,
  );
  api.start(JSON.stringify({ ...requests[0], followed: 5 }));
  const snapshot = api.advance(500);
  assert.deepEqual(keys(snapshot), [
    'agents', 'asks', 'bids', 'diverged', 'followed', 'fundamental', 'reference_price', 'regime',
    'status', 'step', 'tape', 'total_steps',
  ]);
  assert.deepEqual(keys(snapshot.bids[0]), ['followed_qty', 'price', 'qty']);
  assert.deepEqual(keys(snapshot.tape[0]), [
    'aggressor', 'incoming_agent', 'price', 'qty', 'resting_agent', 'seq', 'step',
  ]);
  assert.deepEqual(keys(snapshot.agents[0]), [
    'agent', 'cash', 'fills', 'inventory', 'pnl_fund', 'pnl_mid', 'volume',
  ]);
  const run = api.run_market(JSON.stringify(requests[0]));
  assert.deepEqual(keys(run), ['agents', 'diverged', 'halted', 'seed']);
  assert.deepEqual(keys(run.agents[0]), [
    'agent', 'edge_fund', 'fills', 'final_cash', 'final_inventory', 'final_pnl_fund',
    'final_pnl_mid', 'inventory_fund', 'max_drawdown_fund', 'mean_sq_inventory', 'volume',
  ]);
});

test('the client and worker host drive the real module', async () => {
  const listeners = [];
  const port = {
    post: (data) => setImmediate(() => listeners.forEach((l) => l({ data: structuredClone(data) }))),
    onmessage: null,
  };
  createHost(port, await moduleFactory());
  const client = new DemoClient({
    postMessage: (message) => setImmediate(() => port.onmessage(structuredClone(message))),
    addEventListener: (type, listener) => type === 'message' && listeners.push(listener),
    terminate: () => {},
  });
  await client.init(JSON.parse(dataText));
  const request = requests[3];
  const started = await client.start(request, 5);
  assert.match(started.caveats.join(' '), /failed its spread check on 200 seeds and passed one/);
  const { step } = started.snapshot;
  assert.equal(step, 0);

  const progress = [];
  const { market, volatility, seed } = request;
  const batch = await client.runBatch(
    { market, volatility, first_seed: seed, count: 2 },
    (done, total) => progress.push([done, total]),
  );
  assert.deepEqual(progress, [[1, 2], [2, 2]]);
  assert.deepEqual(batch.caveats, started.caveats);
  assert.deepEqual(batch.agent_types, started.agents.map((a) => a.type));
  assert.deepEqual(batch.runs[0], JSON.parse(readFileSync(golden, 'utf8'))[3]);
  assert.equal(batch.runs[1].seed, seed + 1);

  const played = new Promise((resolve) => client.onSnapshot(resolve));
  await client.play(10_000);
  assert.ok((await played).step > 0);
  await client.pause();
  await assert.rejects(client.start({ ...request, seed: 1_000_000 }, 5), /seed/);
  client.dispose();
});

// The table the native tests use. Exceptions are not caught in the module, so an input that
// throws would abort it here and pass natively.
test('bad inputs are refused with a field and leave the module working', async () => {
  assert.ok(badInputs.length > 0);
  for (const { name, call, loaded, input, field } of badInputs) {
    const api = await loadModule();
    if (loaded) api.load(dataText);
    const reply = api[call](input);
    assert.ok(reply.errors?.length > 0, name);
    assert.equal(reply.errors[0].field, field, name);
    api.load(dataText);
    assert.equal(api.run_market(JSON.stringify(requests[0])).halted, false, name);
  }
});
