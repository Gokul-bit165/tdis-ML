# Feature importance -- rev3

Baseline AUC-PR 0.1078 on 500,000 random test hex-days (both leads).

## Groups (drop in AUC-PR when the group is shuffled jointly)

| Group | Drop in AUC-PR |
|---|---|
| static | 0.0692 |
| new fire-day HRRR (10) | 0.03934 |
| calendar | 0.0078 |
| hrrr snapshot | 0.00426 |
| drought | 0.00186 |
| lead flag | -0.00118 |

## Features: permutation drop and gain share

| Feature | Permutation drop in AUC-PR | Gain share |
|---|---|---|
| `elevation_m` | 0.05216 | 4.37% |
| `ecoregion_id` | 0.03147 | 9.80% |
| `avg_burn_prob` | 0.01846 | 2.68% |
| `tmp_range` | 0.01368 | 12.21% |
| `powerline_dist_km` | 0.01046 | 1.74% |
| `aft_tmp_max` | 0.00822 | 2.51% |
| `slope_deg` | 0.00629 | 1.47% |
| `road_dist_km` | 0.00436 | 1.69% |
| `sin_month` | 0.00381 | 8.22% |
| `aft_vpd_max` | 0.00346 | 6.54% |
| `whp` | 0.00274 | 2.74% |
| `hrrr_mstav` | 0.0023 | 1.78% |
| `aft_wind_max` | 0.00227 | 2.16% |
| `hrrr_vpd` | 0.00191 | 1.92% |
| `aft_mstav_min` | 0.00128 | 1.71% |
| `cos_month` | 0.00099 | 4.76% |
| `drought_score` | 0.00091 | 2.83% |
| `sin_dow` | 0.0007 | 1.90% |
| `mstav_at_peakgust` | 0.00058 | 1.50% |
| `flep4` | 0.00053 | 1.35% |
| `hrrr_tmp` | 0.00046 | 1.83% |
| `aft_gust_max` | 0.00035 | 2.29% |
| `cbh` | 0.00033 | 1.64% |
| `cbd` | 0.00025 | 1.62% |
| `cos_dow` | 0.00024 | 1.57% |
| `vpd_at_peakgust` | 0.00019 | 1.51% |
| `lead` | 0.00018 | 2.44% |
| `hrrr_wind` | 0.00014 | 1.41% |
| `is_weekend` | 2e-05 | 2.43% |
| `is_holiday` | -1e-05 | 1.63% |
| `coin_hours` | -9e-05 | 1.59% |
| `cfl` | -0.0002 | 1.49% |
| `aspect_deg` | -0.0003 | 1.12% |
| `vpd_range` | -0.0004 | 3.58% |