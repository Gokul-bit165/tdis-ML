"""Step 0 -- pre-flight: libraries, GPU, and every Rev3 input file. Exit code 1 if anything required is missing."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import importlib
from config import *

ok = True
print(f"python {sys.version.split()[0]}  ({sys.executable})")
for m in ["numpy", "pandas", "pyarrow", "sklearn", "xgboost", "joblib", "matplotlib", "scipy", "h3"]:
    try:
        mod = importlib.import_module(m); print(f"  {m:11s} {getattr(mod, '__version__', 'ok')}")
    except Exception as e:
        ok = False; print(f"  {m:11s} MISSING  ({e})")
for m in ["herbie", "xarray", "cfgrib"]:     # only for deploy/
    try:
        importlib.import_module(m); print(f"  {m:11s} ok (deployment only)")
    except Exception:
        print(f"  {m:11s} not importable (needed only for deploy/; put <env>/Library/bin on PATH for eccodes)")
from lib import xgb_device
print(f"xgboost device: {xgb_device()}")
print(f"\nRev3 package: {REV3}")
for f in (R3_TRAIN, R3_PANEL_BASE, R3_PANEL_2020, R3_PANEL_2023, R3_ALIGNED_12Z, R3_ALIGNED_00Z, R3_HEX_ECO):
    e = f.exists(); ok &= e
    print(f"  {'OK     ' if e else 'MISSING'} {f.relative_to(REV3) if e else f}")
print(f"TDIS served scores (optional, same-rows comparison): {'OK' if TDIS_SERVED_SCORES.exists() else 'not found -> comparison skipped'}")
print("\nPRE-FLIGHT " + ("PASS" if ok else "FAIL"))
sys.exit(0 if ok else 1)
