"""Build the external-baseline comparison table from the two CSV files."""

from __future__ import annotations

import csv
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from c2sim import stats      # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SEEDS = list(range(30))


def load(name: str) -> dict:
    rows = list(csv.DictReader((ROOT / "results" / "raw" / name).open(encoding="utf-8")))
    return {int(r["seed"]): float(r["completion_mean"]) for r in rows}


by = {"ND": load("external_ND.csv"), "PM": load("external_PM.csv")}
main = list(csv.DictReader((ROOT / "results" / "raw" / "main.csv").open(encoding="utf-8")))
by["Proposed"] = {int(r["seed"]): float(r["completion_mean"])
                  for r in main if r["method"] == "SDMRE"}
by["Static"] = {int(r["seed"]): float(r["completion_mean"])
                for r in main if r["method"] == "SD"}

ref = by["Proposed"]
methods = ["ND", "PM"]
ps = {m: stats.paired_t([ref[s] for s in SEEDS], [by[m][s] for s in SEEDS])["p"]
      for m in methods}
order = sorted(ps, key=lambda k: ps[k])
holm, running = {}, 0.0
for i, m in enumerate(order):
    running = max(running, min(1.0, ps[m] * (len(order) - i)))
    holm[m] = running

rows_tex = []
for m in methods:
    vals = [by[m][s] for s in SEEDS]
    diffs = [ref[s] - by[m][s] for s in SEEDS]
    lo, hi = stats.bootstrap_ci(diffs, seed=7)
    rows_tex.append((m, statistics.mean(vals), statistics.mean(diffs), lo, hi, holm[m]))
for m in ("Proposed", "Static"):
    rows_tex.append((m, statistics.mean([by[m][s] for s in SEEDS]), None, None, None, None))

lines = [
    r"\begin{table}[!t]",
    r"\caption{Comparison with two external design methods on the same scenario, "
    r"inventory and paired seeds; $\Delta$ is against the proposed method.}",
    r"\label{tab:external}",
    r"\centering\scriptsize\setlength{\tabcolsep}{3pt}\renewcommand{\arraystretch}{1.15}",
    r"\begin{tabular}{@{}lcccc@{}}",
    r"\toprule",
    r"Method & Completion & $\Delta$ vs proposal & 95\% CI & $p_{\mathrm{Holm}}$ \\",
    r"\midrule",
]
for name, comp, diff, lo, hi, p in rows_tex:
    if diff is None:
        lines.append(f"{name} & {comp:.3f} & --- & --- & --- \\\\")
    else:
        lines.append(f"{name} & {comp:.3f} & {diff:+.3f} & "
                     f"[{lo:+.3f}, {hi:+.3f}] & {p:.2g} \\\\")
lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
(ROOT / "results" / "tables" / "tab_external.tex").write_text(
    "\n".join(lines) + "\n", encoding="utf-8")

for name, comp, diff, lo, hi, p in rows_tex:
    if diff is None:
        print(f"{name}: completion={comp:.3f}")
    else:
        print(f"{name}: completion={comp:.3f} diff={diff:+.3f} "
              f"CI=[{lo:+.3f},{hi:+.3f}] p_holm={p:.3g}")
print("wrote tab_external.tex")
