// Types for equilibrium.mjs, which Emscripten builds and which is placed beside worker.js.
import type { ModuleFactory } from './module.ts';

declare const createModule: ModuleFactory;
export default createModule;
