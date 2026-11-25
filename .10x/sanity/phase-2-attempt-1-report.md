# Phase 2 sanity gate

| check | cfg | statistic | estimate | 95% CI | threshold | result |
|---|---|---|---|---|---|---|
| CONS | N | inventories and cash sum to 0 over all accounts at every step | 0 | - | 0 violations in every seed and step | PASS |
| CONS | M | inventories and cash sum to 0 over all accounts at every step | 0 | - | 0 violations in every seed and step | PASS |
| MK4 | N | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| MK4 | M | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| ST1 | N | mean over seeds of d = ln(mean spread B / mean spread A) | 0.0140999 | [0.00486214, 0.0238257] | 95% CI of mean d inside [-0.05, +0.05] | PASS |
| ST1 | M | mean over seeds of d = ln(mean spread B / mean spread A) | 0.00500831 | [0.000347216, 0.00970904] | 95% CI of mean d inside [-0.05, +0.05] | PASS |
| ST2 | N | mean over seeds of d = ln(mean depth B / mean depth A) | -0.00776976 | [-0.0188069, 0.00338634] | 95% CI of mean d inside [-0.05, +0.05] | PASS |
| ST2 | M | mean over seeds of d = ln(mean depth B / mean depth A) | -0.00283643 | [-0.0108488, 0.00528264] | 95% CI of mean d inside [-0.05, +0.05] | PASS |
| ST3 | N | share of steps with both sides present (pooled; worst seed in note) [worst seed 50091: 0.9894] | 0.995172 | - | pooled >= 0.99 and every seed >= 0.95 | PASS |
| ST3 | M | share of steps with both sides present (pooled; worst seed in note) [worst seed 50080: 0.9994] | 0.999899 | - | pooled >= 0.99 and every seed >= 0.95 | PASS |
| ACT | M | maker fills and inventory movement (mean final fills per seed) | 1736.11 | - | every seed: >= 1 fill and non-constant inventory; mean fills >= 500 | PASS |
| MK1 | M | mean terminal maker pnl_mid (reported only, not part of the gate) | 18927 | [17469.9, 20341.8] | 95% CI strictly above 0 | PASS (not gated) |
| MK1b | M | mean spread component S = pnl_mid_T - I | 19184.7 | [19005, 19362.4] | 95% CI strictly above 0 | PASS |
| MK2 | M | mean(pnl_mid_T) / mean(maker volume), ticks per share traded | 1.65786 | [1.53235, 1.77968] | upper end of 95% CI <= half_spread_ticks + 0.5 = 2.5 | PASS |
| MK3 | M | mean(I) / mean(S) | -0.0134341 | [-0.0886208, 0.0592803] | 95% CI inside [-0.25, +0.25]; mean S <= 0 fails | PASS |
| REP | M | mean S (spread component) | 19184.7 | [19005, 19362.4] | none (reported) | info |
| REP | M | mean I (inventory component) | -257.73 | [-1701.41, 1134.68] | none (reported) | info |
| REP | M | mean per-seed Pearson corr of q_{t-1} with ref_t - ref_{t-1} | 0.00341683 | [0.00170369, 0.00515044] | none (reported) | info |
| REP | M | mean terminal maker inventory | -14.08 | - | none (reported) | info |
| REP | M | mean maker volume | 11416.5 | - | none (reported) | info |
| REP | M | mean maker fills | 1736.11 | - | none (reported) | info |
| REP | M | mean terminal maker pnl_fund | 37930.4 | - | none (reported) | info |
| REP | N | mean spread (both sides present), steps 1001-10000 | 4.16346 | - | none (reported) | info |
| REP | N | mean bid depth, steps 1001-10000 | 138.31 | - | none (reported) | info |
| REP | N | mean ask depth, steps 1001-10000 | 137.818 | - | none (reported) | info |
| TRD | N | trades per step, steps 1001-10000 | 1.10306 | - | none (reported) | info |
| REP | M | mean spread (both sides present), steps 1001-10000 | 3.43367 | - | none (reported) | info |
| REP | M | mean bid depth, steps 1001-10000 | 164.527 | - | none (reported) | info |
| REP | M | mean ask depth, steps 1001-10000 | 164.141 | - | none (reported) | info |
| TRD | M | trades per step, steps 1001-10000 | 1.08532 | - | none (reported) | info |

- config N: 100 seeds (50000..50099)
- config N config_hash: c4951cdfdc47231f
- config N git_commit: 9c43bb6598565594ecc417163f5fc9a60bb45e45
- config M: 100 seeds (50000..50099)
- config M config_hash: 6f0202a184f839bc
- config M git_commit: 9c43bb6598565594ecc417163f5fc9a60bb45e45

**Gate: PASS**
