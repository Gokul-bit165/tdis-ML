"""Forecast job: build tomorrow's wildfire-ignition map for Texas from NOAA HRRR and publish it to Postgres.

One run = one product for one target date T, scored for all 2,556 Texas H3 resolution-5 hexagons:
  24h product (lead 0): HRRR 12Z run of T-1, F24-F36. Schedule after the 12Z cycle is out   (~14:40 UTC on T-1)
  48h product (lead 1): HRRR 00Z run of T-1, F36-F48. Schedule after the 00Z cycle is out   (~02:40 UTC on T-1)
Both also use the 00Z run of T-1, F24 for the 4 snapshot features. In both cases T = the UTC date of the cycle + 1,
so the 48h run made on the evening of day D (Texas time) is for D+2 and the next afternoon's 24h run replaces it.

Steps: HRRR -> 14 weather inputs (hrrr_features.py) + 12 static layers (data/hex_static.parquet) + calendar +
drought -> score (3 seeds averaged, per-lead calibrator) -> wildfire_ignition_runs / wildfire_ignition_hexes.

Drought: the model needs the latest released US Drought Monitor map per hexagon. There is no live feed yet. If
DROUGHT_URI holds a .csv/.parquet (columns h3_5, drought_score) the newest one is used; otherwise the last values in
the training panels (data/drought_fallback.parquet) are used and the run is marked degraded (the map says so).

Env: DATABASE_URL; PRODUCT = 24h | 48h | auto (default: by UTC hour, 12Z cycle from 12:00 UTC, else 00Z);
     TARGET_DATE (YYYY-MM-DD, backfill/test); MODEL_DIR, MODEL_VARIANT (default rev3); DROUGHT_URI; STATUS_URI;
     HRRR_WAIT_MINUTES (default 60: keep retrying a cycle that is not published yet); HRRR_SAVE_DIR;
     FORCE=1 (re-score a cycle that already has a run); DRY_RUN=1 (no database; write OUT_DIR/scores.parquet).
"""
from __future__ import annotations

import io
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import hrrr_features
from rev3_model import PRODUCTS, STATIC12, ModelBundle, calendar_features, lead_from_cycle, risk_level_raw
from store import Store

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("DATA_DIR", HERE / "data"))
DROUGHT_STALE_DAYS = 14  # USDM maps are weekly; older than two maps means the feed has stopped


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc):%H:%M:%S}] {msg}", flush=True)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def plan_run(now: pd.Timestamp, product: str, target_date: str | None) -> tuple[str, pd.Timestamp, pd.Timestamp, int]:
    """-> (product, target date T, HRRR cycle init (UTC), lead)."""
    if product == "auto":
        product = "24h" if (target_date or now.hour >= 12) else "48h"
    if product not in PRODUCTS:
        raise ValueError(f"PRODUCT must be 24h, 48h or auto, not {product!r}")
    cycle_hour = PRODUCTS[product]["cycle"]
    lead = lead_from_cycle(cycle_hour)  # the ONLY place the lead flag is set
    if lead != PRODUCTS[product]["lead"]:
        raise AssertionError(f"{product} must be lead {PRODUCTS[product]['lead']}")
    target = pd.Timestamp(target_date).normalize() if target_date else now.normalize() + pd.Timedelta(days=1)
    cycle = hrrr_features.hrrr_inits(target, lead)[0]
    return product, target, cycle, lead


def load_drought(hexes: pd.DataFrame, target: pd.Timestamp) -> tuple[pd.Series, str, str | None]:
    """-> (drought_score per hexagon aligned to `hexes`, source description, degraded reason or None)."""
    fb = pd.read_parquet(DATA / "drought_fallback.parquet")
    fallback, fallback_date = fb.set_index("h3_5")["drought_score"], str(fb["date"].max().date())
    uri = os.environ.get("DROUGHT_URI")
    files = []
    if uri:
        try:
            store = Store(uri)
            files = store.list_info((".csv", ".parquet"))
        except Exception as e:  # storage trouble must not stop the forecast
            log(f"WARNING: cannot list drought files in {uri}: {type(e).__name__}: {e}")
    if not files:
        values = hexes["h3_5"].map(fallback).astype("float32")
        return (values, f"training panels as of {fallback_date}",
                f"drought map is stale (no drought file uploaded; using values from {fallback_date})")

    name, uploaded_at = files[-1]
    raw = store.read_bytes(name)
    d = pd.read_parquet(io.BytesIO(raw)) if name.lower().endswith(".parquet") else pd.read_csv(io.BytesIO(raw))
    if not {"h3_5", "drought_score"} <= set(d.columns):
        raise ValueError(f"drought file {name} needs columns h3_5, drought_score (has {list(d.columns)})")
    values = hexes["h3_5"].map(d.drop_duplicates("h3_5").set_index("h3_5")["drought_score"]).astype("float32")
    problems = []
    n_missing = int(values.isna().sum())
    if n_missing:
        problems.append(f"{n_missing} hexagons missing from drought file {name} (filled from {fallback_date} values)")
        values = values.fillna(hexes["h3_5"].map(fallback)).astype("float32")
    age = (target - pd.Timestamp(uploaded_at).tz_convert(None).normalize()).days
    if age > DROUGHT_STALE_DAYS:
        problems.append(f"drought file {name} is {age} days old")
    return values, f"{name} (uploaded {uploaded_at})", "; ".join(problems) or None


def build_features(target: pd.Timestamp, lead: int, hexes: pd.DataFrame) -> pd.DataFrame:
    """HRRR inputs, retried while the cycle is not yet published (up to HRRR_WAIT_MINUTES)."""
    deadline = time.time() + 60 * float(os.environ.get("HRRR_WAIT_MINUTES", "60"))
    save_dir = os.environ.get("HRRR_SAVE_DIR", "/tmp/hrrr")
    attempt = 0
    while True:
        attempt += 1
        try:
            return hrrr_features.build(target, lead, hexes, save_dir=save_dir, log=log)
        except Exception as e:  # not published yet, or a dropped download
            if time.time() + 300 > deadline:
                raise RuntimeError(f"HRRR inputs unavailable after {attempt} attempts: {type(e).__name__}: {e}") from e
            log(f"attempt {attempt}: {type(e).__name__}: {e}; retrying in 5 minutes")
            time.sleep(300)


def score_forecast(bundle: ModelBundle, target: pd.Timestamp, lead: int, hexes: pd.DataFrame,
                   weather: pd.DataFrame, drought: pd.Series) -> pd.DataFrame:
    x = weather.merge(hexes[["h3_5"] + STATIC12], on="h3_5", how="left")
    if len(x) != len(hexes) or x[STATIC12].isna().any().any():
        raise ValueError("static layers missing for some hexagons")
    for k, v in calendar_features(target).items():
        x[k] = np.float32(v)
    x["drought_score"] = x["h3_5"].map(dict(zip(hexes["h3_5"], drought.values))).astype("float32")
    scores = bundle.score(x, lead)  # raises on missing / non-finite / implausible inputs
    out = hexes[["h3_5", "lat", "lon", "east_central"]].merge(
        pd.DataFrame({"h3_5": x["h3_5"].values, "raw_probability": scores["raw_score"].values,
                      "probability": scores["calibrated_probability"].values}), on="h3_5")
    return out


def main() -> int:
    t0 = time.time()
    now = pd.Timestamp.now(tz="UTC").tz_convert(None)
    product, target, cycle, lead = plan_run(now, os.environ.get("PRODUCT", "auto"), os.environ.get("TARGET_DATE"))
    source_key = f"hrrr:{cycle:%Y-%m-%dT%H}Z"
    dry_run = os.environ.get("DRY_RUN") == "1"
    status_store = Store(os.environ["STATUS_URI"]) if os.environ.get("STATUS_URI") else None
    log(f"{product} product | target {target.date()} | lead {lead} | HRRR cycle {cycle:%Y-%m-%d %HZ}"
        f"{' | DRY RUN' if dry_run else ''}")

    conn = None
    if not dry_run:
        import db

        conn = db.connect(autocommit=True)
        db.ensure_schema(conn)
        if not db.try_lock(conn):
            log("another scoring run is in progress; exiting")
            return 0
        if os.environ.get("FORCE") != "1" and db.already_published(conn, source_key):
            log(f"nothing new: {source_key} already has a run (FORCE=1 re-scores it)")
            return 0
        db.job_started(conn)

    def report(ok: bool, **info) -> None:
        if status_store is not None:
            try:
                status_store.write_json("status.json", {"status": "ok" if ok else "error", "product": product,
                                                        "for_date": str(target.date()), "hrrr_cycle": source_key,
                                                        "at": now_iso(), **info})
            except Exception as e:  # never let reporting hide the real result
                log(f"WARNING: could not write status.json: {e}")

    try:
        bundle = ModelBundle(os.environ.get("MODEL_DIR", HERE / "model"), os.environ.get("MODEL_VARIANT", "rev3"))
        hexes = pd.read_parquet(DATA / "hex_static.parquet")
        weather = build_features(target, lead, hexes)
        drought, drought_source, degraded = load_drought(hexes, target)
        log(f"drought: {drought_source}{' | DEGRADED: ' + degraded if degraded else ''}")
        out = score_forecast(bundle, target, lead, hexes, weather, drought)
    except Exception as e:
        message = f"{type(e).__name__}: {e}"
        log(f"ERROR: {message}")
        report(False, error=message)
        if conn is not None:
            try:
                db.record_error(conn, source_key, message, target.date(), product)
                db.job_finished(conn, False)
            except Exception as e2:
                log(f"WARNING: could not record the error in the database: {e2}")
        return 1

    thresholds = bundle.risk_thresholds(lead)
    bands = out["raw_probability"].map(lambda r: risk_level_raw(r, thresholds)).value_counts().to_dict()
    log(f"scored {len(out):,} hexagons: mean probability {out['probability'].mean():.4f}, "
        f"max {out['probability'].max():.4f}, bands {bands}")

    if dry_run:
        out_dir = Path(os.environ.get("OUT_DIR", "/tmp/forecast"))
        out_dir.mkdir(parents=True, exist_ok=True)
        out.to_parquet(out_dir / f"{target.date()}_{product}.parquet", index=False)
        (out_dir / f"{target.date()}_{product}.json").write_text(json.dumps(
            {"product": product, "lead": lead, "for_date": str(target.date()), "hrrr_cycle": source_key,
             "thresholds": thresholds, "bands": bands, "degraded": degraded, "drought": drought_source}, indent=2))
        log(f"dry run: wrote {out_dir} in {time.time() - t0:.0f}s")
        return 0

    meta = {"for_date": target.date(), "product": product, "hrrr_cycle": cycle.tz_localize("UTC"),
            "source_file": source_key, "model": bundle.name, "thresholds": {**thresholds, "lead": lead},
            "degraded": degraded, "data_source": "real"}
    try:
        run_id = db.publish_forecast(conn, out, meta)
    except Exception as e:
        message = f"database write failed: {type(e).__name__}: {e}"
        log(f"ERROR: {message}")
        report(False, error=message)
        db.job_finished(conn, False)
        return 1
    report(True, run_id=run_id, n_hexagons=int(len(out)), degraded=degraded, bands=bands)
    db.job_finished(conn, True)
    log(f"run {run_id}: {product} forecast for {target.date()} published in {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
