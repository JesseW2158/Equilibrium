import assert from 'node:assert/strict';
import { test } from 'node:test';
import { MessageChannel } from 'node:worker_threads';
import { DemoClient, DemoError, randomDemoSeed } from '../src/client.ts';
import type { WorkerLike } from '../src/client.ts';
import { createHost } from '../src/host.ts';
import type { HostPort } from '../src/host.ts';
import { DEMO_SEEDS } from '../src/protocol.ts';
import type { FromWorker, RunRequest, Snapshot, ToWorker } from '../src/protocol.ts';
import { data, FakeModule } from './fakes.ts';

// The page passes a real Worker.
const acceptsWorker: (worker: Worker) => WorkerLike = (worker) => worker;
void acceptsWorker;

const request: RunRequest = { market: 'learned-selective', volatility: 1, seed: 100_000 };

/** A worker the test answers by hand. */
class StubWorker implements WorkerLike {
  sent: ToWorker[] = [];
  terminated = false;
  private onMessage: ((event: { data: FromWorker }) => void)[] = [];
  private onError: ((event: { message?: string }) => void)[] = [];

  postMessage(message: ToWorker): void {
    this.sent.push(message);
  }

  addEventListener(type: 'message', listener: (event: { data: FromWorker }) => void): void;
  addEventListener(type: 'error', listener: (event: { message?: string }) => void): void;
  addEventListener(type: 'message' | 'error', listener: (event: never) => void): void {
    if (type === 'message') this.onMessage.push(listener as (event: { data: FromWorker }) => void);
    else this.onError.push(listener as (event: { message?: string }) => void);
  }

  terminate(): void {
    this.terminated = true;
  }

  emit(message: FromWorker): void {
    for (const listener of this.onMessage) listener({ data: message });
  }

  fail(message: string): void {
    for (const listener of this.onError) listener({ message });
  }
}

const snapshot = (step: number): Snapshot => ({ ...new FakeModule().snapshot(), step });
const dead = (error: unknown) => error instanceof DemoError && error.code === 'dead';

/** The client and the host over a real message channel, with the host's real timers. */
function connect() {
  const { port1, port2 } = new MessageChannel();
  const module = new FakeModule();
  const port: HostPort = { post: (message) => port2.postMessage(message), onmessage: null };
  port2.on('message', (message: ToWorker) => port.onmessage?.(message));
  createHost(port, async () => module);
  const worker = new StubWorker();
  worker.postMessage = (message) => port1.postMessage(message);
  worker.terminate = () => {
    port1.close();
    port2.close();
  };
  port1.on('message', (message: FromWorker) => worker.emit(message));
  return { client: new DemoClient(worker), module };
}

test('the client drives the host through every command', async () => {
  const { client, module } = connect();
  const { markets } = await client.init(data);
  assert.equal(markets.length, 4);
  const { caveats, snapshot: first } = await client.start(request, 1);
  assert.ok(caveats.length > 0);
  assert.equal(first.step, 0);
  assert.equal((await client.step(3)).step, 3);
  assert.equal((await client.follow(2)).followed, 2);

  const seen = new Promise<Snapshot>((resolve) => {
    const unsubscribe = client.onSnapshot((s) => {
      unsubscribe();
      resolve(s);
    });
  });
  await client.play(1000);
  assert.ok((await seen).step > 3);
  await client.pause();

  const progress: [number, number][] = [];
  const result = await client.runBatch(
    { market: 'fixed-selective', volatility: 1, first_seed: 300_000, count: 3 },
    (done, total) => progress.push([done, total]),
  );
  assert.deepEqual(progress, [
    [1, 3],
    [2, 3],
    [3, 3],
  ]);
  assert.deepEqual(
    result.runs.map((r) => r.seed),
    [300_000, 300_001, 300_002],
  );
  await assert.rejects(client.follow(-1), { name: 'DemoError', code: 'invalid' });
  assert.equal(module.inputs.size, 0);
  client.dispose();
});

test('a cancel sent during a batch is handled between seeds', async () => {
  const { client, module } = connect();
  await client.init(data);
  let cancel: Promise<null> | undefined;
  const batch = client.runBatch(
    { market: 'fixed-selective', volatility: 1, first_seed: 300_000, count: 200 },
    () => (cancel ??= client.cancelBatch()),
  );
  await assert.rejects(batch, { code: 'cancelled' });
  assert.equal(await cancel, null);
  assert.ok(module.seeds.length < 200, `${module.seeds.length} seeds ran`);
  client.dispose();
});

test('snapshots are dropped while a start is pending', async () => {
  const worker = new StubWorker();
  const client = new DemoClient(worker);
  const steps: number[] = [];
  const unsubscribe = client.onSnapshot((s) => steps.push(s.step));
  worker.emit({ type: 'snapshot', snapshot: snapshot(1) });
  const first = client.start(request, 0);
  const second = client.start(request, 0);
  worker.emit({ type: 'snapshot', snapshot: snapshot(2) });
  const value = { agents: [], caveats: [], snapshot: snapshot(0) };
  worker.emit({ type: 'reply', id: worker.sent[0]!.id, value });
  worker.emit({ type: 'snapshot', snapshot: snapshot(3) });
  worker.emit({ type: 'error', id: worker.sent[1]!.id, code: 'invalid', message: 'no' });
  await first;
  await assert.rejects(second, { code: 'invalid', message: 'no' });
  worker.emit({ type: 'snapshot', snapshot: snapshot(4) });
  unsubscribe();
  worker.emit({ type: 'snapshot', snapshot: snapshot(5) });
  assert.deepEqual(steps, [1, 4]);
});

test('dispose terminates and rejects what is pending and what comes later', async () => {
  const worker = new StubWorker();
  const client = new DemoClient(worker);
  const pending = client.pause();
  client.dispose();
  assert.ok(worker.terminated);
  await assert.rejects(pending, dead);
  await assert.rejects(client.pause(), dead);
  assert.equal(worker.sent.length, 1);
});

test('a dead module is reported once, by its event or by the worker failing', async () => {
  const worker = new StubWorker();
  const client = new DemoClient(worker);
  const reasons: string[] = [];
  client.onDead((reason) => reasons.push(reason));
  const pending = client.pause();
  worker.emit({ type: 'dead', message: 'aborted' });
  worker.fail('boom');
  client.dispose();
  await assert.rejects(pending, dead);
  await assert.rejects(client.pause(), dead);
  assert.deepEqual(reasons, ['aborted']);
});

test('a command that cannot be sent is rejected and does not silence the snapshots', async () => {
  const worker = new StubWorker();
  const client = new DemoClient(worker);
  const steps: number[] = [];
  client.onSnapshot((s) => steps.push(s.step));
  const post = worker.postMessage.bind(worker);
  worker.postMessage = () => {
    throw new Error('could not be cloned');
  };
  await assert.rejects(client.start(request, 1), /could not be cloned/);
  worker.postMessage = post;
  worker.emit({ type: 'snapshot', snapshot: snapshot(7) });
  assert.deepEqual(steps, [7]);
});

test('a dead client terminates its worker and passes on nothing more', () => {
  const worker = new StubWorker();
  const client = new DemoClient(worker);
  client.onSnapshot(() => assert.fail('a snapshot after the death'));
  worker.fail('boom');
  assert.ok(worker.terminated);
  worker.emit({ type: 'snapshot', snapshot: snapshot(8) });
});

test('dispose is not reported as a death', () => {
  const client = new DemoClient(new StubWorker());
  client.onDead(() => assert.fail('reported'));
  client.dispose();
});

test('an error event from the worker rejects everything pending as dead', async () => {
  const worker = new StubWorker();
  const client = new DemoClient(worker);
  const pending = [client.pause(), client.step(1)];
  worker.fail('boom');
  for (const promise of pending) await assert.rejects(promise, dead);
  await assert.rejects(client.pause(), dead);
});

test('a random first seed keeps its whole block in the demo range', () => {
  const span = DEMO_SEEDS.last - DEMO_SEEDS.first + 1;
  assert.equal(randomDemoSeed(span), DEMO_SEEDS.first);
  for (let i = 0; i < 1000; i++) {
    const count = i % 2 === 0 ? 1 : 200;
    const first = randomDemoSeed(count);
    assert.ok(Number.isInteger(first));
    assert.ok(first >= DEMO_SEEDS.first && first + count - 1 <= DEMO_SEEDS.last);
  }
  assert.ok(Number.isInteger(randomDemoSeed()));
  for (const count of [0, 1.5, span + 1]) assert.throws(() => randomDemoSeed(count), RangeError);
});
