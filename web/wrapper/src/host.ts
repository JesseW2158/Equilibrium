// The worker side of the protocol (protocol.ts), independent of where the messages and the
// module come from.
import { caveatsFor } from './caveats.ts';
import type { EqModule, ModuleFactory, ModuleOptions } from './module.ts';
import { DEMO_SEEDS } from './protocol.ts';
import type {
  AgentType,
  BatchRequest,
  DemoData,
  ErrorCode,
  FromWorker,
  MarketData,
  MarketId,
  MarketRun,
  Replies,
  Snapshot,
  StartResult,
  ToWorker,
  Volatility,
} from './protocol.ts';

export interface HostPort {
  post(message: FromWorker): void;
  onmessage: ((message: ToWorker) => void) | null;
}

export interface HostTimers {
  now(): number;
  setTimeout(fn: () => void, ms: number): unknown;
}

const REAL_TIMERS: HostTimers = {
  now: () => performance.now(),
  setTimeout: (fn, ms) => setTimeout(fn, ms),
};

const TICK_MS = 1000 / 30;
// A background tab's timers are throttled or stopped. A tick counts at most this much elapsed
// time, so waking up does not play all the missed steps at once.
const MAX_TICK_MS = 250;

type Init = Extract<ToWorker, { type: 'init' }>;
type ReplyValue = Replies[keyof Replies];

interface Playing {
  rate: number;
  /** Steps due but not yet played, a fraction between ticks. */
  owed: number;
  last: number;
}

interface Batch {
  id: number;
  request: BatchRequest;
  runs: MarketRun[];
}

class Failure extends Error {
  readonly code: ErrorCode;

  constructor(code: ErrorCode, message: string) {
    super(message);
    this.code = code;
  }
}

const invalid = (message: string): Failure => new Failure('invalid', message);

/** The module takes 32-bit integers and would silently truncate anything else. */
function requireInteger(value: number, min: number, max: number, name: string): void {
  if (!Number.isInteger(value) || value < min || value > max) {
    throw invalid(`${name}: must be an integer from ${min} to ${max}`);
  }
}

const finished = (run: Snapshot): boolean =>
  run.status === 'halted' || run.step >= run.total_steps;

/** The module checks everything else; the caveats' text is used only here (ADR-013 item 5). */
function requireCaveats(data: DemoData): void {
  const markets: unknown = data?.markets;
  if (!Array.isArray(markets)) return; // the module refuses it
  markets.forEach((market, i) => {
    for (const key of ['caveats', 'off_base_volatility_caveats']) {
      const list: unknown = market?.[key];
      const valid =
        Array.isArray(list) &&
        list.length > 0 &&
        list.every((text) => typeof text === 'string' && text !== '');
      if (!valid) throw invalid(`markets[${i}].${key}: expected a non-empty list of texts`);
    }
  });
}

export function createHost(
  port: HostPort,
  createModule: ModuleFactory,
  timers: HostTimers = REAL_TIMERS,
): void {
  const queue: ToWorker[] = [];
  let loading = false;
  let module: EqModule | null = null;
  let dead: string | null = null;
  let data: DemoData | null = null;
  let agentTypes = new Map<MarketId, AgentType[]>();
  /** The live run's latest snapshot. */
  let run: Snapshot | null = null;
  let playing: Playing | null = null;
  let batch: Batch | null = null;

  const postError = (id: number, code: ErrorCode, message: string): void =>
    port.post({ type: 'error', id, code, message });

  function die(reason: unknown): Failure {
    dead = `the module is dead: ${String(reason)}`;
    playing = null;
    if (batch !== null) postError(batch.id, 'dead', dead);
    batch = null;
    port.post({ type: 'dead', message: dead });
    return new Failure('dead', dead);
  }

  function call<T extends object>(invoke: (m: EqModule) => number): T {
    let reply: T | { errors: { field: string; message: string }[] };
    try {
      const m = module!;
      reply = JSON.parse(m.UTF8ToString(invoke(m)));
    } catch (error) {
      throw die(error);
    }
    if ('errors' in reply) {
      throw invalid(reply.errors.map((e) => `${e.field}: ${e.message}`).join('; '));
    }
    return reply;
  }

  function callWithJson<T extends object>(
    input: unknown,
    invoke: (m: EqModule, ptr: number) => number,
  ): T {
    return call<T>((m) => {
      const ptr = m.stringToNewUTF8(JSON.stringify(input));
      if (ptr === 0) throw new Error('out of memory');
      try {
        return invoke(m, ptr);
      } finally {
        m._free(ptr);
      }
    });
  }

  function caveats(id: MarketId, volatility: Volatility): string[] {
    const market: MarketData | undefined = data?.markets.find((m) => m.id === id);
    if (market === undefined) throw invalid(`market: unknown "${id}"`);
    return caveatsFor(market, volatility);
  }

  function load(command: Init): Replies['init'] {
    requireCaveats(command.data);
    const reply = callWithJson<Replies['init']>(command.data, (m, ptr) => m._eq_load(ptr));
    data = command.data;
    agentTypes = new Map(reply.markets.map((m) => [m.id, m.agent_types]));
    run = null;
    playing = null;
    return reply;
  }

  function liveRun(): Snapshot {
    if (run === null) throw invalid('no run has been started');
    return run;
  }

  function advance(steps: number): Snapshot {
    run = call<Snapshot>((m) => m._eq_advance(steps));
    return run;
  }

  function schedule(session: Playing): void {
    timers.setTimeout(() => tick(session), TICK_MS);
  }

  function tick(session: Playing): void {
    // A session that was paused or replaced leaves its timer behind.
    if (playing !== session || run === null) return;
    if (finished(run)) {
      playing = null;
      return;
    }
    const now = timers.now();
    const elapsed = Math.min(now - session.last, MAX_TICK_MS);
    session.last = now;
    session.owed = Math.min(
      session.owed + (session.rate * elapsed) / 1000,
      run.total_steps - run.step,
    );
    const steps = Math.floor(session.owed);
    session.owed -= steps;
    if (steps > 0) {
      try {
        port.post({ type: 'snapshot', snapshot: advance(steps) });
      } catch (error) {
        if (!(error instanceof Failure)) throw error;
        playing = null;
        return;
      }
    }
    if (finished(run)) playing = null;
    else schedule(session);
  }

  function play(rate: number): null {
    const current = liveRun();
    if (!Number.isFinite(rate) || rate <= 0) {
      throw invalid('steps_per_second: must be finite and above 0');
    }
    if (playing !== null) {
      playing.rate = rate;
    } else if (!finished(current)) {
      playing = { rate, owed: 0, last: timers.now() };
      schedule(playing);
    }
    return null;
  }

  function startBatch(id: number, request: BatchRequest): void {
    if (data === null) throw invalid('init has not succeeded');
    if (batch !== null) throw invalid('a batch is already running');
    const { first_seed, count } = request;
    requireInteger(first_seed, DEMO_SEEDS.first, DEMO_SEEDS.last, 'first_seed');
    requireInteger(count, 1, DEMO_SEEDS.last - first_seed + 1, 'count');
    const job: Batch = { id, request, runs: [] };
    batch = job;
    // A timer, not a microtask: queued messages are handled between two seeds.
    timers.setTimeout(() => runSeed(job), 0);
  }

  function runSeed(job: Batch): void {
    if (batch !== job) return;
    const { market, volatility, first_seed, count } = job.request;
    try {
      const input = { market, volatility, seed: first_seed + job.runs.length };
      job.runs.push(callWithJson<MarketRun>(input, (m, ptr) => m._eq_run_market(ptr)));
      port.post({ type: 'progress', id: job.id, done: job.runs.length, total: count });
      if (job.runs.length < count) {
        timers.setTimeout(() => runSeed(job), 0);
        return;
      }
      const value: Replies['batch'] = {
        request: job.request,
        agent_types: agentTypes.get(market) ?? [],
        caveats: caveats(market, volatility),
        runs: job.runs,
      };
      batch = null;
      port.post({ type: 'reply', id: job.id, value });
    } catch (error) {
      if (!(error instanceof Failure)) throw error;
      // die() has already answered a batch that the module's death ended.
      if (batch !== job) return;
      batch = null;
      postError(job.id, error.code, error.message);
    }
  }

  /** The reply to `command`, or undefined if it is answered later. */
  function perform(command: ToWorker): ReplyValue | undefined {
    if (dead !== null) throw new Failure('dead', dead);
    switch (command.type) {
      case 'init':
        if (batch !== null) throw invalid('a batch is running');
        return load(command);
      case 'start': {
        if (data === null) throw invalid('init has not succeeded');
        const { request, followed } = command;
        requireInteger(followed, 0, 2 ** 32 - 1, 'followed');
        const started = callWithJson<Omit<StartResult, 'caveats'>>(
          { ...request, followed },
          (m, ptr) => m._eq_start(ptr),
        );
        run = started.snapshot;
        playing = null;
        return { ...started, caveats: caveats(request.market, request.volatility) };
      }
      case 'play':
        return play(command.steps_per_second);
      case 'pause':
        liveRun();
        playing = null;
        return null;
      case 'step':
        liveRun();
        requireInteger(command.steps, -(2 ** 31), 2 ** 31 - 1, 'steps');
        return advance(command.steps);
      case 'follow':
        liveRun();
        requireInteger(command.agent, 0, 2 ** 32 - 1, 'agent');
        run = call<Snapshot>((m) => m._eq_follow(command.agent));
        return run;
      case 'batch':
        startBatch(command.id, command.request);
        return undefined;
      case 'cancel_batch':
        if (batch !== null) postError(batch.id, 'cancelled', 'the batch was cancelled');
        batch = null;
        return null;
    }
  }

  function answer(command: ToWorker): void {
    try {
      const value = perform(command);
      if (value !== undefined) port.post({ type: 'reply', id: command.id, value });
    } catch (error) {
      if (!(error instanceof Failure)) throw error;
      postError(command.id, error.code, error.message);
    }
  }

  /** The first init: commands that arrive while the module loads wait in the queue. */
  async function instantiate(command: Init): Promise<void> {
    loading = true;
    const url = command.wasm_url;
    const options: ModuleOptions =
      url === undefined ? {} : { locateFile: (path) => (path.endsWith('.wasm') ? url : path) };
    try {
      module = await createModule(options);
    } catch (error) {
      die(error);
    }
    loading = false;
    answer(command);
    drain();
  }

  function drain(): void {
    while (!loading) {
      const command = queue.shift();
      if (command === undefined) return;
      if (command.type === 'init' && module === null && dead === null) void instantiate(command);
      else answer(command);
    }
  }

  port.onmessage = (command) => {
    queue.push(command);
    drain();
  };
}
