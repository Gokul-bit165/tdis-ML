"""
Step 3 -- train a variant (3 seeds), score the validation + test panels, fit one isotonic calibrator PER LEAD.

Variants (config.VARIANTS):
  rev3        Rev3's way: 33 features + lead, their recipe (depth 9, mcw 30, lr 0.02, 1000 trees), no tuning
  bit_tuned   our way, step 1: same 33 features + lead, hyperparameters from models/tuned_params.json
  bit_best    our way, step 2: the data-selected feature set + the tuned hyperparameters
  blend       mean of the rev3 and bit_best raw scores (no new training; needs both to exist)

Outputs per variant:
  models/<variant>/seed{42,1,7}.json, isotonic_lead{0,1}.joblib, bundle.json   (deployable bundle)
  results/scores/<variant>.parquet   h3_5,date,year,lead,y,score,cal  (validation + test, real population)
Run:  python scripts/03_train.py --variant rev3        (add --quick to use 150 trees / 1 seed for a smoke test)
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import argparse
import json
import time
import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from lib import *

ap = argparse.ArgumentParser()
ap.add_argument("--variant", required=True, choices=list(VARIANTS))
ap.add_argument("--quick", action="store_true")
args = ap.parse_args()
SCORES = RESULTS / "scores"; SCORES.mkdir(parents=True, exist_ok=True)
DEV = xgb_device()


def variant_spec(v):
    if v == "rev3":
        return dict(feature_set="f33", params={k: x for k, x in REV3_RECIPE.items() if k not in ("eval_metric", "tree_method", "n_estimators")},
                    spw_mult=1.0, n_estimators=REV3_RECIPE["n_estimators"])
    tp = json.load(open(MODELS / "tuned_params.json"))
    fs = "f33" if v == "bit_tuned" else tp["feature_set"]
    return dict(feature_set=fs, params=tp["params"], spw_mult=tp["spw_mult"], n_estimators=tp["n_estimators"])


def score_panels(models, feats, pn):
    """Score in chunks (7.6M rows x 3 seeds) so GPU memory stays small."""
    out = np.empty(len(pn), dtype="float32")
    for i in range(0, len(pn), 1_000_000):
        out[i:i + 1_000_000] = predict_mean(models, pn.iloc[i:i + 1_000_000], feats)
    return out


def calibrate_and_save(S, outdir, bundle_name):
    """Fit one isotonic per lead on VALIDATION years only; add `cal` column; save calibrators."""
    S["cal"] = np.nan
    cal_stats = {}
    for L in (0, 1):
        m = (S.lead == L)
        v = m & S.year.isin(VAL_YEARS)
        iso = fit_isotonic(S.loc[v, "score"].values, S.loc[v, "y"].values)
        joblib.dump(iso, outdir / f"isotonic_lead{L}.joblib")
        S.loc[m, "cal"] = iso.predict(S.loc[m, "score"].values).astype("float32")
        t = m & S.year.isin(TEST_YEARS[L])
        e, br = ece_brier(S.loc[t, "y"].values, S.loc[t, "cal"].values)
        cal_stats[str(L)] = dict(ece_test=e, brier_test=br, raw_0_5_maps_to=round(float(iso.predict([0.5])[0]), 4))
    S["cal"] = S["cal"].astype("float32")
    return cal_stats


def main():
    v = args.variant
    t0 = time.time()
    outdir = MODELS / v; outdir.mkdir(parents=True, exist_ok=True)
    pn = pd.read_parquet(DATA / "panels.parquet")
    meta_cols = ["h3_5", "date", "year", "lead", "y"]

    if v == "blend":
        a = pd.read_parquet(SCORES / "rev3.parquet"); b = pd.read_parquet(SCORES / "bit_best.parquet")
        assert (a[["h3_5", "date", "lead"]].values == b[["h3_5", "date", "lead"]].values).all(), "score files misaligned"
        S = a[meta_cols].copy(); S["score"] = ((a.score.values + b.score.values) / 2).astype("float32")
        cal_stats = calibrate_and_save(S, outdir, v)
        S.to_parquet(SCORES / "blend.parquet", index=False)
        json.dump(dict(variant="blend", components=["rev3", "bit_best"], calibration=cal_stats,
                       note="deploy = score with both bundles, average raw scores, apply models/blend/isotonic_lead{0,1}.joblib"),
                  open(outdir / "bundle.json", "w"), indent=2)
        log(f"blend saved | calibration {cal_stats}")
        return

    spec = variant_spec(v)
    feats = feats_for(spec["feature_set"])
    tr = pd.read_parquet(DATA / "train.parquet")
    X, y = tr[feats], tr.label.values.astype(int)
    spw = spec["spw_mult"] * (y == 0).sum() / (y == 1).sum()
    seeds = SEEDS[:1] if args.quick else SEEDS
    n_est = 150 if args.quick else spec["n_estimators"]
    log(f"variant={v} | {VARIANTS[v]}\n  device={DEV} features={len(feats)} ({spec['feature_set']}+lead) rows={len(tr):,} spw={spw:.3f} "
        f"trees={n_est} seeds={seeds}\n  params={spec['params']}")

    models = []
    for sd in seeds:
        t = time.time()
        m = xgb.XGBClassifier(n_estimators=n_est, scale_pos_weight=spw, eval_metric="aucpr", tree_method="hist", device=DEV,
                              random_state=sd, n_jobs=-1, **spec["params"])
        m.fit(X, y, verbose=False)
        m.save_model(str(outdir / f"seed{sd}.json"))
        models.append(m)
        log(f"  seed {sd} trained in {time.time() - t:.0f}s")

    log("scoring validation + test panels ...")
    S = pn[meta_cols].copy()
    S["score"] = score_panels(models, feats, pn)
    cal_stats = calibrate_and_save(S, outdir, v)
    S.to_parquet(SCORES / f"{v}.parquet", index=False)

    bundle = dict(
        variant=v, description=VARIANTS[v], created=pd.Timestamp.now().isoformat(), features=feats, feature_set=spec["feature_set"],
        lead_meaning={str(k): x for k, x in LEAD_MEANING.items()}, seeds=seeds, n_estimators=n_est, scale_pos_weight=round(float(spw), 4),
        params=spec["params"], train_rows=int(len(tr)), train_fires=int(y.sum()),
        train_years_by_lead={str(k): x for k, x in TRAIN_YEARS.items()}, train_states=["tx", "nm", "ok"],
        validation_years=VAL_YEARS, test_years={str(k): x for k, x in TEST_YEARS.items()},
        calibration=cal_stats, device=DEV, quick=args.quick,
        engineered_definitions={k: list(x) for k, x in INTERACTIONS.items() if k in feats},
        runtime_min=round((time.time() - t0) / 60, 1))
    json.dump(bundle, open(outdir / "bundle.json", "w"), indent=2)

    # headline numbers so the log is useful straight away
    for L in (0, 1):
        t = S[(S.lead == L) & S.year.isin(TEST_YEARS[L])]
        s = summarize(t.y.values, t.score.values, extended=False)
        log(f"  TEST lead {L}: AUC-ROC {s['auc_roc']}  AUC-PR {s['auc_pr']}  lift {s['lift']}x  (hex-days {s['hex_days']:,}, fires {s['fires']:,})")
    log(f"DONE 03_train {v} in {bundle['runtime_min']} min")


if __name__ == "__main__":
    main()
