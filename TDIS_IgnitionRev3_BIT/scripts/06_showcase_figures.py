"""
Step 6 -- showcase figures (presentation quality) from the real-population results.

Reads results/scores/*.parquet, results/metrics.json, results/feature_importance_*.json, results/tuning/*.csv, models/*/operating_points.json
Writes results/showcase/F01 ... F13 .png  (200 dpi) and results/showcase/showcase_numbers.json
Run: python scripts/06_showcase_figures.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import json
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from sklearn.metrics import roc_curve, precision_recall_curve, roc_auc_score, average_precision_score
from lib import *

OUT = RESULTS / "showcase"; OUT.mkdir(parents=True, exist_ok=True)
C = {"rev3": "#1f77b4", "bit": "#2ca02c", "tdis": "#7f7f7f", "blend": "#9467bd", "v3": "#c44e52", "east": "#d62728", "west": "#1f77b4"}
plt.rcParams.update({"figure.dpi": 100, "savefig.dpi": 200, "font.size": 10, "axes.grid": True, "grid.alpha": 0.25,
                     "axes.spines.top": False, "axes.spines.right": False, "axes.titleweight": "bold", "axes.titlesize": 11})
LEAD = {0: "24-hour product", 1: "48-hour product"}


def save(fig, name):
    fig.savefig(OUT / name, bbox_inches="tight", facecolor="white"); plt.close(fig); log(f"  {name}")


def curve(x, y, n=1500):
    i = np.unique(np.linspace(0, len(x) - 1, n).astype(int)); return x[i], y[i]


def main():
    M = json.load(open(RESULTS / "metrics.json"))
    pn = pd.read_parquet(DATA / "panels.parquet", columns=["h3_5", "east_central", "ecoregion_code"]).drop_duplicates("h3_5").set_index("h3_5")
    hs = pd.read_parquet(ASSETS / "hex_static.parquet").set_index("h3_5")
    S = {}
    for v in ("rev3", "bit_best", "blend"):
        d = pd.read_parquet(RESULTS / "scores" / f"{v}.parquet")
        d["east"] = d.h3_5.map(pn.east_central).fillna(False).values
        d["west"] = d.h3_5.map(pn.ecoregion_code).isin([24, 25, 26, 27]).values
        S[v] = d
    served = pd.read_parquet(TDIS_SERVED_SCORES) if TDIS_SERVED_SCORES.exists() else None
    if served is not None:
        served["date"] = pd.to_datetime(served["date"]); served = served[served.h3_5.isin(pn.index) & served.date.dt.year.isin([2025, 2026])]
    NUM = {}

    def test(v, L):
        s = S[v]; return s[(s.lead == L) & s.year.isin(TEST_YEARS[L])]

    # ---------------- F01 pipeline diagram ---------------------------------------------------------
    fig, ax = plt.subplots(figsize=(12, 4.6)); ax.axis("off"); ax.set_xlim(0, 12); ax.set_ylim(0, 4.6)
    def box(x, y, w, h, txt, fc, ec="#333", fs=8.6, bold=False):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.03,rounding_size=0.08", fc=fc, ec=ec, lw=1.1))
        ax.text(x + w / 2, y + h / 2, txt, ha="center", va="center", fontsize=fs, fontweight="bold" if bold else "normal", wrap=True)
    def arrow(x1, y1, x2, y2):
        ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=13, lw=1.3, color="#444"))
    ax.text(0.05, 4.4, "INPUTS (known the day before)", fontsize=9, fontweight="bold", color="#444")
    ax.text(4.05, 4.4, "MODEL", fontsize=9, fontweight="bold", color="#444"); ax.text(7.25, 4.4, "CALIBRATE + SCORE", fontsize=9, fontweight="bold", color="#444"); ax.text(10.0, 4.4, "OUTPUT", fontsize=9, fontweight="bold", color="#444")
    box(0.05, 3.25, 3.55, 0.95, "HRRR forecasts (issued the day before)\n12Z run F24-F36  |  00Z run F36-F48\n4 snapshot + 10 fire-day features", "#dbe9f6")
    box(0.05, 2.2, 3.55, 0.85, "12 static layers: terrain, fuels, burn\nprobability, roads, powerlines, ecoregion", "#e8f3e0", fs=8.2)
    box(0.05, 1.35, 3.55, 0.65, "6 calendar features +\nweekly US Drought Monitor", "#f6eedb", fs=8.2)
    box(0.05, 0.4, 3.55, 0.75, "Labels: FPA-FOD fires (to 2020) + VIIRS\nsatellite fire detections; flares removed", "#f3dde0")
    box(4.05, 1.55, 2.7, 1.75, "ONE pooled XGBoost\n33 features + lead flag\n(0 = 24 h, 1 = 48 h)\n3 seeds averaged\n926,503 training rows", "#ffffff", bold=True)
    box(7.25, 2.35, 2.35, 1.0, "Isotonic calibrator\nper lead (fit 2023-24)\nraw score -> probability", "#ffffff")
    box(7.25, 1.1, 2.35, 1.0, "Threshold policy\nchosen on validation\n(recall-first)", "#ffffff")
    box(10.0, 2.35, 1.9, 1.0, "24-hour map\n(next day)", "#dff0d8", bold=True); box(10.0, 1.1, 1.9, 1.0, "48-hour map\n(day after)", "#dff0d8", bold=True)
    for y in (3.7, 2.62, 1.67, 0.77): arrow(3.6, y, 4.05, 2.4)
    arrow(6.75, 2.4, 7.25, 2.85); arrow(9.6, 2.85, 10.0, 2.85); arrow(9.6, 1.6, 10.0, 1.6); arrow(8.42, 2.35, 8.42, 2.1)
    ax.add_patch(FancyBboxPatch((4.05, 0.08), 7.85, 0.95, boxstyle="round,pad=0.03,rounding_size=0.08", fc="#fffbe6", ec="#b59b00", lw=1))
    ax.text(7.98, 0.55, "Rev3 (Texas team): fixed recipe, depth 9, 1,000 trees\nBIT retrain: 43-trial search on the real-population validation, feature-set test,\nthresholds picked on validation. Same data and same test years, so results compare directly.", ha="center", va="center", fontsize=8)
    save(fig, "F01_pipeline.png")

    # ---------------- F02 ROC ---------------------------------------------------------------------
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.6))
    t0 = test("rev3", 0); t0b = test("bit_best", 0); k = t0.year.isin([2025, 2026]).values
    jk = t0[k][["h3_5", "date", "y", "score"]].reset_index(drop=True)
    kb = t0b[k][["score"]].reset_index(drop=True).rename(columns={"score": "bit"})
    jj = pd.concat([jk, kb], axis=1)
    if served is not None:
        jj = jj.merge(served[["h3_5", "date", "p"]], on=["h3_5", "date"], how="left")
    for lab, col, c in (("Rev3 recipe", "score", C["rev3"]), ("BIT retrain", "bit", C["bit"])) + ((("TDIS served model", "p", C["tdis"]),) if served is not None else ()):
        f, t_, _ = roc_curve(jj.y, jj[col]); x_, y_ = curve(f, t_); a = roc_auc_score(jj.y, jj[col]); NUM[f"roc24_2526_{col}"] = round(float(a), 4)
        ax[0].plot(x_, y_, c=c, lw=2, label=f"{lab}  AUC {a:.3f}")
    ax[0].plot([0, 1], [0, 1], "--", c="#999"); ax[0].set(title="24-hour product, 2025-26 Texas hex-days\n(same rows for all three)", xlabel="false positive rate", ylabel="recall"); ax[0].legend(loc="lower right", fontsize=8.5)
    t1 = test("rev3", 1); t1b = test("bit_best", 1)
    for lab, d, c in (("Rev3 recipe", t1, C["rev3"]), ("BIT retrain", t1b, C["bit"])):
        f, t_, _ = roc_curve(d.y, d.score); x_, y_ = curve(f, t_); ax[1].plot(x_, y_, c=c, lw=2, label=f"{lab}  AUC {roc_auc_score(d.y, d.score):.3f}")
    ax[1].plot([0, 1], [0, 1], "--", c="#999"); ax[1].set(title="48-hour product, 2025-26", xlabel="false positive rate", ylabel="recall"); ax[1].legend(loc="lower right", fontsize=8.5)
    for lab, m, c in (("All Texas", np.ones(len(t0), bool), "k"), ("East / central", t0.east.values, C["east"]), ("West / plains", t0.west.values, C["west"])):
        f, t_, _ = roc_curve(t0.y.values[m], t0.score.values[m]); x_, y_ = curve(f, t_); ax[2].plot(x_, y_, c=c, lw=2, label=f"{lab}  AUC {roc_auc_score(t0.y.values[m], t0.score.values[m]):.3f}")
    ax[2].plot([0, 1], [0, 1], "--", c="#999"); ax[2].set(title="24-hour product by region (Rev3 recipe)", xlabel="false positive rate", ylabel="recall"); ax[2].legend(loc="lower right", fontsize=8.5)
    fig.tight_layout(); save(fig, "F02_roc_curves.png")

    # ---------------- F03 PR + recall vs flagged -----------------------------------------------------
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.6))
    for L, a_ in ((0, ax[0]), (1, ax[1])):
        for lab, v, c in (("Rev3 recipe", "rev3", C["rev3"]), ("BIT retrain", "bit_best", C["bit"])):
            d = test(v, L); p, r, _ = precision_recall_curve(d.y, d.score); x_, y_ = curve(r[::-1], p[::-1])
            a_.plot(x_, y_, c=c, lw=2, label=f"{lab}  AUC-PR {average_precision_score(d.y, d.score):.3f}")
        a_.axhline(d.y.mean(), ls="--", c="#999", label=f"no-skill (base rate {d.y.mean():.3f})"); a_.set(title=f"Precision-recall, {LEAD[L]}", xlabel="recall", ylabel="precision", ylim=(0, 0.5)); a_.legend(fontsize=8.5)
    for L, ls in ((0, "-"), (1, "--")):
        d = test("rev3", L); y, p = d.y.values, d.score.values; o = np.argsort(-p, kind="stable"); cum = np.cumsum(y[o]) / y.sum(); n = len(y); xs = np.linspace(0.002, 1, 400)
        ax[2].plot(xs, cum[(xs * n).astype(int).clip(1, n) - 1], c=C["rev3"], ls=ls, lw=2, label=LEAD[L])
    ax[2].plot([0, 1], [0, 1], ":", c="#999", label="random flagging"); ax[2].set(title="Recall vs share of hex-days flagged", xlabel="share of hex-days flagged (highest scores first)", ylabel="recall"); ax[2].legend(fontsize=8.5)
    fig.tight_layout(); save(fig, "F03_precision_recall.png")

    # ---------------- F04 comparison bars -----------------------------------------------------------
    pub = {0: dict(roc=0.7527, pr=0.1048), 1: dict(roc=0.7616, pr=0.1113)}
    fig, ax = plt.subplots(2, 2, figsize=(13, 7))
    for L in (0, 1):
        names, roc, pr, cols, hatch = [], [], [], [], []
        if L == 0 and served is not None:
            sj = M["vs_tdis_served"]["same_rows_texas_hexes_2025_26_lead0"]["rev3"]["served"]
            names.append("TDIS served\n(2025-26)"); roc.append(sj["auc_roc"]); pr.append(sj["auc_pr"]); cols.append(C["tdis"]); hatch.append("")
        if L == 0:
            names.append("BIT V3\n(earlier)"); roc.append(0.6438); pr.append(0.0508); cols.append(C["v3"]); hatch.append("//")
        names += ["Rev3\npublished", "Rev3 recipe\n(our replica)", "BIT retrain\n(tuned)", "Blend"]
        roc += [pub[L]["roc"], M["leads"]["rev3"][str(L)]["test"]["combined"]["auc_roc"], M["leads"]["bit_best"][str(L)]["test"]["combined"]["auc_roc"], M["leads"]["blend"][str(L)]["test"]["combined"]["auc_roc"]]
        pr += [pub[L]["pr"], M["leads"]["rev3"][str(L)]["test"]["combined"]["auc_pr"], M["leads"]["bit_best"][str(L)]["test"]["combined"]["auc_pr"], M["leads"]["blend"][str(L)]["test"]["combined"]["auc_pr"]]
        cols += ["#9ecae1", C["rev3"], C["bit"], C["blend"]]; hatch += ["", "", "", ""]
        for a_, vals, lab, lo in ((ax[L, 0], roc, "AUC-ROC", 0.6), (ax[L, 1], pr, "AUC-PR", 0.0)):
            bars = a_.bar(names, vals, color=cols, edgecolor="#333")
            for b_, h_ in zip(bars, hatch): b_.set_hatch(h_)
            for i, x in enumerate(vals): a_.text(i, x, f"{x:.3f}" if lab == "AUC-ROC" else f"{x:.4f}", ha="center", va="bottom", fontsize=8.5)
            a_.set_ylim(lo, max(vals) * 1.06); a_.set_title(f"{lab} - {LEAD[L]}"); a_.tick_params(axis="x", labelsize=8)
    fig.text(0.5, -0.01, "Rev3 / BIT / blend: test years, all Texas hex-days (24 h: 2025, 2020, 2026; 48 h: 2025, 2026). TDIS served: same Texas hex-days, 2025-26 only. "
             "BIT V3: different, smaller sample (not directly comparable).", ha="center", fontsize=8, style="italic")
    fig.tight_layout(); save(fig, "F04_model_comparison.png")

    # ---------------- F05 feature importance --------------------------------------------------------
    fi = {v: json.load(open(RESULTS / f"feature_importance_{v}.json")) for v in ("rev3", "bit_best")}
    fig, ax = plt.subplots(1, 3, figsize=(16, 5.4), gridspec_kw={"width_ratios": [1, 1.1, 1.1]})
    g = fi["rev3"]["permutation_group"]; gl = [k for k in g if k != "lead flag"][::-1]; yy = np.arange(len(gl))
    ax[0].barh(yy + 0.2, [fi["rev3"]["permutation_group"][k] for k in gl], 0.38, color=C["rev3"], label="Rev3 recipe")
    ax[0].barh(yy - 0.2, [fi["bit_best"]["permutation_group"][k] for k in gl], 0.38, color=C["bit"], label="BIT retrain")
    ax[0].set_yticks(yy); ax[0].set_yticklabels(gl); ax[0].set(title="Feature GROUPS\n(drop in AUC-PR when shuffled)"); ax[0].legend(fontsize=8.5)
    top = list(fi["bit_best"]["permutation_single"].items())[:12][::-1]; ax[1].barh([k for k, _ in top], [x for _, x in top], color=C["bit"]); ax[1].set(title="Top 12 single features\n(permutation drop in AUC-PR)")
    tg = list(fi["bit_best"]["gain_share"].items())[:12][::-1]; ax[2].barh([k for k, _ in tg], [x * 100 for _, x in tg], color="#ff7f0e"); ax[2].set(title="Top 12 features by model gain\n(share of total, %)")
    fig.tight_layout(); save(fig, "F05_feature_importance.png")
    NUM["importance_groups_rev3"] = fi["rev3"]["permutation_group"]; NUM["importance_groups_bit"] = fi["bit_best"]["permutation_group"]

    # ---------------- F06 tuning --------------------------------------------------------------------
    s1 = pd.read_csv(RESULTS / "tuning" / "stage1.csv"); fs = pd.read_csv(RESULTS / "tuning" / "featureset.csv")
    allt = {f"stage {i}": pd.read_csv(RESULTS / "tuning" / f"stage{i}.csv").val_aucpr.values for i in (1, 2, 3, 4)}
    pv = pd.read_parquet(DATA / "panels.parquet", columns=["date", "year", "lead"]).query("year in @VAL_YEARS")
    keep_days = set(np.sort(pv.date.unique())[::3])
    base_pr = []
    for L in (0, 1):
        s = S["rev3"]; s = s[(s.lead == L) & s.year.isin(VAL_YEARS) & s.date.isin(keep_days)]; base_pr.append(average_precision_score(s.y, s.score))
    base_val = float(np.mean(base_pr)); NUM["rev3_recipe_val_aucpr_tuning_subset"] = round(base_val, 4)
    fig, ax = plt.subplots(1, 3, figsize=(15.5, 4.8))
    piv = s1.pivot(index="depth", columns="mcw", values="val_aucpr"); im = ax[0].imshow(piv.values, cmap="YlGn", aspect="auto")
    ax[0].set_xticks(range(len(piv.columns))); ax[0].set_xticklabels(piv.columns); ax[0].set_yticks(range(len(piv.index))); ax[0].set_yticklabels(piv.index)
    for i in range(piv.shape[0]):
        for j in range(piv.shape[1]): ax[0].text(j, i, f"{piv.values[i, j]:.4f}", ha="center", va="center", fontsize=8)
    ax[0].set(title="Stage 1: tree depth x min child weight\n(validation AUC-PR)", xlabel="min_child_weight", ylabel="max_depth"); ax[0].grid(False)
    for i, (k_, v_) in enumerate(allt.items()): ax[1].scatter(np.full(len(v_), i) + np.random.default_rng(i).uniform(-0.12, 0.12, len(v_)), v_, c=C["bit"], s=34, alpha=0.8)
    ax[1].axhline(base_val, c=C["rev3"], lw=2, ls="--", label=f"Rev3 recipe, same validation days ({base_val:.4f})")
    ax[1].set_xticks(range(len(allt))); ax[1].set_xticklabels(list(allt)); ax[1].set(title="All 40 tuning trials\n(validation AUC-PR)", ylabel="validation AUC-PR"); ax[1].legend(fontsize=8)
    ax[2].bar(["f33\n(Rev3, 33+lead)", "f31\n(drop 2 dead)", "f36x\n(+5 interactions)"], fs.val_aucpr, color=["#2ca02c", "#bdbdbd", "#bdbdbd"], edgecolor="#333")
    for i, x in enumerate(fs.val_aucpr): ax[2].text(i, x, f"{x:.4f}", ha="center", va="bottom")
    ax[2].set_ylim(0.098, 0.108); ax[2].set(title="Feature-set test with tuned settings\n(validation AUC-PR)")
    fig.tight_layout(); save(fig, "F06_tuning.png")

    # ---------------- F07 operating points + F08 confusion --------------------------------------------
    ops = {L: M["leads"]["rev3"][str(L)]["operating_points_test"] for L in (0, 1)}
    fig, ax = plt.subplots(1, 2, figsize=(12.5, 4.6))
    for L, ls in ((0, "-"), (1, "--")):
        d = test("rev3", L); y, p = d.y.values, d.score.values; o = np.argsort(-p, kind="stable"); cum = np.cumsum(y[o]) / y.sum(); n = len(y); xs = np.linspace(0.002, 1, 400)
        ax[0].plot(xs, cum[(xs * n).astype(int).clip(1, n) - 1], c=C["rev3"], ls=ls, lw=1.8, label=LEAD[L])
        for key, lab, mk in (("best_f1_on_val", "best F1", "o"), ("recall_50_on_val", "50%", "s"), ("recall_70_on_val", "70%", "^"), ("recall_80_on_val", "80%", "D"), ("recall_90_on_val", "90%", "P")):
            o_ = ops[L][key]; ax[0].scatter(o_["flagged_share"], o_["recall"], marker=mk, s=60, c="#d62728" if L == 0 else "#ff9896", zorder=5, edgecolor="k")
            if L == 0: ax[0].annotate(lab, (o_["flagged_share"], o_["recall"]), textcoords="offset points", xytext=(6, -12), fontsize=8)
    ax[0].plot([0, 1], [0, 1], ":", c="#999"); ax[0].set(title="Operating points (thresholds picked on validation,\nmeasured on test)", xlabel="share of hex-days flagged", ylabel="recall"); ax[0].legend(fontsize=8.5)
    lab = ["best F1", "recall 50%", "recall 70%", "recall 80%", "recall 90%"]; keys = ["best_f1_on_val", "recall_50_on_val", "recall_70_on_val", "recall_80_on_val", "recall_90_on_val"]
    xx = np.arange(5)
    ax[1].bar(xx - 0.2, [ops[0][k]["precision"] * 100 for k in keys], 0.4, color=C["rev3"], label="24-hour precision (%)"); ax[1].bar(xx + 0.2, [ops[1][k]["precision"] * 100 for k in keys], 0.4, color="#9ecae1", label="48-hour precision (%)")
    for i, k in enumerate(keys): ax[1].text(i - 0.2, ops[0][k]["precision"] * 100, f"{ops[0][k]['precision'] * 100:.1f}", ha="center", va="bottom", fontsize=8)
    ax2 = ax[1].twinx(); ax2.plot(xx, [ops[0][k]["flagged_share"] * 100 for k in keys], "o-", c="#d62728", label="24-hour share flagged (%)"); ax2.set_ylabel("share of hex-days flagged (%)", color="#d62728"); ax2.grid(False)
    ax[1].set_xticks(xx); ax[1].set_xticklabels(lab); ax[1].set(title="What each policy costs: precision and share of map flagged", ylabel="precision (%)")
    h1, l1 = ax[1].get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels(); ax[1].legend(h1 + h2, l1 + l2, fontsize=8, loc="upper right")
    fig.tight_layout(); save(fig, "F07_operating_points.png")
    fig, ax = plt.subplots(1, 2, figsize=(10.5, 4.2))
    for a_, key, ttl in ((ax[0], "best_f1_on_val", "Best-F1 policy"), (ax[1], "recall_80_on_val", "Recall-80% policy")):
        o_ = ops[0][key]; mat = np.array([[o_["tn"], o_["fp"]], [o_["fn"], o_["tp"]]]); a_.imshow(np.log10(mat + 1), cmap="Blues"); a_.grid(False)
        for i in range(2):
            for j in range(2): a_.text(j, i, f"{mat[i, j]:,}", ha="center", va="center", fontsize=11, color="white" if mat[i, j] > mat.max() * 0.3 else "black", fontweight="bold")
        a_.set(xticks=[0, 1], yticks=[0, 1], xticklabels=["predicted no fire", "predicted fire"], yticklabels=["actual no fire", "actual fire"], title=f"{ttl}\nrecall {o_['recall']:.2f}, precision {o_['precision']:.3f}, flags {o_['flagged_share']:.0%}")
    fig.suptitle("Confusion matrices, 24-hour product, test years (2.40M hex-days, 71,057 fires)", fontsize=10); fig.tight_layout(); save(fig, "F08_confusion_matrices.png")

    # ---------------- F09 calibration ----------------------------------------------------------------
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.4))
    for L, a_ in ((0, ax[0]), (1, ax[1])):
        d = test("rev3", L); q = pd.qcut(d.score, 12, duplicates="drop"); g_ = d.groupby(q, observed=True).agg(cal=("cal", "mean"), obs=("y", "mean"), raw=("score", "mean"))
        a_.plot(g_.obs, g_.cal, "o-", c=C["rev3"], lw=2, label="calibrated probability"); mx = max(g_.obs.max(), g_.cal.max()) * 1.08; a_.plot([0, mx], [0, mx], ":", c="k", label="perfect")
        a_.set(title=f"Reliability, {LEAD[L]}\nECE {M['leads']['rev3'][str(L)]['calibration']['calibrated']['ece']}", xlabel="observed fire rate", ylabel="predicted probability"); a_.legend(fontsize=8.5)
    fig.tight_layout(); save(fig, "F09_calibration.png")

    # ---------------- F10 East vs West ---------------------------------------------------------------
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.5))
    R = {L: M["leads"]["rev3"][str(L)]["regions"] for L in (0, 1)}; xx = np.arange(2)
    ax[0].bar(xx - 0.2, [R[L]["East/central"]["auc_roc"] for L in (0, 1)], 0.4, color=C["east"], label="East / central"); ax[0].bar(xx + 0.2, [R[L]["West/plains"]["auc_roc"] for L in (0, 1)], 0.4, color=C["west"], label="West / plains")
    for i, L in enumerate((0, 1)):
        ax[0].text(i - 0.2, R[L]["East/central"]["auc_roc"], f"{R[L]['East/central']['auc_roc']:.3f}", ha="center", va="bottom"); ax[0].text(i + 0.2, R[L]["West/plains"]["auc_roc"], f"{R[L]['West/plains']['auc_roc']:.3f}", ha="center", va="bottom")
    ax[0].set_xticks(xx); ax[0].set_xticklabels(["24-hour", "48-hour"]); ax[0].set_ylim(0.5, 0.95); ax[0].set(title="AUC-ROC by region (Rev3 recipe)"); ax[0].legend(fontsize=8.5)
    rec = {}
    for L in (0, 1):
        d = test("rev3", L); th = json.load(open(MODELS / "rev3" / "operating_points.json"))[str(L)]["recall_80_on_val"]
        for nm, m in (("East/central", d.east.values), ("West/plains", d.west.values)):
            f = d.score.values[m] >= th; rec[(L, nm)] = (float((f & (d.y.values[m] == 1)).sum() / d.y.values[m].sum()), float(f.mean()), float(d.y.values[m].sum()))
    ax[1].bar(xx - 0.2, [rec[(L, "East/central")][0] for L in (0, 1)], 0.4, color=C["east"]); ax[1].bar(xx + 0.2, [rec[(L, "West/plains")][0] for L in (0, 1)], 0.4, color=C["west"])
    for i, L in enumerate((0, 1)):
        ax[1].text(i - 0.2, rec[(L, "East/central")][0], f"{rec[(L, 'East/central')][0]:.2f}\n(flags {rec[(L, 'East/central')][1]:.0%})", ha="center", va="bottom", fontsize=8.5)
        ax[1].text(i + 0.2, rec[(L, "West/plains")][0], f"{rec[(L, 'West/plains')][0]:.2f}\n(flags {rec[(L, 'West/plains')][1]:.0%})", ha="center", va="bottom", fontsize=8.5)
    ax[1].set_xticks(xx); ax[1].set_xticklabels(["24-hour", "48-hour"]); ax[1].set_ylim(0, 1.05); ax[1].set(title="Recall at the same threshold (recall-80% policy)\n(share of that region's hex-days flagged)")
    fr = [rec[(0, "East/central")][2], rec[(0, "West/plains")][2]]; other = int(test("rev3", 0).y.sum() - sum(fr))
    vals_, labs_, cols_ = fr + ([other] if other > 0 else []), ["East / central", "West / plains"] + (["other ecoregions"] if other > 0 else []), [C["east"], C["west"]] + (["#cccccc"] if other > 0 else [])
    ax[2].pie(vals_, labels=labs_, colors=cols_, autopct=lambda p: f"{p:.0f}%", startangle=90, textprops={"fontsize": 9}); ax[2].set(title="Where the test-year fires are (24-hour)")
    fig.tight_layout(); save(fig, "F10_east_vs_west.png")
    NUM["recall80_by_region"] = {f"lead{L}_{nm}": dict(recall=round(v[0], 3), flagged=round(v[1], 3), fires=int(v[2])) for (L, nm), v in rec.items()}
    NUM["fires_share_24h"] = dict(east=round(fr[0] / test("rev3", 0).y.sum(), 3), west=round(fr[1] / test("rev3", 0).y.sum(), 3))

    # ---------------- F11 maps -----------------------------------------------------------------------
    d = test("rev3", 0)
    gp = d.groupby("h3_5").agg(rate=("y", "mean"), pred=("cal", "mean"), fires=("y", "sum"), n=("y", "size"))
    def hex_auc(x):
        return roc_auc_score(x.y, x.score) if 20 <= x.y.sum() <= len(x) - 20 else np.nan
    gp["auc"] = d.groupby("h3_5")[["y", "score"]].apply(hex_auc)
    gp = gp.join(hs[["lat", "lon"]])
    fig, ax = plt.subplots(1, 3, figsize=(16.5, 5.3))
    for a_, col, ttl, cm, vmax in ((ax[0], "rate", "Observed fire rate per hexagon-day", "YlOrRd", 0.12), (ax[1], "pred", "Model mean predicted probability", "YlOrRd", 0.12), (ax[2], "auc", "Within-hexagon AUC-ROC\n(can it pick the fire days?)", "RdYlGn", None)):
        kw = dict(vmin=0.5, vmax=0.8) if col == "auc" else dict(vmin=0, vmax=vmax)
        sc = a_.scatter(gp.lon, gp.lat, c=gp[col], s=26, cmap=cm, marker="h", **kw); a_.set_aspect(1 / np.cos(np.radians(31))); a_.set_title(ttl); a_.grid(False); a_.set_xlabel("longitude"); a_.set_ylabel("latitude")
        plt.colorbar(sc, ax=a_, shrink=0.8)
    fig.suptitle("24-hour product, test years, one dot per res-5 hexagon (grey/blank = too few fire days for AUC)", fontsize=10); fig.tight_layout(); save(fig, "F11_spatial_maps.png")
    NUM["hex_auc_median"] = round(float(gp.auc.median()), 3)
    ee = gp.join(pn[["east_central"]]); NUM["hex_auc_median_east"] = round(float(ee[ee.east_central == True].auc.median()), 3); NUM["hex_auc_median_west"] = round(float(ee[ee.east_central == False].auc.median()), 3)

    # ---------------- F12 seasonality ----------------------------------------------------------------
    d = test("rev3", 0).copy(); d["month"] = d.date.dt.month
    rows = []
    for mth, g_ in d.groupby("month"):
        for nm in ("east", "west"):
            x = g_[g_[nm]]; rows.append(dict(month=mth, region=nm, rate=x.y.mean(), auc=roc_auc_score(x.y, x.score) if 0 < x.y.sum() < len(x) else np.nan))
    sm = pd.DataFrame(rows)
    fig, ax = plt.subplots(1, 2, figsize=(12.5, 4.3))
    for nm, c in (("east", C["east"]), ("west", C["west"])):
        z = sm[sm.region == nm]; ax[0].plot(z.month, z.rate * 100, "o-", c=c, lw=2, label="East / central" if nm == "east" else "West / plains"); ax[1].plot(z.month, z.auc, "o-", c=c, lw=2, label="East / central" if nm == "east" else "West / plains")
    ax[0].set(title="Fire rate by month (% of hex-days with a fire)", xlabel="month", ylabel="%"); ax[1].set(title="AUC-ROC by month (24-hour, Rev3 recipe)", xlabel="month", ylabel="AUC-ROC", ylim=(0.5, 0.95))
    for a_ in ax: a_.set_xticks(range(1, 13)); a_.legend(fontsize=8.5)
    fig.tight_layout(); save(fig, "F12_seasonality.png")
    NUM["monthly"] = sm.round(4).to_dict("records")

    # ---------------- F13 stability per year ---------------------------------------------------------
    fig, ax = plt.subplots(1, 2, figsize=(12, 4))
    for L, a_ in ((0, ax[0]), (1, ax[1])):
        yrs = [str(y) for y in VAL_YEARS] + [str(y) for y in sorted(TEST_YEARS[L])]; xx = np.arange(len(yrs))
        for k_, (lab, v, c) in enumerate((("Rev3 recipe", "rev3", C["rev3"]), ("BIT retrain", "bit_best", C["bit"]))):
            vals = [M["leads"][v][str(L)]["validation" if int(y) in VAL_YEARS else "test"][y]["auc_roc"] for y in yrs]
            a_.bar(xx + (k_ - 0.5) * 0.38, vals, 0.38, color=c, label=lab)
            for i, x in enumerate(vals): a_.text(i + (k_ - 0.5) * 0.38, x, f"{x:.3f}", ha="center", va="bottom", fontsize=7.5)
        a_.set_xticks(xx); a_.set_xticklabels([f"{y}\n(val)" if int(y) in VAL_YEARS else f"{y}\n(test)" for y in yrs]); a_.set_ylim(0.70, 0.80); a_.set(title=f"AUC-ROC by year, {LEAD[L]}"); a_.legend(fontsize=8.5)
    fig.tight_layout(); save(fig, "F13_per_year.png")

    json.dump(NUM, open(OUT / "showcase_numbers.json", "w"), indent=1, default=str)
    log("DONE 06_showcase_figures -> results/showcase/")


if __name__ == "__main__":
    main()
