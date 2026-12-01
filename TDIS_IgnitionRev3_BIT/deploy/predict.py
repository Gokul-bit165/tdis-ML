"""
Deployment -- the scorer. One class, one job: turn a table of model inputs + a lead into raw and calibrated scores.

    from deploy.predict import ModelBundle, lead_from_cycle
    mb = ModelBundle("bit_best")                       # or "rev3", "bit_tuned", "blend"
    out = mb.score(features_df, lead=lead_from_cycle(12))   # 12Z cycle -> lead 0 (24-hour); 00Z cycle -> lead 1 (48-hour)

Safety rules enforced here (each one was a real finding in Rev3's audit):
  * `lead` is NEVER taken from the data: the caller passes it, and lead_from_cycle() derives it from the HRRR cycle that was read.
    A wrong flag degrades scores quietly (AUC-ROC -0.005) instead of failing loudly, so it is set in exactly one place.
  * all model inputs must be present, finite, and in plausible ranges (checked against the training distribution).
  * the calibrator of the SAME lead is applied; thresholds are raw-score thresholds chosen on validation.

CLI:  python deploy/predict.py --features feats.parquet --lead 0 --variant bit_best --out scores.parquet
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import json
import joblib
import numpy as np
import pandas as pd
from lib import *

PLAUSIBLE = {  # hard physical sanity bounds on the HRRR-derived inputs (units as in the training tables)
    "hrrr_tmp": (-45, 55), "hrrr_vpd": (0, 12), "hrrr_wind": (0, 60), "hrrr_mstav": (0, 1.0001),
    "aft_vpd_max": (0, 12), "aft_gust_max": (0, 80), "aft_wind_max": (0, 60), "aft_tmp_max": (-45, 55),
    "aft_mstav_min": (0, 100.01), "vpd_at_peakgust": (0, 12), "mstav_at_peakgust": (0, 100.01), "coin_hours": (0, 4),
    "vpd_range": (0, 12), "tmp_range": (0, 45), "drought_score": (0, 5.0001),
}


def lead_from_cycle(cycle_hour_utc):
    """HRRR cycle that supplied the fire-day features -> lead flag. 12Z -> 0 (24-hour product), 00Z -> 1 (48-hour product)."""
    c = int(cycle_hour_utc)
    if c == 12:
        return 0
    if c == 0:
        return 1
    raise ValueError(f"cycle {c}Z is not used by this model (only 12Z -> lead 0, 00Z -> lead 1)")


class ModelBundle:
    def __init__(self, variant="bit_best", device="cpu"):
        self.variant, self.dir = variant, MODELS / variant
        self.meta = json.load(open(self.dir / "bundle.json"))
        self.parts = []
        comps = self.meta.get("components") or [variant]
        for c in comps:
            ms, meta = load_models(MODELS / c, device=device)
            self.parts.append((ms, meta["features"]))
        self.iso = {L: joblib.load(self.dir / f"isotonic_lead{L}.joblib") for L in (0, 1)}
        opf = self.dir / "operating_points.json"
        self.operating_points = json.load(open(opf)) if opf.exists() else {}
        self.required = sorted({f for _, feats in self.parts for f in feats if f != "lead"})

    def check_inputs(self, df):
        missing = [c for c in self.required if c not in df.columns]
        assert not missing, f"missing model inputs: {missing}"
        bad = df[self.required].replace([np.inf, -np.inf], np.nan).isna().sum()
        bad = bad[bad > 0]
        assert bad.empty, f"null/non-finite inputs: {bad.to_dict()}"
        oor = {}
        for c, (lo, hi) in PLAUSIBLE.items():
            if c in df.columns:
                n = int(((df[c] < lo) | (df[c] > hi)).sum())
                if n:
                    oor[c] = n
        assert not oor, f"inputs outside physical range (units wrong?): {oor}"

    def score(self, df, lead):
        assert lead in (0, 1), "lead must be 0 (24-hour) or 1 (48-hour)"
        self.check_inputs(df)
        X = add_engineered(df.copy())
        X["lead"] = lead
        raw = np.mean([predict_mean(ms, X, feats) for ms, feats in self.parts], axis=0).astype("float32")
        cal = self.iso[lead].predict(raw).astype("float32")
        out = pd.DataFrame({"raw_score": raw, "calibrated_probability": cal})
        if "h3_5" in df:
            out.insert(0, "h3_5", df["h3_5"].values)
        out["lead"] = lead
        return out

    def flag(self, out, lead, policy="recall_80_on_val"):
        """Flag hexagons with the validation-derived raw threshold of the chosen policy (best_f1_on_val, recall_50/70/80/90_on_val)."""
        thr = self.operating_points[str(lead)][policy]
        out = out.copy(); out["flag"] = out.raw_score >= thr; out["threshold"] = thr; out["policy"] = policy
        return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--features", required=True); ap.add_argument("--lead", type=int, required=True, choices=[0, 1])
    ap.add_argument("--variant", default="bit_best"); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    mb = ModelBundle(a.variant)
    res = mb.score(pd.read_parquet(a.features), a.lead)
    res.to_parquet(a.out, index=False)
    print(f"scored {len(res):,} rows with {a.variant}, lead {a.lead} -> {a.out}")
