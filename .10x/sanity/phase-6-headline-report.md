# Phase 6 headline test (n = 39700 seeds)

In cell A (fixed field, frequent regime), the frozen adaptive maker earned more than the best fixed width on the grid, by 72222.2 [69934.8, 74622.9]; mean per run: adaptive 103209, fixed 30987
In cell B (fixed field, selective regime), the frozen adaptive maker earned more than the best fixed width on the grid, by 46650.7 [45182.7, 48149]; mean per run: adaptive 53378.5, fixed 6727.86
In cell C (learned field, frequent regime), the frozen adaptive maker earned less than the best fixed width on the grid (64, close to not quoting), by 9079.89 [8955.56, 9202.17]; mean per run: adaptive -4640.04, fixed 4439.85
In cell D (learned field, selective regime), the frozen adaptive maker earned less than the best fixed width on the grid (64, close to not quoting), by 1646.47 [1571.07, 1720.86]; mean per run: adaptive 1103.83, fixed 2750.29; this market failed its spread check on 200 seeds and passed one approved repeat on 1,000 fresh seeds

fixed field: the adaptive maker earned more than the fixed width in both markets.
learned field: the adaptive maker earned less than the fixed width in both markets.

## Headline: pnl_fund, adaptive minus fixed, paired by seed

| cell | fixed width | 95% | 98.75% | without diverged seeds (95%; 98.75%) | notes |
|---|---|---|---|---|---|
| A | 14 | 72222.2 [70427.4, 74068.7] | 72222.2 [69934.8, 74622.9] | 72222.2 [70427.4, 74068.7]; 72222.2 [69934.8, 74622.9] | diverged runs: adaptive 0, fixed 0 |
| B | 19 | 46650.7 [45509.8, 47806.5] | 46650.7 [45182.7, 48149] | 46650.7 [45509.8, 47806.5]; 46650.7 [45182.7, 48149] | diverged runs: adaptive 0, fixed 0 |
| C | 64 | -9079.89 [-9176.71, -8981.73] | -9079.89 [-9202.17, -8955.56] | -9079.89 [-9176.71, -8981.73]; -9079.89 [-9202.17, -8955.56] | diverged runs: adaptive 0, fixed 0; the fixed width is at the edge of the grid; the fixed width is close to not quoting |
| D | 64 | -1646.47 [-1704.55, -1588.66] | -1646.47 [-1720.86, -1571.07] | -1646.47 [-1704.55, -1588.66]; -1646.47 [-1720.86, -1571.07] | diverged runs: adaptive 0, fixed 0; the fixed width is at the edge of the grid; the fixed width is close to not quoting |

## Also reported

These rows are descriptive, not findings.

| cell | metric (95%) | adaptive | fixed | adaptive minus fixed |
|---|---|---|---|---|
| A | E | 103232 [103094, 103367] | 29347.7 [29122.8, 29572.1] | 73884.7 [73574.3, 74194.8] |
| A | pnl_fund | 103209 [103080, 103337] | 30987 [29148.8, 32764.5] | 72222.2 [70427.4, 74068.7] |
| A | max_drawdown | 3511.3 [3496.7, 3525.75] | 180077 [178286, 181880] | -176566 [-178365, -174780] |
| A | mean_sq_inventory | 199.779 [199.697, 199.862] | 237420 [234349, 240564] | -237221 [-240364, -234149] |
| A | volume_share | 0.86009 [0.859767, 0.860418] | 0.628812 [0.628678, 0.62895] | 0.231278 [0.231033, 0.231527] |
| A | sharpe | 7.81902 [7.76343, 7.87511] | 0.169232 [0.156865, 0.181837] | 7.64979 [7.59366, 7.7071] |
| B | E | 53375.1 [53289.6, 53459.8] | 6090.01 [5940.08, 6240.37] | 47285.1 [47086.9, 47479.1] |
| B | pnl_fund | 53378.5 [53300.1, 53456.5] | 6727.86 [5582.45, 7867.37] | 46650.7 [45509.8, 47806.5] |
| B | max_drawdown | 3680.09 [3665.43, 3694.75] | 116308 [115168, 117471] | -112628 [-113788, -111492] |
| B | mean_sq_inventory | 171.111 [170.998, 171.222] | 94808.9 [93552.7, 96123.8] | -94637.8 [-95952.7, -93381.6] |
| B | volume_share | 0.870852 [0.870541, 0.871172] | 0.558617 [0.558474, 0.558762] | 0.312235 [0.311954, 0.312523] |
| B | sharpe | 6.63721 [6.58855, 6.68524] | 0.0578733 [0.0474346, 0.0686933] | 6.57934 [6.52975, 6.62877] |
| C | E | -4615.01 [-4680.96, -4548.6] | 4407.44 [4389.65, 4425.4] | -9022.45 [-9094.16, -8949.78] |
| C | pnl_fund | -4640.04 [-4701.38, -4578.23] | 4439.85 [4369.56, 4509.72] | -9079.89 [-9176.71, -8981.73] |
| C | max_drawdown | 9632.96 [9581.85, 9682.99] | 6400.64 [6345.13, 6457.78] | 3232.33 [3167.49, 3296.25] |
| C | mean_sq_inventory | 134.598 [134.514, 134.681] | 366.653 [361.908, 371.54] | -232.055 [-236.952, -227.311] |
| C | volume_share | 0.210297 [0.210259, 0.210336] | 0.000966096 [0.000962366, 0.000969792] | 0.209331 [0.209292, 0.209371] |
| C | sharpe | -0.734676 [-0.743964, -0.725535] | 0.616022 [0.602152, 0.630063] | -1.3507 [-1.36696, -1.33411] |
| D | E | 1092.56 [1063.8, 1122.31] | 2705.68 [2691.07, 2719.95] | -1613.12 [-1643.35, -1581.76] |
| D | pnl_fund | 1103.83 [1081.67, 1126.39] | 2750.29 [2694.36, 2806.21] | -1646.47 [-1704.55, -1588.66] |
| D | max_drawdown | 2895.07 [2884.71, 2905.55] | 5265.53 [5219.08, 5312.11] | -2370.46 [-2416.92, -2323.72] |
| D | mean_sq_inventory | 30.3416 [30.2953, 30.392] | 238.444 [235.228, 241.703] | -208.103 [-211.37, -204.9] |
| D | volume_share | 0.271995 [0.271943, 0.272049] | 0.00132309 [0.00131671, 0.00132929] | 0.270672 [0.270619, 0.270725] |
| D | sharpe | 0.478827 [0.468908, 0.489056] | 0.47925 [0.466905, 0.491971] | -0.000422362 [-0.0161184, 0.0153398] |

## Descriptive arms (outside the four-cell family)

| cell | metric (95%) | adaptive | fixed | adaptive minus fixed |
|---|---|---|---|---|
| A, fixed at 10 | E | 103232 [103094, 103367] | 27513.2 [27278.7, 27743.6] | 75719.2 [75398.1, 76041.8] |
| A, fixed at 10 | pnl_fund | 103209 [103080, 103337] | 29169 [27292, 30998.1] | 74040.3 [72207.8, 75947.2] |
| A, fixed at 10 | max_drawdown | 3511.3 [3496.7, 3525.75] | 186080 [184279, 187946] | -182569 [-184429, -180773] |
| A, fixed at 10 | mean_sq_inventory | 199.779 [199.697, 199.862] | 249762 [246658, 252913] | -249563 [-252713, -246458] |
| A, fixed at 10 | volume_share | 0.86009 [0.859767, 0.860418] | 0.779933 [0.779755, 0.780117] | 0.0801571 [0.079974, 0.0803431] |
| A, fixed at 10 | sharpe | 7.81902 [7.76343, 7.87511] | 0.156148 [0.144031, 0.168281] | 7.66287 [7.60671, 7.71968] |
| B, fixed at 16 | E | 53375.1 [53289.6, 53459.8] | 1358.55 [1193.96, 1524.83] | 52016.5 [51804.4, 52224.8] |
| B, fixed at 16 | pnl_fund | 53378.5 [53300.1, 53456.5] | 2190.04 [928.809, 3413.82] | 51188.5 [49959.7, 52457.7] |
| B, fixed at 16 | max_drawdown | 3680.09 [3665.43, 3694.75] | 128202 [126973, 129466] | -124522 [-125781, -123295] |
| B, fixed at 16 | mean_sq_inventory | 171.111 [170.998, 171.222] | 112892 [111397, 114427] | -112721 [-114256, -111226] |
| B, fixed at 16 | volume_share | 0.870852 [0.870541, 0.871172] | 0.682633 [0.682464, 0.682802] | 0.188219 [0.187956, 0.18849] |
| B, fixed at 16 | sharpe | 6.63721 [6.58855, 6.68524] | 0.0173589 [0.00724774, 0.0274189] | 6.61985 [6.57014, 6.66902] |

Diverged runs: A_w10 0, B_w16 0

## Stated with every result

- The intervals are conditional on one learning run per population.
- The baseline was selected on E and the learner trained on pnl_fund.
- The two regimes share learning episode seeds.
- The frequent dealer's parameters were measured with a focal maker at 10.
- The frequent regime's lag-20 trader loses money.
- u equals pnl_fund because eta = 0.
- The selective regime was selected as the lighter one on informed shares; informed trading in it costs the other accounts more in total, not less (ADR-012). The rename from 'light' came after the fixed-maker tuning matrix was read, and before any 4c payoff, mix or regret was. Two regimes show no trend in informed intensity.
- Learned field: the seats draw independently from their average mixes, so the field is a product of marginals, which 4c's CCE-4 does not certify even if it passes.
- If CCE-4 does not read 'supports', or passes without discriminating, or for D the reported selective check does not, the field is 'co-trained dealers, not shown to be near an equilibrium'. This tool does not read 4c's verdict.
- The fixed-spread maker is outside the 12-strategy grid: a win for it in C or D is a profitable deviation outside the grid and does not contradict a CCE pass.
- The other three dealers learned against a dealer in seat 4 and do not adapt to the fixed-spread maker: the learned-field cells measure a one-seat replacement.
- Only seat 4 is compared, fixed before any mix was read; the result is about that seat's mix.
- Seat 4 is not typical of its field: it was the worst of the four seats in 4c's evaluation and the best of the four in the selective equilibrium check.
- The number of seeds is set by cell A, so C and D resolve far smaller gaps: an interval that excludes 0 there does not mean that the gap is large.

- seeds: 1000000..1039699 (39700)
- git_commit: 33a822944cbc38351e969740353af2ce302b5093
- plan_sha256: 84efdaa08c34210554adcc9a89cbc5ea49824b60c20ade54a972908d660a3d4b
- arms_sha256: 11603393536924bd4591ad371fc4a5b125ec2608f5d1f1607bb90ee5a8add481
