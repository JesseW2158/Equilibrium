// Writes web/data/strategies.json, the demo's frozen markets (ADR-013), from the committed
// configs and learned mixes of the headline test's four populations.
//
//   node web/scripts/build-data.mjs           write the file
//   node web/scripts/build-data.mjs --check   fail if the committed file differs
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const root = new URL('../../', import.meta.url);
const target = new URL('web/data/strategies.json', root);
const read = (path) => readFileSync(new URL(path, root), 'utf8').replaceAll('\r\n', '\n');

const COMMON = [
  'This compares different traders in one market. It is not the headline test, which put the two kinds of market maker in the same seat on 39,700 paired seeds.',
  'Headline test: the adaptive maker earned more than the best fixed-spread maker when the other three makers quoted fixed spreads, and less when they were learned dealers, in both the frequent and the selective market. Against learned dealers the better fixed-spread maker quoted 64 ticks from the middle and hardly traded. The selective market with learned dealers failed its spread check on 200 seeds and passed one approved repeat on 1,000 fresh seeds.',
  'The adaptive makers play strategies from one learning run per population. Another learning run could settle on other strategies.',
];
const SELECTIVE =
  'Selective means that informed traders wait for a larger gap and trade fewer shares, not that trading against them costs less. The makers were fitted again for this market, so it differs from the frequent one in more than the informed traders.';
const LEARNED_SELECTIVE =
  'This market failed its spread check on 200 seeds and passed one approved repeat on 1,000 fresh seeds.';
const OFF_BASE =
  'No maker was fitted again for this volatility, and the adaptive makers size their inventory shift for normal volatility.';
const OFF_BASE_GRID =
  'A sensitivity test found that the price still followed the true value at this volatility. It used the strategy the adaptive maker plays most often, not its full mix, and did not check whether the spread is stable.';
const OFF_BASE_UNCHECKED =
  'At this volatility, whether the price follows the true value and whether the spread is stable were not checked for this market.';

// cell: the headline cell whose arm without a seat swap is this population.
const MARKETS = [
  { id: 'fixed-frequent', cell: 'A', field: 'fixed', informed: 'frequent' },
  { id: 'fixed-selective', cell: 'B', field: 'fixed', informed: 'selective' },
  { id: 'learned-frequent', cell: 'C', field: 'learned', informed: 'frequent' },
  { id: 'learned-selective', cell: 'D', field: 'learned', informed: 'selective' },
];

// The levels that passed the release check (ADR-013 item 4).
const VOLATILITIES = {
  'fixed-frequent': [0.5, 1, 2],
  'fixed-selective': [0.5, 1, 2],
  'learned-frequent': [0.5, 1, 2],
  'learned-selective': [0.5, 1, 2],
};

function fnv1a64(text) {
  let hash = 0xcbf29ce484222325n;
  for (const byte of new TextEncoder().encode(text)) {
    hash = BigInt.asUintN(64, (hash ^ BigInt(byte)) * 0x100000001b3n);
  }
  return hash.toString(16).padStart(16, '0');
}

function buildMarket({ id, cell, field, informed }, arms) {
  const arm = arms.find((a) => a.cell === cell && a.swap === null);
  if (arm === undefined || arm.regime !== informed) throw new Error(`no headline arm for ${id}`);
  const mixesText = read(arm.mixes);
  if (fnv1a64(mixesText) !== arm.mixes_hash) throw new Error(`${arm.mixes}: hash mismatch`);
  const learned = JSON.parse(mixesText);
  if (learned.config_hash !== arm.config_hash) throw new Error(`${id}: mixes of another config`);
  return {
    id,
    field,
    informed,
    volatilities: VOLATILITIES[id],
    caveats: [
      ...COMMON,
      ...(informed === 'selective' ? [SELECTIVE] : []),
      ...(id === 'learned-selective' ? [LEARNED_SELECTIVE] : []),
    ],
    off_base_volatility_caveats: [
      OFF_BASE,
      id === 'fixed-frequent' ? OFF_BASE_GRID : OFF_BASE_UNCHECKED,
    ],
    sources: {
      config: arm.config,
      config_hash: arm.config_hash,
      mixes: arm.mixes,
      mixes_hash: arm.mixes_hash,
    },
    config: JSON.parse(read(arm.config)),
    learning_seats: learned.learning_seats,
    mixes: learned.average_mixes,
  };
}

const { arms } = JSON.parse(read('configs/phase6/headline_arms.json'));
const text = `${JSON.stringify({ markets: MARKETS.map((m) => buildMarket(m, arms)) }, null, 1)}\n`;

if (process.argv.includes('--check')) {
  if (read('web/data/strategies.json') !== text) {
    console.error('web/data/strategies.json is stale: run node web/scripts/build-data.mjs');
    process.exit(1);
  }
} else {
  writeFileSync(target, text);
  console.log(`wrote ${fileURLToPath(target)}`);
}
