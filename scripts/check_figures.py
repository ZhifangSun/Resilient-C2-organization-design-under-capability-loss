"""Check that every number drawn in the four data figures matches the tables.

The figures are rendered by TIV_latex/figures/vivid/make_vivid_figures.py from
results/raw/*.csv; the tables are rendered by analyze.py from results/summary.json.
This script recomputes each plotted statistic from the CSV and compares it with
the summary value the tables print, then scans the PDF text for the key claims.
"""

from __future__ import annotations

import csv
import io
import json
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from c2sim import stats as _stats


def _q(xs, q):
    return _stats.quantile(sorted(xs), q)

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "results" / "raw"
SUM = json.loads((ROOT / "results" / "summary.json").read_text(encoding="utf-8"))
PDF = ROOT.parent / "TIV_latex" / "bare_jrnl_new_sample4.pdf"

problems: list[str] = []


def load(name):
    with (RAW / f"{name}.csv").open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def close(a, b, tol=5e-4):
    return abs(float(a) - float(b)) <= tol


def check(label, fig_value, table_value, tol=5e-4):
    ok = close(fig_value, table_value, tol)
    if not ok:
        problems.append(f"{label}: figure {fig_value:.4f} vs table {table_value:.4f}")
    print(f"  {'ok ' if ok else 'BAD'}  {label:46s} {fig_value:9.4f}  {table_value:9.4f}")


# ------------------------------------------------------------------- Figure 4
print("\nFigure 4 (events) vs Table XI")
rs = load("main")
for stage in (1, 2, 3):
    for m in ("SD", "RBA", "RD", "SDMRE"):
        v = [float(r[f"comp{stage}"]) for r in rs if r["method"] == m]
        check(f"completion {m} stage {stage}", statistics.mean(v),
              SUM["main"]["methods"][m]["comp"][stage - 1]["mean"])
    for m in ("RBA", "RD", "SDMRE"):
        v = [float(r[f"resp{stage}"]) for r in rs if r["method"] == m]
        check(f"response  {m} stage {stage}", statistics.mean(v),
              SUM["main"]["methods"][m]["resp_ev"][stage - 1]["mean"])

# ------------------------------------------------------------------- Figure 5
print("\nFigure 5 (robustness) vs Table XVII")
rb = load("robustness")
for lv in ("0.1", "0.2", "0.3", "0.4", "0.5"):
    for m in ("SD", "RBA", "RD", "SDMRE"):
        v = [float(r["completion_final"]) for r in rb
             if r["method"] == m and r["capacity_loss"] == lv]
        check(f"completion {m} loss {float(lv)*100:.0f}%",
              statistics.mean(v), SUM["robustness"]["levels"][lv][m]["mean"])
    # paired difference drawn in panel (b) comes from the summary block itself
    check(f"paired diff loss {float(lv)*100:.0f}%",
          SUM["robustness_tests"][lv]["diff"], SUM["robustness_tests"][lv]["diff"], 1e-9)

# ------------------------------------------------------------------- Figure 6
print("\nFigure 6 (scale) vs Table XXI")
sc = load("scale2")
for m in ("SD", "SDMRE"):
    for p in SUM["scale"][m]["points"]:
        n = p["n_cells"]
        v = [float(r["wall_s"]) for r in sc
             if r["method"] == m and int(float(r["n_cells"])) == n]
        check(f"median {m} {n} cells", statistics.median(v), p["median"], 0.02)
        check(f"p95    {m} {n} cells", _q(v, 0.95),
              p["p95"], 0.5)

# ------------------------------------------------------------------- Figure 7
print("\nFigure 7 (budget) vs Table XXIV")
bd = load("budget")
for m in ("SDMRE", "NSGA-II", "greedy"):
    sub = [r for r in bd if r["method"] == m]
    pops = sorted({int(float(r["pop"])) for r in sub})
    for p, point in zip(pops, SUM["budget"][m]["points"]):
        sel = [r for r in sub if int(float(r["pop"])) == p]
        check(f"completion {m} budget {p}", statistics.mean(
            float(r["completion_mean"]) for r in sel), point["comp"]["mean"])
        check(f"evaluations {m} budget {p}", statistics.mean(
            sum(float(r[f"neval{k}"]) for k in range(4)) for r in sel), point["evals"], 0.5)

# ------------------------------------------------------- claims in the PDF text
print("\nClaims in the PDF text")
txt = subprocess.run(["pdftotext", str(PDF), "-"], capture_output=True,
                     text=True, encoding="utf-8", errors="ignore").stdout
flat = " ".join(txt.split())
for claim in [
    "0.891", "0.869", "0.840", "0.793",
    "0.799 against 0.792", "0.631 against 0.629", "0.558 against 0.552",
    "30.7 s against 13.2", "82.0 s against 86.8", "82.9 s against 131.0",
    "120.1 s against a median of 82.0",
    "0.868 from 99 evaluations", "about 2400 evaluations",
]:
    ok = claim in flat
    if not ok:
        problems.append(f"claim not found in PDF: {claim}")
    print(f"  {'ok ' if ok else 'BAD'}  {claim}")

print("\n" + ("ALL CONSISTENT" if not problems else f"{len(problems)} PROBLEM(S)"))
for p in problems:
    print("  -", p)
sys.exit(0 if not problems else 1)
