"""
Step 4 -- evaluate every trained variant on the REAL POPULATION (every Texas res-5 hexagon, every day).

For each variant and each lead (24 h, 48 h):
  * AUC-ROC, AUC-PR, lift (= AUC-PR / base rate), recall / precision / F1 / share flagged at raw thresholds 0.3-0.9
  * per year, validation vs test, East/central vs West/plains
  * recall at fixed flagged budgets (1% ... 50% of hex-days)
  * OPERATING POINTS CHOSEN ON VALIDATION (2023-24) and applied to the untouched test years: best-F1 threshold and the
    thresholds that reach 50/70/80/90% recall   <- the numbers that matter for deployment
  * confusion matrices, calibration (ECE, Brier raw vs calibrated)
  * paired week-block bootstrap of every variant against the Rev3 replica
  * same-rows comparison with the TDIS served model (2025-26, Texas hexes)
Writes: results/metrics.json, results/EVALUATION_SUMMARY.md, results/figures/*.png
Run:  python scripts/04_evaluate.py            (add --boot 20 for a faster bootstrap)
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
from sklearn.metrics import roc_curve, precision_recall_curve, precision_recall_curve
from lib import *

ap = argparse.ArgumentParser()
ap.add_argument("--boot", type=int, default=60, help="bootstrap resamples (week blocks)")
args = ap.parse_args()
SC = RESULTS / "scores"
ORDER = ["rev3", "bit_tuned", "bit_best", "blend"]
COL = {"rev3": "#1f77b4", "bit_tuned": "#ff7f0e", "bit_best": "#2ca02c", "blend": "#9467bd", "tdis": "#7f7f7f"}
plt.rcParams.update({"figure.dpi": 110, "axes.grid": True, "grid.alpha": 0.25, "font.size": 9})


def fast_ap_auc(y, s):
    """AP and AUC-ROC from one sort (continuous scores; ties negligible). Used only inside the bootstrap."""
    o = np.argsort(-s, kind="stable"); yo = y[o]; tp = np.cumsum(yo); P = yo.sum(); N = len(yo) - P
    k = np.flatnonzero(yo == 1)
    ap_ = float((tp[k] / (k + 1)).sum() / P)
    auc = float(1.0 - ((k - np.arange(P)).sum()) / (P * N))        # fraction of (pos, neg) pairs ranked correctly
    return ap_, auc


def thr_for_recall(y, s, target):
    o = np.argsort(-s, kind="stable"); cum = np.cumsum(y[o]) / y.sum()
    return float(s[o][min(np.searchsorted(cum, target), len(s) - 1)])


def best_f1_thr(y, s):
    prec, rec, thr = precision_recall_curve(y, s)
    f1 = 2 * prec * rec / np.maximum(prec + rec, 1e-12)
    return float(thr[int(np.nanargmax(f1[:-1]))])


def curve(x, y, n=1500):
    i = np.unique(np.linspace(0, len(x) - 1, n).astype(int))
    return x[i], y[i]


def main():
    pn_meta = pd.read_parquet(DATA / "panels.parquet", columns=["h3_5", "date", "lead", "east_central", "ecoregion_code"])
    hexinfo = pn_meta.drop_duplicates("h3_5").set_index("h3_5")[["east_central", "ecoregion_code"]]
    variants = [v for v in ORDER if (SC / f"{v}.parquet").exists()]
    assert variants, "no score files found: run 03_train.py first"
    log(f"variants found: {variants}")
    S = {v: pd.read_parquet(SC / f"{v}.parquet") for v in variants}
    for v in variants:
        S[v]["east"] = S[v].h3_5.map(hexinfo.east_central).fillna(False).values
        S[v]["west"] = S[v].h3_5.map(hexinfo.ecoregion_code).isin([24, 25, 26, 27]).values

    M = {"variants": variants, "descriptions": {v: VARIANTS[v] for v in variants}, "leads": {}}
    quick = False
    for v in variants:
        try:
            quick = quick or json.load(open(MODELS / v / "bundle.json")).get("quick", False)
        except Exception:
            pass
    M["warning_quick_models"] = bool(quick)
    if quick:
        log("WARNING: at least one bundle was trained with --quick (150 trees, 1 seed): numbers are NOT final")

    # ---------------- per variant / lead metrics ----------------------------------------------------
    for v in variants:
        M["leads"][v] = {}
        for L in (0, 1):
            s = S[v][S[v].lead == L]
            V = s[s.year.isin(VAL_YEARS)]; T = s[s.year.isin(TEST_YEARS[L])]
            yv, sv, yt, st, ct = V.y.values, V.score.values, T.y.values, T.score.values, T.cal.values
            r = dict(validation={str(y): summarize(V[V.year == y].y.values, V[V.year == y].score.values) for y in VAL_YEARS},
                     test={})
            r["validation"]["combined"] = summarize(yv, sv)
            for y in TEST_YEARS[L]:
                m = (T.year == y).values
                r["test"][str(y)] = summarize(yt[m], st[m])
            r["test"]["combined"] = summarize(yt, st)
            r["regions"] = {"East/central": summarize(yt[T.east.values], st[T.east.values]),
                            "West/plains": summarize(yt[T.west.values], st[T.west.values])}
            # operating points chosen on VALIDATION, applied to TEST
            ops = {}
            tb = best_f1_thr(yv, sv)
            ops["best_f1_on_val"] = dict(**confusion(yt, st, tb), flagged_share=round(float((st >= tb).mean()), 4))
            for tgt in (0.5, 0.7, 0.8, 0.9):
                th = thr_for_recall(yv, sv, tgt)
                ops[f"recall_{int(tgt * 100)}_on_val"] = dict(**confusion(yt, st, th), flagged_share=round(float((st >= th).mean()), 4))
            r["operating_points_test"] = ops
            # thresholds (derived on VALIDATION only) are stored with the deployable bundle
            opf = MODELS / v / "operating_points.json"
            cur = json.load(open(opf)) if (opf.exists() and L == 1) else {}
            cur[str(L)] = {k: o["threshold"] for k, o in ops.items()}
            cur["note"] = "raw-score thresholds chosen on validation 2023-24 (never on test); apply to the RAW averaged score"
            json.dump(cur, open(opf, "w"), indent=1)
            r["confusion_raw_0.5"] = confusion(yt, st, 0.5)
            e_raw, b_raw = ece_brier(yt, st); e_cal, b_cal = ece_brier(yt, ct)
            r["calibration"] = dict(raw=dict(ece=e_raw, brier=b_raw), calibrated=dict(ece=e_cal, brier=b_cal),
                                    raw_0_5_maps_to=round(float(np.interp(0.5, np.sort(st)[::5000], np.sort(ct)[::5000])), 4))
            M["leads"][v][str(L)] = r
            c = r["test"]["combined"]
            log(f"{v:10s} lead {L}: test AUC-ROC {c['auc_roc']}  AUC-PR {c['auc_pr']}  lift {c['lift']}x | "
                f"East {r['regions']['East/central']['auc_roc']} West {r['regions']['West/plains']['auc_roc']}")

    # ---------------- paired bootstrap vs rev3 --------------------------------------------------------
    M["bootstrap_vs_rev3"] = {}
    if "rev3" in variants and args.boot > 0:
        for v in [x for x in variants if x != "rev3"]:
            M["bootstrap_vs_rev3"][v] = {}
            for L in (0, 1):
                a = S["rev3"][(S["rev3"].lead == L) & S["rev3"].year.isin(TEST_YEARS[L])]
                b = S[v][(S[v].lead == L) & S[v].year.isin(TEST_YEARS[L])]
                yy = a.y.values.astype(np.int8); sa, sb = a.score.values.astype("float64"), b.score.values.astype("float64")
                wk = a.date.dt.to_period("W").astype(str).values
                ws = np.unique(wk); idx = {w: np.flatnonzero(wk == w) for w in ws}; rng = np.random.default_rng(0); D = []
                for _ in range(args.boot):
                    ii = np.concatenate([idx[w] for w in rng.choice(ws, len(ws))])
                    pa, ra = fast_ap_auc(yy[ii], sa[ii]); pb, rb = fast_ap_auc(yy[ii], sb[ii]); D.append([pb - pa, rb - ra])
                D = np.array(D)
                M["bootstrap_vs_rev3"][v][str(L)] = dict(
                    resamples=args.boot, auc_pr_diff_mean=round(float(D[:, 0].mean()), 4),
                    auc_pr_diff_95ci=[round(float(np.percentile(D[:, 0], 2.5)), 4), round(float(np.percentile(D[:, 0], 97.5)), 4)],
                    auc_roc_diff_mean=round(float(D[:, 1].mean()), 4),
                    auc_roc_diff_95ci=[round(float(np.percentile(D[:, 1], 2.5)), 4), round(float(np.percentile(D[:, 1], 97.5)), 4)])
                log(f"bootstrap {v} - rev3, lead {L}: dAUC-PR {M['bootstrap_vs_rev3'][v][str(L)]['auc_pr_diff_95ci']}  dAUC-ROC {M['bootstrap_vs_rev3'][v][str(L)]['auc_roc_diff_95ci']}")

    # ---------------- same rows as the TDIS served model --------------------------------------------
    M["vs_tdis_served"] = {}
    if TDIS_SERVED_SCORES.exists():
        sv_ = pd.read_parquet(TDIS_SERVED_SCORES)
        sv_["date"] = pd.to_datetime(sv_["date"])
        full = summarize(sv_.y.values, sv_.p.values, extended=False)
        tx_hex = set(hexinfo.index)
        sv_tx = sv_[sv_.h3_5.isin(tx_hex) & sv_.date.dt.year.isin([2025, 2026])]
        M["vs_tdis_served"]["served_own_universe_2024_26"] = dict(rows=full["hex_days"], hexes=int(sv_.h3_5.nunique()), **{k: full[k] for k in ("base_rate", "auc_roc", "auc_pr", "lift")})
        ref = {}
        for v in variants:
            s = S[v][(S[v].lead == 0) & S[v].year.isin([2025, 2026])][["h3_5", "date", "y", "score"]]
            j = s.merge(sv_tx[["h3_5", "date", "p", "y"]].rename(columns={"y": "y_served"}), on=["h3_5", "date"], how="inner")
            ref[v] = dict(rows=int(len(j)), label_agreement=round(float((j.y == j.y_served).mean()), 4),
                          model=summarize(j.y.values, j.score.values, extended=False),
                          served=summarize(j.y.values, j.p.values, extended=False))
        M["vs_tdis_served"]["same_rows_texas_hexes_2025_26_lead0"] = ref
        k0 = variants[0]
        log(f"TDIS served on its own universe: AUC-ROC {full['auc_roc']} AUC-PR {full['auc_pr']} (base {full['base_rate']}); "
            f"on Texas hexes 2025-26: {ref[k0]['served']['auc_roc']} / {ref[k0]['served']['auc_pr']}")
    else:
        log(f"TDIS served scores not found ({TDIS_SERVED_SCORES}); skipping same-rows comparison")

    json.dump(M, open(RESULTS / "metrics.json", "w"), indent=1)
    make_figures(S, M, variants)
    write_summary(M, variants)
    log("DONE 04_evaluate -> results/metrics.json, results/EVALUATION_SUMMARY.md, results/figures/")


# ======================================================================================================
def make_figures(S, M, variants):
    log("drawing figures ...")
    for v in variants:
        for L in (0, 1):
            s = S[v][S[v].lead == L]; V = s[s.year.isin(VAL_YEARS)]; T = s[s.year.isin(TEST_YEARS[L])]
            y, p = T.y.values, T.score.values
            fig, ax = plt.subplots(2, 3, figsize=(15, 8.5))
            # ROC
            for lab, m, c in (("all Texas", np.ones(len(T), bool), "k"), ("East/central", T.east.values, "#d62728"), ("West/plains", T.west.values, "#1f77b4")):
                fpr, tpr, _ = roc_curve(y[m], p[m]); x_, y_ = curve(fpr, tpr)
                ax[0, 0].plot(x_, y_, c=c, label=f"{lab} (AUC {M['leads'][v][str(L)]['test']['combined']['auc_roc'] if lab == 'all Texas' else M['leads'][v][str(L)]['regions'][lab]['auc_roc']})")
            ax[0, 0].plot([0, 1], [0, 1], "--", c="grey"); ax[0, 0].set(title="ROC (test, real population)", xlabel="false positive rate", ylabel="recall"); ax[0, 0].legend()
            # PR
            pr, rc, _ = precision_recall_curve(y, p); x_, y_ = curve(rc[::-1], pr[::-1])
            ax[0, 1].plot(x_, y_, c=COL[v]); ax[0, 1].axhline(y.mean(), ls="--", c="grey", label=f"base rate {y.mean():.3f}")
            ax[0, 1].set(title=f"Precision-recall (AUC-PR {M['leads'][v][str(L)]['test']['combined']['auc_pr']})", xlabel="recall", ylabel="precision"); ax[0, 1].legend()
            # budget curve
            o = np.argsort(-p, kind="stable"); cum = np.cumsum(y[o]) / y.sum(); n = len(y)
            xs = np.linspace(0.001, 1, 400); ax[0, 2].plot(xs, cum[(xs * n).astype(int).clip(1, n) - 1], c=COL[v]); ax[0, 2].plot([0, 1], [0, 1], "--", c="grey")
            ax[0, 2].set(title="Recall vs share of hex-days flagged", xlabel="share flagged (top-scored)", ylabel="recall")
            # threshold sweep
            ths = np.linspace(0.05, 0.95, 37); rec_, pre_, f1_ = [], [], []
            for t in ths:
                f = p >= t; tp = (f & (y == 1)).sum(); r_ = tp / y.sum(); q_ = tp / max(f.sum(), 1); rec_.append(r_); pre_.append(q_); f1_.append(2 * r_ * q_ / max(r_ + q_, 1e-12))
            ax[1, 0].plot(ths, rec_, label="recall"); ax[1, 0].plot(ths, pre_, label="precision"); ax[1, 0].plot(ths, f1_, label="F1")
            ax[1, 0].set(title="Threshold sweep (raw score)", xlabel="threshold"); ax[1, 0].legend()
            # reliability
            q = pd.qcut(T.score, 10, duplicates="drop"); g = T.groupby(q, observed=True).agg(raw=("score", "mean"), cal=("cal", "mean"), obs=("y", "mean"))
            ax[1, 1].plot(g.obs, g.cal, "o-", c=COL[v], label="calibrated"); ax[1, 1].plot(g.obs, g.raw, "s--", c="grey", label="raw")
            mx = float(max(g.obs.max(), g.cal.max())) * 1.1; ax[1, 1].plot([0, mx], [0, mx], ":", c="k")
            ax[1, 1].set(title="Reliability (deciles of raw score)", xlabel="observed fire rate", ylabel="mean predicted"); ax[1, 1].legend()
            # confusion at validation best-F1 threshold
            cm = M["leads"][v][str(L)]["operating_points_test"]["best_f1_on_val"]; mat = np.array([[cm["tn"], cm["fp"]], [cm["fn"], cm["tp"]]])
            ax[1, 2].imshow(np.log10(mat + 1), cmap="Blues")
            for i in range(2):
                for j in range(2):
                    ax[1, 2].text(j, i, f"{mat[i, j]:,}", ha="center", va="center", fontsize=11, color="k")
            ax[1, 2].set(xticks=[0, 1], yticks=[0, 1], xticklabels=["pred no fire", "pred fire"], yticklabels=["actual no fire", "actual fire"],
                         title=f"Confusion @ val-best-F1 thr {cm['threshold']} (P {cm['precision']}, R {cm['recall']})"); ax[1, 2].grid(False)
            fig.suptitle(f"{v} - {'24-hour' if L == 0 else '48-hour'} product - test years {TEST_YEARS[L]} - {len(T):,} hex-days, {int(y.sum()):,} fires", fontsize=12)
            fig.tight_layout(); fig.savefig(FIGS / f"{v}_lead{L}_dashboard.png"); plt.close(fig)

    # ---- cross-variant comparison -------------------------------------------------------------------
    for L in (0, 1):
        fig, ax = plt.subplots(1, 3, figsize=(16, 4.8))
        for v in variants:
            s = S[v][(S[v].lead == L) & S[v].year.isin(TEST_YEARS[L])]; y, p = s.y.values, s.score.values
            fpr, tpr, _ = roc_curve(y, p); x_, y_ = curve(fpr, tpr); ax[0].plot(x_, y_, c=COL[v], label=f"{v} ({M['leads'][v][str(L)]['test']['combined']['auc_roc']})")
            pr, rc, _ = precision_recall_curve(y, p); x_, y_ = curve(rc[::-1], pr[::-1]); ax[1].plot(x_, y_, c=COL[v], label=f"{v} ({M['leads'][v][str(L)]['test']['combined']['auc_pr']})")
            o = np.argsort(-p, kind="stable"); cum = np.cumsum(y[o]) / y.sum(); n = len(y); xs = np.linspace(0.001, 0.6, 300); ax[2].plot(xs, cum[(xs * n).astype(int).clip(1, n) - 1], c=COL[v], label=v)
        ax[0].plot([0, 1], [0, 1], "--", c="grey"); ax[0].set(title="ROC", xlabel="false positive rate", ylabel="recall"); ax[0].legend()
        ax[1].set(title="Precision-recall", xlabel="recall", ylabel="precision"); ax[1].legend()
        ax[2].set(title="Recall vs share flagged", xlabel="share of hex-days flagged", ylabel="recall"); ax[2].legend()
        fig.suptitle(f"All variants - {'24-hour' if L == 0 else '48-hour'} product - test {TEST_YEARS[L]}"); fig.tight_layout(); fig.savefig(FIGS / f"compare_curves_lead{L}.png"); plt.close(fig)

    fig, ax = plt.subplots(2, 4, figsize=(17, 7.5))
    metrics = [("auc_roc", "AUC-ROC"), ("auc_pr", "AUC-PR"), ("lift", "Lift (AUC-PR / base)")]
    for L in (0, 1):
        for k, (mk, lab) in enumerate(metrics):
            vals = [M["leads"][v][str(L)]["test"]["combined"][mk] for v in variants]
            ax[L, k].bar(variants, vals, color=[COL[v] for v in variants]); ax[L, k].set_title(f"{lab} - {'24h' if L == 0 else '48h'}")
            lo = min(vals); ax[L, k].set_ylim(lo * 0.97, max(vals) * 1.015)
            for i, x in enumerate(vals): ax[L, k].text(i, x, f"{x}", ha="center", va="bottom", fontsize=8)
        east = [M["leads"][v][str(L)]["regions"]["East/central"]["auc_roc"] for v in variants]; west = [M["leads"][v][str(L)]["regions"]["West/plains"]["auc_roc"] for v in variants]
        xx = np.arange(len(variants)); ax[L, 3].bar(xx - 0.2, east, 0.4, label="East/central", color="#d62728"); ax[L, 3].bar(xx + 0.2, west, 0.4, label="West/plains", color="#1f77b4")
        ax[L, 3].set_xticks(xx); ax[L, 3].set_xticklabels(variants); ax[L, 3].set_title(f"AUC-ROC by region - {'24h' if L == 0 else '48h'}"); ax[L, 3].set_ylim(0.6, 0.9); ax[L, 3].legend()
    fig.suptitle("Variant comparison on the real population (test years)"); fig.tight_layout(); fig.savefig(FIGS / "compare_metrics.png"); plt.close(fig)

    # per-year stability
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.2))
    for L in (0, 1):
        yrs = [str(y) for y in TEST_YEARS[L]]; xx = np.arange(len(yrs))
        for k, v in enumerate(variants):
            ax[L].bar(xx + (k - (len(variants) - 1) / 2) * 0.18, [M["leads"][v][str(L)]["test"][y]["auc_roc"] for y in yrs], 0.18, color=COL[v], label=v)
        ax[L].set_xticks(xx); ax[L].set_xticklabels(yrs); ax[L].set_ylim(0.70, 0.80); ax[L].set_title(f"AUC-ROC per test year - {'24h' if L == 0 else '48h'}"); ax[L].legend(fontsize=7)
    fig.tight_layout(); fig.savefig(FIGS / "compare_per_year.png"); plt.close(fig)


def write_summary(M, variants):
    L_ = []
    w = L_.append
    w("# Evaluation summary -- TDIS_IgnitionRev3_BIT\n")
    w("All numbers: **real population** (every Texas res-5 hexagon, every day), Texas only, test years never used for any choice. "
      "Operating thresholds are chosen on validation 2023-24 and applied to test.\n")
    if M.get("warning_quick_models"):
        w("> **WARNING: at least one model was trained with --quick (150 trees, 1 seed). These numbers are NOT final.**\n")
    for L in (0, 1):
        name = "24-hour" if L == 0 else "48-hour"
        w(f"## {name} product (lead {L}) -- test years {TEST_YEARS[L]}\n")
        c0 = M["leads"][variants[0]][str(L)]["test"]["combined"]
        w(f"{c0['hex_days']:,} hex-days, {c0['fires']:,} fires, base rate {c0['base_rate']:.4f}\n")
        w("| Variant | AUC-ROC | AUC-PR | Lift | Recall/Prec @0.5 | Flagged @0.5 | East AUC-ROC | West AUC-ROC | Recall @20% budget | Brier raw -> cal |")
        w("|---|---|---|---|---|---|---|---|---|---|")
        for v in variants:
            r = M["leads"][v][str(L)]; c = r["test"]["combined"]; t5 = c["thresholds"]["0.5"]
            w(f"| {v} | {c['auc_roc']} | {c['auc_pr']} | {c['lift']}x | {t5['recall']} / {t5['precision']} | {t5['flagged_share']} | "
              f"{r['regions']['East/central']['auc_roc']} | {r['regions']['West/plains']['auc_roc']} | {c['recall_at_budget']['20%']['recall']} | "
              f"{r['calibration']['raw']['brier']} -> {r['calibration']['calibrated']['brier']} |")
        w("")
        pub = REFERENCE["Rev3 pooled lead 0 (published)"] if L == 0 else REFERENCE["Rev3 pooled lead 1 (published)"]
        w(f"Reference (Rev3 as published): AUC-ROC {pub['auc_roc']}, AUC-PR {pub['auc_pr']}. A close match from `rev3` confirms the replica.\n")
        w("**Operating points chosen on validation, measured on test**\n")
        w("| Variant | Rule | Threshold | Recall | Precision | Share flagged |")
        w("|---|---|---|---|---|---|")
        for v in variants:
            for k, lab in (("best_f1_on_val", "best F1"), ("recall_50_on_val", "recall 50%"), ("recall_70_on_val", "recall 70%"), ("recall_80_on_val", "recall 80%"), ("recall_90_on_val", "recall 90%")):
                o = M["leads"][v][str(L)]["operating_points_test"][k]
                w(f"| {v} | {lab} | {o['threshold']} | {o['recall']} | {o['precision']} | {o['flagged_share']} |")
        w("")
        if M.get("bootstrap_vs_rev3"):
            w("**Paired week-block bootstrap vs `rev3` (variant minus rev3, 95% interval; an interval that excludes 0 is a real difference)**\n")
            w("| Variant | dAUC-PR | dAUC-ROC |"); w("|---|---|---|")
            for v, d in M["bootstrap_vs_rev3"].items():
                b = d[str(L)]; w(f"| {v} | {b['auc_pr_diff_mean']:+} {b['auc_pr_diff_95ci']} | {b['auc_roc_diff_mean']:+} {b['auc_roc_diff_95ci']} |")
            w("")
    ts = M.get("vs_tdis_served", {})
    if ts:
        w("## Same hex-days as the TDIS served model (24-hour product, Texas hexes, 2025-26)\n")
        o = ts["served_own_universe_2024_26"]
        w(f"TDIS served on **its own** universe ({o['hexes']:,} hexes incl. non-Texas, 2024-26, base {o['base_rate']}): AUC-ROC {o['auc_roc']}, AUC-PR {o['auc_pr']}, lift {o['lift']}x (the published 0.797 / 0.0878).\n")
        w("| Scored by | Rows | AUC-ROC | AUC-PR | Lift |"); w("|---|---|---|---|---|")
        any_v = next(iter(ts["same_rows_texas_hexes_2025_26_lead0"].values()))
        w(f"| **TDIS served** | {any_v['rows']:,} | {any_v['served']['auc_roc']} | {any_v['served']['auc_pr']} | {any_v['served']['lift']}x |")
        for v, d in ts["same_rows_texas_hexes_2025_26_lead0"].items():
            w(f"| {v} | {d['rows']:,} | {d['model']['auc_roc']} | {d['model']['auc_pr']} | {d['model']['lift']}x |")
        w("\nLabels agree between the two panels on "
          f"{any_v['label_agreement']:.1%} of joined rows.\n")
    w("## Published reference numbers (not recomputed; different universes)\n")
    w("| Model | Universe | AUC-ROC | AUC-PR | Lift |"); w("|---|---|---|---|---|")
    for k, r in REFERENCE.items():
        w(f"| {k} | {r['universe']} | {r['auc_roc']} | {r['auc_pr']} | {r.get('lift', '')} |")
    w("\nFigures: `results/figures/` (`<variant>_lead<L>_dashboard.png`, `compare_*.png`).")
    open(RESULTS / "EVALUATION_SUMMARY.md", "w", encoding="utf-8").write("\n".join(L_))


if __name__ == "__main__":
    main()
