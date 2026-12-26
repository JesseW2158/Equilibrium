import type { MarketData, Volatility } from './protocol.ts';

/** The text that must be shown with a result of this market at this volatility. */
export function caveatsFor(market: MarketData, volatility: Volatility): string[] {
  return volatility === 1
    ? [...market.caveats]
    : [...market.caveats, ...market.off_base_volatility_caveats];
}
