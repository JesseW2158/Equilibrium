// Puts the module, its loader and the data beside the compiled wrapper in web/dist: the whole
// set of files the page needs (ADR-013 item 10). Run by "npm run dist" after the "web" preset.
import { copyFileSync } from 'node:fs';

const root = new URL('../../', import.meta.url);
for (const path of [
  'build/web/web/bindings/equilibrium.mjs',
  'build/web/web/bindings/equilibrium.wasm',
  'web/data/strategies.json',
]) {
  copyFileSync(new URL(path, root), new URL(`web/dist/${path.split('/').at(-1)}`, root));
}
