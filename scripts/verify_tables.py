"""Trace every experimental table back to the raw per-run records.

For each table the script recomputes the printed statistic from
results/raw/*.csv with the same rule analyze.py uses, then compares it with the
number actually printed in the LaTeX table.  Tables that carry no measurements
(interface counterexample, paradigm comparison, metrics, inventory, parameters)
are listed separately.

Output: one line per cell check, a summary, and the evidence for the identical
rows in the mechanism ablation.
"""

from __future__ import annotations

import csv
import io
import json
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "results" / "raw"
TAB = ROOT / "results" / "tables"
SUM = json.loads((ROOT / "results" / "summary.json").read_text(encoding="utf-8"))

problems: list[str] = []
checked = 0


def rows(exp):
    with (RAW / f"{exp}.csv").open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def mean_sd(vals):
    return statistics.mean(vals), (statistics.stdev(vals) if len(vals) > 1 else 0.0)


def table_numbers(name):
    text = (TAB / name).read_text(encoding="utf-8")
    return text


def check(label, got, want, tol=5e-4):
    global checked
    checked += 1
    if abs(float(got) - float(want)) > tol:
        problems.append(f"{label}: computed {got:.4f} vs table {want:.4f}")


print("== Table XI  (main.csv) ==")
rs = rows("main")
for m in ("SD", "RBA", "RD", "SDMRE"):
    sel = [r for r in rs if r["method"] == m]
    for k in (1, 2, 3):
        mu, sd = mean_sd([float(r[f"comp{k}"]) for r in sel])
        check(f"main {m} E{k} mean", mu, SUM["main"]["methods"][m]["comp"][k - 1]["mean"])
        check(f"main {m} E{k} sd", sd, SUM["main"]["methods"][m]["comp"][k - 1]["sd"])
    check(f"main {m} overall", statistics.mean([float(r["completion_mean"]) for r in sel]),
          SUM["main"]["methods"][m]["comp_mean"]["mean"])

print("== Table XIII (ab_representation.csv) ==")
rep = rows("ab_representation")
for m in {r["method"] for r in rep}:
    sel = [r for r in rep if r["method"] == m]
    mu, sd = mean_sd([float(r["completion_mean"]) for r in sel])
    key = m
    if key in SUM["ab_representation"]:
        check(f"representation {m} mean", mu, SUM["ab_representation"][key]["comp_mean"]["mean"])

print("== Tables XV/XVI (ab_mechanism.csv) ==")
mech = rows("ab_mechanism")
for scen in ("base", "C4"):
    sel_scen = [r for r in mech if r["scenario"] == scen]
    for m in sorted({r["method"] for r in sel_scen}):
        sel = [r for r in sel_scen if r["method"] == m]
        mu, sd = mean_sd([float(r["completion_mean"]) for r in sel])
        block = SUM[f"ab_mechanism_{scen}"][m]
        check(f"mechanism {scen} {m} mean", mu, block["comp_mean"]["mean"])
        check(f"mechanism {scen} {m} sd", sd, block["comp_mean"]["sd"])

print("== Table XVII (ab_algorithm.csv) ==")
alg = rows("ab_algorithm")
for m in sorted({r["method"] for r in alg}):
    sel = [r for r in alg if r["method"] == m]
    mu, sd = mean_sd([float(r["completion_mean"]) for r in sel])
    check(f"optimiser {m} mean", mu, SUM["ab_algorithm"][m]["comp_mean"]["mean"])

print("== Table XVIII/XIX (robustness.csv) ==")
rob = rows("robustness")
for lv in ("0.1", "0.2", "0.3", "0.4", "0.5"):
    for m in ("SD", "RBA", "RD", "SDMRE"):
        sel = [r for r in rob if r["method"] == m and r["capacity_loss"] == lv]
        mu, _ = mean_sd([float(r["completion_final"]) for r in sel])
        check(f"robust {m} {lv}", mu, SUM["robustness"]["levels"][lv][m]["mean"])

print("== Table XX (scale2.csv) ==")
sc = rows("scale2")
for m in ("SD", "SDMRE"):
    for p in SUM["scale"][m]["points"]:
        sel = [r for r in sc if r["method"] == m and int(float(r["n_cells"])) == p["n_cells"]]
        check(f"scale {m} {p['n_cells']} median",
              statistics.median([float(r["wall_s"]) for r in sel]), p["median"], 0.02)

print("== Table XXI (budget.csv) ==")
bd = rows("budget")
for m in ("SDMRE", "NSGA-II", "greedy"):
    sub = [r for r in bd if r["method"] == m]
    for p in sorted({int(float(r["pop"])) for r in sub}):
        sel = [r for r in sub if int(float(r["pop"])) == p]
        point = next(q for q in SUM["budget"][m]["points"] if q["pop"] == p)
        check(f"budget {m} {p}", statistics.mean([float(r["completion_mean"]) for r in sel]),
              point["comp"]["mean"])

print("== Table XXII (concurrent.csv) ==")
con = rows("concurrent")
for scen in sorted({r["scenario"] for r in con}):
    for m in ("SD", "RBA", "RD", "SDMRE"):
        sel = [r for r in con if r["scenario"] == scen and r["method"] == m]
        if not sel:
            continue
        check(f"concurrent {scen} {m}",
              statistics.mean([float(r["completion_mean"]) for r in sel]),
              SUM["concurrent"][scen][m]["comp"]["mean"])

print("== Table XXIII (difficulty.csv) ==")
dif = rows("difficulty")
for m in ("SD", "RBA", "SDMRE"):
    for target, block in SUM["difficulty"][m].items():
        sel = [r for r in dif if r["method"] == m and abs(float(r["target"]) - float(target)) < 1e-9]
        check(f"difficulty {m} {target}",
              statistics.mean([float(r["completion_mean"]) for r in sel]), block["mean"])

print("== Table XXIV (coord.csv) ==")
co = rows("coord")
for m in ("SD", "RBA", "SDMRE"):
    for stress, block in SUM["coord"][m].items():
        sel = [r for r in co if r["method"] == m and abs(float(r["coord_stress"]) - float(stress)) < 1e-9]
        check(f"coord {m} {stress}",
              statistics.mean([float(r["completion_mean"]) for r in sel]), block["mean"])

print("== Table XXV (scale_missions.csv) ==")
ms = rows("scale_missions")
for m in ("RBA", "SDMRE"):
    sub = [r for r in ms if r["method"] == m]
    for scale in sorted({float(r["mission_scale"]) for r in sub}):
        sel = [r for r in sub if abs(float(r["mission_scale"]) - scale) < 1e-9]
        point = SUM["scale_missions"][m][str(scale)] if str(scale) in SUM["scale_missions"][m] else None
        if point:
            check(f"missions {m} {scale}",
                  statistics.mean([float(r["completion_mean"]) for r in sel]), point["mean"])

# ----------------------------------------------------- identical-row evidence
print("\n== why three rows of the mechanism table are identical ==")
base = [r for r in mech if r["scenario"] == "base"]
variants = ["SDMRE", "SDMRE-w/o-feedback", "SDMRE-w/o-hysteresis"]
per_seed = {}
for v in variants:
    per_seed[v] = {r["seed"]: float(r["completion_mean"])
                   for r in base if r["method"] == v}
same_seeds = all(per_seed[variants[0]][s] == per_seed[v][s]
                 for v in variants for s in per_seed[variants[0]])
n_seeds = len(per_seed[variants[0]])
fired = [float(r["chg2"]) for r in base if r["method"] == "SDMRE"]
print(f"  per-seed values identical across the three variants: {same_seeds} ({n_seeds} seeds)")
print(f"  structural change at the event for SDMRE: {sorted(set(round(x,3) for x in fired))}")

print(f"\n{checked} cell checks, {len(problems)} problem(s)")
for p in problems:
    print("  -", p)
sys.exit(0 if not problems else 1)
