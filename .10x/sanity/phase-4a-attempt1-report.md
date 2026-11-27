# Phase 4a attempt 1 report (seeds 50,300-50,499, n = 200)

Copied verbatim from `data/sim_results/phase4a_attempt1/report/gate.md` (gitignored), produced by `phase4a_sanity gate --attempt 1` at b3a5d95. Exit code 1.

# Phase 4a gate

| check | config | unit / statistic | estimate | CI | threshold | result |
|---|---|---|---|---|---|---|
| CONS | T | inventories and cash sum to 0 over all accounts at every step | 0 | - | 0 violations in every seed and step | PASS |
| MK4 | T | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CAP | T | informed \|inventory\| above inventory_cap (step violations) | 0 | - | 0 violations at every step of every seed | PASS |
| INF-PX | T | informed trades outside s +/- exit, and informed resting fills (violations) | 0 | - | 0 violations over every trade of every seed | PASS |
| PAR | T | parent identity, trade-log match and start-step schedule (violations) | 0 | - | 0 violations over every parent of every seed | PASS |
| BOOK | T | steps with best_bid >= best_ask when both exist | 0 | - | 0 violations in every seed and step | PASS |
| ACCT | T | per account edge_fund + inventory_fund = final_pnl_fund; sums over accounts = 0; Python E and sum q s (V_T - p) tie per maker | 0 | - | every seed within the tolerance | PASS |
| CONS | H | inventories and cash sum to 0 over all accounts at every step | 0 | - | 0 violations in every seed and step | PASS |
| MK4 | H | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CAP | H | informed \|inventory\| above inventory_cap (step violations) | 0 | - | 0 violations at every step of every seed | PASS |
| INF-PX | H | informed trades outside s +/- exit, and informed resting fills (violations) | 0 | - | 0 violations over every trade of every seed | PASS |
| PAR | H | parent identity, trade-log match and start-step schedule (violations) | 0 | - | 0 violations over every parent of every seed | PASS |
| BOOK | H | steps with best_bid >= best_ask when both exist | 0 | - | 0 violations in every seed and step | PASS |
| ACCT | H | per account edge_fund + inventory_fund = final_pnl_fund; sums over accounts = 0; Python E and sum q s (V_T - p) tie per maker | 0 | - | every seed within the tolerance | PASS |
| CONS | H-r1 | inventories and cash sum to 0 over all accounts at every step | 0 | - | 0 violations in every seed and step | PASS |
| MK4 | H-r1 | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CAP | H-r1 | informed \|inventory\| above inventory_cap (step violations) | 0 | - | 0 violations at every step of every seed | PASS |
| INF-PX | H-r1 | informed trades outside s +/- exit, and informed resting fills (violations) | 0 | - | 0 violations over every trade of every seed | PASS |
| PAR | H-r1 | parent identity, trade-log match and start-step schedule (violations) | 0 | - | 0 violations over every parent of every seed | PASS |
| BOOK | H-r1 | steps with best_bid >= best_ask when both exist | 0 | - | 0 violations in every seed and step | PASS |
| ACCT | H-r1 | per account edge_fund + inventory_fund = final_pnl_fund; sums over accounts = 0; Python E and sum q s (V_T - p) tie per maker | 0 | - | every seed within the tolerance | PASS |
| CONS | H-r2 | inventories and cash sum to 0 over all accounts at every step | 0 | - | 0 violations in every seed and step | PASS |
| MK4 | H-r2 | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CAP | H-r2 | informed \|inventory\| above inventory_cap (step violations) | 0 | - | 0 violations at every step of every seed | PASS |
| INF-PX | H-r2 | informed trades outside s +/- exit, and informed resting fills (violations) | 0 | - | 0 violations over every trade of every seed | PASS |
| PAR | H-r2 | parent identity, trade-log match and start-step schedule (violations) | 0 | - | 0 violations over every parent of every seed | PASS |
| BOOK | H-r2 | steps with best_bid >= best_ask when both exist | 0 | - | 0 violations in every seed and step | PASS |
| ACCT | H-r2 | per account edge_fund + inventory_fund = final_pnl_fund; sums over accounts = 0; Python E and sum q s (V_T - p) tie per maker | 0 | - | every seed within the tolerance | PASS |
| CONS | H-r3 | inventories and cash sum to 0 over all accounts at every step | 0 | - | 0 violations in every seed and step | PASS |
| MK4 | H-r3 | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CAP | H-r3 | informed \|inventory\| above inventory_cap (step violations) | 0 | - | 0 violations at every step of every seed | PASS |
| INF-PX | H-r3 | informed trades outside s +/- exit, and informed resting fills (violations) | 0 | - | 0 violations over every trade of every seed | PASS |
| PAR | H-r3 | parent identity, trade-log match and start-step schedule (violations) | 0 | - | 0 violations over every parent of every seed | PASS |
| BOOK | H-r3 | steps with best_bid >= best_ask when both exist | 0 | - | 0 violations in every seed and step | PASS |
| ACCT | H-r3 | per account edge_fund + inventory_fund = final_pnl_fund; sums over accounts = 0; Python E and sum q s (V_T - p) tie per maker | 0 | - | every seed within the tolerance | PASS |
| CONS | F1 | inventories and cash sum to 0 over all accounts at every step | 0 | - | 0 violations in every seed and step | PASS |
| MK4 | F1 | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CAP | F1 | informed \|inventory\| above inventory_cap (step violations) | 0 | - | 0 violations at every step of every seed | PASS |
| INF-PX | F1 | informed trades outside s +/- exit, and informed resting fills (violations) | 0 | - | 0 violations over every trade of every seed | PASS |
| PAR | F1 | parent identity, trade-log match and start-step schedule (violations) | 0 | - | 0 violations over every parent of every seed | PASS |
| BOOK | F1 | steps with best_bid >= best_ask when both exist | 0 | - | 0 violations in every seed and step | PASS |
| ACCT | F1 | per account edge_fund + inventory_fund = final_pnl_fund; sums over accounts = 0; Python E and sum q s (V_T - p) tie per maker | 0 | - | every seed within the tolerance | PASS |
| CONS | F1* | inventories and cash sum to 0 over all accounts at every step | 0 | - | 0 violations in every seed and step | PASS |
| MK4 | F1* | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CAP | F1* | informed \|inventory\| above inventory_cap (step violations) | 0 | - | 0 violations at every step of every seed | PASS |
| INF-PX | F1* | informed trades outside s +/- exit, and informed resting fills (violations) | 0 | - | 0 violations over every trade of every seed | PASS |
| PAR | F1* | parent identity, trade-log match and start-step schedule (violations) | 0 | - | 0 violations over every parent of every seed | PASS |
| BOOK | F1* | steps with best_bid >= best_ask when both exist | 0 | - | 0 violations in every seed and step | PASS |
| ACCT | F1* | per account edge_fund + inventory_fund = final_pnl_fund; sums over accounts = 0; Python E and sum q s (V_T - p) tie per maker | 0 | - | every seed within the tolerance | PASS |
| MK4 | TC(1) | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CONS-T | TC(1) | final_inventory and final_cash each sum to 0 over accounts (summary.csv) | 0 | - | exactly 0 in every seed | PASS |
| ACCT | TC(1) | runner parts: edge_fund + inventory_fund = final_pnl_fund per account; sums = 0 | 0 | - | every seed within the tolerance | PASS |
| MK4 | TC(2) | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CONS-T | TC(2) | final_inventory and final_cash each sum to 0 over accounts (summary.csv) | 0 | - | exactly 0 in every seed | PASS |
| ACCT | TC(2) | runner parts: edge_fund + inventory_fund = final_pnl_fund per account; sums = 0 | 0 | - | every seed within the tolerance | PASS |
| MK4 | TC(3) | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CONS-T | TC(3) | final_inventory and final_cash each sum to 0 over accounts (summary.csv) | 0 | - | exactly 0 in every seed | PASS |
| ACCT | TC(3) | runner parts: edge_fund + inventory_fund = final_pnl_fund per account; sums = 0 | 0 | - | every seed within the tolerance | PASS |
| MK4 | TC(4) | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CONS-T | TC(4) | final_inventory and final_cash each sum to 0 over accounts (summary.csv) | 0 | - | exactly 0 in every seed | PASS |
| ACCT | TC(4) | runner parts: edge_fund + inventory_fund = final_pnl_fund per account; sums = 0 | 0 | - | every seed within the tolerance | PASS |
| MK4 | TC(5) | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CONS-T | TC(5) | final_inventory and final_cash each sum to 0 over accounts (summary.csv) | 0 | - | exactly 0 in every seed | PASS |
| ACCT | TC(5) | runner parts: edge_fund + inventory_fund = final_pnl_fund per account; sums = 0 | 0 | - | every seed within the tolerance | PASS |
| MK4 | TC(6) | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CONS-T | TC(6) | final_inventory and final_cash each sum to 0 over accounts (summary.csv) | 0 | - | exactly 0 in every seed | PASS |
| ACCT | TC(6) | runner parts: edge_fund + inventory_fund = final_pnl_fund per account; sums = 0 | 0 | - | every seed within the tolerance | PASS |
| MK4 | TC(8) | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CONS-T | TC(8) | final_inventory and final_cash each sum to 0 over accounts (summary.csv) | 0 | - | exactly 0 in every seed | PASS |
| ACCT | TC(8) | runner parts: edge_fund + inventory_fund = final_pnl_fund per account; sums = 0 | 0 | - | every seed within the tolerance | PASS |
| MK4 | TC(10) | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CONS-T | TC(10) | final_inventory and final_cash each sum to 0 over accounts (summary.csv) | 0 | - | exactly 0 in every seed | PASS |
| ACCT | TC(10) | runner parts: edge_fund + inventory_fund = final_pnl_fund per account; sums = 0 | 0 | - | every seed within the tolerance | PASS |
| MK4 | TC(12) | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CONS-T | TC(12) | final_inventory and final_cash each sum to 0 over accounts (summary.csv) | 0 | - | exactly 0 in every seed | PASS |
| ACCT | TC(12) | runner parts: edge_fund + inventory_fund = final_pnl_fund per account; sums = 0 | 0 | - | every seed within the tolerance | PASS |
| MK4 | TC(20) | status, steps completed and expected-zero counters (maker_marketable, rejected_orders, rejected_cancels) | 0 | - | status running, all steps completed and all counters 0 in every seed | PASS |
| CONS-T | TC(20) | final_inventory and final_cash each sum to 0 over accounts (summary.csv) | 0 | - | exactly 0 in every seed | PASS |
| ACCT | TC(20) | runner parts: edge_fund + inventory_fund = final_pnl_fund per account; sums = 0 | 0 | - | every seed within the tolerance | PASS |
| LOOK | T | T seat 0: mean over seeds of sum s q (V_t+10 - V_t) over the maker's fills | -263.397 | [-1395.74, 888.798] @99.38% | CI (Bonferroni k = 8) contains 0 | PASS |
| LOOK | T | T seat 1: mean over seeds of sum s q (V_t+10 - V_t) over the maker's fills | -560.926 | [-1684.22, 586.928] @99.38% | CI (Bonferroni k = 8) contains 0 | PASS |
| LOOK | T | T seat 2: mean over seeds of sum s q (V_t+10 - V_t) over the maker's fills | -237.756 | [-1472.26, 1004.71] @99.38% | CI (Bonferroni k = 8) contains 0 | PASS |
| LOOK | T | T seat 3: mean over seeds of sum s q (V_t+10 - V_t) over the maker's fills | 161.26 | [-1019.88, 1365.57] @99.38% | CI (Bonferroni k = 8) contains 0 | PASS |
| LOOK | H | H seat 0: mean over seeds of sum s q (V_t+10 - V_t) over the maker's fills | -1374.39 | [-5119.1, 2286.68] @99.38% | CI (Bonferroni k = 8) contains 0 | PASS |
| LOOK | H | H seat 1: mean over seeds of sum s q (V_t+10 - V_t) over the maker's fills | -1049.2 | [-4504.75, 2298.48] @99.38% | CI (Bonferroni k = 8) contains 0 | PASS |
| LOOK | H | H seat 2: mean over seeds of sum s q (V_t+10 - V_t) over the maker's fills | -506.838 | [-1868.87, 854.194] @99.38% | CI (Bonferroni k = 8) contains 0 | PASS |
| LOOK | H | H seat 3: mean over seeds of sum s q (V_t+10 - V_t) over the maker's fills | -218.564 | [-554.933, 104.241] @99.38% | CI (Bonferroni k = 8) contains 0 | PASS |
| WC-FILLS | H | fills w=2: per seed fills(w=1) - fills(w=2), averaged over the four rotations | 8949.7 | [8915.6, 8982.72] @98.33% | CI (Bonferroni k = 3) strictly above 0 | PASS |
| WC-FILLS | H | fills w=4: per seed fills(w=1) - fills(w=4), averaged over the four rotations | 13225.4 | [13198.3, 13252.6] @98.33% | CI (Bonferroni k = 3) strictly above 0 | PASS |
| WC-FILLS | H | fills w=8: per seed fills(w=1) - fills(w=8), averaged over the four rotations | 13913.5 | [13882, 13944.4] @98.33% | CI (Bonferroni k = 3) strictly above 0 | PASS |
| WC-FILLS | H | shares w=2: per seed shares(w=1) - shares(w=2), averaged over the four rotations | 74627.2 | [74442.1, 74807.1] @98.33% | CI (Bonferroni k = 3) strictly above 0 | PASS |
| WC-FILLS | H | shares w=4: per seed shares(w=1) - shares(w=4), averaged over the four rotations | 101778 | [101462, 102090] @98.33% | CI (Bonferroni k = 3) strictly above 0 | PASS |
| WC-FILLS | H | shares w=8: per seed shares(w=1) - shares(w=8), averaged over the four rotations | 106130 | [105747, 106528] @98.33% | CI (Bonferroni k = 3) strictly above 0 | PASS |
| WC-MARKOUT | H | w=2: pooled m_0(w=1) - m_0(w=2), four rotations, all seeds | 6.25745 | [5.93062, 6.58913] @98.33% | CI (Bonferroni k = 3) strictly below 0 | FAIL |
| WC-MARKOUT | H | w=4: pooled m_0(w=1) - m_0(w=4), four rotations, all seeds | 13.3003 | [12.1893, 14.3893] @98.33% | CI (Bonferroni k = 3) strictly below 0 | FAIL |
| WC-MARKOUT | H | w=8: pooled m_0(w=1) - m_0(w=8), four rotations, all seeds | 9.2681 | [7.90133, 10.5926] @98.33% | CI (Bonferroni k = 3) strictly below 0 | FAIL |
| SEAT | T | seat 0: mean over seeds of the seat's share of the four makers' volume | 0.249686 | [0.248507, 0.250862] @98.75% | CI (Bonferroni k = 4) inside [0.24, 0.26] | PASS |
| SEAT | T | seat 1: mean over seeds of the seat's share of the four makers' volume | 0.250174 | [0.249, 0.251418] @98.75% | CI (Bonferroni k = 4) inside [0.24, 0.26] | PASS |
| SEAT | T | seat 2: mean over seeds of the seat's share of the four makers' volume | 0.250235 | [0.249073, 0.25148] @98.75% | CI (Bonferroni k = 4) inside [0.24, 0.26] | PASS |
| SEAT | T | seat 3: mean over seeds of the seat's share of the four makers' volume | 0.249905 | [0.248738, 0.251061] @98.75% | CI (Bonferroni k = 4) inside [0.24, 0.26] | PASS |
| TUNE-CONF | TC | w'=1: per seed E of the first maker seat in TC(w') minus in T (runner edge_fund) [half-width 4205.76] | -262974 | [-267324, -258912] @99.50% | CI (Bonferroni k = 10) not strictly above 0 | PASS |
| TUNE-CONF | TC | w'=2: per seed E of the first maker seat in TC(w') minus in T (runner edge_fund) [half-width 4193.65] | -178867 | [-183070, -174682] @99.50% | CI (Bonferroni k = 10) not strictly above 0 | PASS |
| TUNE-CONF | TC | w'=3: per seed E of the first maker seat in TC(w') minus in T (runner edge_fund) [half-width 3789.47] | -110905 | [-114777, -107199] @99.50% | CI (Bonferroni k = 10) not strictly above 0 | PASS |
| TUNE-CONF | TC | w'=4: per seed E of the first maker seat in TC(w') minus in T (runner edge_fund) [half-width 3440.9] | -62147.5 | [-65667.9, -58786.1] @99.50% | CI (Bonferroni k = 10) not strictly above 0 | PASS |
| TUNE-CONF | TC | w'=5: per seed E of the first maker seat in TC(w') minus in T (runner edge_fund) [half-width 3176.01] | -28514.9 | [-31793.9, -25441.9] @99.50% | CI (Bonferroni k = 10) not strictly above 0 | PASS |
| TUNE-CONF | TC | w'=6: per seed E of the first maker seat in TC(w') minus in T (runner edge_fund) [half-width 3096.91] | -6030.73 | [-9168.34, -2974.53] @99.50% | CI (Bonferroni k = 10) not strictly above 0 | PASS |
| TUNE-CONF | TC | w'=8: per seed E of the first maker seat in TC(w') minus in T (runner edge_fund) [half-width 2596.08] | 20476.5 | [17835, 23027.2] @99.50% | CI (Bonferroni k = 10) not strictly above 0 | FAIL |
| TUNE-CONF | TC | w'=10: per seed E of the first maker seat in TC(w') minus in T (runner edge_fund) [half-width 2290.65] | 28038.2 | [25625.3, 30206.6] @99.50% | CI (Bonferroni k = 10) not strictly above 0 | FAIL |
| TUNE-CONF | TC | w'=12: per seed E of the first maker seat in TC(w') minus in T (runner edge_fund) [half-width 2228.63] | 27816.7 | [25524.3, 29981.5] @99.50% | CI (Bonferroni k = 10) not strictly above 0 | FAIL |
| TUNE-CONF | TC | w'=20: per seed E of the first maker seat in TC(w') minus in T (runner edge_fund) [half-width 2472.6] | -48.1983 | [-2511.08, 2434.12] @99.50% | CI (Bonferroni k = 10) not strictly above 0 | PASS |
| OOS-G | TC | out-of-sample g(w*) = max over w' of mean (E in TC(w') - E in T), at least 0 [the not-rejected set is the tuning one (decisions.md); only the w* column is rerun; argmax w'=10] | 28038.2 | - | none (reported) | info |
| ANCHOR-T | T | mean over seeds of d = ln(mean \|ref - V\| steps 7,001-10,000 / 1,001-4,000) | -0.0097416 | [-0.0427368, 0.0235959] | upper end of the 95% CI of mean d <= +0.15 | PASS |
| ST1-T | T | mean over seeds of d = ln(mean spread B / mean spread A) | -0.00565943 | [-0.0197129, 0.00834525] | 95% CI of mean d inside [-0.05, +0.05] | PASS |
| ST2-T | T | mean over seeds of d = ln(mean depth B / mean depth A) | 0.00355584 | [-0.00514231, 0.0124565] | 95% CI of mean d inside [-0.05, +0.05] | PASS |
| ST3-T | T | share of steps with both sides present (pooled; worst seed in note) [worst seed 50305: 0.9982] | 0.999283 | - | pooled >= 0.99 and every seed >= 0.95 | PASS |
| CAPSHARE-T | T | each informed seat's share of steps at its cap (pooled over seeds) [shares by agent {1: 0.0, 2: 0.0, 3: 0.0}] | 0 | - | < 0.5 for every seat | PASS |
| REF-V | T | quiet vs F1*: mean over seeds of d = ln(mean \|ref - V\| in T / in F1*), steps 1,001-10,000 [0 seed(s) excluded; expected d >= 0] | -0.00573481 | [-0.00850042, -0.00306419] @95.00% | none (reported) | info |
| REF-V | T | quiet vs F1: mean over seeds of d = ln(mean \|ref - V\| in T / in F1), steps 1,001-10,000 [0 seed(s) excluded; expected d >= 0] | 0.0703609 | [0.0589079, 0.0818905] @95.00% | none (reported) | info |
| REF-V | T | stressed vs F1*: mean over seeds of d = ln(mean \|ref - V\| in T / in F1*), steps 1,001-10,000 [0 seed(s) excluded; expected d >= 0] | 0.0504947 | [0.0416367, 0.0591156] @95.00% | none (reported) | info |
| REF-V | T | stressed vs F1: mean over seeds of d = ln(mean \|ref - V\| in T / in F1), steps 1,001-10,000 [0 seed(s) excluded; expected d >= 0] | -0.294325 | [-0.318771, -0.270991] @95.00% | none (reported) | info |
| REF-V-LEVEL | T | T quiet: mean over seeds of mean \|ref - V\| in quiet steps 1,001-10,000 (ticks) [0 seed(s) without a quiet step excluded] | 7.13664 | [7.09684, 7.17596] @95.00% | none (reported) | info |
| REF-V-LEVEL | T | T stressed: mean over seeds of mean \|ref - V\| in stressed steps 1,001-10,000 (ticks) [0 seed(s) without a stressed step excluded] | 25.5494 | [25.0033, 26.1094] @95.00% | none (reported) | info |
| REF-V-LEVEL | F1 | F1 quiet: mean over seeds of mean \|ref - V\| in quiet steps 1,001-10,000 (ticks) [0 seed(s) without a quiet step excluded; Phase 3 DX-3 in F: 6.71 / 33.75 ticks] | 6.6791 | [6.58536, 6.77262] @95.00% | none (reported) | info |
| REF-V-LEVEL | F1 | F1 stressed: mean over seeds of mean \|ref - V\| in stressed steps 1,001-10,000 (ticks) [0 seed(s) without a stressed step excluded; Phase 3 DX-3 in F: 6.71 / 33.75 ticks] | 35.2126 | [33.7537, 36.7897] @95.00% | none (reported) | info |
| REF-V-LEVEL | F1* | F1* quiet: mean over seeds of mean \|ref - V\| in quiet steps 1,001-10,000 (ticks) [0 seed(s) without a quiet step excluded] | 7.17719 | [7.13955, 7.21472] @95.00% | none (reported) | info |
| REF-V-LEVEL | F1* | F1* stressed: mean over seeds of mean \|ref - V\| in stressed steps 1,001-10,000 (ticks) [0 seed(s) without a stressed step excluded] | 24.241 | [23.7669, 24.7188] @95.00% | none (reported) | info |
| INF-DRIFT | T | agent 1: mean over seeds of ln(mean \|q\| in B / mean \|q\| in A), informed seat in T [0 seed(s) excluded (zero mean in A, or in B)] | 0.737096 | [0.63247, 0.839805] @95.00% | none (reported) | info |
| INF-DRIFT | T | agent 2: mean over seeds of ln(mean \|q\| in B / mean \|q\| in A), informed seat in T [0 seed(s) excluded (zero mean in A, or in B)] | 0.703954 | [0.59832, 0.808896] @95.00% | none (reported) | info |
| INF-DRIFT | T | agent 3: mean over seeds of ln(mean \|q\| in B / mean \|q\| in A), informed seat in T [0 seed(s) excluded (zero mean in A, or in B)] | 0.545361 | [0.432391, 0.657449] @95.00% | none (reported) | info |
| MARKOUT | H | H seat 0: pooled markout per share at h = 1, 10, 50, 100 against V, and at h = 10 against the reference price; post-fill move per horizon [width 1; estimate and CI are m_0] | -3.69613 | [-3.81148, -3.58305] @95.00% | none (reported) | info |
| MK1 | H | H seat 0: mean terminal pnl_mid | -393090 | [-496121, -297499] @95.00% | none (reported) | info |
| MK2 | H | H seat 0: mean(pnl_mid_T) / mean(maker volume), ticks per share traded [bound met (a heuristic bound in a multi-maker field, ADR-009 s10)] | -3.6814 | [-4.64436, -2.78916] | upper end of 95% CI <= half_spread_ticks + 0.5 = 1.5 | info |
| MARKOUT | H | H seat 1: pooled markout per share at h = 1, 10, 50, 100 against V, and at h = 10 against the reference price; post-fill move per horizon [width 2; estimate and CI are m_0] | -9.9535 | [-10.3407, -9.57367] @95.00% | none (reported) | info |
| MK1 | H | H seat 1: mean terminal pnl_mid | -331706 | [-415326, -258094] @95.00% | none (reported) | info |
| MK2 | H | H seat 1: mean(pnl_mid_T) / mean(maker volume), ticks per share traded [bound met (a heuristic bound in a multi-maker field, ADR-009 s10)] | -10.3214 | [-12.9219, -8.04974] | upper end of 95% CI <= half_spread_ticks + 0.5 = 2.5 | info |
| MARKOUT | H | H seat 2: pooled markout per share at h = 1, 10, 50, 100 against V, and at h = 10 against the reference price; post-fill move per horizon [width 4; estimate and CI are m_0] | -16.9721 | [-17.9972, -15.9513] @95.00% | none (reported) | info |
| MK1 | H | H seat 2: mean terminal pnl_mid | -80973.7 | [-112091, -53525.4] @95.00% | none (reported) | info |
| MK2 | H | H seat 2: mean(pnl_mid_T) / mean(maker volume), ticks per share traded [bound met (a heuristic bound in a multi-maker field, ADR-009 s10)] | -16.2049 | [-22.3091, -10.7536] | upper end of 95% CI <= half_spread_ticks + 0.5 = 4.5 | info |
| MARKOUT | H | H seat 3: pooled markout per share at h = 1, 10, 50, 100 against V, and at h = 10 against the reference price; post-fill move per horizon [width 8; estimate and CI are m_0] | -13.0356 | [-14.2408, -11.8091] @95.00% | none (reported) | info |
| MK1 | H | H seat 3: mean terminal pnl_mid | -8827.34 | [-14271.1, -3513.69] @95.00% | none (reported) | info |
| MK2 | H | H seat 3: mean(pnl_mid_T) / mean(maker volume), ticks per share traded [bound met (a heuristic bound in a multi-maker field, ADR-009 s10)] | -13.8854 | [-22.2885, -5.56975] | upper end of 95% CI <= half_spread_ticks + 0.5 = 8.5 | info |
| MARKOUT | T | T seat 0: pooled markout per share at h = 1, 10, 50, 100 against V, and at h = 10 against the reference price; post-fill move per horizon [width 16; estimate and CI are m_0] | -0.300249 | [-0.668569, 0.0732531] @95.00% | none (reported) | info |
| MK1 | T | T seat 0: mean terminal pnl_mid | -4570.1 | [-22377, 10711.4] @95.00% | none (reported) | info |
| MK2 | T | T seat 0: mean(pnl_mid_T) / mean(maker volume), ticks per share traded [bound met (a heuristic bound in a multi-maker field, ADR-009 s10)] | -0.833366 | [-4.04771, 1.95521] | upper end of 95% CI <= half_spread_ticks + 0.5 = 16.5 | info |
| MARKOUT | T | T seat 1: pooled markout per share at h = 1, 10, 50, 100 against V, and at h = 10 against the reference price; post-fill move per horizon [width 16; estimate and CI are m_0] | -0.459867 | [-0.861423, -0.0502151] @95.00% | none (reported) | info |
| MK1 | T | T seat 1: mean terminal pnl_mid | -3694.01 | [-19857.4, 11253.6] @95.00% | none (reported) | info |
| MK2 | T | T seat 1: mean(pnl_mid_T) / mean(maker volume), ticks per share traded [bound met (a heuristic bound in a multi-maker field, ADR-009 s10)] | -0.672616 | [-3.62066, 2.04953] | upper end of 95% CI <= half_spread_ticks + 0.5 = 16.5 | info |
| MARKOUT | T | T seat 2: pooled markout per share at h = 1, 10, 50, 100 against V, and at h = 10 against the reference price; post-fill move per horizon [width 16; estimate and CI are m_0] | -0.428298 | [-0.830971, -0.024373] @95.00% | none (reported) | info |
| MK1 | T | T seat 2: mean terminal pnl_mid | 5104.95 | [-10784.3, 19232.3] @95.00% | none (reported) | info |
| MK2 | T | T seat 2: mean(pnl_mid_T) / mean(maker volume), ticks per share traded [bound met (a heuristic bound in a multi-maker field, ADR-009 s10)] | 0.929119 | [-1.95503, 3.50974] | upper end of 95% CI <= half_spread_ticks + 0.5 = 16.5 | info |
| MARKOUT | T | T seat 3: pooled markout per share at h = 1, 10, 50, 100 against V, and at h = 10 against the reference price; post-fill move per horizon [width 16; estimate and CI are m_0] | -0.372866 | [-0.774166, 0.0332534] @95.00% | none (reported) | info |
| MK1 | T | T seat 3: mean terminal pnl_mid | -1271.47 | [-16137.6, 12425] @95.00% | none (reported) | info |
| MK2 | T | T seat 3: mean(pnl_mid_T) / mean(maker volume), ticks per share traded [bound met (a heuristic bound in a multi-maker field, ADR-009 s10)] | -0.231821 | [-2.93405, 2.27748] | upper end of 95% CI <= half_spread_ticks + 0.5 = 16.5 | info |
| DECOMP | H | w=1: per share s (V_t - p) = s (c_t - p) + s (V_t - c_t), pooled over the four rotations (c_t = reference at the end of step t - 1) [estimate is the total; spread, adverse and total in detail] | -3.69582 | [-3.81079, -3.58281] @95.00% | none (reported) | info |
| DECOMP | H | w=2: per share s (V_t - p) = s (c_t - p) + s (V_t - c_t), pooled over the four rotations (c_t = reference at the end of step t - 1) [estimate is the total; spread, adverse and total in detail] | -9.95327 | [-10.3361, -9.57601] @95.00% | none (reported) | info |
| DECOMP | H | w=4: per share s (V_t - p) = s (c_t - p) + s (V_t - c_t), pooled over the four rotations (c_t = reference at the end of step t - 1) [estimate is the total; spread, adverse and total in detail] | -16.9962 | [-17.9907, -15.9998] @95.00% | none (reported) | info |
| DECOMP | H | w=8: per share s (V_t - p) = s (c_t - p) + s (V_t - c_t), pooled over the four rotations (c_t = reference at the end of step t - 1) [estimate is the total; spread, adverse and total in detail] | -12.9639 | [-14.1435, -11.759] @95.00% | none (reported) | info |
| MARKET-T | T | spread: mean over seeds of the mean spread per step in T (ticks, both sides present) | 10.9936 | [10.9353, 11.054] @95.00% | none (reported) | info |
| MARKET-T | T | depth: mean over seeds of the mean depth per step in T (bid + ask) | 205.853 | [205.121, 206.559] @95.00% | none (reported) | info |
| MARKET-T | T | trades: mean over seeds of trades per step in T | 2.5462 | [2.53689, 2.55585] @95.00% | none (reported) | info |
| SEAT-EDGE | T | seat 0: pooled runner edge_fund per share traded, by seat | -0.300249 | [-0.668569, 0.0732531] @95.00% | none (reported) | info |
| SEAT-EDGE | T | seat 1: pooled runner edge_fund per share traded, by seat | -0.459867 | [-0.861423, -0.0502151] @95.00% | none (reported) | info |
| SEAT-EDGE | T | seat 2: pooled runner edge_fund per share traded, by seat | -0.428298 | [-0.830971, -0.024373] @95.00% | none (reported) | info |
| SEAT-EDGE | T | seat 3: pooled runner edge_fund per share traded, by seat | -0.372866 | [-0.774166, 0.0332534] @95.00% | none (reported) | info |
| H-POSITION | H | r0 seat 0: mean fills per seed by maker position (rotation of H) [width 1; mean shares 106778; edge per share -3.69613] | 14030 | - | none (reported) | info |
| H-POSITION | H | r0 seat 1: mean fills per seed by maker position (rotation of H) [width 2; mean shares 32137.7; edge per share -9.9535] | 5075.5 | - | none (reported) | info |
| H-POSITION | H | r0 seat 2: mean fills per seed by maker position (rotation of H) [width 4; mean shares 4996.88; edge per share -16.9721] | 802.025 | - | none (reported) | info |
| H-POSITION | H | r0 seat 3: mean fills per seed by maker position (rotation of H) [width 8; mean shares 635.73; edge per share -13.0356] | 113.13 | - | none (reported) | info |
| H-POSITION | H-r1 | r1 seat 0: mean fills per seed by maker position (rotation of H) [width 2; mean shares 32135.3; edge per share -9.95721] | 5076.46 | - | none (reported) | info |
| H-POSITION | H-r1 | r1 seat 1: mean fills per seed by maker position (rotation of H) [width 4; mean shares 4990.26; edge per share -16.9824] | 801.495 | - | none (reported) | info |
| H-POSITION | H-r1 | r1 seat 2: mean fills per seed by maker position (rotation of H) [width 8; mean shares 640.2; edge per share -12.9254] | 113.68 | - | none (reported) | info |
| H-POSITION | H-r1 | r1 seat 3: mean fills per seed by maker position (rotation of H) [width 1; mean shares 106770; edge per share -3.69544] | 14027.4 | - | none (reported) | info |
| H-POSITION | H-r2 | r2 seat 0: mean fills per seed by maker position (rotation of H) [width 4; mean shares 4976.35; edge per share -16.9946] | 799.66 | - | none (reported) | info |
| H-POSITION | H-r2 | r2 seat 1: mean fills per seed by maker position (rotation of H) [width 8; mean shares 638.27; edge per share -12.9366] | 113.235 | - | none (reported) | info |
| H-POSITION | H-r2 | r2 seat 2: mean fills per seed by maker position (rotation of H) [width 1; mean shares 106752; edge per share -3.68806] | 14024.2 | - | none (reported) | info |
| H-POSITION | H-r2 | r2 seat 3: mean fills per seed by maker position (rotation of H) [width 2; mean shares 32129.6; edge per share -9.94295] | 5076.32 | - | none (reported) | info |
| H-POSITION | H-r3 | r3 seat 0: mean fills per seed by maker position (rotation of H) [width 8; mean shares 634.045; edge per share -12.9585] | 112.875 | - | none (reported) | info |
| H-POSITION | H-r3 | r3 seat 1: mean fills per seed by maker position (rotation of H) [width 1; mean shares 106770; edge per share -3.70367] | 14025.3 | - | none (reported) | info |
| H-POSITION | H-r3 | r3 seat 2: mean fills per seed by maker position (rotation of H) [width 2; mean shares 32158.4; edge per share -9.95942] | 5079.91 | - | none (reported) | info |
| H-POSITION | H-r3 | r3 seat 3: mean fills per seed by maker position (rotation of H) [width 4; mean shares 4993.28; edge per share -17.0355] | 802.08 | - | none (reported) | info |

### MARKOUT H H seat 0

| h | estimate | CI | kept | dropped |
|---|---|---|---|---|
| 1 | -3.69713 | [-3.81383, -3.5834] | 2805756 | 252 |
| 10 | -3.7087 | [-3.8349, -3.58572] | 2803108 | 2900 |
| 50 | -3.71014 | [-3.88152, -3.54259] | 2791133 | 14875 |
| 100 | -3.62414 | [-3.84135, -3.40984] | 2776411 | 29597 |
| ref10 | -0.677333 | [-0.704534, -0.650719] | 2803108 | 2900 |

### MARKOUT H H seat 1

| h | estimate | CI | kept | dropped |
|---|---|---|---|---|
| 1 | -9.96127 | [-10.3528, -9.57838] | 1014999 | 101 |
| 10 | -9.98803 | [-10.4063, -9.57753] | 1013725 | 1375 |
| 50 | -10.0283 | [-10.565, -9.5002] | 1008166 | 6934 |
| 100 | -9.83802 | [-10.4931, -9.18827] | 1001204 | 13896 |
| ref10 | -2.38733 | [-2.47638, -2.29931] | 1013725 | 1375 |

### MARKOUT H H seat 2

| h | estimate | CI | kept | dropped |
|---|---|---|---|---|
| 1 | -16.9852 | [-18.0147, -15.9555] | 160390 | 15 |
| 10 | -17.099 | [-18.2015, -15.9916] | 160015 | 390 |
| 50 | -17.2756 | [-18.734, -15.8398] | 158537 | 1868 |
| 100 | -17.0302 | [-18.8347, -15.2772] | 156767 | 3638 |
| ref10 | -4.54221 | [-4.78403, -4.29626] | 160015 | 390 |

### MARKOUT H H seat 3

| h | estimate | CI | kept | dropped |
|---|---|---|---|---|
| 1 | -13.0783 | [-14.3105, -11.8345] | 22626 | 0 |
| 10 | -13.3925 | [-14.8261, -11.9509] | 22552 | 74 |
| 50 | -13.7657 | [-15.6709, -11.8957] | 22264 | 362 |
| 100 | -13.636 | [-16.0926, -11.2662] | 21960 | 666 |
| ref10 | -2.80476 | [-3.15879, -2.45063] | 22552 | 74 |

### MARKOUT T T seat 0

| h | estimate | CI | kept | dropped |
|---|---|---|---|---|
| 1 | -0.322525 | [-0.699667, 0.0627295] | 176624 | 17 |
| 10 | -0.343116 | [-0.777872, 0.0949822] | 176330 | 311 |
| 50 | -0.16283 | [-0.756678, 0.453714] | 175151 | 1490 |
| 100 | -0.224071 | [-0.987234, 0.537864] | 173768 | 2873 |
| ref10 | 4.88576 | [4.71891, 5.05332] | 176330 | 311 |

### MARKOUT T T seat 1

| h | estimate | CI | kept | dropped |
|---|---|---|---|---|
| 1 | -0.478563 | [-0.887969, -0.0619842] | 176871 | 19 |
| 10 | -0.558603 | [-1.02636, -0.0804093] | 176627 | 263 |
| 50 | -0.476711 | [-1.12947, 0.195889] | 175446 | 1444 |
| 100 | -0.525358 | [-1.37496, 0.300624] | 174109 | 2781 |
| ref10 | 4.82824 | [4.65095, 5.00418] | 176627 | 263 |

### MARKOUT T T seat 2

| h | estimate | CI | kept | dropped |
|---|---|---|---|---|
| 1 | -0.457682 | [-0.870299, -0.0462455] | 176911 | 23 |
| 10 | -0.471404 | [-0.943268, 0.00272736] | 176671 | 263 |
| 50 | -0.457713 | [-1.09914, 0.211206] | 175463 | 1471 |
| 100 | -0.533953 | [-1.34954, 0.276226] | 174048 | 2886 |
| ref10 | 4.85355 | [4.67262, 5.03386] | 176671 | 263 |

### MARKOUT T T seat 3

| h | estimate | CI | kept | dropped |
|---|---|---|---|---|
| 1 | -0.389299 | [-0.797578, 0.0233723] | 176482 | 22 |
| 10 | -0.342036 | [-0.810911, 0.126077] | 176240 | 264 |
| 50 | -0.403238 | [-1.05911, 0.263086] | 175042 | 1462 |
| 100 | -0.351803 | [-1.176, 0.469079] | 173637 | 2867 |
| ref10 | 4.88299 | [4.70252, 5.06102] | 176240 | 264 |

- config T: 200 seeds (50300..50499)
- config T config_hash: 65acb9acbc16a694
- config T git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config H: 200 seeds (50300..50499)
- config H config_hash: 5e1500758e6eeeb9
- config H git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config H-r1: 200 seeds (50300..50499)
- config H-r1 config_hash: 4f9cea67fe662f6f
- config H-r1 git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config H-r2: 200 seeds (50300..50499)
- config H-r2 config_hash: 37d9b0639c3dec41
- config H-r2 git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config H-r3: 200 seeds (50300..50499)
- config H-r3 config_hash: 05b91723d4d0047b
- config H-r3 git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config F1: 200 seeds (50300..50499)
- config F1 config_hash: 816fc9c7a98ae7df
- config F1 git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config F1*: 200 seeds (50300..50499)
- config F1* config_hash: 93a3493688934c64
- config F1* git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config TC(1): 200 seeds (50300..50499)
- config TC(1) config_hash: 5562dbc407664a28
- config TC(1) git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config TC(2): 200 seeds (50300..50499)
- config TC(2) config_hash: 0a71616c42b5de4f
- config TC(2) git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config TC(3): 200 seeds (50300..50499)
- config TC(3) config_hash: 3a1d76b5fd6c8062
- config TC(3) git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config TC(4): 200 seeds (50300..50499)
- config TC(4) config_hash: 9be73bbcc31a1a49
- config TC(4) git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config TC(5): 200 seeds (50300..50499)
- config TC(5) config_hash: 7b7c9a4f0a302014
- config TC(5) git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config TC(6): 200 seeds (50300..50499)
- config TC(6) config_hash: 774ca1c4d116dd3b
- config TC(6) git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config TC(8): 200 seeds (50300..50499)
- config TC(8) config_hash: 234a40e0a00d7b15
- config TC(8) git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config TC(10): 200 seeds (50300..50499)
- config TC(10) config_hash: 244d9613af5306e2
- config TC(10) git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config TC(12): 200 seeds (50300..50499)
- config TC(12) config_hash: 3f92fb21b94cd0a8
- config TC(12) git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45
- config TC(20): 200 seeds (50300..50499)
- config TC(20) config_hash: 92c8f015049f718b
- config TC(20) git_commit: b3a5d95731a378ceff1dafe61ea620b5c44e8a45

**GATE: FAIL**

