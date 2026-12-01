"""Postgres storage for ignition predictions.

The forecast job (forecast_job.py) writes one run per HRRR cycle (wildfire_ignition_runs) and its hexagons
(wildfire_ignition_hexes: res 5 = the model's own hexagons, res 4 = their parents). The tables come from
tdis-portal-db migrations 042-044. The API reads only from here. A run is loaded in one transaction, so a
half-loaded run is never served.

Older uploaded-feature runs (BIT V2, res-8 cells in wildfire_ignition_cells) stay readable.

Connection: DATABASE_URL, e.g. postgresql://user:password@host:5432/wildfire?sslmode=require
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import h3
import pandas as pd
import psycopg
from psycopg.rows import dict_row

KEEP_RUNS = int(os.environ.get("KEEP_RUNS", "60"))  # two runs a day -> about a month
TEXAS_TZ = "America/Chicago"

MIGRATIONS_DIR = Path(os.environ.get(
    "MIGRATIONS_DIR", Path(__file__).resolve().parent.parent / "tdis-portal-db" / "migrations"))
MIGRATIONS = ("042_create_wildfire_ignition_tables.sql", "043_create_wildfire_ignition_hexes.sql",
              "044_add_wildfire_ignition_forecast_columns.sql")
RUNS, CELLS, HEXES = "wildfire_ignition_runs", "wildfire_ignition_cells", "wildfire_ignition_hexes"
BATCH_JOB = "Wildfire Ignition Scoring Job"
DATA_SOURCE = "Wildfire Ignition Model"

RUN_COLUMNS = ("for_date, source_file, uploaded_at, generated_at, data_source, model, status, error, n_cells, "
               "mean_probability, product, hrrr_cycle, resolution, thresholds, degraded")
# For one prediction date, serve the freshest forecast: a 24h run beats a 48h run, any forecast beats an old upload.
BEST_FIRST = "(product IS NOT NULL) DESC, (product = '24h') DESC, generated_at DESC"


def connect(url: str | None = None, **kw) -> psycopg.Connection:
    url = url or os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return psycopg.connect(url, **kw)


def ensure_schema(conn: psycopg.Connection) -> None:
    """Check that migrations 042-044 have been applied. The tables live in the shared TDIS database, so the job does
    not create them itself; AUTO_MIGRATE=1 applies the migration files (dev and tests only)."""
    def missing():
        gone = [t for t in (RUNS, CELLS, HEXES) if conn.execute("SELECT to_regclass(%s)", (t,)).fetchone()[0] is None]
        if not gone and conn.execute(
                "SELECT 1 FROM information_schema.columns WHERE table_name = %s AND column_name = 'product'",
                (RUNS,)).fetchone() is None:
            gone.append(f"{RUNS}.product (migration 044)")
        return gone

    if missing() and os.environ.get("AUTO_MIGRATE") == "1":
        with conn.transaction():
            for name in MIGRATIONS:
                conn.execute((MIGRATIONS_DIR / name).read_text(encoding="utf-8"))
    if missing():
        raise RuntimeError(f"{missing()} not found: apply tdis-portal-db/migrations/042, 043 and "
                           "044_add_wildfire_ignition_forecast_columns.sql first")


LOCK_KEY = 4204201  # advisory lock so two scoring runs never overlap


def try_lock(conn: psycopg.Connection) -> bool:
    """Take the session-level scoring lock; False if another run holds it."""
    return bool(conn.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,)).fetchone()[0])


def already_published(conn: psycopg.Connection, source_key: str) -> bool:
    """True if this HRRR cycle (source_file = 'hrrr:<cycle>') already produced a successful run."""
    return conn.execute(f"SELECT 1 FROM {RUNS} WHERE source_file = %s AND status = 'ok' LIMIT 1",
                        (source_key,)).fetchone() is not None


def job_started(conn: psycopg.Connection) -> None:
    """Mark the batch job STARTED in the portal's batch_jobs table (no-op if the row is absent)."""
    conn.execute("UPDATE batch_jobs SET lastrun_timestamp_start = now(), lastrun_timestamp_end = NULL, "
                 "lastrun_duration = NULL, lastrun_status = 'STARTED' WHERE batch_job = %s", (BATCH_JOB,))


def job_finished(conn: psycopg.Connection, ok: bool) -> None:
    conn.execute("UPDATE batch_jobs SET lastrun_timestamp_end = now(), "
                 "lastrun_duration = now() - lastrun_timestamp_start, "
                 "lastrun_status = %s::batch_job_status WHERE batch_job = %s",
                 ("COMPLETED" if ok else "FAILED", BATCH_JOB))


def _copy_frame(conn: psycopg.Connection, table: str, frame: pd.DataFrame) -> None:
    # The column list comes from the frame itself, so the order can never disagree with the rows.
    with conn.cursor() as cur, cur.copy(f"COPY {table} ({', '.join(frame.columns)}) FROM STDIN") as copy:
        # .tolist() yields native Python values; psycopg cannot adapt numpy scalars.
        for row in zip(*(frame[c].tolist() for c in frame.columns)):
            copy.write_row(row)


def forecast_hex_rows(hexes: pd.DataFrame, run_id: int) -> pd.DataFrame:
    """Rows for wildfire_ignition_hexes from scored res-5 hexagons (h3_5, lat, lon, probability, raw_probability,
    east_central): each hexagon at res 5, plus its res-4 parent aggregated."""
    res5 = pd.DataFrame({
        "res": 5, "hex_id": hexes["h3_5"].values,
        "lat": hexes["lat"].astype("float32").values, "lon": hexes["lon"].astype("float32").values,
        "probability": hexes["probability"].astype("float32").values,
        "max_probability": hexes["probability"].astype("float32").values,
        "raw_probability": hexes["raw_probability"].astype("float32").values,
        "n_cells": 1, "n_observed": 1, "n_east_central": hexes["east_central"].astype("int64").values,
    })
    parent = res5["hex_id"].map(lambda c: h3.cell_to_parent(c, 4))
    res4 = (res5.assign(hex_id=parent).groupby("hex_id", sort=False)
            .agg(lat=("lat", "mean"), lon=("lon", "mean"), probability=("probability", "mean"),
                 max_probability=("probability", "max"), raw_probability=("raw_probability", "mean"),
                 n_cells=("n_cells", "size"), n_observed=("n_observed", "sum"),
                 n_east_central=("n_east_central", "sum"))
            .reset_index())
    res4.insert(0, "res", 4)
    out = pd.concat([res5, res4[res5.columns]], ignore_index=True)
    for c in ("n_cells", "n_observed", "n_east_central"):
        out[c] = out[c].astype("int64")
    out.insert(0, "run_id", run_id)
    return out


def publish_forecast(conn: psycopg.Connection, hexes: pd.DataFrame, meta: dict) -> int:
    """Load a scored forecast run and make it current, atomically. Returns the new run_id.

    `hexes`: h3_5, lat, lon, probability, raw_probability, east_central.
    `meta`: for_date, product, hrrr_cycle, source_file, model, thresholds (dict), degraded (str or None), data_source.
    """
    with conn.transaction():
        run_id = conn.execute(
            f"""INSERT INTO {RUNS} (for_date, source_file, data_source_id, data_source, model, status, n_cells,
                   n_input_cells, fill_method, mean_probability, product, hrrr_cycle, resolution, thresholds, degraded)
               VALUES (%(for_date)s, %(source_file)s,
                   (SELECT data_source_id FROM data_sources WHERE data_source = '{DATA_SOURCE}'),
                   %(data_source)s, %(model)s, 'ok', %(n_cells)s, %(n_cells)s, 'none', %(mean_probability)s,
                   %(product)s, %(hrrr_cycle)s, 5, %(thresholds)s, %(degraded)s)
               RETURNING run_id""",
            {**meta, "thresholds": json.dumps(meta["thresholds"]), "n_cells": len(hexes),
             "mean_probability": float(hexes["probability"].mean())},
        ).fetchone()[0]
        _copy_frame(conn, HEXES, forecast_hex_rows(hexes, run_id))
        conn.execute(f"UPDATE {RUNS} SET is_current = (run_id = %s) WHERE is_current OR run_id = %s", (run_id, run_id))
        # Retention: keep the newest KEEP_RUNS runs (and their hexagons/cells, through the cascade).
        conn.execute(
            f"DELETE FROM {RUNS} WHERE run_id NOT IN (SELECT run_id FROM {RUNS} ORDER BY run_id DESC LIMIT %s) "
            "AND NOT is_current", (KEEP_RUNS,))
    return run_id


def record_error(conn: psycopg.Connection, source_file: str | None, message: str, for_date=None,
                 product: str | None = None) -> None:
    """Log a failed run. The current run keeps being served."""
    with conn.transaction():
        conn.execute(
            f"INSERT INTO {RUNS} (for_date, source_file, status, error, data_source, product, resolution) "
            "VALUES (COALESCE(%s::date, CURRENT_DATE), %s, 'error', %s, 'n/a', %s, 5)",
            (for_date, source_file, message[:2000], product),
        )


# ---------------------------------------------------------------- reads (API)

def texas_today(conn: psycopg.Connection):
    return conn.execute(f"SELECT (now() AT TIME ZONE '{TEXAS_TZ}')::date").fetchone()[0]


def current_run(conn: psycopg.Connection, for_date: str | None = None) -> dict | None:
    """The run to serve. With a date: the best ok run for that date. Without: the best run for the earliest
    prediction date from today on (Texas time), else the newest published run."""
    with conn.cursor(row_factory=dict_row) as cur:
        if for_date:
            cur.execute(f"SELECT run_id, {RUN_COLUMNS} FROM {RUNS} WHERE status = 'ok' AND for_date = %s "
                        f"ORDER BY {BEST_FIRST} LIMIT 1", (for_date,))
            return cur.fetchone()
        cur.execute(f"SELECT run_id, {RUN_COLUMNS} FROM {RUNS} WHERE status = 'ok' "
                    f"AND for_date >= (now() AT TIME ZONE '{TEXAS_TZ}')::date ORDER BY for_date, {BEST_FIRST} LIMIT 1")
        row = cur.fetchone()
        if row is None:
            cur.execute(f"SELECT run_id, {RUN_COLUMNS} FROM {RUNS} WHERE is_current")
            row = cur.fetchone()
        return row


def forecast_dates(conn: psycopg.Connection, limit: int = 4) -> list[dict]:
    """The run served for each prediction date from today on (Texas time), earliest first."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"SELECT * FROM (SELECT DISTINCT ON (for_date) run_id, {RUN_COLUMNS} FROM {RUNS} "
            f"WHERE status = 'ok' AND for_date >= (now() AT TIME ZONE '{TEXAS_TZ}')::date "
            f"ORDER BY for_date, {BEST_FIRST}) d ORDER BY for_date LIMIT %s", (limit,))
        return cur.fetchall()


def list_runs(conn: psycopg.Connection, limit: int = 30) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(f"SELECT run_id, is_current, {RUN_COLUMNS} FROM {RUNS} ORDER BY run_id DESC LIMIT %s", (limit,))
        return cur.fetchall()


def _window_sql(bbox: tuple | None) -> tuple[str, list]:
    if not bbox:
        return "", []
    west, south, east, north = bbox
    return " AND lat BETWEEN %s AND %s AND lon BETWEEN %s AND %s", [south, north, west, east]


def hexagons(conn: psycopg.Connection, run_id: int, res: int, bbox: tuple | None = None) -> list[dict]:
    """Hexagons of a run at H3 resolution `res`, optionally limited to a (w, s, e, n) window.

    Resolutions 4-7 are read from wildfire_ignition_hexes; resolution 8 (old upload runs only) is the cell itself.
    An upload run published before migration 043 has no hexes rows and is aggregated live instead."""
    extra, extra_params = _window_sql(bbox)
    with conn.cursor(row_factory=dict_row) as cur:
        if res == 8:
            cur.execute("SELECT h3_cell AS hex_id, probability, probability AS max_probability, raw_probability, "
                        "1 AS n_cells, observed::int AS n_observed, NULL::int AS n_east_central "
                        f"FROM {CELLS} WHERE run_id = %s{extra}", [run_id, *extra_params])
            return cur.fetchall()
        cur.execute("SELECT hex_id, probability, max_probability, raw_probability, n_cells, n_observed, n_east_central "
                    f"FROM {HEXES} WHERE run_id = %s AND res = %s{extra}", [run_id, res, *extra_params])
        rows = cur.fetchall()
        if rows or cur.execute(f"SELECT 1 FROM {HEXES} WHERE run_id = %s LIMIT 1", (run_id,)).fetchone():
            return rows
        # Not pre-aggregated: group the cells (slow, but correct).
        column = f"h3_{res}"
        cur.execute(f"SELECT {column} AS hex_id, avg(probability) AS probability, max(probability) AS max_probability, "
                    "avg(raw_probability) AS raw_probability, count(*) AS n_cells, sum(observed::int) AS n_observed, "
                    f"NULL::int AS n_east_central FROM {CELLS} WHERE run_id = %s{extra} GROUP BY {column}",
                    [run_id, *extra_params])
        return cur.fetchall()
