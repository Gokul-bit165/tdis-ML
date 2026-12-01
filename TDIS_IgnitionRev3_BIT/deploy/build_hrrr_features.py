"""
Deployment -- build the 14 HRRR-derived model inputs for ONE target date and ONE lead, for every Texas res-5 hexagon.

  lead 0 (24-hour product for target date T):  fire-day features from the HRRR 12Z run initialised on T-1, leads F24,F27,F30,F33,F36
  lead 1 (48-hour product for target date T):  fire-day features from the HRRR 00Z run initialised on T-1, leads F36,F39,F42,F45,F48
  both:  4 snapshot features (hrrr_tmp, hrrr_vpd, hrrr_wind, hrrr_mstav) from the 00Z run initialised on T-1, lead F24 (valid 00Z on T)

Definitions are copied from Rev3's builders (training/code/02_build_aligned_features.py, 23_build_day2_features.py,
22_download_00z_leads.py): VPD = Tetens(T, Td) in kPa; coincidence thresholds VPD >= 2.264 kPa AND gust >= 9.35 m/s;
nearest HRRR grid point to the hexagon centroid. Run deploy/parity_test.py to check this builder against Rev3's own tables.

Needs: herbie-data, xarray, cfgrib, eccodes on PATH (conda env torch_gpu: put <env>/Library/bin on PATH), network access to the NOAA
AWS HRRR archive. Windows has no SIGALRM, so there is no per-fetch timeout: wrap callers in a retry/timeout (see run_daily.py).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import warnings
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from config import ASSETS, NEW10

warnings.filterwarnings("ignore")
TX = dict(lat_min=25.75, lat_max=36.65, lon_min=-106.70, lon_max=-93.40)
QV, QG = 2.264, 9.35
LEADS = {0: dict(cycle=12, fxx=[24, 27, 30, 33, 36]), 1: dict(cycle=0, fxx=[36, 39, 42, 45, 48])}
SEARCH = ":(TMP|DPT):2 m above ground|:WIND:10 m above ground|:GUST:surface|:MSTAV:"


def vpd_from(t, td):
    es = 0.6108 * np.exp(17.27 * t / (t + 237.3)); ea = 0.6108 * np.exp(17.27 * td / (td + 237.3))
    return np.clip(es - ea, 0, None)


def fetch_field(init, fxx, save_dir=None):
    """One HRRR surface file -> DataFrame on the Texas box: lat, lon, tmp_c, dpt_c, wind_ms, gust_ms, vpd_kpa, mstav_pct."""
    from herbie import Herbie
    kw = dict(model="hrrr", product="sfc", fxx=fxx, verbose=False)
    if save_dir:
        kw["save_dir"] = str(save_dir)
    h = Herbie(pd.Timestamp(init).strftime("%Y-%m-%d %H:%M"), **kw)
    if h.grib is None:
        raise FileNotFoundError(f"HRRR file not available: init {init} F{fxx:02d}")
    dsl = h.xarray(SEARCH, remove_grib=True)
    if not isinstance(dsl, list):
        dsl = [dsl]
    mg = {}
    for ds in dsl:
        la = ds.latitude.values.ravel(); lo = ds.longitude.values.ravel(); lo = np.where(lo > 180, lo - 360, lo)
        msk = (la >= TX["lat_min"]) & (la <= TX["lat_max"]) & (lo >= TX["lon_min"]) & (lo <= TX["lon_max"])
        mg.setdefault("lat", la[msk]); mg.setdefault("lon", lo[msk])
        for nm, da in ds.data_vars.items():
            mg[nm] = da.values.ravel()[msk]
    df = pd.DataFrame(mg).rename(columns={"t2m": "tmp_c", "d2m": "dpt_c", "max_10si": "wind_ms", "si10": "wind_ms",
                                          "gust": "gust_ms", "mstav": "mstav_pct"})
    for need in ("tmp_c", "dpt_c", "wind_ms", "gust_ms", "mstav_pct"):
        assert need in df, f"field {need} missing from HRRR file (got {list(df.columns)})"
    df["tmp_c"] -= 273.15; df["dpt_c"] -= 273.15
    df["vpd_kpa"] = vpd_from(df.tmp_c.values, df.dpt_c.values)
    return df


def fire_day_features(arr):
    """arr: dict of (5 leads, n_points) arrays T,V,G,Wd,M -> the 10 features (Rev3 definitions)."""
    V, G, T, M, Wd = arr["V"], arr["G"], arr["T"], arr["M"], arr["Wd"]
    pk = np.argmax(G[1:5], axis=0); ix = np.arange(V.shape[1])
    return {"aft_vpd_max": V[2:5].max(0), "aft_gust_max": G[2:5].max(0), "aft_wind_max": Wd[2:5].max(0),
            "aft_tmp_max": T[2:5].max(0), "aft_mstav_min": M[2:5].min(0),
            "vpd_at_peakgust": V[1:5][pk, ix], "mstav_at_peakgust": M[1:5][pk, ix],
            "coin_hours": ((V[1:5] >= QV) & (G[1:5] >= QG)).sum(0).astype("float32"),
            "vpd_range": V.max(0) - V.min(0), "tmp_range": T.max(0) - T.min(0)}


def build(target_date, lead, hex_static=None, save_dir=None, verbose=True):
    """Return a DataFrame [h3_5, date, hrrr_tmp, hrrr_vpd, hrrr_wind, hrrr_mstav, <10 fire-day features>] for one target date and lead."""
    T = pd.Timestamp(target_date).normalize()
    spec = LEADS[lead]
    init_fire = T - pd.Timedelta(days=1) + pd.Timedelta(hours=spec["cycle"])
    init_snap = T - pd.Timedelta(days=1)                            # 00Z run of T-1, F24 -> valid 00Z on T
    hs = pd.read_parquet(ASSETS / "hex_static.parquet", columns=["h3_5", "lat", "lon"]) if hex_static is None else hex_static[["h3_5", "lat", "lon"]]
    snap = fetch_field(init_snap, 24, save_dir)
    tree = cKDTree(snap[["lat", "lon"]].values)
    _, gidx = tree.query(hs[["lat", "lon"]].values)
    arr = {k: [] for k in ("T", "V", "G", "Wd", "M")}
    for f in spec["fxx"]:
        if verbose:
            print(f"  fetching init {init_fire:%Y-%m-%d %HZ} F{f}", flush=True)
        d = fetch_field(init_fire, f, save_dir)
        if len(d) != len(snap) or not np.allclose(d.lat.values, snap.lat.values):
            d = d.set_index(["lat", "lon"]).reindex(pd.MultiIndex.from_arrays([snap.lat, snap.lon])).reset_index()   # same Texas grid for every file
        for k, c in zip(("T", "V", "G", "Wd", "M"), ("tmp_c", "vpd_kpa", "gust_ms", "wind_ms", "mstav_pct")):
            arr[k].append(d[c].values)
    arr = {k: np.vstack(v) for k, v in arr.items()}
    F = fire_day_features(arr)
    out = pd.DataFrame({"h3_5": hs.h3_5.values, "date": T})
    out["hrrr_tmp"] = snap.tmp_c.values[gidx]; out["hrrr_vpd"] = snap.vpd_kpa.values[gidx]
    out["hrrr_wind"] = snap.wind_ms.values[gidx]; out["hrrr_mstav"] = snap.mstav_pct.values[gidx] / 100.0   # snapshot MSTAV is a 0-1 fraction in Rev3 tables
    for k in NEW10:
        out[k] = F[k][gidx].astype("float32")
    return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True); ap.add_argument("--lead", type=int, required=True, choices=[0, 1]); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    build(a.date, a.lead).to_parquet(a.out, index=False)
    print("saved", a.out)
