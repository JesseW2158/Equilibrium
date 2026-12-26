# Phase 6: the sensitivity grid (volatility by entry threshold)

Descriptive and out of regime: no gate, no test seed. Seat 4 is the frequent market's FF learner as its most-played strategy (join, s = 1, f = 1; 99.8% of its average mix), not the full mix, or the fixed-spread maker at 14, the frequent market's tuned width. Seats 5 to 7 are fixed-spread makers at 16. The grid says nothing about the learned field. Nothing is refitted.

- No claim about which maker is best in a cell. Neither side nor the field at 16 is tuned there, so a cell shows how a fitted pair carries over.
- Neither side is refitted, but the two are not equally rigid. The dealer's skew uses a volatility all but fixed at its prior, so off multiplier 1 it is wrong by design. Its profit floor does adapt during the run, because the adverse-selection estimate is updated from its own market's trades. The fixed maker's width never changes. A difference off multiplier 1 may therefore reflect that adaptation, and the grid does not separate the two.
- The two axes are not independent. The multiplier also changes informed activity, because thresholds, noise offsets and the institutional limit stay in ticks. A higher threshold means fewer trades. It is not less costly informed trading (ADR-012).
- A cell labelled 'not anchored' or 'often one-sided' is shown with its numbers, but is not used in any sentence about the grid as a whole.
- No multiplicity correction and no pass or fail. The cells share seeds, so their errors are correlated. With 12 uncorrected 95% intervals, about 0.6 would exclude 0 by chance if no cell had a difference.
- A trend across cells is described only as what the 12 intervals show. No test of a trend is planned.
- Cell (1, 3) repeats headline cell A on other seeds. It is the grid's reference point, not a second test of the headline. Cell (1, 12) is the selective market with the frequent market's makers. It is not headline cell B: there the field is at 20 and both sides are refitted.

95% percentile bootstrap intervals over seeds. E, pnl_fund and mean squared inventory cover the whole run; the other market statistics use steps 1,001-10,000.

| cell (vol, entry) | seeds | adaptive earns | E, adaptive minus fixed | E adaptive | E fixed | pnl_fund, adaptive minus fixed | pnl_fund adaptive | pnl_fund fixed | label | diverged (adaptive / fixed) |
|---|---|---|---|---|---|---|---|---|---|---|
| (0.5, 3) | 200 | more | 12894.9 [11823.5, 13975.2] | 50779.4 [49573.6, 51952.7] | 37884.5 [37038.1, 38719.2] | 24523.5 [14717, 35662.1] | 50767.5 [49572.4, 51940] | 26244 [14999.9, 35982.5] | - | 0 / 0 |
| (0.5, 6) | 200 | more | 11409.5 [10317.9, 12511.3] | 35609.6 [34601, 36605.5] | 24200.1 [23508.4, 24872.7] | 22754.1 [13289.8, 33787] | 35672.7 [34674.3, 36643.4] | 12918.6 [2022.16, 22383] | - | 0 / 0 |
| (0.5, 9) | 200 | more | 12040.1 [10995, 13081.6] | 28535.8 [27716.7, 29344] | 16495.7 [15819.3, 17156.6] | 22615.1 [14216.3, 32265.1] | 28672.1 [27874.3, 29444.3] | 6056.97 [-3480.99, 14479.9] | - | 0 / 0 |
| (0.5, 12) | 200 | more | 13065.4 [12044.2, 14098.3] | 24379.8 [23648.1, 25099.9] | 11314.4 [10602.4, 12009.9] | 20984 [13575.4, 29300.3] | 24493.4 [23758.7, 25187.1] | 3509.36 [-4765.73, 10892.8] | - | 0 / 0 |
| (1, 3) | 200 | more | 75602.1 [71406.1, 79707.1] | 104381 [102451, 106341] | 28778.7 [25947.9, 31667.4] | 103081 [69647.5, 140718] | 104104 [102253, 105963] | 1022.91 [-36179.8, 34127.2] | - | 0 / 0 |
| (1, 6) | 200 | more | 71788.3 [67476.9, 76018.9] | 74680.4 [72903.6, 76483.9] | 2892.12 [-81.1737, 5929.17] | 107430 [73887.4, 146543] | 74083.6 [72386.4, 75781.2] | -33346.4 [-72111.2, -98.8205] | - | 0 / 0 |
| (1, 9) | 200 | more | 71522.7 [67126, 75760] | 59252.1 [57672.3, 60873.3] | -12270.6 [-15454, -8996.42] | 105977 [74309.9, 142910] | 58759.3 [57309.5, 60198.3] | -47218.2 [-83974.9, -15868.1] | - | 0 / 0 |
| (1, 12) | 200 | more | 71028.3 [66714.5, 75230.9] | 49606.8 [48151.4, 51071.8] | -21421.5 [-24677, -18064.4] | 100941 [70985.4, 136137] | 49433.4 [48115.6, 50768.6] | -51507.4 [-86550.8, -21908.6] | - | 0 / 0 |
| (2, 3) | 200 | more | 320659 [302514, 338908] | 178605 [176408, 180798] | -142054 [-160316, -123909] | 434643 [312504, 575359] | 178881 [176861, 180925] | -255762 [-396376, -133371] | - | 0 / 0 |
| (2, 6) | 200 | more | 322807 [304379, 341100] | 133698 [131538, 135804] | -189109 [-207282, -170893] | 406925 [291842, 538836] | 133526 [131501, 135582] | -273399 [-405489, -158122] | - | 0 / 0 |
| (2, 9) | 200 | more | 320779 [302434, 339291] | 103550 [101580, 105515] | -217229 [-235476, -198995] | 407431 [293124, 541357] | 103493 [101571, 105477] | -303938 [-437912, -189251] | - | 0 / 0 |
| (2, 12) | 200 | more | 320070 [301717, 338386] | 84157.2 [82287.8, 85992.8] | -235912 [-254030, -217627] | 418392 [299759, 557565] | 83756.9 [81898, 85626.2] | -334635 [-473836, -215635] | - | 0 / 0 |

| cell (vol, entry) | arm | mean sq inventory of seat 4 | informed shares per seed | ratio to (1, 3) | spread | mean abs(ref - V) | ANCHOR d | CAPSHARE (worst seat) | ST3 (pooled) |
|---|---|---|---|---|---|---|---|---|---|
| (0.5, 3) | adaptive | 203.155 | 44689.2 | 0.636116 | 5.73944 | 4.53465 | -0.00226166 [-0.0273212, 0.0232319] PASS | 0 PASS | 0.999852 PASS |
| (0.5, 3) | fixed | 98461.2 | 36978.2 | 0.624853 | 8.38016 | 5.74783 | 0.00650557 [-0.014499, 0.0275808] PASS | 0 PASS | 0.999712 PASS |
| (0.5, 6) | adaptive | 202.413 | 31740.1 | 0.451796 | 4.94225 | 5.65184 | 0.00141591 [-0.0187691, 0.0217785] PASS | 0 PASS | 0.999887 PASS |
| (0.5, 6) | fixed | 83235 | 27609.4 | 0.466541 | 7.53654 | 6.7909 | 0.0107163 [-0.00759485, 0.0290954] PASS | 0 PASS | 0.999778 PASS |
| (0.5, 9) | adaptive | 201.237 | 24603.8 | 0.350216 | 4.53852 | 7.00469 | -0.00202081 [-0.0189181, 0.0150981] PASS | 0 PASS | 0.999901 PASS |
| (0.5, 9) | fixed | 66976.5 | 22070.9 | 0.372953 | 7.04932 | 8.04053 | 0.00537064 [-0.0119457, 0.0232539] PASS | 0 PASS | 0.999809 PASS |
| (0.5, 12) | adaptive | 201.095 | 20200.3 | 0.287536 | 4.28862 | 8.46742 | 0.00482761 [-0.0111432, 0.0217061] PASS | 0 PASS | 0.999913 PASS |
| (0.5, 12) | fixed | 57508.4 | 18597.8 | 0.314263 | 6.75421 | 9.42696 | 0.0107639 [-0.00631322, 0.0281199] PASS | 0 PASS | 0.999826 PASS |
| (1, 3) | adaptive | 199.281 | 70253.3 | 1 | 8.1929 | 7.31814 | -0.00315198 [-0.0362266, 0.0307883] PASS | 0 PASS | 0.999582 PASS |
| (1, 3) | fixed | 290628 | 59178.9 | 1 | 10.6837 | 8.59109 | -0.0022607 [-0.0342473, 0.0304461] PASS | 0 PASS | 0.999342 PASS |
| (1, 6) | adaptive | 209.156 | 51080.7 | 0.727094 | 6.87318 | 8.07694 | -0.00256279 [-0.0322485, 0.0280449] PASS | 0 PASS | 0.999678 PASS |
| (1, 6) | fixed | 257911 | 45594.2 | 0.770447 | 9.36545 | 9.31519 | 0.000135486 [-0.0285999, 0.0294932] PASS | 0 PASS | 0.999448 PASS |
| (1, 9) | adaptive | 206.14 | 40430.2 | 0.575492 | 6.16107 | 9.12696 | 0.00106661 [-0.0253015, 0.028053] PASS | 0 PASS | 0.999726 PASS |
| (1, 9) | fixed | 230840 | 37237 | 0.629227 | 8.58551 | 10.3237 | 0.00554733 [-0.0203073, 0.0316681] PASS | 0 PASS | 0.999533 PASS |
| (1, 12) | adaptive | 203.078 | 33921 | 0.482839 | 5.71874 | 10.3473 | 0.00391742 [-0.0196306, 0.0279704] PASS | 0 PASS | 0.999753 PASS |
| (1, 12) | fixed | 209866 | 31554.5 | 0.533204 | 8.06128 | 11.4554 | 0.00418724 [-0.0194871, 0.0279758] PASS | 0 PASS | 0.999582 PASS |
| (2, 3) | adaptive | 208.177 | 105861 | 1.50685 | 12.0741 | 14.0873 | -0.00755734 [-0.053281, 0.0395786] PASS | 0 PASS | 0.998908 PASS |
| (2, 3) | fixed | 1.02285e+06 | 94696.6 | 1.60017 | 14.1253 | 15.8712 | -0.00132252 [-0.0490735, 0.0485358] PASS | 0 PASS | 0.998304 PASS |
| (2, 6) | adaptive | 210.067 | 85598.2 | 1.21842 | 10.5668 | 14.6116 | -0.00489811 [-0.048508, 0.0404489] PASS | 0 PASS | 0.9991 PASS |
| (2, 6) | fixed | 898878 | 78349.8 | 1.32395 | 12.6323 | 16.3638 | 0.000337887 [-0.0454096, 0.047988] PASS | 0 PASS | 0.998601 PASS |
| (2, 9) | adaptive | 212.062 | 69757.7 | 0.992946 | 9.44477 | 15.3197 | -0.00277866 [-0.0438143, 0.0397885] PASS | 0 PASS | 0.999234 PASS |
| (2, 9) | fixed | 853067 | 65863.6 | 1.11296 | 11.4579 | 17.0585 | -7.7086e-05 [-0.0436215, 0.0446921] PASS | 0 PASS | 0.998781 PASS |
| (2, 12) | adaptive | 210.616 | 58440.7 | 0.831858 | 8.64601 | 16.1951 | -0.00285941 [-0.0414492, 0.0370089] PASS | 0 PASS | 0.999306 PASS |
| (2, 12) | fixed | 824453 | 56660.5 | 0.957444 | 10.5828 | 17.9026 | 7.52085e-05 [-0.0410651, 0.0424078] PASS | 0 PASS | 0.998892 PASS |

- diverged seeds: none
- seeds: 3900..4099 (200)
- git_commit: 19d4d6cd892c43231cab7b323e845bfbcb362527
- config_hash: adaptive_m0.5_e3 43254ecefc2b520c, adaptive_m0.5_e6 210e234b0e198b4f, adaptive_m0.5_e9 ec83fbbd451368f6, adaptive_m0.5_e12 112b461e214636a2, adaptive_m1_e3 7ca7438b112d60dd, adaptive_m1_e6 6ae518be3fa53092, adaptive_m1_e9 06b25ffcf134a403, adaptive_m1_e12 00ac57368ea58c79, adaptive_m2_e3 c4c554145c2ea8c6, adaptive_m2_e6 58ebe770bbbc6af9, adaptive_m2_e9 c53024fa10e86bbc, adaptive_m2_e12 a1fcb91877cce090, fixed_m0.5_e3 0b2966b816e12eb7, fixed_m0.5_e6 2043e4dcbc364ccc, fixed_m0.5_e9 2365e11a460f34ad, fixed_m0.5_e12 0e2dbcef576be629, fixed_m1_e3 7e61639f9f6f5dde, fixed_m1_e6 e97c9701f26695f9, fixed_m1_e9 b40b86c37d6062b0, fixed_m1_e12 88e55fa7ace2d37a, fixed_m2_e3 e614d316a0b3db5d, fixed_m2_e6 80b28ad37fd22dfa, fixed_m2_e9 aafb51a3239a57c7, fixed_m2_e12 fa0a94910fe7759b
