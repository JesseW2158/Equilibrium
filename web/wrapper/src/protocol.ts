// Types shared by the page, the client and the worker. The replies mirror the C++ structs
// (web/bindings/include/equilibrium_web/), with the same snake_case names; a test under Node
// checks every key against a real reply. See ADR-013.

export type MarketId =
  | 'fixed-frequent'
  | 'fixed-selective'
  | 'learned-frequent'
  | 'learned-selective';

export type Volatility = 0.5 | 1 | 2;

/** Seeds a demo run may use: never a tuning, learning or test seed. */
export const DEMO_SEEDS = { first: 100_000, last: 999_999 } as const;

export interface RunRequest {
  market: MarketId;
  volatility: Volatility;
  seed: number;
}

export type AgentType =
  | 'noise'
  | 'informed_trader'
  | 'institutional_trader'
  | 'fixed_spread_maker'
  | 'competitive_dealer';

/** One account of the live run. A seat carries its whole config; the keys the page needs are typed. */
export type AgentInfo = { agent: number } & (
  | { type: 'noise' }
  | { type: 'institutional_trader' }
  | { type: 'informed_trader'; entry_threshold_ticks: number; lag_steps: number }
  | { type: 'fixed_spread_maker'; half_spread_ticks: number }
  | {
      type: 'competitive_dealer';
      placement: 'improve' | 'join' | 'behind';
      skew_multiplier: number;
      floor_multiplier: number;
    }
);

export interface SnapshotLevel {
  price: number;
  qty: number;
  followed_qty: number;
}

export interface SnapshotTrade {
  seq: number;
  step: number;
  price: number;
  qty: number;
  aggressor: 'buy' | 'sell';
  resting_agent: number;
  incoming_agent: number;
}

export interface AgentState {
  agent: number;
  inventory: number;
  cash: number;
  pnl_mid: number;
  pnl_fund: number;
  volume: number;
  fills: number;
}

export interface Snapshot {
  step: number;
  total_steps: number;
  status: 'running' | 'halted';
  diverged: boolean;
  fundamental: number;
  reference_price: number;
  regime: 'quiet' | 'stressed';
  followed: number;
  bids: SnapshotLevel[];
  asks: SnapshotLevel[];
  tape: SnapshotTrade[];
  agents: AgentState[];
}

export interface AgentSummary {
  agent: number;
  final_inventory: number;
  final_cash: number;
  final_pnl_mid: number;
  final_pnl_fund: number;
  max_drawdown_fund: number;
  mean_sq_inventory: number;
  volume: number;
  fills: number;
  edge_fund: number;
  inventory_fund: number;
}

/** One market of a batch. A halted or diverged run is kept and flagged, never dropped. */
export interface MarketRun {
  seed: number;
  halted: boolean;
  diverged: boolean;
  agents: AgentSummary[];
}

/** `count` markets on consecutive seeds from `first_seed`; the seeds are always shown. */
export interface BatchRequest {
  market: MarketId;
  volatility: Volatility;
  first_seed: number;
  count: number;
}

export interface BatchResult {
  request: BatchRequest;
  /** By account id, to group `runs[].agents` by agent type. */
  agent_types: AgentType[];
  /** Must be shown with the result. */
  caveats: string[];
  runs: MarketRun[];
}

export interface StartResult {
  agents: AgentInfo[];
  /** Must be shown with the live view. */
  caveats: string[];
  snapshot: Snapshot;
}

/** One market of web/data/strategies.json. */
export interface MarketData {
  id: MarketId;
  field: 'fixed' | 'learned';
  informed: 'frequent' | 'selective';
  /** The volatility levels offered (ADR-013, the release check). Always contains 1. */
  volatilities: Volatility[];
  caveats: string[];
  /** Added to `caveats` when the volatility is not 1. */
  off_base_volatility_caveats: string[];
  sources: { config: string; config_hash: string; mixes: string; mixes_hash: string };
  config: unknown;
  learning_seats: number[];
  mixes: number[][];
}

export interface DemoData {
  markets: MarketData[];
}

// Messages. Every command gets exactly one 'reply' or 'error' with its id; 'snapshot',
// 'progress' and 'dead' are events.
//   start         leaves the run paused at step 0 and replaces the current run.
//   play          posts snapshots until pause, total_steps or a halt; again: changes the speed.
//   batch         refused at once if count < 1 or the last seed is past DEMO_SEEDS.last. One
//                 seed per task, so other commands are handled between seeds.
//   cancel_batch  gets its own reply; the batch gets an error with code 'cancelled'.
// The client drops 'snapshot' events while a start is pending.

export type Command =
  | { type: 'init'; data: DemoData; wasm_url?: string }
  | { type: 'start'; request: RunRequest; followed: number }
  | { type: 'play'; steps_per_second: number }
  | { type: 'pause' }
  | { type: 'step'; steps: number }
  | { type: 'follow'; agent: number }
  | { type: 'batch'; request: BatchRequest }
  | { type: 'cancel_batch' };

/** What the reply to each command carries. */
export interface Replies {
  init: { markets: { id: MarketId; agent_types: AgentType[] }[] };
  start: StartResult;
  play: null;
  pause: null;
  step: Snapshot;
  follow: Snapshot;
  batch: BatchResult;
  cancel_batch: null;
}

/**
 * invalid: the command was refused and nothing changed. cancelled: a batch stopped by
 * cancel_batch. dead: the module aborted (or ran out of memory); every later command fails
 * the same way, and the page must create a new worker. A 'dead' event says so once, also when
 * it happened while playing and no command is waiting.
 */
export type ErrorCode = 'invalid' | 'cancelled' | 'dead';

export type ToWorker = Command & { id: number };

export type FromWorker =
  | { type: 'reply'; id: number; value: Replies[keyof Replies] }
  | { type: 'error'; id: number; code: ErrorCode; message: string }
  | { type: 'snapshot'; snapshot: Snapshot }
  | { type: 'dead'; message: string }
  | { type: 'progress'; id: number; done: number; total: number };
