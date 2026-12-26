// A stand-in for the Emscripten module (a heap of strings) and for the worker's clock and timer.
import { readFileSync } from 'node:fs';
import type { HostPort, HostTimers } from '../src/host.ts';
import type { EqModule } from '../src/module.ts';
import type {
  Command,
  DemoData,
  FromWorker,
  MarketRun,
  Snapshot,
  ToWorker,
} from '../src/protocol.ts';

export const data: DemoData = JSON.parse(
  readFileSync(new URL('../../data/strategies.json', import.meta.url), 'utf8'),
);

export class FakeModule implements EqModule {
  heap = new Map<number, string>();
  /** Pointers from stringToNewUTF8 that have not been freed. */
  inputs = new Set<number>();
  calls: string[] = [];
  seeds: number[] = [];
  advances: number[] = [];
  totalSteps = 10_000;
  haltAt: number | null = null;
  /** The next call of this name throws. */
  throwOn: string | null = null;
  /** The next call of this name replies with errors. */
  refuse: string | null = null;
  step = 0;
  followed = 0;
  private next = 8;

  private store(text: string): number {
    const ptr = this.next;
    this.next += 8;
    this.heap.set(ptr, text);
    return ptr;
  }

  private call(name: string, value: () => unknown): number {
    this.calls.push(name);
    if (this.throwOn === name) throw new Error('Aborted()');
    if (this.refuse === name) {
      this.refuse = null;
      return this.store(
        JSON.stringify({
          errors: [
            { field: 'seed', message: 'out of range' },
            { field: 'market', message: 'unknown' },
          ],
        }),
      );
    }
    return this.store(JSON.stringify(value()));
  }

  snapshot(): Snapshot {
    const halted = this.haltAt !== null && this.step >= this.haltAt;
    return {
      step: this.step,
      total_steps: this.totalSteps,
      status: halted ? 'halted' : 'running',
      diverged: false,
      fundamental: 100,
      reference_price: 100,
      regime: 'quiet',
      followed: this.followed,
      bids: [],
      asks: [],
      tape: [],
      agents: [],
    };
  }

  private read(ptr: number): string {
    const text = this.heap.get(ptr);
    if (text === undefined) throw new Error(`bad pointer ${ptr}`);
    return text;
  }

  stringToNewUTF8(text: string): number {
    const ptr = this.store(text);
    this.inputs.add(ptr);
    return ptr;
  }

  UTF8ToString(ptr: number): string {
    return this.read(ptr);
  }

  _free(ptr: number): void {
    if (!this.inputs.delete(ptr)) throw new Error(`bad free ${ptr}`);
  }

  _eq_load(ptr: number): number {
    const loaded: DemoData = JSON.parse(this.read(ptr));
    return this.call('load', () => ({
      markets: loaded.markets.map((m) => ({ id: m.id, agent_types: ['noise', m.id] })),
    }));
  }

  _eq_start(ptr: number): number {
    const request: { followed: number } = JSON.parse(this.read(ptr));
    return this.call('start', () => {
      this.step = 0;
      this.followed = request.followed;
      return { agents: [{ agent: 0, type: 'noise' }], snapshot: this.snapshot() };
    });
  }

  _eq_advance(steps: number): number {
    return this.call('advance', () => {
      this.advances.push(steps);
      const end = Math.min(this.totalSteps, this.haltAt ?? this.totalSteps);
      this.step = Math.min(this.step + Math.max(steps, 0), end);
      return this.snapshot();
    });
  }

  _eq_follow(agent: number): number {
    return this.call('follow', () => {
      this.followed = agent;
      return this.snapshot();
    });
  }

  _eq_run_market(ptr: number): number {
    const { seed }: { seed: number } = JSON.parse(this.read(ptr));
    return this.call('run_market', (): MarketRun => {
      this.seeds.push(seed);
      return { seed, halted: seed % 2 === 1, diverged: false, agents: [] };
    });
  }
}

export class FakeTimers implements HostTimers {
  time = 1_000;
  pending: { fn: () => void; ms: number }[] = [];

  now = (): number => this.time;

  setTimeout = (fn: () => void, ms: number): void => {
    this.pending.push({ fn, ms });
  };

  /** Lets `elapsed` ms pass, then runs what was pending (not what that schedules). */
  fire(elapsed = 0): void {
    this.time += elapsed;
    for (const { fn } of this.pending.splice(0)) fn();
  }
}

export class FakePort implements HostPort {
  onmessage: ((message: ToWorker) => void) | null = null;
  sent: FromWorker[] = [];
  private id = 0;

  post(message: FromWorker): void {
    this.sent.push(message);
  }

  send(command: Command): number {
    this.id += 1;
    this.onmessage?.({ ...command, id: this.id });
    return this.id;
  }

  /** The replies and errors for one command. */
  answers(id: number): FromWorker[] {
    return this.sent.filter(
      (m) => (m.type === 'reply' || m.type === 'error') && m.id === id,
    );
  }

  snapshots(): Snapshot[] {
    return this.sent.flatMap((m) => (m.type === 'snapshot' ? [m.snapshot] : []));
  }
}

/** Lets pending promise reactions (the module factory) run. */
export const settle = (): Promise<void> => new Promise((resolve) => setImmediate(resolve));
