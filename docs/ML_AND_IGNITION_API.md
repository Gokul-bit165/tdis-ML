# ML models and ignition API

## Models

| | v1 `TDIS_Ignition_BIT` | v2 `TDIS_Ignition_BIT_V2` | Rev3 `TDIS_IgnitionRev3_BIT` (deployed, variant `rev3`) |
|---|---|---|---|
| Unit | H3 res 8 | H3 res 8 | H3 res 5 (2,556 Texas hexagons) |
| Inputs | 38 (includes `lat`, `lon`) | 36 (lat/lon removed), uploaded daily | 33 + `lead`, built by the job from NOAA HRRR |
| Products | next day | next day | 24-hour (HRRR 12Z, lead 0) and 48-hour (HRRR 00Z, lead 1) |
| Training | 2018-07 to 2020-12 | same | TX+NM+OK; 24h 2018-07/2019/2021/2022, 48h 2021/2022; validation 2023-24 |
| Evaluated on | matched sample, ~30% positives | same | real population (every hexagon, every day), test 2025/2026 (+2020 for 24h), Texas only |
| Test AUROC / AUC-PR | 0.8064 / 0.7237 | 0.8026 / 0.7164 | 24h 0.7525 / 0.1047 (base 2.96%); 48h 0.7616 / 0.1112 (base 2.91%) |
| Files | `model_bit_38feat.json`, calibrator | `model_bit_v2_36feat.json`, calibrator | `model/rev3/seed{42,1,7}.json`, `isotonic_lead{0,1}.joblib`, `operating_points.json`, `bundle.json` |

The v1/v2 metrics are on a matched ~30%-positive sample and are **not comparable** with Rev3's real-population numbers.
On the same Texas hex-days (24h, 2025-26) Rev3 scores AUROC 0.759 / AUC-PR 0.110 against 0.741 / 0.107 for the
earlier TDIS served model (`TDIS_IgnitionRev3_BIT/results/EVALUATION_SUMMARY.md`).

Rev3 inputs (order in `model/rev3/bundle.json` is authoritative):
- **12 static:** `road_dist_km`, `ecoregion_id`, `elevation_m`, `slope_deg`, `aspect_deg`, `avg_burn_prob`, `whp`, `flep4`, `cfl`, `cbd`, `cbh`, `powerline_dist_km` (`data/hex_static.parquet`)
- **6 calendar:** `sin_month`, `cos_month`, `sin_dow`, `cos_dow`, `is_weekend`, `is_holiday` (fixed-date holiday list)
- **4 HRRR snapshot:** `hrrr_tmp`, `hrrr_vpd`, `hrrr_wind`, `hrrr_mstav` (00Z run of T-1, F24)
- **10 HRRR fire-day:** `aft_vpd_max`, `aft_gust_max`, `aft_wind_max`, `aft_tmp_max`, `aft_mstav_min`, `vpd_at_peakgust`, `mstav_at_peakgust`, `coin_hours`, `vpd_range`, `tmp_range`
- **1 drought:** `drought_score` (US Drought Monitor; no live feed yet, see `tdis-ignition-api/README.md`)
- **`lead`:** 0 or 1, set only from the HRRR cycle

Retraining: `TDIS_IgnitionRev3_BIT/run_all.py` (needs the Rev3 handoff package and a GPU env), then
`python tdis-ignition-api/import_rev3_bundle.py --variant <variant>` and rebuild the image.

## tdis-ignition-api files

| File | Purpose |
|---|---|
| `main.py` | FastAPI application: `/dates`, `/coverage`, `/runs`, `/status`, `/model-info`, `/predict`, `/health`. Reads only from PostgreSQL. |
| `forecast_job.py` | Container Apps job (02:40 and 14:40 UTC): HRRR -> inputs -> score -> one atomic run in PostgreSQL. Retries a late cycle for 60 minutes. |
| `hrrr_features.py` | Downloads HRRR with Herbie and builds the 14 weather inputs (copied from the Rev3 package). |
| `rev3_model.py` | Feature definitions, `ModelBundle` (3 seeds + per-lead calibrator), `lead_from_cycle`, risk bands. |
| `db.py` | PostgreSQL reads and writes (`publish_forecast` loads hexagons with `COPY`). |
| `store.py` | Storage abstraction for Azure Blob (`az://`) and local folders (drought file, `status.json`). |
| `import_rev3_bundle.py` | Copies a trained bundle and its assets from `TDIS_IgnitionRev3_BIT`, writes `model/model_card.json`. |
| `Dockerfile` | One image: `RUN_MODE=api` for the API, default for the forecast job. Includes ecCodes for GRIB decoding. |
| `deploy_rev3.ps1`, `apply_migration_044.ps1` | Ship the image to the job and API; apply the additive DB migration. |
