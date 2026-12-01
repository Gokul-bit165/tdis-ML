# tdis-ignition-api

Daily wildfire-ignition forecasts for Texas from the **TDIS Ignition Rev3 BIT** model (`TDIS_IgnitionRev3_BIT`, variant
`rev3`): one pooled XGBoost model (3 seeds averaged, per-product isotonic calibrator) scoring all 2,556 Texas H3
resolution-5 hexagons (~250 km² each) from NOAA HRRR forecasts. One container image, two modes (`RUN_MODE=api` serves
HTTP, anything else runs the forecast job).

```
NOAA HRRR (AWS) ─┐
hex_static.parquet ├─> forecast job (Azure, twice a day) ──> Postgres ──> API ──> map tab
drought file (opt.)┘    builds 14 weather inputs, scores    wildfire_ignition_runs / _hexes
```

Nothing has to be uploaded: the job downloads the weather itself.

## Products

| | 24-hour product | 48-hour product |
|---|---|---|
| Model `lead` input | 0 | 1 |
| Fire-day weather | HRRR 12Z run of T-1, F24-F36 | HRRR 00Z run of T-1, F36-F48 |
| Snapshot weather | HRRR 00Z run of T-1, F24 | same |
| Job runs (cron, UTC) | 14:40 | 02:40 |
| Forecast for | tomorrow (Texas time) | the day after tomorrow |

`PRODUCT=auto` picks the product from the UTC hour. The lead is set only by `lead_from_cycle()` in `rev3_model.py`
(a wrong lead degrades scores without failing). For each date the map shows the freshest run: a 24h run replaces the 48h
run for the same date. If a cycle is late, the job retries for 60 minutes (`HRRR_WAIT_MINUTES`); a failed run is
recorded with `status = 'error'` and the map keeps the previous runs.

## What the map shows

- `probability` (calibrated): chance of a satellite-detected fire in the hexagon that day. Texas averages about 3%, so
  read it relative to that (the popup shows "x times the Texas average").
- `risk_level`: bands on the raw score at thresholds chosen on validation 2023-24 (`model/rev3/operating_points.json`):
  very high = best-F1 threshold (top ~5% of hexagon-days on test), high = 50% recall (top ~19%), moderate = 80% recall
  (top ~47%), else low.
- Caveats shown with the map: fires include small and prescribed burns; the model ranks fires much less well in East
  and central Texas (test AUC-ROC ~0.68) than in the West and plains (~0.85).

Test metrics on the real population (`model/model_card.json`): 24h AUC-ROC 0.753, AUC-PR 0.105 (base rate 2.96%);
48h AUC-ROC 0.762, AUC-PR 0.111 (2.91%).

## Drought input (not connected yet)

The model needs the latest released US Drought Monitor map per hexagon (`drought_score`, 0-5). There is no live feed.
Upload a `.csv` or `.parquet` with columns `h3_5, drought_score` to `datatexas / wildfire-data / drought /`; the job
uses the newest file. Without one it uses the last values in the training panels (2026-07-29) and the run is marked
`degraded`, which the map shows as "Reduced accuracy". A file more than 14 days old is also flagged.

## Database

Tables from `tdis-portal-db/migrations/042`, `043` and `044_add_wildfire_ignition_forecast_columns.sql` (044 adds
columns only). A forecast run stores res-5 hexagons and their res-4 parents in `wildfire_ignition_hexes`; it has no
`wildfire_ignition_cells` rows. Older uploaded-feature runs (BIT V2, res 8) stay readable. The job keeps the newest 60
runs (`KEEP_RUNS`). `DATABASE_URL` is a secret on the job and the API.

## Endpoints (`/api/v1/ignition`)

| | |
|---|---|
| `GET /dates` | Prediction dates from today on (Texas time) and the run served for each; `stale: true` if none |
| `GET /coverage?res=4..8&bbox=w,s,e,n&date=` | Hexagons of a run. `res` is capped at the run's finest (5 for forecasts) |
| `GET /runs`, `GET /status` | Recent runs; the newest run including a failed one |
| `GET /model-info` | Test metrics per product, features, risk thresholds and band descriptions |
| `POST /predict` | `{"lead": 0, "rows": [{...33 inputs...}]}` scores caller-supplied rows |

## Azure (`tdis-rg`)

Image `tdiswildfireacr2026.azurecr.io/wildfire-ignition:<tag>`; job `wildfire-ignition-job`; API app
`wildfire-ignition-api`; identity `id-wildfire-job`; storage `datatexas`.

```powershell
.\apply_migration_044.ps1                        # once; asks for the wfadmin password, runs the SQL inside Azure
.\deploy_rev3.ps1 -Tag 3.0 -SkipBuild            # image 3.0 is in ACR; reconfigure job + API, run once, check the API
..\deploy\azure\deploy_frontend.ps1              # publish the portal with the new map tab
```

Postgres is not reachable from the office PC (port 5432), hence the migrate job. The scoring job was a Manual-trigger
job before 3.0; `deploy_rev3.ps1` recreates it as a scheduled job with the same identity and database secret.

Re-score a cycle: start the job with `FORCE=1`; backfill a date: `TARGET_DATE=YYYY-MM-DD PRODUCT=24h`.

## Updating the model

After retraining in `TDIS_IgnitionRev3_BIT`: `python import_rev3_bundle.py --variant rev3` (copies the bundle, the
hexagon table, the drought fallback and writes `model/model_card.json`), rebuild, deploy. `--variant blend` also copies
its component bundles. Keep `rev3_model.py` and `hrrr_features.py` identical to the package's definitions and run its
`deploy/parity_test.py` after any change to the feature builder.

## Local testing

```powershell
python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt
$env:DATABASE_URL = "postgresql://..."; $env:AUTO_MIGRATE = "1"     # AUTO_MIGRATE applies 042-044 (dev only)
$env:DRY_RUN = "1"; $env:OUT_DIR = "_local\out"; .\.venv\Scripts\python forecast_job.py   # no database needed
.\.venv\Scripts\python -m uvicorn main:app --port 8001
```

HRRR decoding needs ecCodes; on Windows it is easiest to run the job in Docker:
`docker build -t wildfire-ignition . ; docker run --rm -e DRY_RUN=1 -e PRODUCT=48h wildfire-ignition`.
