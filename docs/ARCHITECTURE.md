# Architecture

## Repository map

```
tdis-ml/
├── tdis-portal-frontend/   React 19 + Vite map UI (the main page)
├── tdis-portal-backend/    Express email server (Contact Us, subscribe, /health)
├── tdis-portal-db/         PostgreSQL migrations 001-042 + seed scripts + docs
├── tdis-ignition-api/      FastAPI service + scoring job + Azure deploy scripts (wildfire ML serving)
├── TDIS_Ignition_BIT/      Model v1 (38 features, includes lat/lon) - history
├── TDIS_Ignition_BIT_V2/   Model v2 (36 features) - training scripts, results, figures, report
├── upload_tests/           Sample daily feature parquet files for upload testing
├── 2026-10-5.parquet       A sample daily feature file
└── docs/                   This knowledge base
```

Git: branch `master`, remote `https://github.com/Gokul-bit165/tdis-ML.git`, two commits (2026-10-12).

## System 1: TDIS Portal

```
Browser (React SPA, tdis-portal-frontend)
   |-- VITE_API_URL ............. Portal FastAPI (events, LTS, hazards, flood hub, power outage)   [NOT in repo]
   |-- VITE_EMAIL_API_URL ....... POST /api/emails/send-email, /api/emails/subscribe-user-request  [tdis-portal-backend]
   |-- VITE_CUBE_API_BASE_URL ... Cube.js analytics API                                            [NOT in repo]
   |-- VITE_TILE_SERVER_BASE_URL  pg_tileserv vector tiles                                          [NOT in repo]
   |-- VITE_RAMP_API_ROOT ....... RAMP critical facilities GeoJSON                                  [NOT in repo]
   |-- VITE_TDIS_API_KEY / HELPDESK / AI services (tdisAiApi, aiAssistantService)                   [NOT in repo]
   |-- Keycloak (keycloak-js) ... login / SSO
   '-- VITE_IGNITION_API_URL .... tdis-ignition-api (default http://localhost:8001)                 [in repo]

tdis-portal-backend (Express, port 8080)
   routes: /api/emails (contact form, subscribe), /health
   middleware: cls-rtracer request id, morgan->winston logging, helmet, compression, cors, https redirect in production
   mail via config/mailer.js, templates in emails/<name>/{html.pug,style.css,subject.pug}

tdis-portal-db (PostgreSQL)
   migrate.js applies only migrations not recorded in table _migrations
   core tables: event_types, data_sources, counties, cities, events_store, batch_jobs (+ views)
   migrations 042-044 add wildfire_ignition_runs, wildfire_ignition_cells and wildfire_ignition_hexes
```

CI/CD: `azure-pipelines.yml` exists in the frontend and backend (Azure DevOps, Key Vault secrets feed the Vite env vars).
SonarQube config in both. Backend has a Dockerfile.

## System 2: Wildfire ignition ML

```
NOAA HRRR forecasts (AWS, public)  +  hex_static.parquet (12 static layers)  +  drought file (optional upload,
   |                                                                            wildfire-data/drought/)
   v
Forecast job  wildfire-ignition-job (Azure Container Apps job, cron 02:40 and 14:40 UTC)
   forecast_job.py -> hrrr_features.py (14 weather inputs) -> rev3_model.py (TDIS Ignition Rev3 BIT: 3 XGBoost seeds,
   per-product isotonic calibrator). 24h product from the 12Z cycle, 48h product from the 00Z cycle.
   2,556 Texas H3 res-5 hexagons per run; one transaction: insert run, COPY hexagons (res 5 + res-4 parents)
   v
PostgreSQL: wildfire_ignition_runs, wildfire_ignition_hexes   (migrations 042-044; keeps newest 60 runs)
   ^
   |  read only
Ignition API  wildfire-ignition-api (FastAPI, main.py; /dates, /coverage, /model-info, /predict)
   ^
   |  VITE_IGNITION_API_URL
Frontend WildfireIgnitionTab (date/product picker, hexagons coloured by validation-chosen risk bands)
```

Same Docker image runs both modes: `RUN_MODE=api` serves HTTP, anything else runs the job.
Azure: resource group `tdis-rg`, registry `tdiswildfireacr2026`, identity `id-wildfire-job`.
Deploy with `tdis-ignition-api/deploy_rev3.ps1 -Tag <tag>` after `apply_migration_044.ps1`; a retrained model is
brought in with `import_rev3_bundle.py`. Until 2026-11 the job scored uploaded BIT V2 feature files (res 8); those
runs remain readable.

## Integration points (the only places the two systems touch)

1. DB: [042_create_wildfire_ignition_tables.sql](../tdis-portal-db/migrations/042_create_wildfire_ignition_tables.sql). A copy of 003, 005 and 042 also lives in `tdis-ignition-api/sql/`.
2. API contract: `GET /api/v1/ignition/{coverage,runs,status,model-info}`, `POST /predict`, `GET /health`.
3. Frontend: [ignitionService.js](../tdis-portal-frontend/src/services/ignitionService.js) and [WildfireIgnitionTab.jsx](../tdis-portal-frontend/src/components/WildfireIgnitionTab.jsx).
4. Model files are duplicated: `TDIS_Ignition_BIT_V2/models/` (source of truth) and `tdis-ignition-api/model/` (deployed copy). Keep them in sync.

## Design decisions worth knowing

- Ignition scores live in their own tables, not `events_store`: ~250k rows per day would bury real events and break `view_events_store`.
- Runs load atomically; a half-loaded run is never visible. Rejected uploads are stored as `status='error'` runs and the last good run keeps being served.
- The API reads only from Postgres, so the map never waits on scoring.
- Resolution rule: res 4-6 are cheap statewide; res 7-8 require a `bbox` (100k+ polygons otherwise).
- Risk bands (calibrated probability): >=0.6 very_high, >=0.4 high, >=0.2 moderate, else low.
- Probabilities are calibrated on a ~30% fire-day sample, so they are relative risk, not real-world frequencies.
- Retention: newest 30 runs, about 60 MB per run (~1.8 GB for 30).
