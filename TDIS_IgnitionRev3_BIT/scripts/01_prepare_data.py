"""
Step 1 -- prepare data (no training).

Reads the Rev3 package (read-only) and writes compact working files into ./data :
  data/train.parquet    matched-sample training rows (TX+NM+OK), lead 0 and lead 1, 33 features + interactions + label
  data/panels.parquet   REAL-POPULATION res-5 hexagon-days for validation (2023-24) and test (2025, 2026, and 2020 for
                        lead 0): every Texas hexagon on every day, both leads, 33 features + interactions + y
  deploy/assets/hex_static.parquet   per-hex static features + centroid + ecoregion (needed by the daily scorer)
  data/prep_report.json  row counts + every gate that was checked

Design (identical to Rev3 so results are comparable):
  lead 0 (24 h)  train 2018-07, 2019, 2021, 2022 | val 2023-24 | test 2025, 2020, 2026 | fire-day feats = HRRR 12Z run F24-F36
  lead 1 (48 h)  train 2021, 2022                | val 2023-24 | test 2025, 2026       | fire-day feats = HRRR 00Z run F36-F48
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import json
import numpy as np
import pandas as pd
from lib import *


def main():
    for f in (R3_TRAIN, R3_PANEL_BASE, R3_PANEL_2020, R3_PANEL_2023, R3_ALIGNED_12Z, R3_ALIGNED_00Z, R3_HEX_ECO):
        assert f.exists(), f"missing Rev3 input: {f}  (set TDIS_REV3_DIR)"
    rep = dict(rev3_dir=str(REV3), gates={})

    # ---------------- training table -----------------------------------------------------------------
    log("loading Rev3 pooled training table ...")
    tr = pd.read_parquet(R3_TRAIN)
    tr["date"] = pd.to_datetime(tr["date"])
    for f in FEATS33 + ["lead"]:
        assert tr[f].nunique() > 1 and tr[f].isna().mean() == 0, f"training gate failed: {f}"
    assert set(tr.state) == {"tx", "nm", "ok"}
    for L, yrs in TRAIN_YEARS.items():
        assert set(tr[tr.lead == L].year) == set(yrs), f"lead {L} training years {sorted(set(tr[tr.lead==L].year))}"
    assert not tr.year.isin([2020] + VAL_YEARS + [2025, 2026]).any(), "val/test/2020 year found in training"
    assert tr.duplicated(["h3_cell", "date", "lead"]).sum() == 0
    rep["gates"]["train"] = "PASS: 33 features vary, no nulls; years per lead as designed; no 2020/val/test year; no duplicates"
    tr = add_engineered(tr)
    keep = ["h3_cell", "date", "year", "state", "label", "lead"] + FEATS33 + list(INTERACTIONS)
    tr = tr[keep].reset_index(drop=True)
    for c in FEATS33 + list(INTERACTIONS):
        tr[c] = tr[c].astype("float32")
    tr.to_parquet(DATA / "train.parquet", index=False)
    rep["train"] = dict(rows=int(len(tr)), fires=int(tr.label.sum()),
                        by_lead={int(k): int(v) for k, v in tr.lead.value_counts().items()},
                        by_state=tr.state.value_counts().to_dict(),
                        positive_rate=round(float(tr.label.mean()), 4))
    log(f"train: {len(tr):,} rows, {int(tr.label.sum()):,} fires, by lead {rep['train']['by_lead']}")

    # ---------------- real-population panels ---------------------------------------------------------
    log("building real-population res-5 panels (val + test, both leads) ...")
    b = pd.read_parquet(R3_PANEL_BASE); b["date"] = pd.to_datetime(b["date"]); bc = b.columns.tolist()
    r1 = pd.read_parquet(R3_ALIGNED_12Z); r1["date"] = pd.to_datetime(r1["date"])
    r2 = pd.read_parquet(R3_ALIGNED_00Z); r2["date"] = pd.to_datetime(r2["date"])
    p20 = pd.read_parquet(R3_PANEL_2020); p20["date"] = pd.to_datetime(p20["date"]); p20["y"] = p20["y_all"]
    p23 = pd.read_parquet(R3_PANEL_2023); p23["date"] = pd.to_datetime(p23["date"]); p23["y"] = p23["y_all"]
    F0 = pd.concat([p20[bc + NEW10], p23[bc + NEW10], b.merge(r1, on=["h3_5", "date"])], ignore_index=True) \
           .dropna(subset=NEW10).assign(lead=0)
    F1 = pd.concat([p23[bc], b], ignore_index=True).merge(r2, on=["h3_5", "date"]) \
           .dropna(subset=NEW10).assign(lead=1)
    P = pd.concat([F0, F1], ignore_index=True)
    P["year"] = P["date"].dt.year
    keep_rows = ((P.lead == 0) & P.year.isin(VAL_YEARS + TEST_YEARS[0])) | ((P.lead == 1) & P.year.isin(VAL_YEARS + TEST_YEARS[1]))
    P = P[keep_rows].reset_index(drop=True)
    P = add_engineered(P)
    eco = pd.read_csv(R3_HEX_ECO)[["h3_5", "ecoregion_code", "east_central"]]
    P = P.merge(eco, on="h3_5", how="left")
    P["east_central"] = P["east_central"].fillna(False).astype(bool)
    P["y"] = P["y"].astype("int8")
    for c in FEATS33 + list(INTERACTIONS):
        P[c] = P[c].astype("float32")
    P["lead"] = P["lead"].astype("int8")

    # gates (these mirror the Rev3 QC audit)
    for L in (0, 1):
        s = P[P.lead == L]
        assert set(s.year) == set(VAL_YEARS + TEST_YEARS[L]), f"lead {L} panel years {sorted(set(s.year))}"
        assert s.duplicated(["h3_5", "date"]).sum() == 0, "duplicate hex-days"
        assert s[FEATS33].isna().mean().max() == 0, "nulls in panel features"
        assert s.h3_5.nunique() >= 2550, f"only {s.h3_5.nunique()} hexes"
    assert not set(tr.year) & set(VAL_YEARS + [2025, 2026]), "train/eval year overlap"
    rep["gates"]["panels"] = "PASS: years per lead as designed; no duplicate hex-days; no nulls; ~2,556 Texas hexes; train years disjoint from val/test"
    # cross-check against the Rev3 saved scores row counts (same universe)
    try:
        sv = pd.read_parquet(REV3 / "Res5" / "scores" / "pooled_scores_validation.parquet", columns=["lead"])
        st = pd.read_parquet(REV3 / "Res5" / "scores" / "pooled_scores_test.parquet", columns=["lead"])
        ours = len(P); theirs = len(sv) + len(st)
        rep["gates"]["rows_vs_rev3_scores"] = f"ours {ours:,} vs Rev3 {theirs:,}" + (" PASS" if ours == theirs else " MISMATCH")
        log(rep["gates"]["rows_vs_rev3_scores"])
    except Exception as e:
        rep["gates"]["rows_vs_rev3_scores"] = f"skipped ({e})"
    P.to_parquet(DATA / "panels.parquet", index=False)
    rep["panels"] = {f"lead{L}": dict(rows=int((P.lead == L).sum()), fires=int(P[P.lead == L].y.sum()),
                                      hexes=int(P[P.lead == L].h3_5.nunique()),
                                      years=sorted(int(y) for y in P[P.lead == L].year.unique()))
                     for L in (0, 1)}
    log(f"panels: {len(P):,} hex-days; {rep['panels']}")

    # ---------------- per-hex static asset for deployment ------------------------------------------
    import h3
    st_cols = STATIC12
    hs = b.groupby("h3_5")[st_cols].first().reset_index()
    ll = hs.h3_5.map(lambda h: h3.cell_to_latlng(h))
    hs["lat"] = [x[0] for x in ll]; hs["lon"] = [x[1] for x in ll]
    hs = hs.merge(eco, on="h3_5", how="left")
    hs.to_parquet(ASSETS / "hex_static.parquet", index=False)
    rep["hex_static"] = dict(hexes=int(len(hs)), path=str(ASSETS / "hex_static.parquet"))
    log(f"hex_static asset: {len(hs):,} hexes")

    json.dump(rep, open(DATA / "prep_report.json", "w"), indent=2)
    log("DONE 01_prepare_data")


if __name__ == "__main__":
    main()
