# Phase 5: stylized facts

Seeds 51200..51399, steps 1001 to 10000, base price at the end of step 1000. Each cell: the pooled value, its 95% bootstrap interval over seeds (10000 resamples, seed 20261113), the word for that interval and the seeds that contribute. A re-read of seeds already used: it feeds no gate and no parameter. Descriptive, with no multiplicity correction. Expected, stated in advance: TR-STEP below 0 (bid-ask bounce).

A difference says that the price has more or less of the property than V. It does not identify a cause: lag behind V, the half-tick grid, noise in the mid and steps with an empty side all enter it.

## Headline: N4

Input: `C:\Users\jesse\GitHub\Equilibrium\data\sim_results\phase4c_attempt1\eval_N4`

A confound in the rows that pool seeds. Each seed draws its own strategy profile, so the price's variance can differ between seeds. Pooling alone then puts K and VC above 0, at every lag, with nothing inside any run. The own-mean and own-variance rows remove this. A within-regime row is called clustering, or fat tails, inside a run only if its own-seed version is also above 0 and larger than V's. The unconditional K and VC rows have no such check, so there the price can exceed V for this reason alone.

| Statistic | Price | V | Price - V |
|---|---|---|---|
| K-1 | 48.75 [25.55, 88.7], above 0 (200 seeds) | 14.11 [13.67, 14.55], above 0 (200 seeds) | 34.64 [11.47, 74.56], larger than V's (200 seeds) |
| K-1 (V rounded) | 48.75 [25.55, 88.7], above 0 (200 seeds) | 14.01 [13.59, 14.45], above 0 (200 seeds) | 34.74 [11.57, 74.67], larger than V's (200 seeds) |
| K-10 | 20.82 [19.34, 22.58], above 0 (200 seeds) | 13.59 [13.01, 14.22], above 0 (200 seeds) | 7.227 [5.823, 8.917], larger than V's (200 seeds) |
| K-100 | 9.983 [9.186, 10.82], above 0 (200 seeds) | 9.734 [8.78, 10.75], above 0 (200 seeds) | 0.2491 [-0.3447, 0.8102], not distinguished from V's (200 seeds) |
| K-1 minus K-10 | 27.93 [5.231, 66.65], above 0 (200 seeds) | 0.5115 [0.03984, 0.9622], above 0 (200 seeds) | 27.41 [4.664, 66.09], larger than V's (200 seeds) |
| K-10 minus K-100 | 10.84 [9.251, 12.69], above 0 (200 seeds) | 3.86 [2.818, 4.948], above 0 (200 seeds) | 6.978 [5.321, 9.029], larger than V's (200 seeds) |
| VC-1 | 0.1613 [0.09109, 0.2888], above 0 (200 seeds) | 0.2882 [0.2834, 0.293], above 0 (200 seeds) | -0.1269 [-0.1976, 0.001832], not distinguished from V's (200 seeds) |
| VC-10 | 0.07598 [0.05829, 0.1132], above 0 (200 seeds) | 0.2631 [0.2589, 0.2673], above 0 (200 seeds) | -0.1871 [-0.2055, -0.1495], smaller than V's (200 seeds) |
| VC-50 | 0.02873 [0.01652, 0.05183], above 0 (200 seeds) | 0.1718 [0.1667, 0.1767], above 0 (200 seeds) | -0.1431 [-0.1561, -0.1193], smaller than V's (200 seeds) |
| VC-100 | 0.01739 [0.01042, 0.03096], above 0 (200 seeds) | 0.1011 [0.09412, 0.1079], above 0 (200 seeds) | -0.08371 [-0.09288, -0.06922], smaller than V's (200 seeds) |
| W-K-1-quiet | 18.73 [9.91, 30.07], above 0 (200 seeds) | -0.0007152 [-0.007767, 0.006339], not distinguished from 0 (200 seeds) | 18.73 [9.909, 30.07], larger than V's (200 seeds) |
| W-K-1-stressed | 16.78 [6.442, 34.44], above 0 (200 seeds) | 0.004844 [-0.02069, 0.03026], not distinguished from 0 (200 seeds) | 16.77 [6.432, 34.45], larger than V's (200 seeds) |
| W-VC-1-quiet | 0.1803 [0.1535, 0.2143], above 0 (200 seeds) | -2.864e-06 [-0.001358, 0.001363], not distinguished from 0 (200 seeds) | 0.1804 [0.1535, 0.2144], larger than V's (200 seeds) |
| W-VC-1-stressed | 0.1173 [0.05951, 0.2631], above 0 (200 seeds) | -0.001791 [-0.007542, 0.004028], not distinguished from 0 (200 seeds) | 0.1191 [0.06074, 0.2654], larger than V's (200 seeds) |
| W-VC-10-quiet | 0.07442 [0.04346, 0.1088], above 0 (200 seeds) | -0.0002955 [-0.001791, 0.001208], not distinguished from 0 (200 seeds) | 0.07472 [0.04341, 0.1095], larger than V's (200 seeds) |
| W-VC-10-stressed | 0.04205 [0.03086, 0.05509], above 0 (200 seeds) | 0.0001879 [-0.005859, 0.006117], not distinguished from 0 (200 seeds) | 0.04186 [0.02968, 0.05598], larger than V's (200 seeds) |
| W-K-1-quiet-100 | 8.139 [6.214, 10.91], above 0 (200 seeds) | -0.001106 [-0.00846, 0.006083], not distinguished from 0 (200 seeds) | 8.14 [6.216, 10.91], larger than V's (200 seeds) |
| W-VC-1-quiet-100 | 0.2145 [0.192, 0.2405], above 0 (200 seeds) | 0.000136 [-0.001244, 0.001538], not distinguished from 0 (200 seeds) | 0.2144 [0.1917, 0.2407], larger than V's (200 seeds) |
| W-K-1-quiet-own | 12.9 [8.621, 18.47], above 0 (200 seeds) | -0.001376 [-0.008448, 0.005726], not distinguished from 0 (200 seeds) | 12.9 [8.624, 18.47], larger than V's (200 seeds) |
| W-K-1-stressed-own | 6.816 [4.778, 9.623], above 0 (200 seeds) | -0.003904 [-0.02926, 0.02142], not distinguished from 0 (200 seeds) | 6.82 [4.78, 9.619], larger than V's (200 seeds) |
| W-VC-1-quiet-own | 0.18 [0.153, 0.214], above 0 (200 seeds) | -0.0001275 [-0.00148, 0.001236], not distinguished from 0 (200 seeds) | 0.1801 [0.1532, 0.2142], larger than V's (200 seeds) |
| W-VC-1-stressed-own | 0.1138 [0.05632, 0.2588], above 0 (200 seeds) | -0.0034 [-0.009158, 0.002409], not distinguished from 0 (200 seeds) | 0.1172 [0.05914, 0.2629], larger than V's (200 seeds) |
| W-VC-10-quiet-own | 0.07403 [0.04315, 0.1083], above 0 (200 seeds) | -0.0004201 [-0.00192, 0.001088], not distinguished from 0 (200 seeds) | 0.07445 [0.0432, 0.1092], larger than V's (200 seeds) |
| W-VC-10-stressed-own | 0.03771 [0.02641, 0.04944], above 0 (200 seeds) | -0.001365 [-0.007445, 0.004566], not distinguished from 0 (200 seeds) | 0.03908 [0.02705, 0.05202], larger than V's (200 seeds) |
| AC-1 | 0.4803 [0.4732, 0.4871], above 0 (200 seeds) | 0.002698 [-0.0003834, 0.005754], not distinguished from 0 (200 seeds) | 0.4776 [0.4699, 0.4849], larger than V's (200 seeds) |
| TR-FILL | -0.2844 [-0.2866, -0.2822], below 0 (200 seeds) | - | - |
| TR-STEP | -0.2894 [-0.2934, -0.2856], below 0 (200 seeds) | - | - |
| ZERO (V rounded) | 0.2159 [0.2145, 0.2173], above 0 (200 seeds) | 0.09191 [0.09122, 0.09263], above 0 (200 seeds) | 0.1239 [0.1229, 0.125], larger than V's (200 seeds) |
| ONE-SIDED | 0.0005983 [0.0005589, 0.0006389], above 0 (200 seeds) | - | - |
| K-1 two-sided | 48.56 [24.31, 90.5], above 0 (200 seeds) | - | - |
| Median per-seed K-1 | 14.45 [12.82, 15.9], above 0 (200 seeds) | 13.64 [13.09, 14.14], above 0 (200 seeds) | 0.8067 [-0.9238, 2.478], not distinguished from V's (200 seeds) |
| Largest seed's share of m4 | 0.346 (200 seeds) | 0.01641 (200 seeds) | 0.3296 (200 seeds) |

## Appendix

Input of FF: `C:\Users\jesse\GitHub\Equilibrium\data\sim_results\phase4c_attempt1\eval_FF`
Input of N2: `C:\Users\jesse\GitHub\Equilibrium\data\sim_results\phase4c_attempt1\eval_N2`
Input of N1: `C:\Users\jesse\GitHub\Equilibrium\data\sim_results\phase4c_attempt1\eval_N1`

A confound in the rows that pool seeds. Each seed draws its own strategy profile, so the price's variance can differ between seeds. Pooling alone then puts K and VC above 0, at every lag, with nothing inside any run. The own-mean and own-variance rows remove this. A within-regime row is called clustering, or fat tails, inside a run only if its own-seed version is also above 0 and larger than V's. The unconditional K and VC rows have no such check, so there the price can exceed V for this reason alone.

| Batch | Statistic | Price | V | Price - V |
|---|---|---|---|---|
| FF | K-1 | 16.84 [8.471, 32.02], above 0 (200 seeds) | 14.11 [13.67, 14.55], above 0 (200 seeds) | 2.734 [-5.735, 17.86], not distinguished from V's (200 seeds) |
| FF | K-1 (V rounded) | 16.84 [8.471, 32.02], above 0 (200 seeds) | 14.01 [13.59, 14.45], above 0 (200 seeds) | 2.828 [-5.639, 17.96], not distinguished from V's (200 seeds) |
| FF | K-10 | 8.187 [7.773, 8.627], above 0 (200 seeds) | 13.59 [13.01, 14.22], above 0 (200 seeds) | -5.407 [-6.083, -4.759], smaller than V's (200 seeds) |
| FF | K-100 | 9.417 [8.54, 10.33], above 0 (200 seeds) | 9.734 [8.78, 10.75], above 0 (200 seeds) | -0.3172 [-1.001, 0.3645], not distinguished from V's (200 seeds) |
| FF | K-1 minus K-10 | 8.652 [0.3296, 23.81], above 0 (200 seeds) | 0.5115 [0.03984, 0.9622], above 0 (200 seeds) | 8.14 [-0.3076, 23.37], not distinguished from V's (200 seeds) |
| FF | K-10 minus K-100 | -1.23 [-2.198, -0.2829], below 0 (200 seeds) | 3.86 [2.818, 4.948], above 0 (200 seeds) | -5.09 [-6.012, -4.192], smaller than V's (200 seeds) |
| FF | VC-1 | 0.2682 [0.1317, 0.3632], above 0 (200 seeds) | 0.2882 [0.2834, 0.293], above 0 (200 seeds) | -0.02002 [-0.157, 0.07503], not distinguished from V's (200 seeds) |
| FF | VC-10 | 0.05674 [0.0318, 0.1003], above 0 (200 seeds) | 0.2631 [0.2589, 0.2673], above 0 (200 seeds) | -0.2064 [-0.2333, -0.1614], smaller than V's (200 seeds) |
| FF | VC-50 | 0.02936 [0.01588, 0.05252], above 0 (200 seeds) | 0.1718 [0.1667, 0.1767], above 0 (200 seeds) | -0.1424 [-0.1573, -0.1181], smaller than V's (200 seeds) |
| FF | VC-100 | 0.01356 [0.007426, 0.0245], above 0 (200 seeds) | 0.1011 [0.09412, 0.1079], above 0 (200 seeds) | -0.08754 [-0.0965, -0.07429], smaller than V's (200 seeds) |
| FF | W-K-1-quiet | 6.724 [6.338, 7.19], above 0 (200 seeds) | -0.0007152 [-0.007767, 0.006339], not distinguished from 0 (200 seeds) | 6.725 [6.34, 7.19], larger than V's (200 seeds) |
| FF | W-K-1-stressed | 12.13 [3.308, 27.53], above 0 (200 seeds) | 0.004844 [-0.02069, 0.03026], not distinguished from 0 (200 seeds) | 12.12 [3.297, 27.53], larger than V's (200 seeds) |
| FF | W-VC-1-quiet | 0.1612 [0.1529, 0.1686], above 0 (200 seeds) | -2.864e-06 [-0.001358, 0.001363], not distinguished from 0 (200 seeds) | 0.1612 [0.153, 0.1688], larger than V's (200 seeds) |
| FF | W-VC-1-stressed | 0.2804 [0.04435, 0.3899], above 0 (200 seeds) | -0.001791 [-0.007542, 0.004028], not distinguished from 0 (200 seeds) | 0.2822 [0.04525, 0.3922], larger than V's (200 seeds) |
| FF | W-VC-10-quiet | 0.08824 [0.08349, 0.0928], above 0 (200 seeds) | -0.0002955 [-0.001791, 0.001208], not distinguished from 0 (200 seeds) | 0.08854 [0.08357, 0.09329], larger than V's (200 seeds) |
| FF | W-VC-10-stressed | 0.005123 [0.00151, 0.01608], above 0 (200 seeds) | 0.0001879 [-0.005859, 0.006117], not distinguished from 0 (200 seeds) | 0.004935 [-0.002137, 0.01853], not distinguished from V's (200 seeds) |
| FF | W-K-1-quiet-100 | 6.435 [6.229, 6.7], above 0 (200 seeds) | -0.001106 [-0.00846, 0.006083], not distinguished from 0 (200 seeds) | 6.436 [6.23, 6.701], larger than V's (200 seeds) |
| FF | W-VC-1-quiet-100 | 0.1668 [0.1615, 0.1715], above 0 (200 seeds) | 0.000136 [-0.001244, 0.001538], not distinguished from 0 (200 seeds) | 0.1667 [0.1614, 0.1714], larger than V's (200 seeds) |
| FF | W-K-1-quiet-own | 6.611 [6.276, 7.017], above 0 (200 seeds) | -0.001376 [-0.008448, 0.005726], not distinguished from 0 (200 seeds) | 6.612 [6.277, 7.017], larger than V's (200 seeds) |
| FF | W-K-1-stressed-own | 3.892 [2.447, 5.763], above 0 (200 seeds) | -0.003904 [-0.02926, 0.02142], not distinguished from 0 (200 seeds) | 3.896 [2.446, 5.777], larger than V's (200 seeds) |
| FF | W-VC-1-quiet-own | 0.1607 [0.1524, 0.1681], above 0 (200 seeds) | -0.0001275 [-0.00148, 0.001236], not distinguished from 0 (200 seeds) | 0.1608 [0.1525, 0.1684], larger than V's (200 seeds) |
| FF | W-VC-1-stressed-own | 0.2782 [0.04201, 0.3878], above 0 (200 seeds) | -0.0034 [-0.009158, 0.002409], not distinguished from 0 (200 seeds) | 0.2816 [0.04449, 0.3917], larger than V's (200 seeds) |
| FF | W-VC-10-quiet-own | 0.0877 [0.08297, 0.09225], above 0 (200 seeds) | -0.0004201 [-0.00192, 0.001088], not distinguished from 0 (200 seeds) | 0.08812 [0.08315, 0.09286], larger than V's (200 seeds) |
| FF | W-VC-10-stressed-own | 0.001596 [-0.002407, 0.01318], not distinguished from 0 (200 seeds) | -0.001365 [-0.007445, 0.004566], not distinguished from 0 (200 seeds) | 0.00296 [-0.004286, 0.01725], not distinguished from V's (200 seeds) |
| FF | AC-1 | 0.1832 [0.1778, 0.1876], above 0 (200 seeds) | 0.002698 [-0.0003834, 0.005754], not distinguished from 0 (200 seeds) | 0.1805 [0.1742, 0.1858], larger than V's (200 seeds) |
| FF | TR-FILL | -0.2773 [-0.2792, -0.2753], below 0 (200 seeds) | - | - |
| FF | TR-STEP | -0.4422 [-0.4444, -0.44], below 0 (200 seeds) | - | - |
| FF | ZERO (V rounded) | 0.2158 [0.2145, 0.2172], above 0 (200 seeds) | 0.09191 [0.09122, 0.09263], above 0 (200 seeds) | 0.1239 [0.1229, 0.125], larger than V's (200 seeds) |
| FF | ONE-SIDED | 0.000385 [0.0003528, 0.0004178], above 0 (200 seeds) | - | - |
| FF | K-1 two-sided | 8.775 [7.239, 10.61], above 0 (200 seeds) | - | - |
| FF | Median per-seed K-1 | 6.093 [5.92, 6.262], above 0 (200 seeds) | 13.64 [13.09, 14.14], above 0 (200 seeds) | -7.545 [-8.05, -6.951], smaller than V's (200 seeds) |
| FF | Largest seed's share of m4 | 0.3679 (200 seeds) | 0.01641 (200 seeds) | 0.3515 (200 seeds) |
| N2 | K-1 | 119.6 [91.37, 150.4], above 0 (200 seeds) | 14.11 [13.67, 14.55], above 0 (200 seeds) | 105.5 [77.23, 136.3], larger than V's (200 seeds) |
| N2 | K-1 (V rounded) | 119.6 [91.37, 150.4], above 0 (200 seeds) | 14.01 [13.59, 14.45], above 0 (200 seeds) | 105.6 [77.33, 136.4], larger than V's (200 seeds) |
| N2 | K-10 | 20.83 [18.93, 22.9], above 0 (200 seeds) | 13.59 [13.01, 14.22], above 0 (200 seeds) | 7.233 [5.265, 9.373], larger than V's (200 seeds) |
| N2 | K-100 | 9.969 [9.109, 10.87], above 0 (200 seeds) | 9.734 [8.78, 10.75], above 0 (200 seeds) | 0.235 [-0.4632, 0.9251], not distinguished from V's (200 seeds) |
| N2 | K-1 minus K-10 | 98.78 [70.95, 129.4], above 0 (200 seeds) | 0.5115 [0.03984, 0.9622], above 0 (200 seeds) | 98.26 [70.39, 128.9], larger than V's (200 seeds) |
| N2 | K-10 minus K-100 | 10.86 [8.817, 13.06], above 0 (200 seeds) | 3.86 [2.818, 4.948], above 0 (200 seeds) | 6.998 [4.952, 9.21], larger than V's (200 seeds) |
| N2 | VC-1 | 0.1784 [0.1321, 0.2366], above 0 (200 seeds) | 0.2882 [0.2834, 0.293], above 0 (200 seeds) | -0.1099 [-0.1558, -0.05235], smaller than V's (200 seeds) |
| N2 | VC-10 | 0.04909 [0.03806, 0.06506], above 0 (200 seeds) | 0.2631 [0.2589, 0.2673], above 0 (200 seeds) | -0.214 [-0.2262, -0.1973], smaller than V's (200 seeds) |
| N2 | VC-50 | 0.02242 [0.01691, 0.03053], above 0 (200 seeds) | 0.1718 [0.1667, 0.1767], above 0 (200 seeds) | -0.1494 [-0.1575, -0.1391], smaller than V's (200 seeds) |
| N2 | VC-100 | 0.01436 [0.01097, 0.01895], above 0 (200 seeds) | 0.1011 [0.09412, 0.1079], above 0 (200 seeds) | -0.08674 [-0.09398, -0.07869], smaller than V's (200 seeds) |
| N2 | W-K-1-quiet | 60.2 [29.97, 112.1], above 0 (200 seeds) | -0.0007152 [-0.007767, 0.006339], not distinguished from 0 (200 seeds) | 60.2 [29.97, 112.1], larger than V's (200 seeds) |
| N2 | W-K-1-stressed | 28.89 [20.34, 37.82], above 0 (200 seeds) | 0.004844 [-0.02069, 0.03026], not distinguished from 0 (200 seeds) | 28.89 [20.34, 37.82], larger than V's (200 seeds) |
| N2 | W-VC-1-quiet | 0.1125 [0.06461, 0.2011], above 0 (200 seeds) | -2.864e-06 [-0.001358, 0.001363], not distinguished from 0 (200 seeds) | 0.1125 [0.06454, 0.2014], larger than V's (200 seeds) |
| N2 | W-VC-1-stressed | 0.1682 [0.1105, 0.2428], above 0 (200 seeds) | -0.001791 [-0.007542, 0.004028], not distinguished from 0 (200 seeds) | 0.1699 [0.1129, 0.244], larger than V's (200 seeds) |
| N2 | W-VC-10-quiet | 0.0397 [0.02118, 0.07682], above 0 (200 seeds) | -0.0002955 [-0.001791, 0.001208], not distinguished from 0 (200 seeds) | 0.04 [0.02125, 0.07701], larger than V's (200 seeds) |
| N2 | W-VC-10-stressed | 0.0279 [0.01757, 0.04386], above 0 (200 seeds) | 0.0001879 [-0.005859, 0.006117], not distinguished from 0 (200 seeds) | 0.02771 [0.01562, 0.04468], larger than V's (200 seeds) |
| N2 | W-K-1-quiet-100 | 26.78 [19.39, 36.39], above 0 (200 seeds) | -0.001106 [-0.00846, 0.006083], not distinguished from 0 (200 seeds) | 26.78 [19.4, 36.39], larger than V's (200 seeds) |
| N2 | W-VC-1-quiet-100 | 0.1829 [0.1321, 0.2341], above 0 (200 seeds) | 0.000136 [-0.001244, 0.001538], not distinguished from 0 (200 seeds) | 0.1828 [0.1315, 0.2344], larger than V's (200 seeds) |
| N2 | W-K-1-quiet-own | 33.42 [25.6, 44.45], above 0 (200 seeds) | -0.001376 [-0.008448, 0.005726], not distinguished from 0 (200 seeds) | 33.42 [25.6, 44.44], larger than V's (200 seeds) |
| N2 | W-K-1-stressed-own | 16.57 [13.39, 20.2], above 0 (200 seeds) | -0.003904 [-0.02926, 0.02142], not distinguished from 0 (200 seeds) | 16.57 [13.4, 20.19], larger than V's (200 seeds) |
| N2 | W-VC-1-quiet-own | 0.1122 [0.06421, 0.2007], above 0 (200 seeds) | -0.0001275 [-0.00148, 0.001236], not distinguished from 0 (200 seeds) | 0.1123 [0.06427, 0.2013], larger than V's (200 seeds) |
| N2 | W-VC-1-stressed-own | 0.1651 [0.107, 0.2399], above 0 (200 seeds) | -0.0034 [-0.009158, 0.002409], not distinguished from 0 (200 seeds) | 0.1685 [0.1112, 0.2429], larger than V's (200 seeds) |
| N2 | W-VC-10-quiet-own | 0.03934 [0.02083, 0.07648], above 0 (200 seeds) | -0.0004201 [-0.00192, 0.001088], not distinguished from 0 (200 seeds) | 0.03976 [0.021, 0.07675], larger than V's (200 seeds) |
| N2 | W-VC-10-stressed-own | 0.024 [0.01404, 0.0395], above 0 (200 seeds) | -0.001365 [-0.007445, 0.004566], not distinguished from 0 (200 seeds) | 0.02536 [0.0135, 0.04194], larger than V's (200 seeds) |
| N2 | AC-1 | 0.1698 [0.161, 0.1782], above 0 (200 seeds) | 0.002698 [-0.0003834, 0.005754], not distinguished from 0 (200 seeds) | 0.1671 [0.1574, 0.1763], larger than V's (200 seeds) |
| N2 | TR-FILL | -0.2825 [-0.2852, -0.2797], below 0 (200 seeds) | - | - |
| N2 | TR-STEP | -0.4007 [-0.405, -0.3964], below 0 (200 seeds) | - | - |
| N2 | ZERO (V rounded) | 0.2043 [0.2031, 0.2055], above 0 (200 seeds) | 0.09191 [0.09122, 0.09263], above 0 (200 seeds) | 0.1124 [0.1115, 0.1133], larger than V's (200 seeds) |
| N2 | ONE-SIDED | 0.004506 [0.004362, 0.004652], above 0 (200 seeds) | - | - |
| N2 | K-1 two-sided | 99.84 [69.08, 135.3], above 0 (200 seeds) | - | - |
| N2 | Median per-seed K-1 | 44.81 [41.57, 50.28], above 0 (200 seeds) | 13.64 [13.09, 14.14], above 0 (200 seeds) | 31.17 [27.91, 36.91], larger than V's (200 seeds) |
| N2 | Largest seed's share of m4 | 0.103 (200 seeds) | 0.01641 (200 seeds) | 0.08663 (200 seeds) |
| N1 | K-1 | 113.8 [84.25, 146.8], above 0 (200 seeds) | 14.11 [13.67, 14.55], above 0 (200 seeds) | 99.66 [70.09, 132.6], larger than V's (200 seeds) |
| N1 | K-1 (V rounded) | 113.8 [84.25, 146.8], above 0 (200 seeds) | 14.01 [13.59, 14.45], above 0 (200 seeds) | 99.76 [70.18, 132.7], larger than V's (200 seeds) |
| N1 | K-10 | 18.31 [16.79, 19.97], above 0 (200 seeds) | 13.59 [13.01, 14.22], above 0 (200 seeds) | 4.713 [3.056, 6.453], larger than V's (200 seeds) |
| N1 | K-100 | 9.815 [8.811, 10.88], above 0 (200 seeds) | 9.734 [8.78, 10.75], above 0 (200 seeds) | 0.08137 [-0.7271, 0.9226], not distinguished from V's (200 seeds) |
| N1 | K-1 minus K-10 | 95.46 [66.34, 128.1], above 0 (200 seeds) | 0.5115 [0.03984, 0.9622], above 0 (200 seeds) | 94.95 [65.86, 127.6], larger than V's (200 seeds) |
| N1 | K-10 minus K-100 | 8.492 [6.765, 10.33], above 0 (200 seeds) | 3.86 [2.818, 4.948], above 0 (200 seeds) | 4.632 [2.801, 6.467], larger than V's (200 seeds) |
| N1 | VC-1 | 0.2154 [0.1663, 0.2635], above 0 (200 seeds) | 0.2882 [0.2834, 0.293], above 0 (200 seeds) | -0.07281 [-0.1219, -0.02433], smaller than V's (200 seeds) |
| N1 | VC-10 | 0.04338 [0.03469, 0.0553], above 0 (200 seeds) | 0.2631 [0.2589, 0.2673], above 0 (200 seeds) | -0.2197 [-0.2293, -0.2074], smaller than V's (200 seeds) |
| N1 | VC-50 | 0.02552 [0.01905, 0.03505], above 0 (200 seeds) | 0.1718 [0.1667, 0.1767], above 0 (200 seeds) | -0.1463 [-0.1538, -0.1359], smaller than V's (200 seeds) |
| N1 | VC-100 | 0.01273 [0.009681, 0.01688], above 0 (200 seeds) | 0.1011 [0.09412, 0.1079], above 0 (200 seeds) | -0.08837 [-0.09486, -0.08121], smaller than V's (200 seeds) |
| N1 | W-K-1-quiet | 95.45 [49.08, 152.5], above 0 (200 seeds) | -0.0007152 [-0.007767, 0.006339], not distinguished from 0 (200 seeds) | 95.45 [49.08, 152.5], larger than V's (200 seeds) |
| N1 | W-K-1-stressed | 28.25 [18.52, 38.77], above 0 (200 seeds) | 0.004844 [-0.02069, 0.03026], not distinguished from 0 (200 seeds) | 28.24 [18.51, 38.75], larger than V's (200 seeds) |
| N1 | W-VC-1-quiet | 0.237 [0.117, 0.345], above 0 (200 seeds) | -2.864e-06 [-0.001358, 0.001363], not distinguished from 0 (200 seeds) | 0.237 [0.1174, 0.3445], larger than V's (200 seeds) |
| N1 | W-VC-1-stressed | 0.1846 [0.1202, 0.2457], above 0 (200 seeds) | -0.001791 [-0.007542, 0.004028], not distinguished from 0 (200 seeds) | 0.1864 [0.1228, 0.2465], larger than V's (200 seeds) |
| N1 | W-VC-10-quiet | 0.03024 [0.02113, 0.03933], above 0 (200 seeds) | -0.0002955 [-0.001791, 0.001208], not distinguished from 0 (200 seeds) | 0.03053 [0.02124, 0.03981], larger than V's (200 seeds) |
| N1 | W-VC-10-stressed | 0.02069 [0.01343, 0.03047], above 0 (200 seeds) | 0.0001879 [-0.005859, 0.006117], not distinguished from 0 (200 seeds) | 0.02051 [0.01073, 0.03216], larger than V's (200 seeds) |
| N1 | W-K-1-quiet-100 | 28.92 [22.99, 37.77], above 0 (200 seeds) | -0.001106 [-0.00846, 0.006083], not distinguished from 0 (200 seeds) | 28.92 [22.99, 37.77], larger than V's (200 seeds) |
| N1 | W-VC-1-quiet-100 | 0.1935 [0.1532, 0.2411], above 0 (200 seeds) | 0.000136 [-0.001244, 0.001538], not distinguished from 0 (200 seeds) | 0.1934 [0.153, 0.241], larger than V's (200 seeds) |
| N1 | W-K-1-quiet-own | 50.28 [36.78, 67.07], above 0 (200 seeds) | -0.001376 [-0.008448, 0.005726], not distinguished from 0 (200 seeds) | 50.28 [36.78, 67.07], larger than V's (200 seeds) |
| N1 | W-K-1-stressed-own | 14.47 [11.81, 17.63], above 0 (200 seeds) | -0.003904 [-0.02926, 0.02142], not distinguished from 0 (200 seeds) | 14.47 [11.8, 17.63], larger than V's (200 seeds) |
| N1 | W-VC-1-quiet-own | 0.2367 [0.1167, 0.3448], above 0 (200 seeds) | -0.0001275 [-0.00148, 0.001236], not distinguished from 0 (200 seeds) | 0.2368 [0.1173, 0.3444], larger than V's (200 seeds) |
| N1 | W-VC-1-stressed-own | 0.1814 [0.1172, 0.2422], above 0 (200 seeds) | -0.0034 [-0.009158, 0.002409], not distinguished from 0 (200 seeds) | 0.1848 [0.1212, 0.2448], larger than V's (200 seeds) |
| N1 | W-VC-10-quiet-own | 0.02994 [0.02081, 0.03904], above 0 (200 seeds) | -0.0004201 [-0.00192, 0.001088], not distinguished from 0 (200 seeds) | 0.03036 [0.02106, 0.03962], larger than V's (200 seeds) |
| N1 | W-VC-10-stressed-own | 0.01667 [0.009439, 0.02607], above 0 (200 seeds) | -0.001365 [-0.007445, 0.004566], not distinguished from 0 (200 seeds) | 0.01803 [0.00822, 0.02933], larger than V's (200 seeds) |
| N1 | AC-1 | -0.03023 [-0.03781, -0.02318], below 0 (200 seeds) | 0.002698 [-0.0003834, 0.005754], not distinguished from 0 (200 seeds) | -0.03293 [-0.04148, -0.02518], smaller than V's (200 seeds) |
| N1 | TR-FILL | -0.2633 [-0.2656, -0.2609], below 0 (200 seeds) | - | - |
| N1 | TR-STEP | -0.4057 [-0.4097, -0.4018], below 0 (200 seeds) | - | - |
| N1 | ZERO (V rounded) | 0.2268 [0.2252, 0.2284], above 0 (200 seeds) | 0.09191 [0.09122, 0.09263], above 0 (200 seeds) | 0.1349 [0.1336, 0.1362], larger than V's (200 seeds) |
| N1 | ONE-SIDED | 0.01903 [0.01857, 0.01949], above 0 (200 seeds) | - | - |
| N1 | K-1 two-sided | 73.54 [59.3, 90.23], above 0 (200 seeds) | - | - |
| N1 | Median per-seed K-1 | 37.31 [34.71, 42.23], above 0 (200 seeds) | 13.64 [13.09, 14.14], above 0 (200 seeds) | 23.67 [20.97, 28.69], larger than V's (200 seeds) |
| N1 | Largest seed's share of m4 | 0.08248 (200 seeds) | 0.01641 (200 seeds) | 0.06606 (200 seeds) |
