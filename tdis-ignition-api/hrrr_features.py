"""Build the 14 HRRR-derived model inputs for ONE target date and ONE lead, for every Texas res-5 hexagon.

Copied from TDIS_IgnitionRev3_BIT/deploy/build_hrrr_features.py (only the asset path and imports changed). Keep the
definitions identical to the training tables; check with that package's deploy/parity_test.py after any change.

  lead 0 (24-hour product for target date T): fire-day features from the HRRR 12Z run initialised on T-1, F24..F36
  lead 1 (48-hour product for target date T): fire-day features from the HRRR 00Z run initialised on T-1, F36..F48
  both: 4 snapshot features (hrrr_tmp, hrrr_vpd, hrrr_wind, hrrr_mstav) from the 00Z run of T-1, F24 (valid 00Z on T)

VPD = Tetens(T, Td) in kPa; coincidence = VPD >= 2.264 kPa AND gust >= 9.35 m/s; nearest HRRR grid point to the
hexagon centre. Needs herbie-data, xarray, cfgrib, eccodes and outbound HTTPS to the NOAA HRRR archive (AWS).
"""
from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
from scipy.spatial import cKDTree

from rev3_model import NEW10

warnings.filterwarnings("ignore")
TX = dict(lat_min=25.75, lat_max=36.65, lon_min=-106.70, lon_max=-93.40)
QV, QG = 2.264, 9.35
LEADS = {0: dict(cycle=12, fxx=[24, 27, 30, 33, 36]), 1: dict(cycle=0, fxx=[36, 39, 42, 45, 48])}
SEARCH = ":(TMP|DPT):2 m above ground|:WIND:10 m above ground|:GUST:surface|:MSTAV:"


class HrrrNotAvailable(FileNotFoundError):
    """The requested HRRR file is not published yet (or the cycle is missing)."""


def vpd_from(t, td):
    es = 0.6108 * np.exp(17.27 * t / (t + 237.3))
    ea = 0.6108 * np.exp(17.27 * td / (td + 237.3))
    return np.clip(es - ea, 0, None)


def fetch_field(init, fxx: int, save_dir=None) -> pd.DataFrame:
    """One HRRR surface file -> DataFrame on the Texas box: lat, lon, tmp_c, dpt_c, wind_ms, gust_ms, vpd_kpa, mstav_pct."""
    from herbie import Herbie

    kw = dict(model="hrrr", product="sfc", fxx=fxx, verbose=False)
    if save_dir:
        kw["save_dir"] = str(save_dir)
    h = Herbie(pd.Timestamp(init).strftime("%Y-%m-%d %H:%M"), **kw)
    if h.grib is None or h.idx is None:
        raise HrrrNotAvailable(f"HRRR file not available: init {pd.Timestamp(init):%Y-%m-%d %HZ} F{fxx:02d}")
    dsl = h.xarray(SEARCH, remove_grib=True)
    if not isinstance(dsl, list):
        dsl = [dsl]
    mg = {}
    for ds in dsl:
        la = ds.latitude.values.ravel()
        lo = ds.longitude.values.ravel()
        lo = np.where(lo > 180, lo - 360, lo)
        msk = (la >= TX["lat_min"]) & (la <= TX["lat_max"]) & (lo >= TX["lon_min"]) & (lo <= TX["lon_max"])
        mg.setdefault("lat", la[msk])
        mg.setdefault("lon", lo[msk])
        for nm, da in ds.data_vars.items():
            mg[nm] = da.values.ravel()[msk]
    df = pd.DataFrame(mg).rename(columns={"t2m": "tmp_c", "d2m": "dpt_c", "max_10si": "wind_ms", "si10": "wind_ms",
                                          "gust": "gust_ms", "mstav": "mstav_pct"})
    for need in ("tmp_c", "dpt_c", "wind_ms", "gust_ms", "mstav_pct"):
        if need not in df:
            raise ValueError(f"field {need} missing from HRRR file (got {list(df.columns)})")
    df["tmp_c"] -= 273.15
    df["dpt_c"] -= 273.15
    df["vpd_kpa"] = vpd_from(df.tmp_c.values, df.dpt_c.values)
    return df


def fire_day_features(arr: dict) -> dict:
    """arr: dict of (5 leads, n_points) arrays T, V, G, Wd, M -> the 10 fire-day features (Rev3 definitions)."""
    V, G, T, M, Wd = arr["V"], arr["G"], arr["T"], arr["M"], arr["Wd"]
    pk = np.argmax(G[1:5], axis=0)
    ix = np.arange(V.shape[1])
    return {"aft_vpd_max": V[2:5].max(0), "aft_gust_max": G[2:5].max(0), "aft_wind_max": Wd[2:5].max(0),
            "aft_tmp_max": T[2:5].max(0), "aft_mstav_min": M[2:5].min(0),
            "vpd_at_peakgust": V[1:5][pk, ix], "mstav_at_peakgust": M[1:5][pk, ix],
            "coin_hours": ((V[1:5] >= QV) & (G[1:5] >= QG)).sum(0).astype("float32"),
            "vpd_range": V.max(0) - V.min(0), "tmp_range": T.max(0) - T.min(0)}


def hrrr_inits(target_date, lead: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    """(fire-day run init, snapshot run init) for a target date and lead, both UTC."""
    t = pd.Timestamp(target_date).normalize()
    return t - pd.Timedelta(days=1) + pd.Timedelta(hours=LEADS[lead]["cycle"]), t - pd.Timedelta(days=1)


def build(target_date, lead: int, hexes: pd.DataFrame, save_dir=None, log=print) -> pd.DataFrame:
    """[h3_5, date, hrrr_tmp, hrrr_vpd, hrrr_wind, hrrr_mstav, <10 fire-day features>] for one target date and lead.
    `hexes` needs h3_5, lat, lon."""
    t = pd.Timestamp(target_date).normalize()
    init_fire, init_snap = hrrr_inits(t, lead)
    log(f"  fetching init {init_snap:%Y-%m-%d %HZ} F24 (snapshot)")
    snap = fetch_field(init_snap, 24, save_dir)
    _, gidx = cKDTree(snap[["lat", "lon"]].values).query(hexes[["lat", "lon"]].values)
    arr = {k: [] for k in ("T", "V", "G", "Wd", "M")}
    for f in LEADS[lead]["fxx"]:
        log(f"  fetching init {init_fire:%Y-%m-%d %HZ} F{f}")
        d = fetch_field(init_fire, f, save_dir)
        if len(d) != len(snap) or not np.allclose(d.lat.values, snap.lat.values):
            # same Texas grid for every file
            d = d.set_index(["lat", "lon"]).reindex(pd.MultiIndex.from_arrays([snap.lat, snap.lon])).reset_index()
        for k, c in zip(("T", "V", "G", "Wd", "M"), ("tmp_c", "vpd_kpa", "gust_ms", "wind_ms", "mstav_pct")):
            arr[k].append(d[c].values)
    feats = fire_day_features({k: np.vstack(v) for k, v in arr.items()})
    out = pd.DataFrame({"h3_5": hexes.h3_5.values, "date": t})
    out["hrrr_tmp"] = snap.tmp_c.values[gidx]
    out["hrrr_vpd"] = snap.vpd_kpa.values[gidx]
    out["hrrr_wind"] = snap.wind_ms.values[gidx]
    out["hrrr_mstav"] = snap.mstav_pct.values[gidx] / 100.0  # snapshot MSTAV is a 0-1 fraction in the Rev3 tables
    for k in NEW10:
        out[k] = feats[k][gidx].astype("float32")
    return out
