"""
Step 2 -- OUR WAY of tuning: regularization-aware multi-stage search, judged on the REAL-POPULATION validation.

What differs from Rev3 (they kept the served recipe; a 16-trial random search gave no gain):
  * selection metric = mean over the two leads of AUC-PR on real res-5 hex-days of 2023-24 (not a matched sample)
  * 4 staged searches (depth x min_child_weight, lr x subsample, gamma x colsample, scale_pos_weight), each preferring
    the MORE regularized option when it is within --margin AUC-PR of the best (our BIT V2/V3 rule)
  * then a feature-set ablation (f33 / f31 / f36x) with the tuned parameters, picking the smallest set within noise
  * early stopping on the validation set; the chosen iteration count is stored (final models train without it)
Test years (2025, 2020, 2026) are NEVER read here.

Validation is subsampled to every --stride-th day (default 3) so each trial is fast; the final evaluation uses all days.
Outputs: results/tuning/stage{1..4}.csv, results/tuning/featureset.csv, models/tuned_params.json
Run:  python scripts/02_tune_bit.py            (full, ~30-60 min on the RTX 3060)
      python scripts/02_tune_bit.py --quick    (tiny grids, ~3 min, for a smoke test)
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import argparse
import json
import time
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import average_precision_score, roc_auc_score
from lib import *

ap = argparse.ArgumentParser()
ap.add_argument("--quick", action="store_true")
ap.add_argument("--stride", type=int, default=3, help="use every Nth validation day for tuning")
ap.add_argument("--margin", type=float, default=0.001, help="AUC-PR margin within which the more regularized option wins")
args = ap.parse_args()

OUT = RESULTS / "tuning"; OUT.mkdir(parents=True, exist_ok=True)
DEV = xgb_device()


def load():
    tr = pd.read_parquet(DATA / "train.parquet")
    pn = pd.read_parquet(DATA / "panels.parquet")
    va = pn[pn.year.isin(VAL_YEARS)].copy()
    days = np.sort(va.date.unique())
    keep = set(days[:: args.stride])
    va = va[va.date.isin(keep)].reset_index(drop=True)
    return tr, va


def run_trial(Xtr, ytr, Xva, yva, lead_va, params, es, n_est):
    spw = params.pop("spw_mult", 1.0) * (ytr == 0).sum() / (ytr == 1).sum()
    m = xgb.XGBClassifier(n_estimators=n_est, scale_pos_weight=spw, eval_metric="aucpr", early_stopping_rounds=es,
                          tree_method="hist", device=DEV, random_state=42, n_jobs=-1, **params)
    t = time.time()
    m.fit(Xtr, ytr, eval_set=[(Xva, yva)], verbose=False)
    p = m.predict_proba(Xva)[:, 1]
    per = {L: average_precision_score(yva[lead_va == L], p[lead_va == L]) for L in (0, 1)}
    roc = {L: roc_auc_score(yva[lead_va == L], p[lead_va == L]) for L in (0, 1)}
    return dict(val_aucpr=float(np.mean(list(per.values()))), val_aucpr_l0=float(per[0]), val_aucpr_l1=float(per[1]),
                val_auroc=float(np.mean(list(roc.values()))), best_iter=int(m.best_iteration), secs=round(time.time() - t, 1))


def pick(results, reg_key):
    """Best AUC-PR; among options within --margin of it choose the most regularized (largest reg_key)."""
    best = max(r["val_aucpr"] for r in results)
    cand = [r for r in results if best - r["val_aucpr"] <= args.margin]
    return max(cand, key=lambda r: (r[reg_key], r["val_aucpr"]))


def main():
    t0 = time.time()
    tr, va = load()
    feats = feats_for("f33")
    Xtr, ytr = tr[feats], tr.label.values.astype(int)
    Xva, yva, lva = va[feats], va.y.values.astype(int), va.lead.values
    log(f"device={DEV} | train {len(tr):,} rows | val(tuning) {len(va):,} hex-days (stride {args.stride}), fires {int(yva.sum()):,}")

    base = dict(max_depth=9, min_child_weight=30, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8, gamma=0.0)

    # ---------- stage 1 ----------
    depths = [7, 9] if args.quick else [6, 7, 8, 9, 10]
    mcws = [30, 50] if args.quick else [10, 30, 50, 100]
    s1 = []
    log("=== stage 1: max_depth x min_child_weight ===")
    for d in depths:
        for w in mcws:
            r = run_trial(Xtr, ytr, Xva, yva, lva, {**base, "max_depth": d, "min_child_weight": w}, 40, 300 if args.quick else 800)
            r.update(depth=d, mcw=w); s1.append(r)
            log(f"  depth={d} mcw={w}: AUC-PR {r['val_aucpr']:.4f} (24h {r['val_aucpr_l0']:.4f} / 48h {r['val_aucpr_l1']:.4f}) AUC-ROC {r['val_auroc']:.4f} it={r['best_iter']} {r['secs']}s")
    w1 = pick(s1, "mcw"); base.update(max_depth=w1["depth"], min_child_weight=w1["mcw"])
    log(f"stage 1 winner: depth={w1['depth']} mcw={w1['mcw']}")
    pd.DataFrame(s1).to_csv(OUT / "stage1.csv", index=False)

    # ---------- stage 2 ----------
    lrs = [0.05] if args.quick else [0.01, 0.02, 0.05]
    subs = [0.8, 0.9] if args.quick else [0.7, 0.8, 0.9]
    s2 = []
    log("=== stage 2: learning_rate x subsample ===")
    for lr in lrs:
        for sb in subs:
            r = run_trial(Xtr, ytr, Xva, yva, lva, {**base, "learning_rate": lr, "subsample": sb}, 60, 300 if args.quick else 2500)
            r.update(lr=lr, subsample=sb); s2.append(r)
            log(f"  lr={lr} sub={sb}: AUC-PR {r['val_aucpr']:.4f} AUC-ROC {r['val_auroc']:.4f} it={r['best_iter']} {r['secs']}s")
    w2 = max(s2, key=lambda r: r["val_aucpr"]); base.update(learning_rate=w2["lr"], subsample=w2["subsample"])
    log(f"stage 2 winner: lr={w2['lr']} subsample={w2['subsample']}")
    pd.DataFrame(s2).to_csv(OUT / "stage2.csv", index=False)

    # ---------- stage 3 ----------
    gammas = [0.0, 0.3] if args.quick else [0.0, 0.1, 0.3]
    css = [0.8] if args.quick else [0.6, 0.8, 0.9]
    s3 = []
    log("=== stage 3: gamma x colsample_bytree ===")
    for g in gammas:
        for cs in css:
            r = run_trial(Xtr, ytr, Xva, yva, lva, {**base, "gamma": g, "colsample_bytree": cs}, 60, 300 if args.quick else 2500)
            r.update(gamma=g, colsample_bytree=cs); s3.append(r)
            log(f"  gamma={g} colsample={cs}: AUC-PR {r['val_aucpr']:.4f} AUC-ROC {r['val_auroc']:.4f} it={r['best_iter']} {r['secs']}s")
    w3 = max(s3, key=lambda r: r["val_aucpr"]); base.update(gamma=w3["gamma"], colsample_bytree=w3["colsample_bytree"])
    log(f"stage 3 winner: gamma={w3['gamma']} colsample={w3['colsample_bytree']}")
    pd.DataFrame(s3).to_csv(OUT / "stage3.csv", index=False)

    # ---------- stage 4: class weight ----------
    s4 = []
    log("=== stage 4: scale_pos_weight multiplier (1.0 = negatives/positives) ===")
    for mult in ([1.0] if args.quick else [0.5, 1.0]):
        r = run_trial(Xtr, ytr, Xva, yva, lva, {**base, "spw_mult": mult}, 60, 300 if args.quick else 2500)
        r.update(spw_mult=mult); s4.append(r)
        log(f"  spw x{mult}: AUC-PR {r['val_aucpr']:.4f} AUC-ROC {r['val_auroc']:.4f} it={r['best_iter']}")
    w4 = max(s4, key=lambda r: r["val_aucpr"])
    pd.DataFrame(s4).to_csv(OUT / "stage4.csv", index=False)
    tuned = dict(base); tuned["spw_mult"] = w4["spw_mult"]; best_iter = w4["best_iter"]

    # ---------- feature-set ablation with the tuned parameters ----------
    log("=== feature-set ablation with tuned parameters ===")
    fs = []
    for name in ["f33", "f31", "f36x"]:
        cols = feats_for(name)
        p = {k: v for k, v in tuned.items()}
        r = run_trial(tr[cols], ytr, va[cols], yva, lva, p, 60, 300 if args.quick else 2500)
        r.update(feature_set=name, n_features=len(cols)); fs.append(r)
        log(f"  {name} ({len(cols)} inputs): AUC-PR {r['val_aucpr']:.4f} (24h {r['val_aucpr_l0']:.4f} / 48h {r['val_aucpr_l1']:.4f}) AUC-ROC {r['val_auroc']:.4f} it={r['best_iter']}")
    pd.DataFrame(fs).to_csv(OUT / "featureset.csv", index=False)
    top = max(r["val_aucpr"] for r in fs)
    # within-noise ties go to the smaller feature set (parsimony)
    chosen = min([r for r in fs if top - r["val_aucpr"] <= args.margin / 2], key=lambda r: r["n_features"])
    log(f"feature set chosen: {chosen['feature_set']} ({chosen['n_features']} inputs)")

    final = dict(
        created=pd.Timestamp.now().isoformat(), runtime_min=round((time.time() - t0) / 60, 1), device=DEV, quick=args.quick,
        selection_metric="mean over leads of AUC-PR, real-population res-5 validation 2023-24 (every %d-th day)" % args.stride,
        margin=args.margin,
        params={k: v for k, v in tuned.items() if k != "spw_mult"},
        spw_mult=tuned["spw_mult"],
        n_estimators=int(round(chosen["best_iter"] * 1.05)) + 1,       # +5%: final models see no early stopping
        feature_set=chosen["feature_set"],
        winners=dict(stage1=w1, stage2=w2, stage3=w3, stage4=w4, feature_sets=fs),
    )
    json.dump(final, open(MODELS / "tuned_params.json", "w"), indent=2, default=str)
    log(f"saved models/tuned_params.json | n_estimators={final['n_estimators']} | total {final['runtime_min']} min")
    log("DONE 02_tune_bit")


if __name__ == "__main__":
    main()
