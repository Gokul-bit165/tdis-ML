# TDIS_IgnitionRev3_BIT

Texas wildfire **ignition detection** for the **24-hour and 48-hour** forecast, built on the Rev3 dataset (`../TDIS_IgnitionRev3`, read-only), with **their way** and **our way** of training side by side, evaluated on the **real population**, and a deployment path.

## The one command (torch_gpu only)

```bash
cd "/c/Nk/Texas ML Wildfire/TDIS_IgnitionRev3_BIT"
/c/Users/Admin/anaconda3/envs/torch_gpu/python.exe run_all.py
```

PowerShell:

```powershell
cd "C:\Nk\Texas ML Wildfire\TDIS_IgnitionRev3_BIT"
C:\Users\Admin\anaconda3\envs\torch_gpu\python.exe run_all.py
```

Full run takes roughly 25 to 45 minutes on the RTX 3060. Smoke test of every step (not final numbers): add `--quick`. Resume after a failure: `run_all.py --from 3`. One step: `run_all.py --only 4`.

Then read **`results/EVALUATION_SUMMARY.md`** and look at **`results/figures/`**.

## What it does

| Step | Script | What |
|---|---|---|
| 0 | `scripts/00_check_env.py` | libraries, GPU, every Rev3 input file |
| 1 | `scripts/01_prepare_data.py` | training table (TX+NM+OK, 926,503 rows) and **real-population res-5 panels** (7.6M hex-days: every Texas hexagon, every day, both leads) with gates; row counts match Rev3's saved scores exactly |
| 2 | `scripts/02_tune_bit.py` | **our way**: 4-stage regularization-aware search judged on the **real-population validation**, then a feature-set ablation |
| 3 | `scripts/03_train.py --variant ...` | trains 3 seeds, scores val+test, fits one isotonic calibrator **per lead** |
| 4 | `scripts/04_evaluate.py` | metrics, operating points chosen on validation, East/West, bootstrap vs Rev3, same-rows comparison with the TDIS served model, figures |
| 5 | `scripts/05_feature_importance.py` | gain, single-feature and group permutation |
| 6 | `scripts/06_showcase_figures.py` | 13 presentation figures in `results/showcase/` (pipeline, ROC, precision-recall, model comparison, importance, tuning, operating points, confusion matrices, calibration, East vs West, Texas maps, seasonality, per-year) |
| 7 | `scripts/07_build_report.py` | the 4-page report `results/Rev3_Comparison_Report.pdf` (every number read from the result files) |

## The four variants

| Variant | Features | Hyperparameters | Idea |
|---|---|---|---|
| `rev3` | 33 + lead | Rev3 recipe (depth 9, mcw 30, lr 0.02, 1,000 trees) | **their way**, a replica to confirm we match their published numbers |
| `bit_tuned` | 33 + lead | tuned by us on the real-population validation | isolates the effect of tuning |
| `bit_best` | best of `f33` / `f31` (drop `flep4`, `cfl`) / `f36x` (+5 interaction terms), chosen on validation | tuned | **our way**, full |
| `blend` | average of `rev3` and `bit_best` scores | both | keep each recipe's strengths |

All use the Rev3 design so numbers are comparable: train 2018-07/2019/2021/2022 (24 h) and 2021/2022 (48 h) on TX+NM+OK; validate 2023-24 (tuning + calibrators only); test 2025 and 2026 (and 2020 for the 24-hour product), Texas only. **Test years are never read before step 4.**

## What we take from each side

| From Rev3 (kept) | From our line (added) |
|---|---|
| 10 fire-day HRRR features (afternoon peaks, coincidence, ranges) | tuning against the **real population**, not the matched sample |
| one pooled model with a `lead` flag, per-lead calibrators | regularization-aware pick, early-stopping iteration count |
| 3-seed averaging | data-driven feature-set choice; drop the two dead features; interaction terms |
| Texas-only test; NM/OK train-only; no gridMET, no lat/lon | operating points chosen on validation, applied to test |
| leakage-minded design (disjoint years, shuffle control in their audit) | paired bootstrap vs the Rev3 replica; same-rows comparison with the TDIS served model |

## Outputs

```
data/                      working tables (git-ignored)
models/<variant>/          seed*.json, isotonic_lead{0,1}.joblib, bundle.json, operating_points.json
models/tuned_params.json   what the search chose
results/EVALUATION_SUMMARY.md   the tables to read first
results/metrics.json            every number
results/tuning/*.csv            every trial of the search
results/feature_importance_<variant>.md/.json
results/figures/                <variant>_lead{0,1}_dashboard.png, compare_*.png, feature_importance_*.png
results/run_all.log
```

## Deployment

See **`deploy/DEPLOYMENT_PLAN.md`**. In short: two scheduled jobs (24 h after the HRRR 12Z cycle, 48 h after the 00Z cycle), one model, the lead flag derived from the cycle in exactly one place.

```bash
# live HRRR needs eccodes on PATH
PATH="/c/Users/Admin/anaconda3/envs/torch_gpu/Library/bin:$PATH" python deploy/parity_test.py --date 2025-07-10 --lead 0
PATH="/c/Users/Admin/anaconda3/envs/torch_gpu/Library/bin:$PATH" python deploy/run_daily.py --product 24h --date 2026-07-15 --drought-file <usdm_by_hex.parquet>
```

## Honest limits

- The drought feed (USDM county to hexagon) is not in the Rev3 package: the daily job needs `--drought-file`, otherwise the run is marked DEGRADED.
- Evaluation is at res-5 (the unit Rev3 headlines). Res-8 needs the lab-server HRRR archive and is not run here.
- Labels are satellite-visible fire (plus FPA records to 2020): small and scheduled burns count. East and central Texas ranks fires much less well than West and plains in every Rev3 model.
- Rev3 data are read, never modified. Test years carry label-regime differences (2020 fused, 2021+ VIIRS only).
