# Deployment plan -- TDIS_IgnitionRev3_BIT

**Status:** plan + working code. Offline training/evaluation, the scorer (`predict.py`) and the HRRR feature builder were run and checked against
Rev3's tables (section 3). Nothing here has run on a schedule yet, and the drought feed is not connected (section 3, row "drought").
Choose the model variant **after** reading `results/EVALUATION_SUMMARY.md` (section 6 gives the rule).

---

## 1. What gets deployed

One bundle directory per variant in `models/<variant>/`:

| File | Purpose |
|---|---|
| `seed42.json`, `seed1.json`, `seed7.json` | three XGBoost models, scores averaged |
| `isotonic_lead0.joblib`, `isotonic_lead1.joblib` | one calibrator per product (raw score -> probability) |
| `operating_points.json` | raw-score thresholds chosen on validation 2023-24: best-F1 and 50/70/80/90% recall |
| `bundle.json` | exact feature order, hyperparameters, training years, calibration stats, versions |

`blend` is the average of two bundles (`rev3` + `bit_best`); the scorer loads both automatically.

## 2. Daily operation: two jobs, one model

| | 24-hour product | 48-hour product |
|---|---|---|
| Lead flag | 0 | 1 |
| HRRR run for the fire-day features | 12Z run of day T-1, F24 to F36 | 00Z run of day T-1, F36 to F48 |
| Snapshot (4 features) | 00Z run of T-1, F24 | same |
| Run the job | about 09:00 CST on day T-1 (12Z cycle available) | about 19:30 CST on day T-2 (00Z cycle available) |
| Scores target date | T = tomorrow | T = the day after tomorrow |
| Command | `python deploy/run_daily.py --product 24h` | `python deploy/run_daily.py --product 48h` |
| Calibrator | `isotonic_lead0` | `isotonic_lead1` |

A fresher 24-hour run replaces the 48-hour run for the same target date.

```
 NOAA HRRR (AWS)        static layers           USDM weekly map
   12Z / 00Z runs        hex_static.parquet      (county -> hex, mode)
        |                       |                        |
        v                       v                        v
 build_hrrr_features.py --> run_daily.py <------- calendar (fixed holidays)
   14 weather inputs            |
                                v
                     predict.py: input checks -> 3 seeds -> mean -> calibrator(lead) -> threshold
                                |
                                v
            outputs/<date>_<product>/scores.parquet | scores.csv | run_meta.json
                                |
                      map / dashboard / alerts (platform team)
```

## 3. Inputs and what has been verified

| Input | Source | Status |
|---|---|---|
| 14 HRRR-derived features | live HRRR via Herbie, `build_hrrr_features.py` | **Checked.** Rebuilt for 2025-07-10 and compared with Rev3's panel values: both leads, all 2,556 hexagons. Lead 1: feature correlation 0.91 to 0.996, score correlation 0.994, day AUC-ROC 0.647 (Rev3 inputs) vs 0.655 (rebuilt). Lead 0: correlation 0.85 to 0.99, score correlation 0.990. Not exact: Rev3 maps a hexagon to the HRRR point nearest the mean of its true-Texas child cells (a lab-server file); we use the H3 hexagon centre. Tolerances are in `parity_test.py`. One date per lead was tested. |
| 12 static features | `deploy/assets/hex_static.parquet` (taken from Rev3's panel; constant per hexagon) | Checked: constant per hexagon in the source. Layer vintage matches training. |
| Calendar (6) | computed in `run_daily.py` | Checked against the training tables: month and weekday encodings match; `is_holiday` is a fixed-date list (Jan 1, Jun 19, Jul 4, Oct 31, Nov 11, Dec 25), not the federal calendar, and is reproduced exactly. |
| Drought score | latest **released** US Drought Monitor map, county category, mode per hexagon | **NOT connected.** The county-to-hexagon feed is not in the Rev3 package. The job takes `--drought-file` (columns `h3_5`, `drought_score`); without it the run is marked DEGRADED in `run_meta.json` and uses stale values. The USDM map for a week is released on Thursday; Rev3 measured the timing optimism at +0.0004 AUC-ROC. |
| Lead flag | derived from the HRRR cycle in exactly one place (`lead_from_cycle`) | Wrong flag changes AUC-ROC by about 0.005 in Rev3's test and fails quietly, so it has a unit test (section 8). |

## 4. What the output means

- `raw_score`: ranking score, not a probability. Thresholds apply to this.
- `calibrated_probability`: probability that the hexagon has a satellite-detected non-flare fire that day (about 3% base rate). Use it to compare hexagons, days and products.
- `flag`: raw score at or above the policy threshold. Policies (all chosen on validation, applied to the untouched test years in the evaluation): `recall_50_on_val` ... `recall_90_on_val`, `best_f1_on_val`. **Recommended default: `recall_80_on_val`** (this is a detection product; recall leads). The evaluation tables show how much of the map each policy flags and how many fires it misses. Confirm the policy with the users before launch.
- Caveats to show next to the map: East and central Texas ranks fires much less well than West and plains; fires include small and scheduled burns (labels are satellite-visible fire); a high score means vulnerable land, not that an ignition will happen.

## 5. Repository layout for the platform team

```
deploy/predict.py              ModelBundle, lead_from_cycle, input checks           (import this)
deploy/build_hrrr_features.py  HRRR -> 14 features                                  (Herbie, eccodes)
deploy/run_daily.py            the job: one product per call
deploy/parity_test.py          live-HRRR check vs the training tables               (run before each release)
deploy/assets/hex_static.parquet  per-hexagon static layers + centroids
deploy/outputs/                one folder per run
```

Runtime needs: Python env with xgboost, pandas, scikit-learn, joblib, scipy, h3, herbie-data, xarray, cfgrib and the eccodes library on `PATH`; outbound HTTPS to the NOAA HRRR bucket. CPU is enough for scoring (2,556 hexagons x 3 models, seconds); the HRRR download (about 6 small GRIB subsets) dominates: about 100 s per product in the parity runs.

## 6. Go / no-go before the first production run

Run `python run_all.py`, then decide with `results/EVALUATION_SUMMARY.md`. Proposed gates (adjust with the team):

| Gate | Rule |
|---|---|
| Model choice | Pick the variant with the best real-population AUC-PR on test for **both** leads. Prefer `rev3` unless an alternative beats it with a paired-bootstrap 95% interval that excludes 0 for AUC-PR. Prefer the simpler model on a tie. |
| Replica check | `rev3` reproduces Rev3's published test numbers (AUC-ROC about 0.7527 / 0.7616; AUC-PR about 0.1048 / 0.1113). If not, stop and find out why. |
| Calibration | test ECE of the calibrated score at or below 0.003 on both leads |
| Operating point | at the chosen policy, test recall within 5 points of the validation recall |
| Parity | `parity_test.py` PASS on at least 3 dates per lead across seasons (only one date per lead has been run so far) |
| Drought | feed connected, `degraded` empty in `run_meta.json` |
| Shadow period | at least 4 weeks of daily runs scored against the next-day satellite detections: rolling recall at the policy threshold within 10 points of the offline value, flagged share within 5 points of the offline value |

## 7. Monitoring (daily, automated)

| Check | Alert when |
|---|---|
| HRRR availability | any of the 6 files missing after 60 min: retry, then skip the run and keep the previous product (mark stale) |
| Input health | any null, non-finite or out-of-range value (the scorer already refuses to score) |
| Input drift | population stability index above 0.2 for any HRRR feature against the training distribution for the same month |
| Output drift | flagged share more than 10 points away from the validation value for the same month; mean calibrated probability more than 2x away from 0.03 |
| Outcome tracking | rolling 30-day recall at the policy threshold and weekly AUC-PR against the next-day detections; alert if recall drops 10 points or AUC-ROC falls below 0.70 |
| Calibration | monthly reliability check; refit the isotonic calibrators on the latest validated year if ECE exceeds 0.005 |
| Lead flag | unit test in CI plus a run-time assertion that the cycle read matches the product |

## 8. Failure modes and fallbacks

| Failure | Behaviour |
|---|---|
| 12Z or 00Z run late or missing | retry for 60 min; then use the previous day's product for that target date and mark it stale; never substitute the other cycle without changing the lead flag |
| Drought map not yet released | use the latest released map (this is what training did); log its date |
| New bundle fails parity or monitoring | keep the previous bundle (versioned directories, switch by changing `--variant`) |
| Wrong lead flag | prevented by `lead_from_cycle`; add a CI test that `--product 24h` always yields lead 0 and `48h` lead 1 |
| Model file corrupt | the loader asserts the feature order; fall back to the previous bundle |

## 9. Retraining and versioning

- Retrain once a year when a full new label year is available, or earlier if monitoring fails. Matched training rows are built on the lab server (HRRR archive, label files); `run_all.py` then retrains everything from `data/train.parquet`.
- Keep the same design: a validation block that is never trained on (it tunes and calibrates), and a test block that is never used for any choice.
- Version every bundle (`bundle.json` records data, parameters and creation time). Keep the last two bundles deployable.
- Open improvement ideas, not done here: prescribed/agricultural-burn labels to explain the East Texas gap; a spatial holdout test; a res-8 evaluation of the pooled model (needs the HRRR archive on the lab server).

## 10. Rollout phases

| Phase | Duration | Exit criterion |
|---|---|---|
| 0. Offline | now | `run_all.py` finished; EVALUATION_SUMMARY read; variant chosen (section 6) |
| 1. Integration | 1 to 2 weeks | drought feed connected; `parity_test.py` PASS on 3 dates per lead; scheduler set up for the two jobs |
| 2. Shadow | 4 weeks | outputs stored but not shown; monitoring rules met |
| 3. Pilot | 4 weeks | shown to a small user group with the caveats in section 4; policy threshold confirmed with them |
| 4. Production | ongoing | monitoring and retraining cadence in sections 7 and 9 |

## 11. Open decisions for the team

1. Which variant ships (decided by section 6 after the run).
2. Threshold policy and who owns changing it.
3. Who provides the USDM county-to-hexagon feed and where the jobs run (scheduler, server, secrets).
4. Whether the product is shown at res-5 only (the evaluated unit) or also zoomed to res-8 (not evaluated for the pooled model).
5. How East and central Texas is presented, given its weaker ranking.
