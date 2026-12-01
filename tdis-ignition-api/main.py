"""
TDIS Ignition API (Rev3 BIT model).

Serves wildfire-ignition forecasts to the TDIS portal map. Forecasts are written to Postgres by the forecast job
(forecast_job.py: NOAA HRRR -> model -> 2,556 Texas H3 resolution-5 hexagons, a 24-hour and a 48-hour product
each day); this API reads only from the database, and also exposes the model for scoring caller-supplied rows.

Endpoints (all under /api/v1/ignition):
  GET  /dates                                               prediction dates from today on, with the run served for each
  GET  /coverage?res=4..8&bbox=w,s,e,n[&date=YYYY-MM-DD]    hexagons of a run (feeds the map); res is capped at the run's
                                                            finest resolution (5 for forecasts)
  GET  /runs                                                recent runs, newest first
  GET  /status                                              the latest run, including a failed one
  GET  /model-info                                          test metrics per product, features, risk bands
  POST /predict                                             score caller-supplied rows for one lead

Env: DATABASE_URL (required), MODEL_DIR, MODEL_VARIANT (default rev3), CORS_ORIGINS.
"""
import os
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

import db
from rev3_model import ModelBundle, risk_level_raw

HERE = Path(__file__).resolve().parent
MODEL_DIR = Path(os.environ.get("MODEL_DIR", HERE / "model"))
MODEL_VARIANT = os.environ.get("MODEL_VARIANT", "rev3")
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")

# Old uploaded-feature runs (BIT V2) have no thresholds: they keep the calibrated-probability bands they were shown with.
LEGACY_RISK_BANDS = [(0.6, "very_high"), (0.4, "high"), (0.2, "moderate"), (0.0, "low")]
COVERAGE_RESOLUTIONS = (4, 5, 6, 7, 8)
BBOX_REQUIRED_FROM_RES = 7  # statewide hexagons this fine would be 100k+ polygons
CURRENT_RUN_REFRESH_SECONDS = 30
CACHE_MAX_ENTRIES = 64
BROWSER_CACHE_SECONDS = 60
POOL_MAX_SIZE = int(os.environ.get("DB_POOL_MAX", "8"))

state: dict = {}
_lock = threading.Lock()


def risk_level(run: dict, probability: float, raw: float | None) -> str:
    thresholds = run.get("thresholds")
    if thresholds and raw is not None:
        return risk_level_raw(raw, thresholds)
    for floor, name in LEGACY_RISK_BANDS:
        if probability >= floor:
            return name
    return "low"


def warm_up() -> None:
    """Pre-load the statewide views so the first visitor after a restart does not wait on the database."""
    try:
        runs = [current_run(None)] + with_db(lambda c: db.forecast_dates(c))
        for run in runs:
            for res in (4, 5):
                build_coverage(run, res, None)
    except Exception as e:  # noqa: BLE001
        print(f"warm-up skipped: {type(e).__name__}: {e}", flush=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    bundle = ModelBundle(MODEL_DIR, MODEL_VARIANT)
    pool = None
    url = os.environ.get("DATABASE_URL")
    if url:
        # Open lazily so the API still starts (and /health reports the problem) if the database is down.
        pool = ConnectionPool(url, min_size=1, max_size=POOL_MAX_SIZE, open=False, timeout=15,
                              kwargs={"autocommit": True})
        pool.open(wait=False)
    state.update(bundle=bundle, pool=pool, current=None, current_checked=0.0, cache={})
    if pool is not None:
        threading.Thread(target=warm_up, daemon=True).start()
    yield
    if pool is not None:
        pool.close()
    state.clear()


app = FastAPI(title="TDIS Ignition API", version="3.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["GET", "POST"], allow_headers=["*"])
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=4)


def pool() -> ConnectionPool:
    if state.get("pool") is None:
        raise HTTPException(503, "DATABASE_URL is not configured on this instance.")
    return state["pool"]


def with_db(fn):
    """Run fn(conn) on a pooled connection; any database failure becomes a 503."""
    try:
        with pool().connection() as conn:
            return fn(conn)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(503, f"Database unavailable: {type(e).__name__}")


def current_run(for_date: str | None) -> dict:
    """The run to serve. The default run is re-checked at most every CURRENT_RUN_REFRESH_SECONDS."""
    if for_date is None and state["current"] and time.time() - state["current_checked"] < CURRENT_RUN_REFRESH_SECONDS:
        return state["current"]
    run = with_db(lambda c: db.current_run(c, for_date))
    if run is None:
        raise HTTPException(404, f"No predictions for {for_date}." if for_date else "No predictions have been published yet.")
    if for_date is None:
        state["current"], state["current_checked"] = run, time.time()
    return run


def iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


def base_rate(product: str | None) -> float | None:
    p = state["bundle"].card.get("products", {}).get(product or "")
    return p["test"]["base_rate"] if p else None


def run_meta(run: dict) -> dict:
    thresholds = run.get("thresholds") or None
    return {
        "for_date": iso(run["for_date"]),
        "generated_at": iso(run["generated_at"]),
        "uploaded_at": iso(run["uploaded_at"]),
        "source_file": run["source_file"],
        "data_source": run["data_source"],
        "model": run["model"],
        "product": run.get("product"),
        "lead": thresholds.get("lead") if thresholds else None,
        "hrrr_cycle": iso(run.get("hrrr_cycle")),
        "max_resolution": int(run.get("resolution") or 8),
        "degraded": run.get("degraded"),
        "base_rate": base_rate(run.get("product")),
        "thresholds": {k: v for k, v in thresholds.items() if k != "lead"} if thresholds else None,
    }


@app.get("/health")
def health():
    ok = False
    if state.get("pool") is not None:
        try:
            with state["pool"].connection() as conn:
                conn.execute("SELECT 1")
            ok = True
        except Exception:
            ok = False
    return {"status": "ok", "model_loaded": "bundle" in state, "model": state["bundle"].name,
            "database_configured": state.get("pool") is not None, "database_ok": ok}


def risk_bands() -> list[dict]:
    """Legend entries, with how much of the map each band covered on the test years (24h product)."""
    ops = state["bundle"].card.get("products", {}).get("24h", {}).get("operating_points_test", {})

    def share(policy):
        p = ops.get(policy)
        return f"top {p['flagged_share']:.0%} of hexagon-days; catches {p['recall']:.0%} of fires" if p else ""

    return [
        {"level": "low", "label": "Low", "description": "below the moderate threshold"},
        {"level": "moderate", "label": "Moderate", "description": share("recall_80_on_val")},
        {"level": "high", "label": "High", "description": share("recall_50_on_val")},
        {"level": "very_high", "label": "Very high", "description": share("best_f1_on_val")},
    ]


@app.get("/api/v1/ignition/model-info")
def model_info(response: Response):
    response.headers["Cache-Control"] = "public, max-age=3600"  # changes only with a new image
    b = state["bundle"]
    card = b.card
    products = card.get("products", {})
    return {
        "model": b.name,
        "variant": b.variant,
        "description": card.get("description"),
        "created": card.get("created"),
        "n_features": len(b.required) + 1,
        "features": b.required + ["lead"],
        "train_years_by_lead": card.get("train_years_by_lead"),
        "validation_years": card.get("validation_years"),
        "products": products,
        "risk_thresholds": {p: b.risk_thresholds(v["lead"]) for p, v in products.items()},
        "risk_bands": risk_bands(),
        "drought_fallback_date": card.get("drought_fallback_date"),
        # kept for portal builds that predate this model
        "metrics_raw": {"test": {"auroc": products.get("24h", {}).get("test", {}).get("auc_roc")}},
        "note": ("Metrics are on the real population (every Texas res-5 hexagon, every day, test years never used for "
                 "any choice). Fires are satellite-detected and include small and prescribed burns. The model ranks "
                 "fires much less well in East and central Texas than in the West and plains."),
    }


def parse_bbox(raw: str | None) -> tuple | None:
    if not raw:
        return None
    try:
        west, south, east, north = (float(x) for x in raw.split(","))
    except ValueError:
        raise HTTPException(422, "bbox must be 'west,south,east,north' in degrees")
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise HTTPException(422, "bbox out of range")
    return west, south, east, north


@app.get("/api/v1/ignition/dates")
def dates(response: Response):
    """Prediction dates from today on (Texas time), earliest first, with the run served for each. If the job has
    produced nothing current, the latest run is returned with stale = true so the map is not empty."""
    response.headers["Cache-Control"] = f"public, max-age={BROWSER_CACHE_SECONDS}"
    cached = state.get("dates")
    if cached and time.time() - cached[0] < CURRENT_RUN_REFRESH_SECONDS:
        return cached[1]
    rows = with_db(lambda c: db.forecast_dates(c))
    stale = False
    if not rows:
        rows = [current_run(None)]
        stale = True
    today = with_db(db.texas_today)
    payload = {"today": iso(today), "stale": stale,
               "dates": [{"run_id": r["run_id"], **run_meta(r)} for r in rows]}
    state["dates"] = (time.time(), payload)
    return payload


@app.get("/api/v1/ignition/coverage")
def coverage(
    date: str | None = Query(None, description="Prediction date YYYY-MM-DD; defaults to the nearest upcoming date"),
    res: int = Query(5, description="H3 resolution of the returned hexagons (4-8); capped at the run's finest"),
    bbox: str | None = Query(None, description="west,south,east,north; required for res >= 7"),
    response: Response = None,
):
    if res not in COVERAGE_RESOLUTIONS:
        raise HTTPException(422, f"res must be one of {COVERAGE_RESOLUTIONS}")
    window = parse_bbox(bbox)
    if date is not None:
        try:
            pd.Timestamp(date)
        except Exception:
            raise HTTPException(422, "date must be YYYY-MM-DD")

    run = current_run(date)
    res = min(res, int(run.get("resolution") or 8))
    if res >= BBOX_REQUIRED_FROM_RES and window is None:
        raise HTTPException(422, f"res {res} needs a bbox (west,south,east,north)")
    t0 = time.perf_counter()
    payload = build_coverage(run, res, window)
    response.headers["Cache-Control"] = f"public, max-age={BROWSER_CACHE_SECONDS}"
    response.headers["Server-Timing"] = f"total;dur={(time.perf_counter() - t0) * 1000:.0f}"
    return payload


def build_coverage(run: dict, res: int, window: tuple | None) -> dict:
    key = (run["run_id"], res, window)
    with _lock:
        cached = state["cache"].get(key)
    if cached is not None:
        return cached

    rows = with_db(lambda c: db.hexagons(c, run["run_id"], res, window))
    meta = run_meta(run)
    cells = []
    for r in rows:
        p = float(r["probability"])
        raw = None if r["raw_probability"] is None else float(r["raw_probability"])
        cells.append({
            "hex_id": r["hex_id"],
            "probability": round(p, 5),
            "max_probability": round(float(r["max_probability"]), 5),
            "raw_probability": None if raw is None else round(raw, 4),
            "n_cells": int(r["n_cells"]),
            "n_observed": int(r["n_observed"]),
            "n_east_central": None if r["n_east_central"] is None else int(r["n_east_central"]),
            "risk_level": risk_level(run, p, raw),
        })
    payload = {"date": meta["for_date"], **meta, "run_id": run["run_id"], "resolution": res,
               "count": len(cells), "cells": cells}
    if res < 8:
        with _lock:
            if len(state["cache"]) >= CACHE_MAX_ENTRIES:
                state["cache"].pop(next(iter(state["cache"])))
            state["cache"][key] = payload
    return payload


@app.get("/api/v1/ignition/runs")
def runs(limit: int = Query(30, ge=1, le=200)):
    out = with_db(lambda c: db.list_runs(c, limit))
    return {"runs": [{k: iso(v) for k, v in r.items()} for r in out]}


@app.get("/api/v1/ignition/status")
def status():
    """Newest run, successful or not, so a failed forecast is visible."""
    out = with_db(lambda c: db.list_runs(c, 1))
    if not out:
        raise HTTPException(404, "No runs yet.")
    return {k: iso(v) for k, v in out[0].items()}


class PredictRequest(BaseModel):
    lead: int = Field(0, ge=0, le=1, description="0 = 24-hour product (HRRR 12Z inputs), 1 = 48-hour (HRRR 00Z inputs)")
    rows: list[dict[str, float]] = Field(..., min_length=1, max_length=10000,
                                         description="Each row must contain every model input (see /model-info)")


@app.post("/api/v1/ignition/predict")
def predict(req: PredictRequest):
    bundle = state["bundle"]
    frame = pd.DataFrame(req.rows)
    try:
        out = bundle.score(frame, req.lead)
    except ValueError as e:
        raise HTTPException(422, str(e))
    thresholds = bundle.risk_thresholds(req.lead)
    return {
        "lead": req.lead,
        "predictions": [
            {"raw_probability": round(float(r), 4), "probability": round(float(c), 5),
             "risk_level": risk_level_raw(float(r), thresholds)}
            for r, c in zip(out["raw_score"], out["calibrated_probability"])
        ],
    }
