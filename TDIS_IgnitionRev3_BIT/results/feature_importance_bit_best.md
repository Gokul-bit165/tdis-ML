# Feature importance -- bit_best

Baseline AUC-PR 0.1081 on 500,000 random test hex-days (both leads).

## Groups (drop in AUC-PR when the group is shuffled jointly)

| Group | Drop in AUC-PR |
|---|---|
| static | 0.06934 |
| new fire-day HRRR (10) | 0.03846 |
| calendar | 0.00753 |
| hrrr snapshot | 0.00355 |
| drought | 0.00183 |
| lead flag | -0.00111 |

## Features: permutation drop and gain share

| Feature | Permutation drop in AUC-PR | Gain share |
|---|---|---|
| `elevation_m` | 0.05235 | 4.41% |
| `ecoregion_id` | 0.0311 | 9.75% |
| `avg_burn_prob` | 0.01795 | 2.66% |
| `tmp_range` | 0.01305 | 13.27% |
| `powerline_dist_km` | 0.01086 | 1.69% |
| `aft_tmp_max` | 0.00671 | 2.44% |
| `slope_deg` | 0.00638 | 1.43% |
| `sin_month` | 0.00382 | 8.50% |
| `road_dist_km` | 0.00369 | 1.63% |
| `aft_vpd_max` | 0.00305 | 6.79% |
| `whp` | 0.00226 | 2.65% |
| `hrrr_mstav` | 0.00212 | 1.73% |
| `aft_wind_max` | 0.00205 | 2.14% |
| `hrrr_vpd` | 0.00169 | 1.88% |
| `drought_score` | 0.00087 | 2.79% |
| `aft_mstav_min` | 0.00081 | 1.67% |
| `cos_month` | 0.00081 | 4.72% |
| `sin_dow` | 0.00065 | 1.89% |
| `aft_gust_max` | 0.00062 | 2.24% |
| `mstav_at_peakgust` | 0.00057 | 1.48% |
| `hrrr_tmp` | 0.00043 | 1.84% |
| `lead` | 0.00037 | 2.17% |
| `cbd` | 0.00024 | 1.57% |
| `cos_dow` | 0.00023 | 1.51% |
| `cbh` | 0.00021 | 1.57% |
| `vpd_range` | 0.00012 | 3.61% |
| `hrrr_wind` | 4e-05 | 1.37% |
| `is_holiday` | 2e-05 | 1.60% |
| `is_weekend` | 1e-05 | 2.19% |
| `coin_hours` | -6e-05 | 1.58% |
| `flep4` | -0.0001 | 1.29% |
| `cfl` | -0.00016 | 1.42% |
| `vpd_at_peakgust` | -0.00021 | 1.48% |
| `aspect_deg` | -0.00026 | 1.04% |