"""
Deployment -- the daily job. One command per product.

  24-hour product: run after the HRRR 12Z cycle is available (about 09:00 CST) -> scores TOMORROW (T = today + 1), lead 0
  48-hour product: run after the HRRR 00Z cycle is available (about 19:30 CST) -> scores the day AFTER tomorrow (T = today + 2), lead 1

  python deploy/run_daily.py --product 24h
  python deploy/run_daily.py --product 48h --variant bit_best --policy recall_80_on_val
  python deploy/run_daily.py --product 24h --date 2026-07-15            # backfill / test a historical target date

Stages: (1) pull HRRR + build the 14 weather inputs  (2) join static layers  (3) calendar  (4) drought  (5) score + calibrate + flag
        (6) write outputs/<date>_<product>/{scores.parquet, scores.csv, run_meta.json}
Needs herbie + eccodes (see build_hrrr_features.py). Output is one row per Texas res-5 hexagon (2,556).

DROUGHT: the model needs the latest RELEASED US Drought Monitor map (county category, mode per hexagon). The county->hexagon feed is
not part of the Rev3 package, so this job takes it from --drought-file (parquet/csv with h3_5, drought_score). If it is not given the job
falls back to the last value stored in the evaluation panels and marks the run as DEGRADED in run_meta.json -- do not ship a degraded run.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import argparse
import json
import numpy as np
import pandas as pd
from lib import *
from predict import ModelBundle, lead_from_cycle
import build_hrrr_features as B

HOLIDAYS_MMDD = {"01-01", "06-19", "07-04", "10-31", "11-11", "12-25"}     # the fixed dates present in the training tables
PRODUCTS = {"24h": dict(lead=0, cycle=12, days_ahead=1), "48h": dict(lead=1, cycle=0, days_ahead=2)}


def calendar_features(T):
    T = pd.Timestamp(T)
    return dict(sin_month=np.sin(2 * np.pi * T.month / 12), cos_month=np.cos(2 * np.pi * T.month / 12),
                sin_dow=np.sin(2 * np.pi * T.dayofweek / 7), cos_dow=np.cos(2 * np.pi * T.dayofweek / 7),
                is_weekend=float(T.dayofweek >= 5), is_holiday=float(T.strftime("%m-%d") in HOLIDAYS_MMDD))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--product", required=True, choices=list(PRODUCTS))
    ap.add_argument("--date", help="target date YYYY-MM-DD (default: today + 1 for 24h, today + 2 for 48h, local time)")
    ap.add_argument("--variant", default="bit_best")
    ap.add_argument("--policy", default="recall_80_on_val", help="best_f1_on_val | recall_50_on_val | recall_70_on_val | recall_80_on_val | recall_90_on_val")
    ap.add_argument("--drought-file", help="parquet/csv with columns h3_5, drought_score (latest released USDM map)")
    ap.add_argument("--outdir", default=str(ROOT / "deploy" / "outputs"))
    a = ap.parse_args()
    spec = PRODUCTS[a.product]
    lead = lead_from_cycle(spec["cycle"])                     # the ONLY place the flag is set
    assert lead == spec["lead"]
    T = pd.Timestamp(a.date) if a.date else pd.Timestamp.now().normalize() + pd.Timedelta(days=spec["days_ahead"])
    meta = dict(product=a.product, lead=lead, target_date=str(T.date()), variant=a.variant, policy=a.policy, started=pd.Timestamp.now().isoformat(),
                hrrr_fire_day_init=str((T - pd.Timedelta(days=1) + pd.Timedelta(hours=spec["cycle"]))) + "Z",
                hrrr_snapshot_init=str(T - pd.Timedelta(days=1)) + " 00Z (F24)", degraded=[])
    log(f"{a.product} product | target {T.date()} | lead {lead} | model {a.variant}")

    hs = pd.read_parquet(ASSETS / "hex_static.parquet")
    wx = B.build(T, lead, hex_static=hs)                                                  # (1)
    X = wx.merge(hs[["h3_5"] + STATIC12], on="h3_5", how="left")                          # (2)
    for k, v in calendar_features(T).items():                                             # (3)
        X[k] = v
    if a.drought_file:                                                                    # (4)
        d = pd.read_parquet(a.drought_file) if a.drought_file.endswith(".parquet") else pd.read_csv(a.drought_file)
        X = X.merge(d[["h3_5", "drought_score"]], on="h3_5", how="left")
        miss = float(X.drought_score.isna().mean())
        if miss:
            meta["degraded"].append(f"drought_score missing for {miss:.1%} of hexagons (filled with 1.0, as the served scorer does)")
            X["drought_score"] = X.drought_score.fillna(1.0)
        meta["drought_source"] = a.drought_file
    else:
        pn = pd.read_parquet(DATA / "panels.parquet", columns=["h3_5", "date", "drought_score"])
        last = pn.sort_values("date").groupby("h3_5").drought_score.last().rename("drought_score").reset_index()
        X = X.merge(last, on="h3_5", how="left")
        meta["degraded"].append("drought_score is STALE (last value in the evaluation panels) -- supply --drought-file")
        meta["drought_source"] = "stale fallback"
        log("WARNING: no --drought-file; using stale drought scores (run is DEGRADED)")

    mb = ModelBundle(a.variant)                                                           # (5)
    out = mb.score(X, lead)
    out = mb.flag(out, lead, a.policy) if mb.operating_points else out
    out.insert(1, "target_date", T)
    out = out.merge(hs[["h3_5", "lat", "lon", "east_central"]], on="h3_5", how="left")
    od = Path(a.outdir) / f"{T.date()}_{a.product}"; od.mkdir(parents=True, exist_ok=True)   # (6)
    out.to_parquet(od / "scores.parquet", index=False); out.to_csv(od / "scores.csv", index=False)
    meta.update(finished=pd.Timestamp.now().isoformat(), hexagons=int(len(out)), mean_raw=float(out.raw_score.mean()),
                mean_calibrated=float(out.calibrated_probability.mean()),
                flagged_share=float(out["flag"].mean()) if "flag" in out else None)
    json.dump(meta, open(od / "run_meta.json", "w"), indent=2)
    log(f"wrote {od}  | flagged share {meta['flagged_share']} | degraded: {meta['degraded'] or 'no'}")


if __name__ == "__main__":
    main()
