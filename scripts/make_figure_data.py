"""Emit per-method pgfplots tables so each curve is read from a data file.

Output (results/figures/data/):
  events_<M>.dat : stage mean sd n
  robust_<M>.dat : loss mean sd n
  scale_<M>.dat  : cells median p25 p75 p95 n
  budget_<M>.dat : evals mean sd n
"""

import csv
import io
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

RAW = ROOT / "results" / "raw"
OUT = ROOT / "results" / "figures" / "data"
OUT.mkdir(parents=True, exist_ok=True)


def rows(name):
    p = RAW / f"{name}.csv"
    if not p.exists():
        return []
    with io.open(p, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def quant(xs, q):
    xs = sorted(xs)
    if not xs:
        return 0.0
    k = (len(xs) - 1) * q
    lo = int(k)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def dump(name, header, lines):
    (OUT / name).write_text(" ".join(header) + "\n" + "\n".join(lines) + "\n",
                            encoding="utf-8")


# --------------------------------------------------------------------- events
rs = rows("main")
for m in ("SD", "RBA", "RD", "SDMRE"):
    lines = []
    for stage in (1, 2, 3):
        vals = [float(r[f"comp{stage}"]) for r in rs if r["method"] == m]
        if vals:
            lines.append(f"{stage} {statistics.mean(vals):.4f} "
                         f"{statistics.stdev(vals):.4f} {len(vals)}")
    if lines:
        dump(f"events_{m}.dat", ("stage", "mean", "sd", "n"), lines)

# ------------------------------------------------------ response time panel
for m in ("RBA", "RD", "SDMRE"):
    lines = []
    for stage in (1, 2, 3):
        vals = [float(r[f"resp{stage}"]) for r in rs if r["method"] == m]
        if vals:
            lines.append(f"{stage} {statistics.mean(vals):.4f} "
                         f"{statistics.stdev(vals):.4f} {len(vals)}")
    if lines:
        dump(f"resp_{m}.dat", ("stage", "mean", "sd", "n"), lines)

# -------------------------------------------------------------------- robust
rs = rows("robustness")
for m in ("SD", "RBA", "RD", "SDMRE"):
    lines = []
    for lv in ("0.1", "0.2", "0.3", "0.4", "0.5"):
        vals = [float(r["completion_mean"]) for r in rs
                if r["method"] == m and r["capacity_loss"] == lv]
        if vals:
            lines.append(f"{float(lv)*100:.1f} {statistics.mean(vals):.4f} "
                         f"{statistics.stdev(vals):.4f} {len(vals)}")
    if lines:
        dump(f"robust_{m}.dat", ("loss", "mean", "sd", "n"), lines)

# --------------------------------------------------------------------- scale
rs = rows("scale2")
by = defaultdict(list)
for r in rs:
    if r["method"] in ("SD", "SDMRE"):
        by[(int(float(r["n_cells"])), r["method"])].append(float(r["wall_s"]))
for m in ("SD", "SDMRE"):
    lines = []
    for (cells, mm) in sorted(by):
        if mm != m:
            continue
        xs = by[(cells, mm)]
        lines.append(f"{cells} {quant(xs,0.5):.2f} {quant(xs,0.25):.2f} "
                     f"{quant(xs,0.75):.2f} {quant(xs,0.95):.2f} {len(xs)}")
    if lines:
        dump(f"scale_{m}.dat", ("cells", "median", "p25", "p75", "p95", "n"), lines)

# -------------------------------------------------------------------- budget
rs = rows("budget")
for m in ("SDMRE", "NSGA-II", "greedy"):
    rs_m = [r for r in rs if r["method"] == m]
    lines = []
    for pop in sorted({int(float(r["pop"])) for r in rs_m}):
        sel = [r for r in rs_m if int(float(r["pop"])) == pop]
        vals = [float(r["completion_mean"]) for r in sel]
        evals = statistics.mean(float(r["neval3"]) for r in sel)
        lines.append(f"{evals:.0f} {statistics.mean(vals):.4f} "
                     f"{statistics.stdev(vals):.4f} {len(vals)}")
    if lines:
        dump(f"budget_{m}.dat", ("evals", "mean", "sd", "n"), lines)

print("wrote", len(list(OUT.glob("*.dat"))), "tables")
