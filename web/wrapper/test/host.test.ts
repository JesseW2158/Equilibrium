import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createHost } from '../src/host.ts';
import type { ModuleOptions } from '../src/module.ts';
import { DEMO_SEEDS } from '../src/protocol.ts';
import type { BatchRequest, Command, DemoData, FromWorker, RunRequest } from '../src/protocol.ts';
import { data, FakeModule, FakePort, FakeTimers, settle } from './fakes.ts';

const request: RunRequest = { market: 'learned-selective', volatility: 1, seed: 100_000 };
const start: Command = { type: 'start', request, followed: 1 };
const play = (steps_per_second: number): Command => ({ type: 'play', steps_per_second });
const batch = (overrides: Partial<BatchRequest> = {}): Command => ({
  type: 'batch',
  request: {
    market: 'fixed-frequent',
    volatility: 1,
    first_seed: 200_000,
    count: 3,
    ...overrides,
  },
});

function setUp() {
  const module = new FakeModule();
  const port = new FakePort();
  const timers = new FakeTimers();
  createHost(port, async () => module, timers);
  return { module, port, timers };
}

async function ready() {
  const host = setUp();
  host.port.send({ type: 'init', data });
  await settle();
  host.port.sent.length = 0;
  return host;
}

async function started() {
  const host = await ready();
  host.port.send(start);
  host.port.sent.length = 0;
  return host;
}

function only(port: FakePort, id: number): FromWorker {
  const answers = port.answers(id);
  assert.equal(answers.length, 1, `command ${id}: ${JSON.stringify(answers)}`);
  return answers[0]!;
}

function value(port: FakePort, id: number): unknown {
  const answer = only(port, id);
  assert.equal(answer.type, 'reply', JSON.stringify(answer));
  return answer.type === 'reply' ? answer.value : undefined;
}

function code(port: FakePort, id: number): string {
  const answer = only(port, id);
  assert.equal(answer.type, 'error', JSON.stringify(answer));
  return answer.type === 'error' ? answer.code : '';
}

test('one reply per command, in order, also for commands sent while the module loads', async () => {
  const { port, module } = setUp();
  const ids = [
    port.send({ type: 'init', data }),
    port.send(start),
    port.send({ type: 'step', steps: 5 }),
    port.send({ type: 'follow', agent: 2 }),
    port.send({ type: 'pause' }),
    port.send({ type: 'cancel_batch' }),
  ];
  assert.equal(port.sent.length, 0);
  await settle();
  const answered = port.sent.flatMap((m) =>
    m.type === 'reply' || m.type === 'error' ? [m.id] : [],
  );
  assert.deepEqual(answered, ids);
  for (const id of ids) value(port, id);
  assert.deepEqual(module.calls, ['load', 'start', 'advance', 'follow']);
});

test('init replies with the markets the module loaded', async () => {
  const { port } = setUp();
  const id = port.send({ type: 'init', data });
  await settle();
  assert.deepEqual(value(port, id), {
    markets: data.markets.map((m) => ({ id: m.id, agent_types: ['noise', m.id] })),
  });
});

test('wasm_url reaches locateFile for the .wasm file only', async () => {
  for (const wasm_url of ['/x/eq.wasm', undefined]) {
    const port = new FakePort();
    let options: ModuleOptions | undefined;
    createHost(port, async (o) => {
      options = o;
      return new FakeModule();
    });
    port.send(wasm_url === undefined ? { type: 'init', data } : { type: 'init', data, wasm_url });
    await settle();
    assert.equal(options?.locateFile?.('equilibrium.wasm'), wasm_url);
    if (wasm_url !== undefined) assert.equal(options?.locateFile?.('other.js'), 'other.js');
  }
});

test('commands before init, or without a started run, are invalid', async () => {
  const before = setUp();
  for (const command of [start, play(10), { type: 'pause' } as const, batch()]) {
    assert.equal(code(before.port, before.port.send(command)), 'invalid');
  }
  assert.deepEqual(before.module.calls, []);

  const after = await ready();
  for (const command of [
    play(10),
    { type: 'pause' },
    { type: 'step', steps: 1 },
    { type: 'follow', agent: 0 },
  ] satisfies Command[]) {
    assert.equal(code(after.port, after.port.send(command)), 'invalid');
  }
  assert.deepEqual(after.module.calls, ['load']);
});

test('start replies with the agents, the step-0 snapshot and the caveats', async () => {
  const { port, module } = await ready();
  const id = port.send({
    type: 'start',
    request: { ...request, volatility: 2 },
    followed: 1,
  });
  const market = data.markets.find((m) => m.id === request.market)!;
  assert.deepEqual(value(port, id), {
    agents: [{ agent: 0, type: 'noise' }],
    snapshot: module.snapshot(),
    caveats: [...market.caveats, ...market.off_base_volatility_caveats],
  });
});

test('module errors become one invalid error, and every input is freed', async () => {
  const { port, module } = await started();
  port.send(play(100));
  module.refuse = 'start';
  const id = port.send(start);
  assert.deepEqual(only(port, id), {
    type: 'error',
    id,
    code: 'invalid',
    message: 'seed: out of range; market: unknown',
  });
  assert.equal(module.inputs.size, 0);
  // The refused start left the current run playing.
  value(port, port.send({ type: 'step', steps: 1 }));
});

test('a refused load is invalid and a later init can succeed', async () => {
  const { port, module } = setUp();
  module.refuse = 'load';
  const first = port.send({ type: 'init', data });
  await settle();
  assert.equal(code(port, first), 'invalid');
  assert.equal(code(port, port.send(start)), 'invalid');
  const second = port.send({ type: 'init', data });
  await settle();
  value(port, second);
  assert.equal(module.inputs.size, 0);
});

test('numbers the module would truncate are refused', async () => {
  const { port, module } = await started();
  for (const command of [
    { type: 'step', steps: 1.5 },
    { type: 'step', steps: 2 ** 32 + 1 },
    { type: 'follow', agent: -1 },
    { type: 'follow', agent: 2 ** 32 },
    play(0),
    play(-1),
    play(Infinity),
    play(NaN),
  ] satisfies Command[]) {
    assert.equal(code(port, port.send(command)), 'invalid');
  }
  assert.deepEqual(module.calls, ['load', 'start']);
});

test('a throw marks the host dead for that and every later command', async () => {
  const { port, module, timers } = await started();
  port.send(play(100));
  module.throwOn = 'follow';
  assert.equal(code(port, port.send({ type: 'follow', agent: 1 })), 'dead');
  module.throwOn = null;
  timers.fire(100);
  assert.deepEqual(port.snapshots(), []);
  assert.equal(timers.pending.length, 0);
  for (const command of [start, play(1), batch(), { type: 'cancel_batch' } as const]) {
    assert.equal(code(port, port.send(command)), 'dead');
  }
  port.send({ type: 'init', data });
  await settle();
  assert.equal(module.calls.length, 3);
  assert.equal(module.inputs.size, 0);
});

test('a throw during a batch ends the batch as dead', async () => {
  const { port, module, timers } = await ready();
  const id = port.send(batch());
  timers.fire();
  module.throwOn = 'run_market';
  timers.fire();
  assert.equal(code(port, id), 'dead');
  assert.equal(timers.pending.length, 0);
  assert.equal(module.inputs.size, 0);
  assert.equal(code(port, port.send(batch())), 'dead');
});

test('a throw from another command ends a running batch as dead', async () => {
  const { port, module, timers } = await started();
  const running = port.send(batch());
  module.throwOn = 'advance';
  const step = port.send({ type: 'step', steps: 1 });
  assert.equal(code(port, running), 'dead');
  assert.equal(code(port, step), 'dead');
  timers.fire();
  assert.deepEqual(module.seeds, []);
});

test('a throw while playing stops playing', async () => {
  const { port, module, timers } = await started();
  port.send(play(100));
  module.throwOn = 'advance';
  timers.fire(100);
  assert.equal(timers.pending.length, 0);
  assert.equal(code(port, port.send({ type: 'pause' })), 'dead');
});

test('data without its caveats is refused before the module sees it', async () => {
  for (const key of ['caveats', 'off_base_volatility_caveats'] as const) {
    for (const bad of [[], null, [''], [1], 'text']) {
      const { module, port } = setUp();
      const markets = data.markets.map((m, i) => (i === 3 ? { ...m, [key]: bad } : m));
      const id = port.send({ type: 'init', data: { markets } as unknown as DemoData });
      await settle();
      assert.equal(code(port, id), 'invalid', `${key}: ${JSON.stringify(bad)}`);
      assert.deepEqual(module.calls, []);
    }
  }
});

test('the death of the module is posted once, also when no command is waiting', async () => {
  const { port, timers, module } = await started();
  port.send({ type: 'play', steps_per_second: 300 });
  module.throwOn = 'advance';
  timers.fire(100);
  port.send({ type: 'pause' });
  assert.equal(port.sent.filter((m) => m.type === 'dead').length, 1);
});

test('a factory that fails is dead', async () => {
  for (const factory of [
    () => Promise.reject(new Error('no wasm')),
    () => {
      throw new Error('no wasm');
    },
  ]) {
    const port = new FakePort();
    createHost(port, factory);
    const init = port.send({ type: 'init', data });
    const next = port.send(start);
    await settle();
    assert.equal(code(port, init), 'dead');
    assert.equal(code(port, next), 'dead');
  }
});

test('play turns elapsed time into steps and carries the fraction', async () => {
  const { port, module, timers } = await started();
  value(port, port.send(play(10)));
  assert.equal(timers.pending[0]?.ms, 1000 / 30);
  timers.fire(40); // 0.4
  timers.fire(40); // 0.8
  assert.deepEqual(module.advances, []);
  assert.deepEqual(port.snapshots(), []);
  timers.fire(40); // 1.2
  timers.fire(200); // 0.2 + 2
  assert.deepEqual(module.advances, [1, 2]);
  assert.deepEqual(
    port.snapshots().map((s) => s.step),
    [1, 3],
  );
});

test('a second play only changes the speed', async () => {
  const { port, module, timers } = await started();
  port.send(play(10));
  timers.fire(50); // 0.5
  value(port, port.send(play(100)));
  assert.equal(timers.pending.length, 1);
  timers.fire(35); // 0.5 + 3.5
  assert.deepEqual(module.advances, [4]);
});

test('one tick plays at most a quarter of a second', async () => {
  const { port, module, timers } = await started();
  port.send(play(100));
  timers.fire(60_000);
  timers.fire(100);
  assert.deepEqual(module.advances, [25, 10]);
});

test('playing stops at the last step', async () => {
  const { port, module, timers } = await started();
  module.totalSteps = 30;
  value(port, port.send(start));
  port.sent.length = 0;
  port.send(play(1e308));
  timers.fire(100);
  assert.deepEqual(module.advances, [30]);
  assert.equal(port.snapshots().at(-1)?.step, 30);
  assert.equal(timers.pending.length, 0);
  value(port, port.send(play(10)));
  assert.equal(timers.pending.length, 0);
});

test('playing stops at a halt, and the halt is posted even if no step completed', async () => {
  for (const haltAt of [5, 0]) {
    const { port, module, timers } = await started();
    module.haltAt = haltAt;
    port.send(play(100));
    timers.fire(100);
    assert.deepEqual(
      port.snapshots().map((s) => [s.step, s.status]),
      [[haltAt, 'halted']],
    );
    assert.equal(timers.pending.length, 0);
  }
});

test('pause stops the snapshots, and playing again does not tick twice', async () => {
  const { port, module, timers } = await started();
  port.send(play(100));
  value(port, port.send({ type: 'pause' }));
  timers.fire(100);
  assert.deepEqual(module.advances, []);

  port.send(play(100));
  port.send({ type: 'pause' });
  port.send(play(100));
  timers.fire(100);
  assert.deepEqual(module.advances, [10]);
  assert.equal(timers.pending.length, 1);
});

test('start pauses a playing run', async () => {
  const { port, module, timers } = await started();
  port.send(play(100));
  port.send(start);
  timers.fire(100);
  assert.deepEqual(module.advances, []);
});

test('follow while paused replies the snapshot of the followed account', async () => {
  const { port, module } = await started();
  assert.deepEqual(value(port, port.send({ type: 'follow', agent: 3 })), module.snapshot());
  assert.equal(module.followed, 3);
});

test('a batch runs one seed per task, in order, and reports progress', async () => {
  const { port, module, timers } = await ready();
  const command = batch({ volatility: 0.5 });
  const id = port.send(command);
  assert.deepEqual(module.seeds, []);
  timers.fire();
  assert.deepEqual(module.seeds, [200_000]);
  assert.equal(timers.pending[0]?.ms, 0);
  timers.fire();
  timers.fire();
  assert.deepEqual(module.seeds, [200_000, 200_001, 200_002]);
  assert.equal(timers.pending.length, 0);
  assert.deepEqual(
    port.sent.slice(0, 3),
    [1, 2, 3].map((done) => ({ type: 'progress', id, done, total: 3 })),
  );
  const market = data.markets.find((m) => m.id === 'fixed-frequent')!;
  assert.deepEqual(value(port, id), {
    request: command.type === 'batch' ? command.request : null,
    agent_types: ['noise', 'fixed-frequent'],
    caveats: [...market.caveats, ...market.off_base_volatility_caveats],
    runs: [
      { seed: 200_000, halted: false, diverged: false, agents: [] },
      { seed: 200_001, halted: true, diverged: false, agents: [] },
      { seed: 200_002, halted: false, diverged: false, agents: [] },
    ],
  });
  assert.equal(module.inputs.size, 0);
});

test('a cancel between seeds stops the batch', async () => {
  const { port, module, timers } = await ready();
  const id = port.send(batch());
  timers.fire();
  const cancel = port.send({ type: 'cancel_batch' });
  assert.equal(value(port, cancel), null);
  assert.equal(code(port, id), 'cancelled');
  timers.fire();
  assert.deepEqual(module.seeds, [200_000]);

  // A new batch is accepted, and the cancelled one does not tick along with it.
  const next = port.send(batch({ count: 2 }));
  timers.fire();
  timers.fire();
  value(port, next);
  assert.deepEqual(module.seeds, [200_000, 200_000, 200_001]);
});

test('batch refusals', async () => {
  const { port, module, timers } = await ready();
  for (const overrides of [
    { count: 0 },
    { count: 1.5 },
    { first_seed: 200_000.5 },
    { first_seed: DEMO_SEEDS.first - 1 },
    { first_seed: DEMO_SEEDS.last, count: 2 },
    { first_seed: 1_000_000, count: 1 },
  ]) {
    assert.equal(code(port, port.send(batch(overrides))), 'invalid', JSON.stringify(overrides));
  }
  assert.equal(timers.pending.length, 0);

  const first = port.send(batch({ first_seed: DEMO_SEEDS.last, count: 1 }));
  assert.equal(code(port, port.send(batch())), 'invalid');
  assert.equal(code(port, port.send({ type: 'init', data })), 'invalid');
  timers.fire();
  value(port, first);
  assert.deepEqual(module.seeds, [DEMO_SEEDS.last]);

  module.refuse = 'run_market';
  const refused = port.send(batch());
  timers.fire();
  assert.equal(code(port, refused), 'invalid');
  assert.equal(timers.pending.length, 0);
  value(port, port.send({ type: 'cancel_batch' }));
});

test('a batch runs while the live view plays', async () => {
  const { port, module, timers } = await started();
  port.send(play(100));
  const id = port.send(batch({ count: 2 }));
  timers.fire(100);
  timers.fire(100);
  value(port, id);
  assert.deepEqual(module.advances, [10, 10]);
  assert.equal(module.seeds.length, 2);
});
