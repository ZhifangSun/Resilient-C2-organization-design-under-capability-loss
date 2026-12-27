"""Build the external-comparison table (A2C2-line and recent methods).

Rows
----
ND, PM       literature-derived objective models in the common engine (not
             original-method reproductions);
PGQ          standalone re-implementation of the PGQNSGA-II model (published
             objectives and parameter settings; no proposed-system repair,
             demand-guided initialisation, generator or validator in the search);
ALCARO       abstract-level reconstruction (full text not open access).

All are paired with the proposed system on seeds 0--29 of the base
(public-data-grounded carrier-strike-group) scenario.  Holm adjustment is over
the four comparisons against the proposal.
"""

from __future__ import annotations

import csv
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from c2sim import stats      # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SEEDS = list(range(30))
FILES = {"ND": "external_ND", "PM": "external_PM",
         "PGQ": "standalone_PGQo", "ALCARO": "standalone_ALCAROo"}
METHODS = list(FILES)


def load(name: str) -> dict:
    rows = list(csv.DictReader((ROOT / "results" / "raw" / f"{name}.csv").open(encoding="utf-8")))
    return {int(r["seed"]): r for r in rows}


by = {m: load(f) for m, f in FILES.items()}
main = list(csv.DictReader((ROOT / "results" / "raw" / "main.csv").open(encoding="utf-8")))
by["Proposed"] = {int(r["seed"]): r for r in main if r["method"] == "SDMRE"}
by["Static"] = {int(r["seed"]): r for r in main if r["method"] == "SD"}

comp = {m: {s: float(by[m][s]["completion_mean"]) for s in SEEDS} for m in by}
valid = {m: statistics.mean(float(by[m][s]["validity_rate"]) for s in SEEDS)
         for m in METHODS}

ref = comp["Proposed"]
ps = {m: stats.paired_t([ref[s] for s in SEEDS], [comp[m][s] for s in SEEDS])["p"]
      for m in METHODS}
order = sorted(ps, key=lambda k: ps[k])
holm, running = {}, 0.0
for i, m in enumerate(order):
    running = max(running, min(1.0, ps[m] * (len(order) - i)))
    holm[m] = running

rows_tex = []
for m in METHODS:
    vals = [comp[m][s] for s in SEEDS]
    diffs = [ref[s] - comp[m][s] for s in SEEDS]
    lo, hi = stats.bootstrap_ci(diffs, seed=7)
    rows_tex.append((m, statistics.mean(vals), statistics.mean(diffs), lo, hi, holm[m]))

lines = [
    r"\begin{table}[!htbp]",
    r"\caption{External-method comparison on the same public-data-grounded scenario, inventory and paired seeds (30 seeds); $\Delta$ is against the proposal. ND: normative design; PM: measurement-driven design (common-engine objective models); PGQ: standalone PGQNSGA-II model; ALCARO: abstract-level reconstruction (full text unavailable). Outputs are scored post hoc with the same $\Psi$/validator/assessment.}",
    r"\label{tab:external}",
    r"\centering\scriptsize\setlength{\tabcolsep}{2.4pt}\renewcommand{\arraystretch}{1.10}",
    r"\begin{tabular}{@{}lcccc@{}}",
    r"\toprule",
    r"Method & Completion & $\Delta$ vs proposal & 95\% CI & $p_{\mathrm{Holm}}$ \\",
    r"\midrule",
]
for name, comp_, diff, lo, hi, p in rows_tex:
    lines.append(f"{name} & {comp_:.3f} & {diff:+.3f} & "
                 f"[{lo:+.3f}, {hi:+.3f}] & {p:.2g} \\\\")
lines += [r"\midrule"]
lines.append(f"Proposed & {statistics.mean([ref[s] for s in SEEDS]):.3f} & --- & --- & --- \\\\")
lines.append(f"Static & {statistics.mean([comp['Static'][s] for s in SEEDS]):.3f} & --- & --- & --- \\\\")
lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
(ROOT / "results" / "tables" / "tab_external.tex").write_text(
    "\n".join(lines) + "\n", encoding="utf-8")

for name, comp_, diff, lo, hi, p in rows_tex:
    print(f"{name}: completion={comp_:.3f} diff={diff:+.3f} "
          f"CI=[{lo:+.3f},{hi:+.3f}] p_holm={p:.3g} valid={valid[name]:.3f}")
print("Proposed:", round(statistics.mean([ref[s] for s in SEEDS]), 3))
print("wrote tab_external.tex")
