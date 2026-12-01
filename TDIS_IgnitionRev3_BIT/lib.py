"""Shared helpers: device choice, feature engineering, metrics, calibration, model IO."""
import json
import time
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import average_precision_score, roc_auc_score, precision_recall_curve
from config import *


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def xgb_device():
    """'cuda' if a GPU works, else 'cpu'. Force CPU with env XGB_DEVICE=cpu."""
    import os
    if os.environ.get("XGB_DEVICE") == "cpu":
        return "cpu"
    try:
        m = xgb.XGBClassifier(n_estimators=2, device="cuda", tree_method="hist")
        m.fit(np.random.rand(64, 3), np.r_[np.zeros(32), np.ones(32)].astype(int))
        return "cuda"
    except Exception:
        return "cpu"


def add_engineered(df):
    """Add our interaction terms (float32). Safe to call twice."""
    for name, (a, b) in INTERACTIONS.items():
        if name not in df:
            df[name] = (df[a].astype("float64") * df[b].astype("float64")).astype("float32")
    return df


def feats_for(set_name):
    return FEATURE_SETS[set_name] + ["lead"]


# ---- metrics ------------------------------------------------------------------------------------------
def summarize(y, p, thresholds=THRESHOLDS, budgets=BUDGETS, extended=True):
    """Real-population metrics for one set of hex-days. y in {0,1}; p = score (raw or calibrated)."""
    y = np.asarray(y).astype(np.int8)
    p = np.asarray(p, dtype="float64")
    base = float(y.mean())
    out = dict(hex_days=int(len(y)), fires=int(y.sum()), base_rate=round(base, 5))
    if y.sum() == 0 or y.sum() == len(y):
        return out
    out["auc_roc"] = round(float(roc_auc_score(y, p)), 4)
    out["auc_pr"] = round(float(average_precision_score(y, p)), 4)
    out["lift"] = round(out["auc_pr"] / base, 3)          # AUC-PR / base rate (same definition as the TDIS README)
    if not extended:
        return out
    th = {}
    P = float(y.sum())
    for t in thresholds:
        f = p >= t
        tp = float((f & (y == 1)).sum())
        rec, pre = tp / P, tp / max(f.sum(), 1)
        th[str(t)] = dict(recall=round(rec, 4), precision=round(pre, 4),
                          f1=round(2 * pre * rec / max(pre + rec, 1e-12), 4), flagged_share=round(float(f.mean()), 4))
    out["thresholds"] = th
    prec, rec, thr = precision_recall_curve(y, p)
    f1 = 2 * prec * rec / np.maximum(prec + rec, 1e-12)
    i = int(np.nanargmax(f1[:-1]))
    out["best_f1"] = dict(threshold=round(float(thr[i]), 4), f1=round(float(f1[i]), 4),
                          precision=round(float(prec[i]), 4), recall=round(float(rec[i]), 4))
    order = np.argsort(-p, kind="stable")
    cum = np.cumsum(y[order])
    n = len(y)
    out["recall_at_budget"] = {f"{int(round(b * 100))}%": dict(recall=round(float(cum[max(int(n * b), 1) - 1] / P), 4),
                                                                precision=round(float(cum[max(int(n * b), 1) - 1] / max(int(n * b), 1)), 4))
                               for b in budgets}
    return out


def confusion(y, p, thr):
    y = np.asarray(y).astype(int)
    f = np.asarray(p) >= thr
    tp = int((f & (y == 1)).sum()); fp = int((f & (y == 0)).sum())
    fn = int((~f & (y == 1)).sum()); tn = int((~f & (y == 0)).sum())
    return dict(threshold=round(float(thr), 4), tn=tn, fp=fp, fn=fn, tp=tp,
                precision=round(tp / max(tp + fp, 1), 4), recall=round(tp / max(tp + fn, 1), 4),
                accuracy=round((tp + tn) / len(y), 4))


def ece_brier(y, p, bins=10):
    y = np.asarray(y, dtype="float64"); p = np.asarray(p, dtype="float64")
    brier = float(np.mean((p - y) ** 2))
    idx = np.clip(np.digitize(p, np.linspace(0, 1, bins + 1)) - 1, 0, bins - 1)
    ece = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            ece += m.mean() * abs(p[m].mean() - y[m].mean())
    return round(float(ece), 5), round(brier, 5)


def fit_isotonic(score_val, y_val):
    return IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(score_val, y_val)


# ---- model IO -----------------------------------------------------------------------------------------
def load_models(model_dir, device="cpu", n_jobs=-1):
    """Load every seed model in a bundle directory -> list of XGBClassifier."""
    meta = json.load(open(model_dir / "bundle.json"))
    ms = []
    for sd in meta["seeds"]:
        m = xgb.XGBClassifier()
        m.load_model(str(model_dir / f"seed{sd}.json"))
        m.set_params(device=device, n_jobs=n_jobs)
        assert m.get_booster().feature_names == meta["features"], "feature order mismatch"
        ms.append(m)
    return ms, meta


def predict_mean(models, X, features):
    X = X[features]
    return np.mean([m.predict_proba(X)[:, 1] for m in models], axis=0).astype("float32")
