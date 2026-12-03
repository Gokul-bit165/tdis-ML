# TDIS Portal on Azure: purpose, use, costs and operations

Snapshot: **1 December 2026**. Sources: Azure Resource Manager, Azure Monitor and Cost Management (read-only queries)
and this repository. Costs are in **INR** as billed (pay-as-you-go subscription). Re-check before acting on any figure.

## 1. Needs attention

| # | Finding | Effect | Suggested action |
|---|---------|--------|------------------|
| 1 | **Damage Assessment is down.** `damage-loader-job` logs `password authentication failed for user "wfadmin"`. Its latest successful run in the retained history was 18 November 07:15 UTC, when the `wfadmin` password was reset for the wildfire migration. `tdis-damage-api` `/health` returns 503. | The Damage tab's backend does not work, yet the two services still cost about **₹6,200 a month**. | Update the `database-url` secret on the API and the job (see 7.4), or switch both off. The API's log was not read; that it shares the cause is inferred. |
| 2 | The loader runs every 5 minutes (2 vCPU, 4 GiB, one retry). | Largest single cost, about ₹4,000 a month while failing. | After the fix, run it hourly or on demand. |
| 3 | `tdis-damage-api` keeps at least 1 replica running. | About ₹2,200 a month even with no visitors. | Set minimum replicas to 0 if a slow first load is acceptable. |
| 4 | The Odoo app is stopped but its database `pg-odoo-tdis2026` is running. Odoo is not part of the portal. | About ₹1,700 a month for the database, plus the backup vault. | If unused: back up, then delete the database, registry and vault. A stopped flexible server restarts automatically after 7 days. |
| 5 | `wildfire-backend` (image `wildfire-api:1.0`) was not found referenced in this repository. | Little cost; an old public endpoint stays open. | Confirm nobody calls it, then delete. |
| 6 | The registry holds 11.8 GB; the Basic tier includes 10 GB. | Small overage that grows with each build. | Delete old image tags. |
| 7 | No budget is defined on the subscription. | Problems like finding 1 can go unnoticed. | Create a monthly budget with email alerts. |
| 8 | The local `.env` used for deployment sets Contact Us/subscribe to `http://localhost:8080`; that backend is not deployed. | Those forms cannot work for visitors. | Deploy with `deploy_backend.ps1`, or hide the forms. |

## 2. Purpose

The portal is a map website for Texas disaster information. This subscription hosts the parts added to it.

| Feature | Purpose | How data reaches the user | State |
|---------|---------|---------------------------|-------|
| Wildfire Ignition (`?tab=wildfire-ignition`) | 24 h and 48 h ignition risk on 2,556 H3 hexagons from NOAA HRRR forecasts (Rev3 model) | Scheduled job → PostgreSQL → API → browser | Working: recent runs succeeded, API healthy |
| Drainage Monitoring (`?tab=drainage-monitoring`) | Defects found in drone surveys of bayous, with photo evidence | Local inference → static files in Blob → browser | Working; all 153 photos published (2 December) |
| Damage Assessment | Building damage assessments on the map | Blob → loader job → PostGIS → API → browser | **Down** (finding 1) |
| Other portal tabs (events, hazards, flood, outages) | Existing portal data | APIs outside this repository (`VITE_API_URL`) | Not checked |

Live site: https://wonderful-moss-0963acc10.2.azurestaticapps.net/

## 3. Architecture

```mermaid
flowchart LR
  U[Browser] --> SWA[Static Web App]
  HRRR[NOAA HRRR] --> IJ[wildfire-ignition-job] --> PG[(pg-wildfire-tdis)]
  U --> IA[wildfire-ignition-api] --> PG
  U --> DA[tdis-damage-api] --> PG
  BD[(datatexas: damage-data)] --> DL[damage-loader-job] --> PG
  PC[Local inference PC] --> BR[(datatexas: drainage-data)]
  U --> BR
```

Container images for the apps and jobs come from `tdiswildfireacr2026`.

## 4. Resource inventory

### 4.1 Portal resources (resource group `tdis-rg`, Central US)

| Resource | Type | Size and settings | Use |
|----------|------|-------------------|-----|
| `tdis-wildfire-map` | Static Web App | Free | Hosts the React frontend; deployed from a local machine, not GitHub-linked |
| `wildfire-ignition-api` | Container App | 1 vCPU, 2 GiB, 0–2 replicas, `wildfire-ignition:3.1` | Serves ignition risk; scales to zero (a cold request took about 25 s) |
| `wildfire-ignition-job` | Container Apps job | 2 vCPU, 4 GiB, 02:40 and 14:40 UTC, `wildfire-ignition:3.1` | Builds forecasts; recent runs took about 1 minute |
| `wildfire-ignition-migrate` | Container Apps job | 0.5 vCPU, 1 GiB, manual | Runs database migrations |
| `tdis-damage-api` | Container App | 1 vCPU, 2 GiB, 1–3 replicas | Damage map data |
| `damage-loader-job` | Container Apps job | 2 vCPU, 4 GiB, every 5 minutes | Loads damage files into the database |
| `pg-wildfire-tdis` | PostgreSQL flexible server 15 | B1ms, 32 GB, 7-day backup, no high availability, public network access | Wildfire and damage data |
| `datatexas` | Storage account | Standard LRS, hot, about 9.6 GB | See section 5 |
| `tdiswildfireacr2026` | Container Registry | Basic, 11.8 GB | Images `damage-api`, `damage-loader`, `wildfire-api`, `wildfire-ignition` |
| `managedEnvironment-tdisrg-b1be` | Container Apps environment | Consumption | Runs the apps and jobs above |
| `workspacetdisrgb869` | Log Analytics | 30-day retention | Logs for that environment |
| `id-wildfire-job` | Managed identity | AcrPull and Storage Blob Data Contributor on `datatexas` | Passwordless access for apps and jobs |
| `wildfire-backend` | Container App | 3 vCPU, 6 GiB, 0–10 replicas | Legacy (finding 5) |

### 4.2 Not part of the portal (also in `tdis-rg`)

`odoo-app` (stopped), `pg-odoo-tdis2026` (B1ms, 32 GB), `odootdis2026` (Standard registry), `cae-odoo-env`,
`workspacetdisrg96f0`, and `vault-mu86gy71` (backs up `odoo-filestore`).

### 4.3 Resource group `bit-rg` (East US)

Private storage accounts. The deploy scripts reviewed do not use them; their purpose is inferred from their names.

| Account | Redundancy | Used | Containers |
|---------|-----------|------|------------|
| `bitprojectstorage01` | ZRS | 50.7 GB | `diverse-data-annotated-images`, `drainage-infra`, `drainage-infrasturcture-monitoring` |
| `wildfire0ignition01` | RA-GRS | 16.6 GB | `wildfire-ignition` |
| `damage0assesment01` | RA-GRS | 10.5 GB | `damage-assesment` |

If this data can be recreated, moving it to LRS or a cool tier would lower the cost.

## 5. Data storage (`datatexas`)

| Container | Anonymous access | Content |
|-----------|------------------|---------|
| `drainage-data` | **Public** file read, no listing | `current/`: manifest, points, outlines, photo index, photos, zoom tiles, defect crops (about 1.6 GB since 2 December) |
| `wildfire-data` | **Public** file read | Wildfire inputs, including `drought/`. Confirm it needs to be public |
| `damage-data` | Private | Building footprints and assessment runs |
| `data-damage-assement` | Private | Purpose not confirmed |

## 6. Costs

### 6.1 Billed to date (whole subscription)

| Month | Billed (₹) | Note |
|-------|-----------:|------|
| September 2026 | 4,481 | Includes resources since removed |
| October 2026 | 13,143 | Includes resources since removed |
| November 2026 | 8,601 | |
| 1 December (partial) | 14 | Billing data arrives late |

### 6.2 November 2026 by resource

| Resource | ₹ | Area |
|----------|--:|------|
| `damage-loader-job` | 4,316 | Damage |
| `tdis-damage-api` | 2,185 | Damage |
| `pg-odoo-tdis2026` (compute and storage) | 498 | Odoo |
| `pg-wildfire-tdis` (compute and storage) | 496 | Wildfire, damage |
| `tdiswildfireacr2026` | 482 | Shared |
| `vault-mu86gy71` | 276 | Odoo |
| Three `bit-rg` storage accounts | 258 | Data |
| `wildfire-ignition-api` and job | 74 | Wildfire |
| `datatexas`, `wildfire-backend`, removed trial resources | about 16 | |

### 6.3 Current run rate

Daily charges for 24–30 November were about ₹345–370. Each database rose from about ₹13 to ₹57 a day on
24–25 November (possibly a free allowance running out; not confirmed), so **November understates a normal month**.

| Item | Estimated ₹ per month (30 days) |
|------|--------------------------------:|
| Damage loader | 4,000 |
| Damage API | 2,200 |
| Wildfire database | 1,700 |
| Odoo database | 1,700 |
| Wildfire registry | 490 |
| Odoo backup vault | 280 |
| `bit-rg` storage | 260 |
| Wildfire API and job (varies with use and free grants) | 0–300 |
| **Total** | **about 10,600–10,900** |

Drainage Monitoring adds very little: about 1.6 GB of Blob storage plus downloads. The whole `datatexas` account was
billed about ₹7 in November, mostly before the photos were uploaded.

### 6.4 Savings options (estimates)

| Action | Saves about ₹ per month | Trade-off |
|--------|------------------------:|-----------|
| A. Run the loader hourly or on demand | 3,500 or more | New damage data appears later |
| B. Damage API minimum replicas 0 | up to 2,200 | Slow first request |
| C. Switch the damage feature off | 6,200 | Tab unavailable (the shared database remains) |
| D. Delete the unused Odoo database and vault | about 2,000 | Only if Odoo is not needed |

A and B are part of C; do not add them to it.

## 7. Operations

Confirm the subscription first: `az account show`.

### 7.1 Deploy the frontend

```powershell
.\deploy\azure\deploy_frontend.ps1
```

Builds with the local `.env` plus overrides (damage, ignition and drainage URLs), publishes to `tdis-wildfire-map`
and updates CORS on the ignition and damage APIs.

### 7.2 Wildfire model

Run `tdis-ignition-api/apply_migration_044.ps1` when the schema changes, then `deploy_rev3.ps1 -Tag <tag>`.
Check runs: `az containerapp job execution list -g tdis-rg -n wildfire-ignition-job -o table`.
Drought data has no live feed: the job uses the newest file in `wildfire-data/drought/`; with stale values the run is
marked `degraded`.

### 7.3 Publish a drainage survey

1. `python export_evidence.py --photos <photos> --out <evidence>` (in the drone backend)
2. `python tdis-drainage/prepare_drainage.py --data <data> --evidence <evidence> --out <upload> --name <survey>`
3. `.\deploy\azure\setup_drainage_storage.ps1 -Upload <upload>`
4. `node tdis-drainage/verify_drainage.mjs https://datatexas.blob.core.windows.net/drainage-data/current`

No frontend redeploy is needed. Details: [DRAINAGE_EVIDENCE_PLAN.md](DRAINAGE_EVIDENCE_PLAN.md).

### 7.4 Repair Damage Assessment

To change only the password: set the `database-url` secret on `tdis-damage-api` (then restart its active revision)
and on `damage-loader-job`.

To redeploy instead: `deploy/azure/deploy_damage.ps1 -DbHost <host> -Database <database with the damage_* tables> -DbUser <user>`.
It prompts for the password, rebuilds the images, recreates the job on a 5-minute schedule (pass
`-Cron "0 * * * *"` for hourly) and resets the API's CORS list, so run `deploy_frontend.ps1` afterwards.

A separate database user for the damage services would stop administrator password resets breaking them.

### 7.5 Troubleshooting

| Symptom | Check |
|---------|-------|
| Tab empty, or a network/CORS error | API `/health`, the API's `CORS_ORIGINS`, the storage CORS rule |
| First wildfire load slow | Expected: the API scales up from zero |
| Job failing | `az containerapp job logs show -g tdis-rg -n <job> --container <job> --tail 50` |
| `az login` blocked by security defaults | `az login --tenant <tenant>`, without device code |

## 8. Security and privacy

- Drone photos, zoom tiles and crops are **public** by decision (1 December 2026). They show houses and gardens.
- Both PostgreSQL servers have public network access enabled. Firewall rules were not reviewed.
- Apps pull images and read storage through managed identities; database URLs are Container Apps secrets.
- The damage loader connects as the `wfadmin` administrator. Prefer a least-privilege user.
- Only one human owner appears in the role assignments. Consider a second for recovery.
- CORS does not stop direct requests to public APIs; API authentication was not reviewed.

## 9. Not covered

Firewall rules, API authentication, database contents and sizes, restore testing, network egress forecasts and the
externally hosted portal APIs were not checked.
