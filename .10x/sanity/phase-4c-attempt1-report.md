# Phase 4c evaluation

- seeds: [51200, 51399]
- git_commits: ['8a7e0534e0572fc9033770eae189ab08bfea26c9']
- thresholds_sha256: fe2e46578f73cc1be9dc96fea9a54a9f15c997850805f54143fe95cbbbd80ff8
- thresholds_fnv1a64: ce624d5b63ea8160
- delta: 5000.0
- delta_note: delta = 5,000 was confirmed by the user on 2026-12-23, before any pilot or learning run
- config_hashes: {'ff': '7ca7438b112d60dd', 'n4': '61ce61a2c648785c', 'n2': '3bfb012c2e2a64a8', 'n1': 'fd18eecf8f931559'}
- learn_hashes: {'ff': '91e7e3355dfe2ff6', 'n4': '2b3422dffc116836', 'n2': '908a0841db74ed22', 'n1': 'aa7676b7eff70a63'}
- estimator: pnl_fund
- s_by_population: {'ff': 282196.4119825292, 'n4': 178777.82355361435, 'n2': 134321.17772765877, 'n1': 218809.7984820021}
- final_json_fnv1a64: {'ff': '3938d15abf3647dc', 'n4': '051e60ee13a24f8d', 'n2': '701361ecda627385', 'n1': '8af4c57931470020'}
- episodes_jsonl_fnv1a64: {'ff': '83dd296305ac3327', 'n4': '3f5578a752ece014', 'n2': '2ccf65f925694808', 'n1': 'd2b2e2b6e0f50e74'}
- analysis_commit: d79cb892902e09d0bad3c7065d67a2e38f5e98ee
- head_commit: 11a1b2930c7f4904542d906e698e7fe6bbd74a1e
- episodes_requested: 40000
- release: None
- void: False
- held_for_advisor: []
- verdict: PASS
- claim: an approximate CCE of the 12-strategy game at tolerance delta, conditional on one learning run; it is not a Nash equilibrium and says nothing about strategies outside the grid
- The field is not an equilibrium (carry-forward i).
- The dealer's a is a market-wide average over all aggressor volume, not conditioned on the depth it quotes at (carry-forward iii).
- Every run is 10,000 steps (carry-forward v).
- The no-rival fallback is exercised; its share is in the DEALERS rows (carry-forward vii).

| check | config | unit / statistic | estimate | CI | threshold | result |
|---|---|---|---|---|---|---|
| LEARNING | ff | halts, reproduce failures, diverged runs, integrity counts and CONS-T over every learning run | 0 | - | all 0 | PASS |
| LEARNING | n4 | halts, reproduce failures, diverged runs, integrity counts and CONS-T over every learning run | 0 | - | all 0 | PASS |
| LEARNING | n2 | halts, reproduce failures, diverged runs, integrity counts and CONS-T over every learning run | 0 | - | all 0 | PASS |
| LEARNING | n1 | halts, reproduce failures, diverged runs, integrity counts and CONS-T over every learning run | 0 | - | all 0 | PASS |
| DEVIATIONS | ff frozen | halted, reproduce, integrity counts, CONS-T, diverged runs and missing lines | 0 | - | every seed | PASS |
| DEVIATIONS | n4 frozen | halted, reproduce, integrity counts, CONS-T, diverged runs and missing lines | 0 | - | every seed | PASS |
| DEVIATIONS | n2 frozen | halted, reproduce, integrity counts, CONS-T, diverged runs and missing lines | 0 | - | every seed | PASS |
| DEVIATIONS | n1 frozen | halted, reproduce, integrity counts, CONS-T, diverged runs and missing lines | 0 | - | every seed | PASS |
| DEVIATIONS | n4 joint | halted, reproduce, integrity counts, CONS-T, diverged runs and missing lines | 0 | - | every seed | PASS |
| DEVIATIONS | n2 joint | halted, reproduce, integrity counts, CONS-T, diverged runs and missing lines | 0 | - | every seed | PASS |
| TIE | ff evaluate | evaluate's edge_fund and final_pnl_fund against the frozen deviations at the played strategy | 0 | - | every seed | PASS |
| OUTPUT | ff evaluate | seeds missing or unreadable | 0 | - | every seed | PASS |
| MK4 | ff evaluate | status running, all steps completed, expected-zero counters | 0 | - | every seed | PASS |
| CONS | ff evaluate | inventories and cash sum to 0 at every step | 0 | - | every seed | PASS |
| CONS-T | ff evaluate | final inventories and cash each sum to 0 (summary.csv) | 0 | - | every seed | PASS |
| BOOK | ff evaluate | steps with best_bid >= best_ask when both exist | 0 | - | every seed | PASS |
| CAP | ff evaluate | informed \|inventory\| above inventory_cap | 0 | - | every seed | PASS |
| INF-PX | ff evaluate | informed trades outside s +/- exit | 0 | - | every seed | PASS |
| PAR | ff evaluate | parent identity and schedule | 0 | - | every seed | PASS |
| ACCT | ff evaluate | accounting identities | 0 | - | every seed | PASS |
| DL-POST | ff evaluate | trades whose incoming account is a dealer | 0 | - | every seed | PASS |
| DL-FLOOR | ff evaluate | floor_violations and builder_violations of every dealer | 0 | - | every seed | PASS |
| DL-EST | ff evaluate | estimators_consistent of every dealer | 0 | - | every seed | PASS |
| DIVERGED | ff evaluate | runs with \|reference - fundamental\| above 1,000 ticks or not finite, a builder violation or an inconsistent estimator, and agreement with the recorded diverged_runs | 0 | - | every seed | PASS |
| TIE | n4 evaluate | evaluate's edge_fund and final_pnl_fund against the frozen deviations at the played strategy | 0 | - | every seed | PASS |
| OUTPUT | n4 evaluate | seeds missing or unreadable | 0 | - | every seed | PASS |
| MK4 | n4 evaluate | status running, all steps completed, expected-zero counters | 0 | - | every seed | PASS |
| CONS | n4 evaluate | inventories and cash sum to 0 at every step | 0 | - | every seed | PASS |
| CONS-T | n4 evaluate | final inventories and cash each sum to 0 (summary.csv) | 0 | - | every seed | PASS |
| BOOK | n4 evaluate | steps with best_bid >= best_ask when both exist | 0 | - | every seed | PASS |
| CAP | n4 evaluate | informed \|inventory\| above inventory_cap | 0 | - | every seed | PASS |
| INF-PX | n4 evaluate | informed trades outside s +/- exit | 0 | - | every seed | PASS |
| PAR | n4 evaluate | parent identity and schedule | 0 | - | every seed | PASS |
| ACCT | n4 evaluate | accounting identities | 0 | - | every seed | PASS |
| DL-POST | n4 evaluate | trades whose incoming account is a dealer | 0 | - | every seed | PASS |
| DL-FLOOR | n4 evaluate | floor_violations and builder_violations of every dealer | 0 | - | every seed | PASS |
| DL-EST | n4 evaluate | estimators_consistent of every dealer | 0 | - | every seed | PASS |
| DIVERGED | n4 evaluate | runs with \|reference - fundamental\| above 1,000 ticks or not finite, a builder violation or an inconsistent estimator, and agreement with the recorded diverged_runs | 0 | - | every seed | PASS |
| TIE | n2 evaluate | evaluate's edge_fund and final_pnl_fund against the frozen deviations at the played strategy | 0 | - | every seed | PASS |
| OUTPUT | n2 evaluate | seeds missing or unreadable | 0 | - | every seed | PASS |
| MK4 | n2 evaluate | status running, all steps completed, expected-zero counters | 0 | - | every seed | PASS |
| CONS | n2 evaluate | inventories and cash sum to 0 at every step | 0 | - | every seed | PASS |
| CONS-T | n2 evaluate | final inventories and cash each sum to 0 (summary.csv) | 0 | - | every seed | PASS |
| BOOK | n2 evaluate | steps with best_bid >= best_ask when both exist | 0 | - | every seed | PASS |
| CAP | n2 evaluate | informed \|inventory\| above inventory_cap | 0 | - | every seed | PASS |
| INF-PX | n2 evaluate | informed trades outside s +/- exit | 0 | - | every seed | PASS |
| PAR | n2 evaluate | parent identity and schedule | 0 | - | every seed | PASS |
| ACCT | n2 evaluate | accounting identities | 0 | - | every seed | PASS |
| DL-POST | n2 evaluate | trades whose incoming account is a dealer | 0 | - | every seed | PASS |
| DL-FLOOR | n2 evaluate | floor_violations and builder_violations of every dealer | 0 | - | every seed | PASS |
| DL-EST | n2 evaluate | estimators_consistent of every dealer | 0 | - | every seed | PASS |
| DIVERGED | n2 evaluate | runs with \|reference - fundamental\| above 1,000 ticks or not finite, a builder violation or an inconsistent estimator, and agreement with the recorded diverged_runs | 0 | - | every seed | PASS |
| TIE | n1 evaluate | evaluate's edge_fund and final_pnl_fund against the frozen deviations at the played strategy | 0 | - | every seed | PASS |
| OUTPUT | n1 evaluate | seeds missing or unreadable | 0 | - | every seed | PASS |
| MK4 | n1 evaluate | status running, all steps completed, expected-zero counters | 0 | - | every seed | PASS |
| CONS | n1 evaluate | inventories and cash sum to 0 at every step | 0 | - | every seed | PASS |
| CONS-T | n1 evaluate | final inventories and cash each sum to 0 (summary.csv) | 0 | - | every seed | PASS |
| BOOK | n1 evaluate | steps with best_bid >= best_ask when both exist | 0 | - | every seed | PASS |
| CAP | n1 evaluate | informed \|inventory\| above inventory_cap | 0 | - | every seed | PASS |
| INF-PX | n1 evaluate | informed trades outside s +/- exit | 0 | - | every seed | PASS |
| PAR | n1 evaluate | parent identity and schedule | 0 | - | every seed | PASS |
| ACCT | n1 evaluate | accounting identities | 0 | - | every seed | PASS |
| DL-POST | n1 evaluate | trades whose incoming account is a dealer | 0 | - | every seed | PASS |
| DL-FLOOR | n1 evaluate | floor_violations and builder_violations of every dealer | 0 | - | every seed | PASS |
| DL-EST | n1 evaluate | estimators_consistent of every dealer | 0 | - | every seed | PASS |
| DIVERGED | n1 evaluate | runs with \|reference - fundamental\| above 1,000 ticks or not finite, a builder violation or an inconsistent estimator, and agreement with the recorded diverged_runs | 0 | - | every seed | PASS |
| LOOK | ff | ticks x shares: mean over seeds of sum s q (V_t+10 - V_t) over the learner seats' fills | 972.161 | [-326.476, 2284.54] @98.75% | CI (Bonferroni k = 4) contains 0 | PASS |
| LOOK | n4 | ticks x shares: mean over seeds of sum s q (V_t+10 - V_t) over the learner seats' fills | 1172.09 | [-1017.6, 3304.19] @98.75% | CI (Bonferroni k = 4) contains 0 | PASS |
| LOOK | n2 | ticks x shares: mean over seeds of sum s q (V_t+10 - V_t) over the learner seats' fills | 1072.51 | [-635.92, 2748.45] @98.75% | CI (Bonferroni k = 4) contains 0 | PASS |
| LOOK | n1 | ticks x shares: mean over seeds of sum s q (V_t+10 - V_t) over the learner seats' fills | 613.265 | [-673.568, 1858.13] @98.75% | CI (Bonferroni k = 4) contains 0 | PASS |
| TOO-GOOD | - | (a) fixed-field learner's mean edge above 130000; (b) a pooled V-based adverse part s (V_t - c_t) per share at or above 0 [not triggered] | 102555 | - | advisor review if triggered | info |
| FF-BR | ff | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [supports; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (76.6451, 0.000744675, 15040.8)] | 76.6451 | - | every upper bound (t and bootstrap) <= delta = 5000 | PASS |
| CCE-4 | n4 | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [supports; concentrated play (seat, k, 1 - p_k, B, bound): (4, 9, 0.00035, 178778, 125.144), (5, 11, 0.000225, 178778, 80.45), (6, 10, 0.0004, 178778, 143.022), (7, 11, 0.000775, 178778, 277.106); without the concentrated-play rule: inconclusive; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (125.144, -, 8247.51), 5 (80.45, 0.0319258, 8217.89), 6 (143.022, 0.0253172, 7895.39), 7 (277.106, 0.116667, 8194.57)] | 277.106 | - | every upper bound (t and bootstrap) <= delta = 5000 | PASS |
| CCE-2 | n2 | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [supports; concentrated play (seat, k, 1 - p_k, B, bound): (4, 11, 2.5e-05, 134321, 6.71606), (5, 5, 0.00015, 134321, 40.2964); without the concentrated-play rule: inconclusive; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (6.71606, 0.000186541, 9249.94), 5 (40.2964, 0.000922561, 11960.1)] | 40.2964 | - | every upper bound (t and bootstrap) <= delta = 5000 | PASS |
| HS-4 | n4 | gamma: Goodman-Kruskal gamma of inventory against posted price, mean over eligible seeds; estimate and bound are the larger of the two sides [bid: 200 eligible seeds, 0 with C + D = 0; ask: 200 eligible seeds, 0 with C + D = 0] | -0.644704 | <= -0.642468 (one-sided @98.75%) | both one-sided upper bounds < 0 | PASS |
| CHECK3 | ff eta_b | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [supports; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (1339.77, 0.0148473, 11183.7); reported only] | 1339.77 | - | every upper bound (t and bootstrap) <= delta = 5000 | info |
| CHECK3 | ff unselected | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [supports; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (459.352, 0.00447913, 14880.8); reported only] | 459.352 | - | every upper bound (t and bootstrap) <= delta = 5000 | info |
| CHECK3 | n4 | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [supports; some deviation's lower bound is above 0; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (1.10602, -, 8247.51), 5 (0.808582, 0.000320969, 8217.89), 6 (1.10261, 0.000195211, 7895.39), 7 (2.04363, 0.000861041, 8194.57); reported only; product-of-marginals diagnostic, not in the family] | 2.04363 | - | every upper bound (t and bootstrap) <= delta = 5000 | info |
| CHECK3 | n4 eta_b | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [inconclusive; some deviation's lower bound is above 0; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (6192.32, -, 11136.8), 5 (1.09739, 0.00215305, 12086.5), 6 (104.654, 0.0302122, 11650.5), 7 (3.15009, 0.00882176, 12065.2); reported only; product-of-marginals diagnostic, not in the family] | 6192.32 | - | every upper bound (t and bootstrap) <= delta = 5000 | info |
| CHECK3 | n4 unselected | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [supports; some deviation's lower bound is above 0; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (1.24322, -, 8755.34), 5 (0.794512, 0.000324294, 8236.92), 6 (107.227, 0.0197176, 7851.96), 7 (2.15963, 0.000935204, 8419.74); reported only; product-of-marginals diagnostic, not in the family] | 107.227 | - | every upper bound (t and bootstrap) <= delta = 5000 | info |
| CHECK3 | n2 | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [supports; some deviation's lower bound is above 0; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (0.507396, 1.40933e-05, 9249.94), 5 (0.860628, 1.97039e-05, 11960.1); reported only; product-of-marginals diagnostic, not in the family] | 0.860628 | - | every upper bound (t and bootstrap) <= delta = 5000 | info |
| CHECK3 | n2 eta_b | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [supports; some deviation's lower bound is above 0; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (0.775436, 2.31903e-05, 13685.1), 5 (3484.92, 0.109663, 9942.92); reported only; product-of-marginals diagnostic, not in the family] | 3484.92 | - | every upper bound (t and bootstrap) <= delta = 5000 | info |
| CHECK3 | n2 unselected | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [supports; some deviation's lower bound is above 0; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (0.510709, 1.41755e-05, 9292.28), 5 (0.921504, 2.10107e-05, 12121.2); reported only; product-of-marginals diagnostic, not in the family] | 0.921504 | - | every upper bound (t and bootstrap) <= delta = 5000 | info |
| CHECK3 | n1 | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [supports; some deviation's lower bound is above 0; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (565.015, 0.00710225, 17870.4); reported only; product-of-marginals diagnostic, not in the family] | 565.015 | - | every upper bound (t and bootstrap) <= delta = 5000 | info |
| CHECK3 | n1 eta_b | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [against; some deviation's lower bound is above 0; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (13834.5, 0.220426, 23686.7); reported only; product-of-marginals diagnostic, not in the family] | 13834.5 | - | every upper bound (t and bootstrap) <= delta = 5000 | info |
| CHECK3 | n1 unselected | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [supports; some deviation's lower bound is above 0; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (445.382, 0.00559581, 17901.2); reported only; product-of-marginals diagnostic, not in the family] | 445.382 | - | every upper bound (t and bootstrap) <= delta = 5000 | info |
| CHECK3B | n4 eta_b | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [inconclusive; some deviation's lower bound is above 0; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (-, -, 11136.8), 5 (-, -, 12086.5), 6 (-, -, 11650.5), 7 (-, -, 12065.2); reported only] | - | - | every upper bound (t and bootstrap) <= delta = 5000 | info |
| CHECK3B | n4 unselected | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [inconclusive; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (-, -, 8755.34), 5 (-, -, 8236.92), 6 (-, -, 7851.96), 7 (-, -, 8419.74); reported only] | - | - | every upper bound (t and bootstrap) <= delta = 5000 | info |
| CHECK3B | n2 eta_b | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [inconclusive; some deviation's lower bound is above 0; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (-, -, 13685.1), 5 (-, -, 9942.92); reported only] | - | - | every upper bound (t and bootstrap) <= delta = 5000 | info |
| CHECK3B | n2 unselected | u: max over (seat, k) of the t upper bounds of mean d_k = u(k) - baseline, floor 0 [inconclusive; by seat (epsilon_upper, ratio to the mean payoff, D): 4 (-, -, 9292.28), 5 (-, -, 12121.2); reported only] | - | - | every upper bound (t and bootstrap) <= delta = 5000 | info |
| CHECK4 | n2 | gamma: Goodman-Kruskal gamma of inventory against posted price, mean over eligible seeds; estimate and bound are the larger of the two sides [bid: 200 eligible seeds, 0 with C + D = 0; ask: 200 eligible seeds, 0 with C + D = 0] | -0.295713 | <= -0.292339 (one-sided @98.75%) | both one-sided upper bounds < 0 | info |
| RANK-SHARE | n4 | share: rank-share form of check 4 (detail) [longest dealer holds the best ask: 0.5298 against 1/n 0.2500; shortest dealer holds the best bid: 0.5281 against 1/n 0.2500] | - | - | none (reported) | info |
| RANK-SHARE | n2 | share: rank-share form of check 4 (detail) [longest dealer holds the best ask: 0.6153 against 1/n 0.5000; shortest dealer holds the best bid: 0.6155 against 1/n 0.5000] | - | - | none (reported) | info |
| CHECK5-SPREAD | n1 | ticks: dealers' mean quoted spread (ask - bid over two-sided dealer-steps), mean over seeds | 12.8223 | [12.7129, 12.9335] @95.00% | none (reported) | info |
| CHECK5-M0 | n1 | ticks per share: net profit per share m_0 = s (V_t - p) on the dealers' fills, ratio of sums per seed, mean over seeds | 2.28339 | [2.25032, 2.31624] @95.00% | none (reported) | info |
| CHECK5-SPREAD | n2 | ticks: dealers' mean quoted spread (ask - bid over two-sided dealer-steps), mean over seeds | 10.0864 | [9.9606, 10.2126] @95.00% | none (reported) | info |
| CHECK5-M0 | n2 | ticks per share: net profit per share m_0 = s (V_t - p) on the dealers' fills, ratio of sums per seed, mean over seeds | 1.12165 | [1.09555, 1.14821] @95.00% | none (reported) | info |
| CHECK5-SPREAD | n4 | ticks: dealers' mean quoted spread (ask - bid over two-sided dealer-steps), mean over seeds | 8.06545 | [7.99169, 8.1404] @95.00% | none (reported) | info |
| CHECK5-M0 | n4 | ticks per share: net profit per share m_0 = s (V_t - p) on the dealers' fills, ratio of sums per seed, mean over seeds | 0.05522 | [0.0380614, 0.0730949] @95.00% | none (reported) | info |
| CHECK5-SPREAD-DIFF | n1 to n2 | ticks: per seed n2 minus n1, mean over seeds with both values [descriptive: falls (unadjusted 95% interval)] | -2.73599 | [-2.78983, -2.68204] @95.00% | none (reported) | info |
| CHECK5-M0-DIFF | n1 to n2 | ticks per share: per seed n2 minus n1, mean over seeds with both values [descriptive: falls (unadjusted 95% interval)] | -1.16174 | [-1.19879, -1.1244] @95.00% | none (reported) | info |
| CHECK5-SPREAD-DIFF | n2 to n4 | ticks: per seed n4 minus n2, mean over seeds with both values [descriptive: falls (unadjusted 95% interval)] | -2.02091 | [-2.08268, -1.95958] @95.00% | none (reported) | info |
| CHECK5-M0-DIFF | n2 to n4 | ticks per share: per seed n4 minus n2, mean over seeds with both values [descriptive: falls (unadjusted 95% interval)] | -1.06643 | [-1.09334, -1.04047] @95.00% | none (reported) | info |
| CHECK6 | n4 | ticks per share: m_0 against the competitive benchmark 0.5 tick (spread above 2a + 1) [at or below it; not gated; bias stated in advance (coarse f grid): the only non-zero floor is f = 1, at the dealer's a, so weight on f = 1 widens quotes because the grid is coarse; join and behind are price-matching rules; strategies cannot condition on rivals' history, so 'collusion' means a supra-competitive outcome only] | 0.05522 | [0.0380614, 0.0730949] @95.00% | none (reported) | info |
| CHECK6-SPREAD | n4 | ticks: dealers' mean quoted spread minus (2 a + 1), a the V-based adverse part per share of the dealers' window fills [endogenous: adverse selection per share rises with depth] | 3.71943 | [3.68427, 3.75539] @95.00% | none (reported) | info |
| GRID-MASS | ff | share: mass of each frozen mix on f = 1, join and behind [seat 4: f=1 1.000, join 0.998, behind 0.002] | - | - | none (reported) | info |
| INVENTORY-FUND | ff | ticks x shares: learners' summed inventory_fund per seed, mean over seeds (about 0 with no leak) | 370.944 | [-314.243, 1052.38] @95.00% | none (reported) | info |
| DEALERS | ff | share: dealers' mean fallback_share over seeds; mean raw a in detail | 0.000242 | - | none (reported) | info |
| MAX-GAP | ff | ticks: largest \|reference_price - fundamental\| over every step of every seed [largest 181.074 ticks over 200 seeds] | 181.074 | - | none (reported) | info |
| ANCHOR | ff | mean over seeds of d = ln(mean \|ref - V\| steps 7,001-10,000 / 1,001-4,000) | -0.0110464 | [-0.046721, 0.0232166] | upper end of the 95% CI of mean d <= +0.15 | PASS |
| CAPSHARE | ff | each informed seat's share of steps at its cap (pooled over seeds) [shares by agent {1: 0.0, 2: 0.0, 3: 0.0}] | 0 | - | < 0.5 for every seat | PASS |
| ST3 | ff | share of steps with both sides present (pooled; worst seed in note) [worst seed 51255: 0.9989] | 0.999615 | - | pooled >= 0.99 and every seed >= 0.95 | PASS |
| GRID-MASS | n4 | share: mass of each frozen mix on f = 1, join and behind [seat 4: f=1 1.000, join 0.000, behind 1.000; seat 5: f=1 1.000, join 0.000, behind 1.000; seat 6: f=1 0.000, join 0.000, behind 1.000; seat 7: f=1 0.999, join 0.000, behind 1.000] | - | - | none (reported) | info |
| INVENTORY-FUND | n4 | ticks x shares: learners' summed inventory_fund per seed, mean over seeds (about 0 with no leak) | 35.6239 | [-1271.03, 1324.82] @95.00% | none (reported) | info |
| DEALERS | n4 | share: dealers' mean fallback_share over seeds; mean raw a in detail | 0.00023875 | - | none (reported) | info |
| MAX-GAP | n4 | ticks: largest \|reference_price - fundamental\| over every step of every seed [largest 141.154 ticks over 200 seeds] | 141.154 | - | none (reported) | info |
| ANCHOR | n4 | mean over seeds of d = ln(mean \|ref - V\| steps 7,001-10,000 / 1,001-4,000) | -0.00883352 | [-0.0449799, 0.0257545] | upper end of the 95% CI of mean d <= +0.15 | PASS |
| CAPSHARE | n4 | each informed seat's share of steps at its cap (pooled over seeds) [shares by agent {1: 0.0, 2: 0.0, 3: 0.0}] | 0 | - | < 0.5 for every seat | PASS |
| ST3 | n4 | share of steps with both sides present (pooled; worst seed in note) [worst seed 51301: 0.9982] | 0.999402 | - | pooled >= 0.99 and every seed >= 0.95 | PASS |
| GRID-MASS | n2 | share: mass of each frozen mix on f = 1, join and behind [seat 4: f=1 1.000, join 0.000, behind 1.000; seat 5: f=1 1.000, join 1.000, behind 0.000] | - | - | none (reported) | info |
| INVENTORY-FUND | n2 | ticks x shares: learners' summed inventory_fund per seed, mean over seeds (about 0 with no leak) | -205.801 | [-1240.95, 814.645] @95.00% | none (reported) | info |
| DEALERS | n2 | share: dealers' mean fallback_share over seeds; mean raw a in detail | 0.005429 | - | none (reported) | info |
| MAX-GAP | n2 | ticks: largest \|reference_price - fundamental\| over every step of every seed [largest 191.298 ticks over 200 seeds] | 191.298 | - | none (reported) | info |
| ANCHOR | n2 | mean over seeds of d = ln(mean \|ref - V\| steps 7,001-10,000 / 1,001-4,000) | -0.00626857 | [-0.0422723, 0.0287752] | upper end of the 95% CI of mean d <= +0.15 | PASS |
| CAPSHARE | n2 | each informed seat's share of steps at its cap (pooled over seeds) [shares by agent {1: 0.0, 2: 0.0, 3: 0.0}] | 0 | - | < 0.5 for every seat | PASS |
| ST3 | n2 | share of steps with both sides present (pooled; worst seed in note) [worst seed 51295: 0.9916] | 0.995494 | - | pooled >= 0.99 and every seed >= 0.95 | PASS |
| GRID-MASS | n1 | share: mass of each frozen mix on f = 1, join and behind [seat 4: f=1 1.000, join 0.000, behind 1.000] | - | - | none (reported) | info |
| INVENTORY-FUND | n1 | ticks x shares: learners' summed inventory_fund per seed, mean over seeds (about 0 with no leak) | -37.644 | [-1274.35, 1228.51] @95.00% | none (reported) | info |
| DEALERS | n1 | share: dealers' mean fallback_share over seeds; mean raw a in detail | 0.0755815 | - | none (reported) | info |
| MAX-GAP | n1 | ticks: largest \|reference_price - fundamental\| over every step of every seed [largest 250.111 ticks over 200 seeds] | 250.111 | - | none (reported) | info |
| ANCHOR | n1 | mean over seeds of d = ln(mean \|ref - V\| steps 7,001-10,000 / 1,001-4,000) | -0.00863382 | [-0.0460537, 0.0277119] | upper end of the 95% CI of mean d <= +0.15 | PASS |
| CAPSHARE | n1 | each informed seat's share of steps at its cap (pooled over seeds) [shares by agent {1: 0.0, 2: 0.0, 3: 0.0}] | 0 | - | < 0.5 for every seat | PASS |
| ST3 | n1 | share of steps with both sides present (pooled; worst seed in note) [worst seed 51249: 0.9694] | 0.980973 | - | pooled >= 0.99 and every seed >= 0.95 | FAIL (not gated) |
