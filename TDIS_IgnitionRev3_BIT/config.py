"""
TDIS_IgnitionRev3_BIT -- shared configuration.

One place for paths, feature lists, years and recipes. Every script imports from here.

DATA SOURCE: the Rev3 handoff package (read-only, never modified). Default location is the sibling
folder ../TDIS_IgnitionRev3 ; override with the environment variable TDIS_REV3_DIR.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REV3 = Path(os.environ.get("TDIS_REV3_DIR", ROOT.parent / "TDIS_IgnitionRev3"))
# TDIS served model's scored res-5 panel (used only as a same-rows reference in the evaluation)
TDIS_SERVED_SCORES = Path(os.environ.get(
    "TDIS_SERVED_SCORES", ROOT.parent / "TDIS_Ignition" / "data" / "scored" / "operational_historical_res5_v2.parquet"))

DATA = ROOT / "data"
MODELS = ROOT / "models"
RESULTS = ROOT / "results"
FIGS = RESULTS / "figures"
ASSETS = ROOT / "deploy" / "assets"
for _d in (DATA, MODELS, RESULTS, FIGS, ASSETS):
    _d.mkdir(parents=True, exist_ok=True)

# ---- Rev3 input files (read-only) -----------------------------------------------------------------
R3_TRAIN = REV3 / "training" / "inputs" / "pooled_training_table.parquet"
R3_PANEL_BASE = REV3 / "Res5" / "inputs" / "realpop_panel_base.parquet"      # 2024-01..2026-07, 23 served feats + y
R3_PANEL_2020 = REV3 / "Res5" / "inputs" / "panel2020.parquet"
R3_PANEL_2023 = REV3 / "Res5" / "inputs" / "panel2023.parquet"
R3_ALIGNED_12Z = REV3 / "Res5" / "inputs" / "aligned_res5.parquet"           # 10 fire-day feats, 12Z run (lead 0)
R3_ALIGNED_00Z = REV3 / "Res5" / "inputs" / "day2_res5.parquet"              # 10 fire-day feats, 00Z run (lead 1)
R3_HEX_ECO = REV3 / "Res5" / "inputs" / "hex_ecoregion.csv"

# ---- Features -------------------------------------------------------------------------------------
STATIC12 = ["road_dist_km", "ecoregion_id", "elevation_m", "slope_deg", "aspect_deg", "avg_burn_prob", "whp",
            "flep4", "cfl", "cbd", "cbh", "powerline_dist_km"]
CAL6 = ["sin_month", "cos_month", "sin_dow", "cos_dow", "is_weekend", "is_holiday"]
SNAP4 = ["hrrr_tmp", "hrrr_vpd", "hrrr_wind", "hrrr_mstav"]
DROUGHT1 = ["drought_score"]
NEW10 = ["aft_vpd_max", "aft_gust_max", "aft_wind_max", "aft_tmp_max", "aft_mstav_min", "vpd_at_peakgust",
         "mstav_at_peakgust", "coin_hours", "vpd_range", "tmp_range"]
FEATS33 = STATIC12 + CAL6 + SNAP4 + DROUGHT1 + NEW10
DEAD = ["flep4", "cfl"]            # 0.00% gain in every TDIS / BIT / Rev3 model

# Interaction terms (our addition). bp_x_vpd / whp_x_vpd / bp_x_drought are plain products (checked on BIT V3 data).
INTERACTIONS = {
    "bp_x_vpd": ("avg_burn_prob", "hrrr_vpd"),
    "whp_x_vpd": ("whp", "hrrr_vpd"),
    "bp_x_drought": ("avg_burn_prob", "drought_score"),
    "bp_x_aftvpd": ("avg_burn_prob", "aft_vpd_max"),     # new: ties the static hazard to the fire-day VPD peak
    "whp_x_aftvpd": ("whp", "aft_vpd_max"),
}
F31 = [f for f in FEATS33 if f not in DEAD]
FEATURE_SETS = {                       # all scored with the `lead` flag appended
    "f33": FEATS33,                    # Rev3 exactly
    "f31": F31,                        # Rev3 minus the two dead LANDFIRE features
    "f36x": F31 + list(INTERACTIONS),  # f31 + our interaction terms
}

# ---- Years / design (identical to Rev3 so results are directly comparable) ----------------------------
TRAIN_YEARS = {0: [2018, 2019, 2021, 2022], 1: [2021, 2022]}   # 2020 held out of training
VAL_YEARS = [2023, 2024]                                        # tuning + calibrators ONLY
TEST_YEARS = {0: [2025, 2020, 2026], 1: [2025, 2026]}           # never used for any choice
LEAD_MEANING = {0: "24-hour product: fire-day features from HRRR 12Z run F24-F36",
                1: "48-hour product: fire-day features from HRRR 00Z run F36-F48"}

SEEDS = [42, 1, 7]
REV3_RECIPE = dict(n_estimators=1000, max_depth=9, min_child_weight=30, learning_rate=0.02, subsample=0.8,
                   colsample_bytree=0.8, eval_metric="aucpr", tree_method="hist")
THRESHOLDS = (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
BUDGETS = (0.01, 0.05, 0.10, 0.20, 0.30, 0.40, 0.50)            # share of hex-days flagged

# variants trained by 03_train.py
VARIANTS = {
    "rev3":       "Rev3 way: f33 + lead, Rev3 recipe (depth 9, mcw 30, lr 0.02, 1000 trees), 3 seeds",
    "bit_tuned":  "Our way, step 1: f33 + lead, hyperparameters tuned on the real-population validation",
    "bit_best":   "Our way, step 2: best feature set (data-selected) + tuned hyperparameters",
    "blend":      "Average of rev3 and bit_best raw scores (both recipes' strengths)",
}

# ---- Published reference numbers (from the source documents; NOT recomputed here) --------------------
REFERENCE = {
    "TDIS served (23 feat)": dict(source="TDIS_Ignition/README.md", universe="res-5, 2024-2026, base 1.92%",
                                  auc_roc=0.7968, auc_pr=0.0878, lift=4.58),
    "BIT V3 final (27 feat)": dict(source="TDIS_Ignition_BIT_V3/FINAL_MODEL_COMPARISON_REPORT.md",
                                   universe="res-5, 19 sampled dates, base 1.61%", auc_roc=0.6438, auc_pr=0.0508, lift=3.15),
    "Rev3 pooled lead 0 (published)": dict(source="TDIS_IgnitionRev3/docs/POOLED_MODEL.md",
                                           universe="res-5 Texas, 2025+2020+2026, base 2.96%", auc_roc=0.7527, auc_pr=0.1048),
    "Rev3 pooled lead 1 (published)": dict(source="TDIS_IgnitionRev3/docs/POOLED_MODEL.md",
                                           universe="res-5 Texas, 2025+2026, base 2.91%", auc_roc=0.7616, auc_pr=0.1113),
}
