import assert from 'node:assert/strict';
import { test } from 'node:test';
import { caveatsFor } from '../src/caveats.ts';
import { data } from './fakes.ts';

const CELL_D =
  'failed its spread check on 200 seeds and passed one approved repeat on 1,000 fresh seeds';

test('every market carries its caveats, and the off-base ones away from volatility 1', () => {
  assert.deepEqual(
    data.markets.map((m) => m.id),
    ['fixed-frequent', 'fixed-selective', 'learned-frequent', 'learned-selective'],
  );
  for (const market of data.markets) {
    assert.ok(market.caveats.length > 0);
    assert.ok(market.off_base_volatility_caveats.length > 0);
    assert.deepEqual(caveatsFor(market, 1), market.caveats);
    for (const volatility of [0.5, 2] as const) {
      assert.deepEqual(caveatsFor(market, volatility), [
        ...market.caveats,
        ...market.off_base_volatility_caveats,
      ]);
    }
  }
});

test('learned-selective always states its failed and repeated spread check', () => {
  const market = data.markets.find((m) => m.id === 'learned-selective');
  assert.ok(market);
  for (const volatility of [0.5, 1, 2] as const) {
    assert.ok(caveatsFor(market, volatility).some((c) => c.includes(CELL_D)));
  }
});
