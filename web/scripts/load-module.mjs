// Loads the built WebAssembly module under Node and wraps its five functions as text in, object
// out. For the module test and the release check; the worker has its own host (host.ts).
import { existsSync, readFileSync } from 'node:fs';

const root = new URL('../../', import.meta.url);
const built = new URL('build/web/web/bindings/equilibrium.mjs', root);

export const dataText = readFileSync(new URL('web/data/strategies.json', root), 'utf8');

/** The module's own factory, as the worker imports it. */
export async function moduleFactory() {
  if (!existsSync(built)) {
    throw new Error(`${built.pathname} is missing: build the "web" preset first`);
  }
  return (await import(built.href)).default;
}

/** A fresh instance: its own memory, nothing loaded. */
export async function loadModule() {
  const module = await (await moduleFactory())();
  const reply = (pointer) => JSON.parse(module.UTF8ToString(pointer));
  const withText = (call) => (text) => {
    const pointer = module.stringToNewUTF8(text);
    try {
      return reply(call(pointer));
    } finally {
      module._free(pointer);
    }
  };
  return {
    load: withText(module._eq_load),
    start: withText(module._eq_start),
    run_market: withText(module._eq_run_market),
    advance: (steps) => reply(module._eq_advance(steps)),
    follow: (agent) => reply(module._eq_follow(agent)),
  };
}
