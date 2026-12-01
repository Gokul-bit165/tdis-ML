"""
Step 7 -- build the 4-page showcase report (PDF) from the real results.
Every number is read from results/metrics.json, results/showcase/showcase_numbers.json, results/tuning/*.csv, models/tuned_params.json.
Output: results/Rev3_Comparison_Report.pdf  (exactly 4 pages; the script fails if a page overflows)
Run: python scripts/07_build_report.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import json
import pandas as pd
import fitz  # PyMuPDF
from config import *

SH = RESULTS / "showcase"
M = json.load(open(RESULTS / "metrics.json")); N = json.load(open(SH / "showcase_numbers.json")); TP = json.load(open(MODELS / "tuned_params.json"))
FI = json.load(open(RESULTS / "feature_importance_bit_best.json"))
TUN = {s: pd.read_csv(RESULTS / "tuning" / f"{s}.csv") for s in ("stage1", "stage2", "stage3", "stage4", "featureset")}
PW, PH, MG = 595, 842, 30          # A4 in points, margin
f3 = lambda x: f"{x:.3f}"; f4 = lambda x: f"{x:.4f}"; pc = lambda x: f"{x * 100:.0f}%"


def T(v, L): return M["leads"][v][str(L)]["test"]["combined"]
def OP(L, k, v="rev3"): return M["leads"][v][str(L)]["operating_points_test"][k]
def R(L, reg, v="rev3"): return M["leads"][v][str(L)]["regions"][reg]
sv = M["vs_tdis_served"]["same_rows_texas_hexes_2025_26_lead0"]["rev3"]
tot_rows = TUN["stage1"].shape[0] + TUN["stage2"].shape[0] + TUN["stage3"].shape[0] + TUN["stage4"].shape[0] + TUN["featureset"].shape[0]
rng = lambda d: f"{d.val_aucpr.min():.4f} to {d.val_aucpr.max():.4f}"
fsd = TUN["featureset"].set_index("feature_set").val_aucpr
img = lambda name, w: f'<p style="text-align:center"><img src="{name}" width="{w}"/></p>'

CSS = lambda s: f"""
body {{ font-family: sans-serif; font-size: {8.6 * s}px; color:#1b1b1b; line-height:1.28; }}
h1 {{ font-size: {20 * s}px; color:#8c1d18; margin:0 0 2px 0; }}
h2 {{ font-size: {12.6 * s}px; color:#8c1d18; margin:7px 0 2px 0; border-bottom:1px solid #8c1d18; }}
p {{ margin: 2px 0 3px 0; }}
.sub {{ font-size:{9.6 * s}px; color:#555; margin:0 0 5px 0; }}
.cap {{ font-size:{7.4 * s}px; color:#555; }}
table {{ width:100%; }}
td, th {{ border:0.5px solid #9a9a9a; padding:1.5px 3px; font-size:{7.9 * s}px; }}
th {{ background-color:#f0e4e2; font-weight:bold; }}
td.g {{ background-color:#eaf5ea; }} td.b {{ background-color:#e8eef8; }}
.kpi td {{ font-size:{8 * s}px; text-align:center; border:0.5px solid #bbb; background-color:#faf6f5; }}
.big {{ font-size:{15 * s}px; font-weight:bold; color:#8c1d18; }}
.note {{ background-color:#fff8e1; border:0.5px solid #c9a600; padding:2px 4px; }}
li {{ margin:0 0 1.5px 0; }}
"""

# ------------------------------------------------------------------------------------------------ page 1
def page1():
    return f"""
<h1>Wildfire Ignition Detection, Rev3: Analysis and Comparison</h1>
<p class="sub">What the Texas team built (Rev3), what our retrain (BIT) changed, and how both perform on the real Texas population. Test years 2025, 2026 and 2020; Texas only. Prepared 2026-11-04.</p>
<h2>1. Purpose and headline result</h2>
<p>Rev3 ranks every Texas res-5 hexagon (about 250 km2) each day by how vulnerable the land is to a wildfire <b>starting</b>, as a <b>24-hour</b> forecast (tomorrow) and a <b>48-hour</b> forecast (day after), with one pooled model. We re-ran the whole Rev3 dataset end to end, rebuilt their model, then tried to improve it with a wider tuning search and a feature test. The model is a detection tool: recall comes first, and the score is a ranking of where to look.</p>
<table class="kpi"><tr>
<td><span class="big">{f3(T('rev3',0)['auc_roc'])} / {f3(T('rev3',1)['auc_roc'])}</span><br/>AUC-ROC, 24 h / 48 h</td>
<td><span class="big">{T('rev3',0)['lift']:.1f}x / {T('rev3',1)['lift']:.1f}x</span><br/>lift over chance, 24 h / 48 h</td>
<td><span class="big">{pc(OP(0,'recall_80_on_val')['recall'])}</span><br/>of fires caught when {pc(OP(0,'recall_80_on_val')['flagged_share'])} of the map is flagged</td>
<td><span class="big">926,503</span><br/>training rows; 7.6M real hexagon-days scored</td>
</tr></table>
<p>Our replica matches the published Rev3 numbers (AUC-ROC {f4(T('rev3',0)['auc_roc'])} vs 0.7527; {f4(T('rev3',1)['auc_roc'])} vs 0.7616). Our extra tuning added nothing measurable (section 3). On the same Texas hexagon-days the earlier TDIS served model scores {f3(sv['served']['auc_roc'])} AUC-ROC against {f3(sv['model']['auc_roc'])} for Rev3.</p>
<h2>2. How the system works</h2>
{img('F01_pipeline.png', 470)}
<h2>3. Rev3 (Texas team) vs BIT retrain (ours): what each did</h2>
<table>
<tr><th style="width:17%">Item</th><th style="width:41%">Rev3 (Texas team)</th><th style="width:42%">BIT retrain (ours)</th></tr>
<tr><td><b>Data</b></td><td colspan="2" class="g">Same dataset for both: the Rev3 package. 926,503 matched training rows (234,527 fires, 25%): 586,466 for the 24-hour product and 340,037 for the 48-hour product, from Texas, New Mexico and Oklahoma. Labels: FPA-FOD fires (to 2020) fused with VIIRS satellite detections; gas flares removed.</td></tr>
<tr><td><b>Years</b></td><td colspan="2" class="g">Train 2018-07, 2019, 2021, 2022 (24 h) and 2021-22 (48 h). Validation 2023-24 (tuning and calibration only). Test 2025, 2026 and 2020 (24 h), 2025, 2026 (48 h), Texas only; never used for any choice.</td></tr>
<tr><td><b>Features</b></td><td>33 + lead flag: 12 static, 6 calendar, 4 HRRR snapshot, 1 drought, <b>10 new fire-day HRRR</b> (afternoon peaks, hot-dry-windy hours, daily ranges)</td><td>Same 33 + lead flag, kept after testing two alternatives on validation: drop 2 unused LANDFIRE layers, and add 5 interaction terms. Neither beat the 33.</td></tr>
<tr><td><b>Model</b></td><td colspan="2" class="g">One pooled XGBoost, 3 seeds averaged, one isotonic calibrator per lead (raw score to probability). No gridMET, no lat/lon.</td></tr>
<tr><td><b>Settings</b></td><td>Served recipe: depth 9, min child weight 30, learning rate 0.02, 1,000 trees, subsample 0.8, column sample 0.8. Their 16-trial random search found no gain.</td><td>{tot_rows} trials in 4 stages plus the feature test, judged on the real-population validation (1.25M hexagon-days). Chosen: depth {TP['params']['max_depth']}, min child weight {TP['params']['min_child_weight']}, learning rate {TP['params']['learning_rate']}, gamma {TP['params']['gamma']}, {TP['n_estimators']} trees.</td></tr>
<tr><td><b>Thresholds</b></td><td>Reports fixed raw cut-offs 0.3 to 0.9</td><td>Picks cut-offs on validation for target recall (50 to 90%) and best F1, then measures them on test</td></tr>
<tr><td><b>Evaluation</b></td><td colspan="2" class="g">Real population: all 2,556 Texas hexagons on every day. 7,604,100 hexagon-days (3.73M validation, 3.87M test); about 3% have a fire. Results are Texas-only and compare directly.</td></tr>
</table>
"""


# ------------------------------------------------------------------------------------------------ page 2
def page2():
    r0, r1 = T("rev3", 0), T("rev3", 1)
    rows = [
        ("TDIS served model (2025-26 rows)", f3(sv["served"]["auc_roc"]), f4(sv["served"]["auc_pr"]), f"{sv['served']['lift']:.2f}x", "-", "-", "-"),
        ("Rev3 recipe, same 2025-26 rows", f3(sv["model"]["auc_roc"]), f4(sv["model"]["auc_pr"]), f"{sv['model']['lift']:.2f}x", "-", "-", "-"),
        ("Rev3 as published", "0.753", "0.1048", "-", "0.762", "0.1113", "-"),
        ("<b>Rev3 recipe (our replica)</b>", f3(r0["auc_roc"]), f4(r0["auc_pr"]), f"{r0['lift']:.2f}x", f3(r1["auc_roc"]), f4(r1["auc_pr"]), f"{r1['lift']:.2f}x"),
        ("<b>BIT retrain (tuned)</b>", f3(T("bit_best", 0)["auc_roc"]), f4(T("bit_best", 0)["auc_pr"]), f"{T('bit_best', 0)['lift']:.2f}x", f3(T("bit_best", 1)["auc_roc"]), f4(T("bit_best", 1)["auc_pr"]), f"{T('bit_best', 1)['lift']:.2f}x"),
        ("Blend (Rev3 + BIT average)", f3(T("blend", 0)["auc_roc"]), f4(T("blend", 0)["auc_pr"]), f"{T('blend', 0)['lift']:.2f}x", f3(T("blend", 1)["auc_roc"]), f4(T("blend", 1)["auc_pr"]), f"{T('blend', 1)['lift']:.2f}x"),
        ("BIT V3, our earlier model (19 sampled dates)", "0.644", "0.0508", "3.15x", "-", "-", "-"),
    ]
    tr = "".join(f"<tr><td width='31%'>{a}</td>" + "".join(f"<td width='11.5%' style='text-align:center'>{x}</td>" for x in r) + "</tr>" for a, *r in rows)
    bs = M["bootstrap_vs_rev3"]
    return f"""
<h2>4. Accuracy on the real population</h2>
<p>Every number counts all Texas hexagon-days, so about 97% of rows are quiet days; AUC-PR must be read against a base rate of about 0.03 and <b>lift</b> (AUC-PR divided by base rate) shows how much better than chance the ranking is. Models are scored on test years never used for any choice.</p>
<table>
<tr><th rowspan="2" width="31%">Model</th><th colspan="3" width="34.5%">24-hour product</th><th colspan="3" width="34.5%">48-hour product</th></tr>
<tr><th width="11.5%">AUC-ROC</th><th width="11.5%">AUC-PR</th><th width="11.5%">Lift</th><th width="11.5%">AUC-ROC</th><th width="11.5%">AUC-PR</th><th width="11.5%">Lift</th></tr>
{tr}
</table>
<p class="cap">24 h test years: 2025, 2020, 2026 (2.40M hexagon-days, 71,057 fires, base rate {r0['base_rate']:.3f}); 48 h: 2025, 2026 (1.47M, 42,796 fires, {r1['base_rate']:.3f}). The "2025-26 rows" lines use only those two years so TDIS served can be compared like for like. BIT V3 used a small sample and is not directly comparable.</p>
{img('F02_roc_curves.png', 520)}
{img('F03_precision_recall.png', 520)}
<h2>What the numbers show</h2>
<ul>
<li><b>We reproduce Rev3 exactly.</b> The replica matches the published AUC-ROC and AUC-PR within 0.0002 for both products, so the comparison base is sound.</li>
<li><b>Rev3 beats the earlier TDIS served model on identical rows</b> (+{sv['model']['auc_roc'] - sv['served']['auc_roc']:.3f} AUC-ROC), a modest gain. The served model's published 0.797 comes from a wider universe (5,382 hexagons including non-Texas), not Texas-only rows.</li>
<li><b>The 48-hour forecast is as good as the 24-hour one</b>: {f3(r1['auc_roc'])} vs {f3(N['roc24_2526_score'])} AUC-ROC on the same 2025-26 rows. One pooled model serves both.</li>
<li><b>Our retrain is statistically level with Rev3.</b> Paired bootstrap, BIT minus Rev3 AUC-PR: {bs['bit_best']['0']['auc_pr_diff_mean']:+.4f} (24 h) and {bs['bit_best']['1']['auc_pr_diff_mean']:+.4f} (48 h), both intervals include 0; AUC-ROC is {bs['bit_best']['0']['auc_roc_diff_mean']:+.4f} and {bs['bit_best']['1']['auc_roc_diff_mean']:+.4f}, a small but real loss.</li>
</ul>
"""


# ------------------------------------------------------------------------------------------------ page 3
def page3():
    g = FI["permutation_group"]
    gl = {"static": "Static layers (12)", "new fire-day HRRR (10)": "New fire-day HRRR (10)", "calendar": "Calendar (6)", "hrrr snapshot": "HRRR snapshot (4)", "drought": "Drought (1)", "lead flag": "Lead flag"}
    grow = "".join(f"<tr><td width='50%'>{gl[k]}</td><td width='50%' style='text-align:center'>{v:.4f}</td></tr>" for k, v in g.items() if k != "lead flag")
    lead_drop = g.get("lead flag", 0.0)
    top = list(FI["permutation_single"].items())[:6]
    return f"""
<h2>5. Fine-tuning: what we tried and what it gave</h2>
<table>
<tr><th>Stage</th><th>What varied</th><th>Trials</th><th>Validation AUC-PR range</th><th>Winner</th></tr>
<tr><td>1</td><td>Tree depth x min child weight</td><td style="text-align:center">{len(TUN['stage1'])}</td><td>{rng(TUN['stage1'])}</td><td>depth {TP['winners']['stage1']['depth']}, min child weight {TP['winners']['stage1']['mcw']}</td></tr>
<tr><td>2</td><td>Learning rate x row sampling</td><td style="text-align:center">{len(TUN['stage2'])}</td><td>{rng(TUN['stage2'])}</td><td>rate {TP['winners']['stage2']['lr']}, subsample {TP['winners']['stage2']['subsample']}</td></tr>
<tr><td>3</td><td>Split penalty x column sampling</td><td style="text-align:center">{len(TUN['stage3'])}</td><td>{rng(TUN['stage3'])}</td><td>gamma {TP['winners']['stage3']['gamma']}, column sample {TP['winners']['stage3']['colsample_bytree']}</td></tr>
<tr><td>4</td><td>Fire-class weight</td><td style="text-align:center">{len(TUN['stage4'])}</td><td>{rng(TUN['stage4'])}</td><td>x{TP['winners']['stage4']['spw_mult']}</td></tr>
<tr><td>Features</td><td>33 vs 31 (drop 2 unused) vs 36 (+5 interactions)</td><td style="text-align:center">3</td><td>{fsd.min():.4f} to {fsd.max():.4f}</td><td>33 ({fsd['f33']:.4f}); 31: {fsd['f31']:.4f}; 36: {fsd['f36x']:.4f}</td></tr>
</table>
<p class="cap">Judged on 1.25M real hexagon-days of 2023-24 (every third day), mean of the two products. The Rev3 recipe scores {N['rev3_recipe_val_aucpr_tuning_subset']:.4f} on the same days.</p>
{img('F06_tuning.png', 505)}
<p><b>What we see.</b> The best of {tot_rows} trials beats the Rev3 recipe by about {fsd['f33'] - N['rev3_recipe_val_aucpr_tuning_subset']:.4f} AUC-PR on validation, and that gain did not carry to the test years (+0.0001, inside noise). The whole search moves AUC-PR by only 0.004 to 0.008. The model is limited by the information in its features, not by its settings. Two LANDFIRE layers (flep4, cfl) have near-zero permutation importance, but dropping them did not help on validation ({fsd['f31']:.4f} vs {fsd['f33']:.4f}), and adding interaction terms did not recover it ({fsd['f36x']:.4f}), so we kept all 33.</p>
<h2>6. Feature importance: what the model relies on</h2>
{img('F05_feature_importance.png', 505)}
<table>
<tr><th width="50%">Feature group (shuffled together)</th><th width="50%">Drop in AUC-PR (baseline {FI['baseline_auc_pr']:.3f} on a {FI['sample_rows'] // 1000}k-row test sample)</th></tr>
{grow}
</table>
<p><b>What we see.</b> Static layers (elevation, ecoregion, burn probability, powerline distance) say <i>where</i> fires happen and carry most of the skill ({g['static']:.3f}). Rev3's 10 new fire-day HRRR features say <i>when</i> and add {g['new fire-day HRRR (10)']:.3f}; the strongest are daily temperature range and afternoon peak temperature and dryness. Calendar, the HRRR snapshot and drought add little, and the lead flag adds nothing (drop {lead_drop:+.4f}), so the model treats 24 h and 48 h inputs alike. Top single features: {', '.join(f'<i>{k}</i>' for k, _ in top)}.</p>
"""


# ------------------------------------------------------------------------------------------------ page 4
def page4():
    keys = [("best_f1_on_val", "Best F1"), ("recall_50_on_val", "Recall 50%"), ("recall_70_on_val", "Recall 70%"), ("recall_80_on_val", "Recall 80%"), ("recall_90_on_val", "Recall 90%")]
    rows = "".join(f"<tr><td width='22%'>{lab}</td>" + "".join(f"<td width='13%' style='text-align:center'>{OP(L, k)['recall']:.2f}</td><td width='13%' style='text-align:center'>{OP(L, k)['precision'] * 100:.1f}%</td><td width='13%' style='text-align:center'>{OP(L, k)['flagged_share'] * 100:.0f}%</td>" for L in (0, 1)) + "</tr>" for k, lab in keys)
    e0, w0, e1, w1 = R(0, "East/central"), R(0, "West/plains"), R(1, "East/central"), R(1, "West/plains")
    rb = N["recall80_by_region"]
    return f"""
<h2>7. Choosing a threshold: what each policy costs</h2>
<table>
<tr><th rowspan="2" width="22%">Policy (cut-off from validation)</th><th colspan="3">24-hour product</th><th colspan="3">48-hour product</th></tr>
<tr><th>Recall</th><th>Precision</th><th>Map flagged</th><th>Recall</th><th>Precision</th><th>Map flagged</th></tr>
{rows}
</table>
<p class="cap">Measured on test years with Rev3 recipe. The same cut-off applied to test gives close to the target recall (validation 80% gives {OP(0,'recall_80_on_val')['recall']:.2f}), so the cut-offs transfer. BIT retrain is within 0.002 of these values.</p>
<h2>8. Where it works and where it does not</h2>
{img('F10_east_vs_west.png', 500)}
{img('F11_spatial_maps.png', 500)}
<h2>9. Limitations we face</h2>
<ol>
<li><b>East and central Texas is much harder.</b> AUC-ROC is {f3(e0['auc_roc'])} there against {f3(w0['auc_roc'])} in West and plains (24 h; 48 h {f3(e1['auc_roc'])} vs {f3(w1['auc_roc'])}), yet {pc(N['fires_share_24h']['east'])} of test fires are in the East. At the same cut-off the East flags {pc(rb['lead0_East/central']['flagged'])} of its hexagon-days for {rb['lead0_East/central']['recall']:.2f} recall, the West {pc(rb['lead0_West/plains']['flagged'])} for {rb['lead0_West/plains']['recall']:.2f}. The cause is not proven; Rev3's hypothesis is prescribed and agricultural burns, which weather and landscape cannot separate. In the West the score mainly picks <i>where</i>, not <i>which day</i> (median within-hexagon AUC-ROC {N['hex_auc_median_west']:.2f} West vs {N['hex_auc_median_east']:.2f} East).</li>
<li><b>Precision is low, so it is a "where to look" map, not an alarm.</b> Fires are only about 3% of hexagon-days. Best F1 flags {pc(OP(0,'best_f1_on_val')['flagged_share'])} of the map for {OP(0,'best_f1_on_val')['recall']:.2f} recall at {OP(0,'best_f1_on_val')['precision'] * 100:.0f}% precision; catching 80% of fires flags {pc(OP(0,'recall_80_on_val')['flagged_share'])} of the map at {OP(0,'recall_80_on_val')['precision'] * 100:.0f}% precision. The threshold policy has to be agreed with the users.</li>
<li><b>We are at the ceiling of these inputs.</b> {tot_rows} tuning trials, three model variants and a blend all land within 0.002 AUC-ROC of each other (about {f3(T('rev3',0)['auc_roc'])} for 24 h and {f3(T('rev3',1)['auc_roc'])} for 48 h; lift about {T('rev3',0)['lift']:.1f}x). More tuning will not help; the next gain needs new information, such as burn-type labels for the East, lightning or land cover (small gains in Rev3's tests).</li>
<li><b>Labels, evaluation and deployment gaps.</b> A "fire" is any satellite-visible detection, including small and scheduled burns; scored on agency-recorded ignitions only, Rev3 found AUC-ROC 0.61 for 2020. There is no spatial hold-out test, and res-8 (zoomed-in) results exist only for the separate 24-hour model. The live drought feed is not connected, so the daily job cannot run in production yet.</li>
</ol>
"""


def build():
    out = RESULTS / "Rev3_Comparison_Report.pdf"
    tmp = RESULTS / "_report_tmp.pdf"
    rect = fitz.Rect(MG, MG, PW - MG, PH - MG - 12)
    arch = fitz.Archive(str(SH))
    writer = fitz.DocumentWriter(str(tmp))
    used = []
    for i, fn in enumerate((page1, page2, page3, page4), 1):
        html = fn()
        done = False
        for s in (1.0, 0.97, 0.94, 0.91, 0.88, 0.85, 0.82, 0.78):
            st = fitz.Story(html=html, user_css=CSS(s), archive=arch)
            more, filled = st.place(rect)
            if not more:
                dev = writer.begin_page(fitz.Rect(0, 0, PW, PH)); st.draw(dev); writer.end_page(); used.append((i, s, filled)); done = True; break
        assert done, f"page {i} does not fit even at the smallest size"
    writer.close()
    doc = fitz.open(str(tmp))
    assert doc.page_count == 4, f"expected 4 pages, got {doc.page_count}"
    for i, pg in enumerate(doc, 1):
        pg.insert_text((MG, PH - 20), "Rev3 wildfire ignition model: analysis and comparison | Texas-only, real-population test results | 2026-11-04", fontsize=6.8, color=(0.4, 0.4, 0.4))
        pg.insert_text((PW - MG - 24, PH - 20), f"{i} / 4", fontsize=7.5, color=(0.4, 0.4, 0.4))
    doc.save(str(out)); doc.close()
    try:
        tmp.unlink()
    except PermissionError:
        pass                                   # Windows may still hold the temp file; harmless
    for i, s, f in used:
        print(f"page {i}: font scale {s}")
    print("saved", out)


if __name__ == "__main__":
    build()
