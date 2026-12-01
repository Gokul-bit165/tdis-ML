"""TDIS Ignition Rev3 BIT model: feature definitions and the scorer, shared by the forecast job and the API.

Ported from TDIS_IgnitionRev3_BIT (config.py, lib.py, deploy/predict.py, deploy/run_daily.py) without changing any
definition. Keep them identical when the model is retrained: a different holiday list or interaction formula
changes scores quietly.

One pooled XGBoost model (3 seeds, averaged) serves two products through a `lead` input:
    24h product (lead 0): fire-day features from the HRRR 12Z run of T-1 (F24-F36)
    48h product (lead 1): fire-day features from the HRRR 00Z run of T-1 (F36-F48)
The lead is NEVER read from data: it comes from the HRRR cycle via lead_from_cycle(), the only place it is set.
Each lead has its own isotonic calibrator; risk bands use raw-score thresholds chosen on validation 2023-24.
"""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

STATIC12 = ["road_dist_km", "ecoregion_id", "elevation_m", "slope_deg", "aspect_deg", "avg_burn_prob", "whp",
            "flep4", "cfl", "cbd", "cbh", "powerline_dist_km"]
CAL6 = ["sin_month", "cos_month", "sin_dow", "cos_dow", "is_weekend", "is_holiday"]
SNAP4 = ["hrrr_tmp", "hrrr_vpd", "hrrr_wind", "hrrr_mstav"]
NEW10 = ["aft_vpd_max", "aft_gust_max", "aft_wind_max", "aft_tmp_max", "aft_mstav_min", "vpd_at_peakgust",
         "mstav_at_peakgust", "coin_hours", "vpd_range", "tmp_range"]
INTERACTIONS = {
    "bp_x_vpd": ("avg_burn_prob", "hrrr_vpd"),
    "whp_x_vpd": ("whp", "hrrr_vpd"),
    "bp_x_drought": ("avg_burn_prob", "drought_score"),
    "bp_x_aftvpd": ("avg_burn_prob", "aft_vpd_max"),
    "whp_x_aftvpd": ("whp", "aft_vpd_max"),
}

# Hard physical sanity bounds on the HRRR-derived inputs (units as in the training tables).
PLAUSIBLE = {
    "hrrr_tmp": (-45, 55), "hrrr_vpd": (0, 12), "hrrr_wind": (0, 60), "hrrr_mstav": (0, 1.0001),
    "aft_vpd_max": (0, 12), "aft_gust_max": (0, 80), "aft_wind_max": (0, 60), "aft_tmp_max": (-45, 55),
    "aft_mstav_min": (0, 100.01), "vpd_at_peakgust": (0, 12), "mstav_at_peakgust": (0, 100.01), "coin_hours": (0, 4),
    "vpd_range": (0, 12), "tmp_range": (0, 45), "drought_score": (0, 5.0001),
}

# The fixed dates present in the training tables (not the federal calendar); reproduced exactly.
HOLIDAYS_MMDD = {"01-01", "06-19", "07-04", "10-31", "11-11", "12-25"}

PRODUCTS = {"24h": {"lead": 0, "cycle": 12}, "48h": {"lead": 1, "cycle": 0}}

# Map risk bands -> operating point (raw-score threshold chosen on validation). Highest first.
RISK_POLICIES = (("very_high", "best_f1_on_val"), ("high", "recall_50_on_val"), ("moderate", "recall_80_on_val"))


def lead_from_cycle(cycle_hour_utc: int) -> int:
    """HRRR cycle that supplied the fire-day features -> lead flag. 12Z -> 0 (24-hour), 00Z -> 1 (48-hour)."""
    c = int(cycle_hour_utc)
    if c == 12:
        return 0
    if c == 0:
        return 1
    raise ValueError(f"cycle {c}Z is not used by this model (only 12Z -> lead 0, 00Z -> lead 1)")


def calendar_features(target_date) -> dict:
    t = pd.Timestamp(target_date)
    return {"sin_month": np.sin(2 * np.pi * t.month / 12), "cos_month": np.cos(2 * np.pi * t.month / 12),
            "sin_dow": np.sin(2 * np.pi * t.dayofweek / 7), "cos_dow": np.cos(2 * np.pi * t.dayofweek / 7),
            "is_weekend": float(t.dayofweek >= 5), "is_holiday": float(t.strftime("%m-%d") in HOLIDAYS_MMDD)}


def add_engineered(df: pd.DataFrame) -> pd.DataFrame:
    """Add the interaction terms (float32). Safe to call twice."""
    for name, (a, b) in INTERACTIONS.items():
        if name not in df:
            df[name] = (df[a].astype("float64") * df[b].astype("float64")).astype("float32")
    return df


def _load_seeds(bundle_dir: Path) -> tuple[list, list[str]]:
    import xgboost as xgb  # imported here: the map API never needs it

    meta = json.loads((bundle_dir / "bundle.json").read_text())
    models = []
    for seed in meta["seeds"]:
        m = xgb.XGBClassifier()
        m.load_model(str(bundle_dir / f"seed{seed}.json"))
        m.set_params(device="cpu", n_jobs=-1)  # trained on GPU; CPU scores 2,556 hexagons in about a second
        if m.get_booster().feature_names != meta["features"]:
            raise ValueError(f"feature order mismatch in {bundle_dir}")
        models.append(m)
    return models, meta["features"]


class ModelBundle:
    """A variant directory (model/<variant>/): seed*.json, isotonic_lead{0,1}.joblib, operating_points.json, bundle.json.
    A blend bundle lists `components`; their directories sit next to it and their raw scores are averaged."""

    def __init__(self, model_dir: str | Path, variant: str = "rev3"):
        model_dir = Path(model_dir)
        self.model_dir, self.variant, self.dir = model_dir, variant, model_dir / variant
        self.meta = json.loads((self.dir / "bundle.json").read_text())
        self.components = self.meta.get("components") or [variant]
        features = {f for c in self.components for f in json.loads((model_dir / c / "bundle.json").read_text())["features"]}
        self.required = sorted(features - {"lead"} - set(INTERACTIONS))
        self.operating_points = json.loads((self.dir / "operating_points.json").read_text())
        card = model_dir / "model_card.json"
        self.card = json.loads(card.read_text()) if card.exists() else {}
        self.name = f"tdis_ignition_rev3_bit:{variant}"
        # The XGBoost seeds (~90 MB) and calibrators load on first use: the map API never scores, so it starts faster.
        self._parts = self._calibrators = None

    @property
    def parts(self) -> list:
        if self._parts is None:
            self._parts = [_load_seeds(self.model_dir / c) for c in self.components]
        return self._parts

    @property
    def calibrators(self) -> dict:
        if self._calibrators is None:
            self._calibrators = {lead: joblib.load(self.dir / f"isotonic_lead{lead}.joblib") for lead in (0, 1)}
        return self._calibrators

    def check_inputs(self, df: pd.DataFrame) -> None:
        missing = [c for c in self.required if c not in df.columns]
        if missing:
            raise ValueError(f"missing model inputs: {missing}")
        bad = df[self.required].replace([np.inf, -np.inf], np.nan).isna().sum()
        bad = bad[bad > 0]
        if not bad.empty:
            raise ValueError(f"null/non-finite inputs: {bad.to_dict()}")
        out_of_range = {c: int(((df[c] < lo) | (df[c] > hi)).sum()) for c, (lo, hi) in PLAUSIBLE.items() if c in df}
        out_of_range = {c: n for c, n in out_of_range.items() if n}
        if out_of_range:
            raise ValueError(f"inputs outside physical range (units wrong?): {out_of_range}")

    def score(self, df: pd.DataFrame, lead: int) -> pd.DataFrame:
        """raw_score (ranking score; thresholds apply to it) and calibrated_probability (chance of a satellite-detected
        fire in the hexagon that day, about 3% on average) for every row."""
        if lead not in (0, 1):
            raise ValueError("lead must be 0 (24-hour) or 1 (48-hour)")
        self.check_inputs(df)
        x = add_engineered(df.copy())
        x["lead"] = lead
        raw = np.mean([np.mean([m.predict_proba(x[feats])[:, 1] for m in models], axis=0)
                       for models, feats in self.parts], axis=0).astype("float32")
        cal = self.calibrators[lead].predict(raw).astype("float32")
        return pd.DataFrame({"raw_score": raw, "calibrated_probability": cal}, index=df.index)

    def risk_thresholds(self, lead: int) -> dict:
        """{'very_high': t1, 'high': t2, 'moderate': t3} raw-score thresholds for this lead."""
        ops = self.operating_points[str(lead)]
        return {band: float(ops[policy]) for band, policy in RISK_POLICIES}


def risk_level_raw(raw: float, thresholds: dict) -> str:
    for band, _ in RISK_POLICIES:
        if raw >= thresholds[band]:
            return band
    return "low"
