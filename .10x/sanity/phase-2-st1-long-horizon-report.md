# Phase 2 long-horizon spread drift (ST1-LH)

**Reading: no material drift** (worst of the four cells)

Band: r in [-0.01, +0.01] per 10,000 steps. 16 windows of 3,000 steps, steps 2,001-50,000 (burn-in 1-2,000 excluded).

## LH1 and LH2 (the reading)

| id | cfg | statistic | mean r | 95% CI | unevaluable | change over 100,000 steps | cell reading |
|---|---|---|---|---|---|---|---|
| LH1 | N | mean r of ln(spread) per 10,000 steps | 0.000286716 | [-0.00112048, 0.00168427] | 0/100 | +0.3% | no material drift |
| LH1 | M | mean r of ln(spread) per 10,000 steps | -3.14516e-05 | [-0.000720269, 0.000657122] | 0/100 | -0.0% | no material drift |
| LH2 | N | mean r of ln(depth) per 10,000 steps | -0.000388963 | [-0.00170249, 0.000961459] | 0/100 | -0.4% | no material drift |
| LH2 | M | mean r of ln(depth) per 10,000 steps | -0.000173822 | [-0.0011327, 0.000792592] | 0/100 | -0.2% | no material drift |

## Integrity (INT) and ST3-LH

| check | cfg | statistic | estimate | threshold | result |
|---|---|---|---|---|---|
| CONS | N | inventories and cash sum to 0 over all accounts at every step | 0 | 0 violations in every seed and step | PASS |
| MK4 | N | status, steps completed and expected-zero counters | 0 | status running, all steps completed and all counters 0 in every seed | PASS |
| CONS | M | inventories and cash sum to 0 over all accounts at every step | 0 | 0 violations in every seed and step | PASS |
| MK4 | M | status, steps completed and expected-zero counters | 0 | status running, all steps completed and all counters 0 in every seed | PASS |
| ST3-LH | N | share of steps with both sides present after burn-in (pooled; worst seed in note) [worst seed 325: 0.9935] | 0.995563 | pooled >= 0.99 and every seed >= 0.95 | PASS |
| ST3-LH | M | share of steps with both sides present after burn-in (pooled; worst seed in note) [worst seed 388: 0.9997] | 0.999871 | pooled >= 0.99 and every seed >= 0.95 | PASS |

## LH3 (reported: spread slope by half)

| cfg | statistic | mean r | 95% CI | note |
|---|---|---|---|---|
| N | spread r, windows 0-7 (first half) | 0.0020307 | [-0.00188116, 0.00606711] |  |
| N | spread r, windows 8-15 (second half) | 0.00189212 | [-0.00222295, 0.00592245] |  |
| M | spread r, windows 0-7 (first half) | 0.000605417 | [-0.00118885, 0.00243282] |  |
| M | spread r, windows 8-15 (second half) | 0.000392778 | [-0.00162312, 0.00238794] |  |

## LH4 (reported: attempt-1 shift on these seeds)

| cfg | statistic | mean d | 95% CI | note |
|---|---|---|---|---|
| N | mean d = ln(mean spread 7,001-10,000 / mean spread 1,001-4,000) | 0.00925174 | [-0.00228955, 0.0205033] |  |
| M | mean d = ln(mean spread 7,001-10,000 / mean spread 1,001-4,000) | 0.0034844 | [-0.00165443, 0.00859392] |  |

## LH5 (reported: pooled mean per window)

| k | steps | N spread | N depth | M spread | M depth |
|---|---|---|---|---|---|
| 0 | 2001-5000 | 4.12549 | 278.142 | 3.42221 | 330.063 |
| 1 | 5001-8000 | 4.14074 | 277.656 | 3.42972 | 329.569 |
| 2 | 8001-11000 | 4.17316 | 277.189 | 3.43941 | 330.571 |
| 3 | 11001-14000 | 4.15808 | 277.112 | 3.42887 | 329.296 |
| 4 | 14001-17000 | 4.17012 | 276.865 | 3.4368 | 329.556 |
| 5 | 17001-20000 | 4.14156 | 277.86 | 3.43252 | 330.247 |
| 6 | 20001-23000 | 4.18498 | 276.251 | 3.44012 | 328.4 |
| 7 | 23001-26000 | 4.1365 | 277.454 | 3.42401 | 329.439 |
| 8 | 26001-29000 | 4.133 | 276.647 | 3.42718 | 328.659 |
| 9 | 29001-32000 | 4.17187 | 276.035 | 3.43917 | 328.876 |
| 10 | 32001-35000 | 4.14476 | 279.726 | 3.42476 | 331.601 |
| 11 | 35001-38000 | 4.13771 | 277.639 | 3.42651 | 329.857 |
| 12 | 38001-41000 | 4.15287 | 276.331 | 3.43158 | 328.88 |
| 13 | 41001-44000 | 4.15471 | 277.805 | 3.42634 | 330.23 |
| 14 | 44001-47000 | 4.13168 | 278.828 | 3.42209 | 331.069 |
| 15 | 47001-50000 | 4.18316 | 274.875 | 3.44265 | 327.91 |

## Inputs

- config N: 100 seeds (301..400)
- config N config_hash: ddae5bb8ce16831b
- config N git_commit: 548f5cfee52318e1fa6b698ddda567d392d83709
- config M: 100 seeds (301..400)
- config M config_hash: 276d14279d85d9b8
- config M git_commit: 548f5cfee52318e1fa6b698ddda567d392d83709
