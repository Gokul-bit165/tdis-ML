"""Copy a trained TDIS_IgnitionRev3_BIT model into this service (run on a PC after retraining, then rebuild the image).

    python import_rev3_bundle.py                         # variant rev3 from ../TDIS_IgnitionRev3_BIT
    python import_rev3_bundle.py --variant blend         # blend also copies its component bundles (rev3, bit_best)
    python import_rev3_bundle.py --source D:/path/TDIS_IgnitionRev3_BIT

Writes
  model/<variant>/...            seed*.json, isotonic_lead{0,1}.joblib, operating_points.json, bundle.json
  model/model_card.json          variant, test metrics per product, operating points, drought fallback date (read by the API)
  data/hex_static.parquet        2,556 Texas res-5 hexagons: 12 static layers, centroid, east_central flag
  data/drought_fallback.parquet  last drought_score per hexagon in the training panels (used only when no drought file
                                 is uploaded; such runs are marked degraded)
"""
import argparse
import json
import shutil
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
PRODUCTS = {"24h": 0, "48h": 1}
CARD_POLICIES = ("best_f1_on_val", "recall_50_on_val", "recall_80_on_val")


def copy_bundle(src_models: Path, variant: str, dst_models: Path) -> list[str]:
    meta = json.loads((src_models / variant / "bundle.json").read_text())
    copied = []
    for name in [variant, *meta.get("components", [])]:
        src, dst = src_models / name, dst_models / name
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst)
        copied.append(name)
    return copied


def model_card(source: Path, variant: str, drought_date: str) -> dict:
    metrics = json.loads((source / "results" / "metrics.json").read_text())
    bundle = json.loads((source / "models" / variant / "bundle.json").read_text())
    products = {}
    for product, lead in PRODUCTS.items():
        m = metrics["leads"][variant][str(lead)]
        test = m["test"]["combined"]
        products[product] = {
            "lead": lead,
            "test_years": bundle.get("test_years", {}).get(str(lead)) or [y for y in m["test"] if y != "combined"],
            "test": {k: test[k] for k in ("hex_days", "fires", "base_rate", "auc_roc", "auc_pr", "lift")},
            "regions": {r: {k: v[k] for k in ("base_rate", "auc_roc", "auc_pr")} for r, v in m["regions"].items()},
            "operating_points_test": {p: {k: m["operating_points_test"][p][k] for k in
                                          ("threshold", "recall", "precision", "flagged_share")} for p in CARD_POLICIES},
            "calibration_test": m["calibration"]["calibrated"],
        }
    return {
        "variant": variant,
        "description": metrics["descriptions"].get(variant, ""),
        "created": bundle.get("created"),
        "train_years_by_lead": bundle.get("train_years_by_lead"),
        "validation_years": bundle.get("validation_years"),
        "products": products,
        "drought_fallback_date": drought_date,
        "source": "TDIS_IgnitionRev3_BIT results/metrics.json (real population: every Texas res-5 hexagon, every day)",
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=str(HERE.parent / "TDIS_IgnitionRev3_BIT"))
    ap.add_argument("--variant", default="rev3", choices=["rev3", "bit_tuned", "bit_best", "blend"])
    a = ap.parse_args()
    source = Path(a.source)

    dst_models = HERE / "model"
    dst_models.mkdir(exist_ok=True)
    copied = copy_bundle(source / "models", a.variant, dst_models)
    print(f"model bundles copied: {copied}")

    data = HERE / "data"
    data.mkdir(exist_ok=True)
    shutil.copy2(source / "deploy" / "assets" / "hex_static.parquet", data / "hex_static.parquet")

    panels = pd.read_parquet(source / "data" / "panels.parquet", columns=["h3_5", "date", "drought_score"])
    last = (panels.sort_values("date").groupby("h3_5", as_index=False)
            .agg(drought_score=("drought_score", "last"), date=("date", "last")))
    last["drought_score"] = last["drought_score"].astype("float32")
    last.to_parquet(data / "drought_fallback.parquet", index=False)
    drought_date = str(last["date"].max().date())
    print(f"drought fallback: {len(last):,} hexagons, values as of {drought_date}")

    card = model_card(source, a.variant, drought_date)
    (dst_models / "model_card.json").write_text(json.dumps(card, indent=2))
    for product, p in card["products"].items():
        t = p["test"]
        print(f"{product}: test AUC-ROC {t['auc_roc']}, AUC-PR {t['auc_pr']}, base rate {t['base_rate']}")
    print(f"set MODEL_VARIANT={a.variant} on the job and the API")


if __name__ == "__main__":
    main()
