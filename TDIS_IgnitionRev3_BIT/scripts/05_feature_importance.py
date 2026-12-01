"""
Step 5 -- feature importance of a trained variant on the real-population test years.

  * gain share (XGBoost built-in, mean over seeds)
  * single-feature permutation: drop in AUC-PR when one column is shuffled (500k random test hex-days, both leads)
  * group permutation: shuffle a whole group jointly (features substitute for each other, so groups are the honest view)
Writes results/feature_importance_<variant>.json, .md and figures/feature_importance_<variant>.png
Run:  python scripts/05_feature_importance.py --variant bit_best
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import argparse
import json
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.metrics import average_precision_score
from lib import *

ap = argparse.ArgumentParser()
ap.add_argument("--variant", default="bit_best", choices=["rev3", "bit_tuned", "bit_best"])
ap.add_argument("--n", type=int, default=500_000)
args = ap.parse_args()

GROUPS = {"static": STATIC12, "calendar": CAL6, "hrrr snapshot": SNAP4, "drought": DROUGHT1,
          "new fire-day HRRR (10)": NEW10, "interactions": list(INTERACTIONS), "lead flag": ["lead"]}


def main():
    v = args.variant
    dev = xgb_device()
    models, meta = load_models(MODELS / v, device=dev)
    feats = meta["features"]
    pn = pd.read_parquet(DATA / "panels.parquet")
    pn = pn[((pn.lead == 0) & pn.year.isin(TEST_YEARS[0])) | ((pn.lead == 1) & pn.year.isin(TEST_YEARS[1]))]
    smp = pn.sample(min(args.n, len(pn)), random_state=0).reset_index(drop=True)
    y = smp.y.values
    X = smp[feats].copy()
    base = average_precision_score(y, predict_mean(models, X, feats))
    log(f"{v}: baseline AUC-PR on {len(smp):,} sampled test hex-days = {base:.4f}")

    # gain
    gain = {}
    for m in models:
        for k, g in m.get_booster().get_score(importance_type="gain").items():
            gain[k] = gain.get(k, 0) + g / len(models)
    tot = sum(gain.values()); gain_share = {k: gain.get(k, 0.0) / tot for k in feats}

    rng = np.random.default_rng(0)
    def drop(cols):
        Xp = X.copy(); perm = rng.permutation(len(X))
        for c in cols:
            Xp[c] = X[c].values[perm]
        return base - average_precision_score(y, predict_mean(models, Xp, feats))

    single = {f: float(drop([f])) for f in feats}
    group = {g: float(drop([c for c in cols if c in feats])) for g, cols in GROUPS.items() if any(c in feats for c in cols)}
    res = dict(variant=v, sample_rows=int(len(smp)), baseline_auc_pr=round(float(base), 4),
               gain_share={k: round(x, 4) for k, x in sorted(gain_share.items(), key=lambda t: -t[1])},
               permutation_single={k: round(x, 5) for k, x in sorted(single.items(), key=lambda t: -t[1])},
               permutation_group={k: round(x, 5) for k, x in sorted(group.items(), key=lambda t: -t[1])})
    json.dump(res, open(RESULTS / f"feature_importance_{v}.json", "w"), indent=1)

    L = [f"# Feature importance -- {v}\n", f"Baseline AUC-PR {res['baseline_auc_pr']} on {len(smp):,} random test hex-days (both leads).\n",
         "## Groups (drop in AUC-PR when the group is shuffled jointly)\n", "| Group | Drop in AUC-PR |", "|---|---|"]
    L += [f"| {k} | {x} |" for k, x in res["permutation_group"].items()]
    L += ["", "## Features: permutation drop and gain share\n", "| Feature | Permutation drop in AUC-PR | Gain share |", "|---|---|---|"]
    for k in res["permutation_single"]:
        L.append(f"| `{k}` | {res['permutation_single'][k]} | {res['gain_share'][k]:.2%} |")
    open(RESULTS / f"feature_importance_{v}.md", "w", encoding="utf-8").write("\n".join(L))

    fig, ax = plt.subplots(1, 3, figsize=(17, 6.5))
    g = res["permutation_group"]; ax[0].barh(list(g)[::-1], list(g.values())[::-1], color="#2ca02c"); ax[0].set_title("Group permutation: drop in AUC-PR")
    top = list(res["permutation_single"].items())[:15][::-1]; ax[1].barh([k for k, _ in top], [x for _, x in top], color="#1f77b4"); ax[1].set_title("Top 15 features: permutation drop in AUC-PR")
    topg = list(res["gain_share"].items())[:15][::-1]; ax[2].barh([k for k, _ in topg], [x * 100 for _, x in topg], color="#ff7f0e"); ax[2].set_title("Top 15 features: gain share (%)")
    fig.suptitle(f"{v} feature importance"); fig.tight_layout(); fig.savefig(FIGS / f"feature_importance_{v}.png"); plt.close(fig)
    log(f"groups: {res['permutation_group']}")
    log("DONE 05_feature_importance")


if __name__ == "__main__":
    main()
