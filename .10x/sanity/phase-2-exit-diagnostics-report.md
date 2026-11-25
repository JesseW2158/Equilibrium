# Phase 2 exit diagnostics

100 seeds, agent 1. Diagnostic only, not a gate.

| id | statistic | estimate | 95% CI | expectation | result |
|---|---|---|---|---|---|
| D0 | mean corr(q_{t-1}, dref_t) | 0.00341683 | [0.00170369, 0.00515044] | baseline (reported) | report only |
| D1 | seeds passing \|pnl_fund - pnl_mid - q_T (V_T - ref_T)\| <= 1e-6 max(1, \|pnl_fund\|) [0 seeds fail (first []); worst relative error 6.97e-14] | 100 | - | all 100 seeds pass | as expected |
| D2 | mean q_T (V_T - V_0) | 15251 | [-2340.98, 34516.5] | 95% CI covers 0 | as expected |
| D3 | mean -q_T (ref_T - ref_0) [mean pnl_fund_T - pnl_mid_T = 19003.4] | 3752.39 | [2010.44, 5660.6] | positive, close to mean pnl_fund - pnl_mid | as expected |
| D4 | mean corr(dq_t, dV_t), t = 2..T | 0.00041471 | [-0.00134733, 0.0021526] | 95% CI covers 0 | as expected |
| D5 | mean pnl_fund_T | 37930.4 | [19899, 57674.8] | report only | report only |
| D6 | mean corr(q_{t-2}, dref_t) | 0.00423149 | [0.00249087, 0.00596532] | 95% CI covers 0 | NOT as expected |
| D7 | mean corr(dq_{t-1}, dref_t) | -0.0265892 | [-0.0296729, -0.0235409] | 95% CI above 0 | NOT as expected |
