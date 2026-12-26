// The page side of the protocol (protocol.ts). The page creates the Worker and hands it over.
import { DEMO_SEEDS } from './protocol.ts';
import type {
  BatchRequest,
  BatchResult,
  Command,
  DemoData,
  ErrorCode,
  FromWorker,
  Replies,
  RunRequest,
  Snapshot,
  StartResult,
  ToWorker,
} from './protocol.ts';

/** The part of a Worker the client uses. */
export interface WorkerLike {
  postMessage(message: ToWorker): void;
  addEventListener(type: 'message', listener: (event: { data: FromWorker }) => void): void;
  addEventListener(type: 'error', listener: (event: { message?: string }) => void): void;
  terminate(): void;
}

export class DemoError extends Error {
  readonly code: ErrorCode;

  constructor(code: ErrorCode, message: string) {
    super(message);
    this.name = 'DemoError';
    this.code = code;
  }
}

interface Pending {
  type: Command['type'];
  // A method, so that TypeScript accepts the resolver of one command's reply type.
  resolve(value: unknown): void;
  reject(error: DemoError): void;
  onProgress: ((done: number, total: number) => void) | undefined;
}

export class DemoClient {
  private readonly worker_: WorkerLike;
  private readonly pending_ = new Map<number, Pending>();
  private readonly listeners_ = new Set<(snapshot: Snapshot) => void>();
  private readonly dead_listeners_ = new Set<(reason: string) => void>();
  private next_id_ = 1;
  private dead_: string | null = null;

  constructor(worker: WorkerLike) {
    this.worker_ = worker;
    worker.addEventListener('message', (event) => this.receive(event.data));
    worker.addEventListener('error', (event) =>
      this.die(`the worker failed: ${event.message ?? 'unknown error'}`),
    );
  }

  init(data: DemoData, wasmUrl?: string): Promise<Replies['init']> {
    return this.send<'init'>(
      wasmUrl === undefined ? { type: 'init', data } : { type: 'init', data, wasm_url: wasmUrl },
    );
  }

  start(request: RunRequest, followed: number): Promise<StartResult> {
    return this.send<'start'>({ type: 'start', request, followed });
  }

  play(stepsPerSecond: number): Promise<null> {
    return this.send<'play'>({ type: 'play', steps_per_second: stepsPerSecond });
  }

  pause(): Promise<null> {
    return this.send<'pause'>({ type: 'pause' });
  }

  step(steps: number): Promise<Snapshot> {
    return this.send<'step'>({ type: 'step', steps });
  }

  follow(agent: number): Promise<Snapshot> {
    return this.send<'follow'>({ type: 'follow', agent });
  }

  runBatch(
    request: BatchRequest,
    onProgress?: (done: number, total: number) => void,
  ): Promise<BatchResult> {
    return this.send<'batch'>({ type: 'batch', request }, onProgress);
  }

  cancelBatch(): Promise<null> {
    return this.send<'cancel_batch'>({ type: 'cancel_batch' });
  }

  /** The snapshots of a playing run. Returns the unsubscribe function. */
  onSnapshot(listener: (snapshot: Snapshot) => void): () => void {
    this.listeners_.add(listener);
    return () => {
      this.listeners_.delete(listener);
    };
  }

  /** Called once if the worker or its module dies: the page must create a new one. */
  onDead(listener: (reason: string) => void): () => void {
    this.dead_listeners_.add(listener);
    return () => {
      this.dead_listeners_.delete(listener);
    };
  }

  dispose(): void {
    this.fail('the client was disposed');
    this.worker_.terminate();
  }

  private send<K extends Command['type']>(
    command: Extract<Command, { type: K }>,
    onProgress?: (done: number, total: number) => void,
  ): Promise<Replies[K]> {
    return new Promise<Replies[K]>((resolve, reject) => {
      if (this.dead_ !== null) {
        reject(new DemoError('dead', this.dead_));
        return;
      }
      const id = this.next_id_++;
      this.pending_.set(id, { type: command.type, resolve, reject, onProgress });
      try {
        this.worker_.postMessage({ ...command, id });
      } catch (error) {
        // Not cloneable. A pending start would hold back every later snapshot.
        this.pending_.delete(id);
        reject(error);
      }
    });
  }

  private receive(message: FromWorker): void {
    if (this.dead_ !== null) return;
    if (message.type === 'snapshot') {
      // Until a start is answered, snapshots still belong to the run it replaces.
      if ([...this.pending_.values()].some((p) => p.type === 'start')) return;
      for (const listener of this.listeners_) listener(message.snapshot);
      return;
    }
    if (message.type === 'dead') {
      this.die(message.message);
      return;
    }
    const pending = this.pending_.get(message.id);
    if (pending === undefined) return;
    if (message.type === 'progress') {
      pending.onProgress?.(message.done, message.total);
      return;
    }
    this.pending_.delete(message.id);
    if (message.type === 'reply') pending.resolve(message.value);
    else pending.reject(new DemoError(message.code, message.message));
  }

  private die(reason: string): void {
    if (this.dead_ !== null) return;
    this.fail(reason);
    this.worker_.terminate();
    for (const listener of this.dead_listeners_) listener(reason);
  }

  private fail(reason: string): void {
    this.dead_ = reason;
    for (const pending of this.pending_.values()) {
      pending.reject(new DemoError('dead', reason));
    }
    this.pending_.clear();
  }
}

/** A random first seed whose block of `count` seeds stays inside DEMO_SEEDS. */
export function randomDemoSeed(count = 1): number {
  const span = DEMO_SEEDS.last - DEMO_SEEDS.first + 1;
  if (!Number.isInteger(count) || count < 1 || count > span) {
    throw new RangeError(`count must be an integer from 1 to ${span}`);
  }
  // Picks what the visitor sees; the simulation's own randomness stays in the module.
  return DEMO_SEEDS.first + Math.floor(Math.random() * (span - count + 1));
}
