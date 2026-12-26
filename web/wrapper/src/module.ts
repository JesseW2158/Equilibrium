// The part of the Emscripten module the host uses (ADR-013). Pointers are numbers.

export interface EqModule {
  _eq_load(data: number): number;
  _eq_start(request: number): number;
  _eq_advance(steps: number): number;
  _eq_follow(agent: number): number;
  _eq_run_market(request: number): number;
  _free(ptr: number): void;
  UTF8ToString(ptr: number): string;
  stringToNewUTF8(text: string): number;
}

export interface ModuleOptions {
  locateFile?: (path: string) => string;
}

export type ModuleFactory = (options?: ModuleOptions) => Promise<EqModule>;
