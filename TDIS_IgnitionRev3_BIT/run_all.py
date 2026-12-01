"""
Run the whole pipeline with ONE command (uses the Python that launches it -- start it with the torch_gpu interpreter).

  python run_all.py                 full run  (about 25-45 min on an RTX 3060)
  python run_all.py --quick         smoke test of every step (about 6 min; numbers are NOT final)
  python run_all.py --from 3        resume from a step (0 check, 1 prepare, 2 tune, 3 train, 4 evaluate, 5 importance, 6 showcase figures, 7 report PDF)
  python run_all.py --from 6        only rebuild the figures + the 4-page PDF from existing results (about 1 min)
  python run_all.py --only 4        run a single step

Steps:  0 pre-flight | 1 prepare data | 2 tune (our way) | 3 train rev3, bit_tuned, bit_best, blend | 4 evaluate | 5 feature importance
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable
ap = argparse.ArgumentParser()
ap.add_argument("--quick", action="store_true")
ap.add_argument("--from", dest="start", type=int, default=0)
ap.add_argument("--only", type=int)
ap.add_argument("--boot", type=int, default=60)
a = ap.parse_args()
q = ["--quick"] if a.quick else []

STEPS = [
    (0, "pre-flight check", [PY, "scripts/00_check_env.py"]),
    (1, "prepare data", [PY, "scripts/01_prepare_data.py"]),
    (2, "tune hyperparameters + feature set (our way)", [PY, "scripts/02_tune_bit.py"] + q),
    (3, "train rev3 (their way)", [PY, "scripts/03_train.py", "--variant", "rev3"] + q),
    (3, "train bit_tuned", [PY, "scripts/03_train.py", "--variant", "bit_tuned"] + q),
    (3, "train bit_best", [PY, "scripts/03_train.py", "--variant", "bit_best"] + q),
    (3, "build blend", [PY, "scripts/03_train.py", "--variant", "blend"] + q),
    (4, "evaluate on the real population", [PY, "scripts/04_evaluate.py", "--boot", str(5 if a.quick else a.boot)]),
    (5, "feature importance (bit_best)", [PY, "scripts/05_feature_importance.py", "--variant", "bit_best"] + (["--n", "100000"] if a.quick else [])),
    (5, "feature importance (rev3)", [PY, "scripts/05_feature_importance.py", "--variant", "rev3"] + (["--n", "100000"] if a.quick else [])),
    (6, "showcase figures", [PY, "scripts/06_showcase_figures.py"]),
    (7, "4-page report (PDF)", [PY, "scripts/07_build_report.py"]),
]
t0 = time.time()
for n, name, cmd in STEPS:
    if (a.only is not None and n != a.only) or (a.only is None and n < a.start):
        continue
    print(f"\n{'=' * 100}\nSTEP {n}: {name}\n{'=' * 100}", flush=True)
    t = time.time()
    r = subprocess.run(cmd, cwd=ROOT)
    print(f"-- step {n} '{name}' finished with code {r.returncode} in {(time.time() - t) / 60:.1f} min", flush=True)
    if r.returncode != 0:
        sys.exit(f"STOPPED: step {n} '{name}' failed (code {r.returncode}). Fix and resume with: python run_all.py --from {n}")
print(f"\nALL DONE in {(time.time() - t0) / 60:.1f} min. Read results/Rev3_Comparison_Report.pdf, results/EVALUATION_SUMMARY.md, results/showcase/ and results/figures/.")
