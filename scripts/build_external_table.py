"""Build the external-baseline comparison table (A2C2-line and recent models).

Methods
-------
ND, PM   the two A2C2-line external baselines (original table);
PGQ      PGQNSGA-II architecture model, re-implemented (Wang & Cao 2024);
ALCARO   mission-driven C2-architecture model, re-implemented (Wang et al. 2025).

All four are paired with the proposed system on seeds 0--29 of the base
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
METHODS = ["ND", "PM", "PGQ", "ALCARO"]


def load(name: str) -> dict:
    rows = list(csv.DictReader((ROOT / "results" / "raw" / name).open(encoding="utf-8")))
    return {int(r["seed"]): r for r in rows}


by = {m: load(f"external_{m}.csv") for m in METHODS}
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
    r"\caption{Comparison with four external design methods on the same public-data-grounded scenario, inventory and paired seeds (30 seeds); $\Delta$ is against the proposed system. ND: normative design; PM: measurement-driven design; PGQ: the PGQNSGA-II model \cite{wang2024pgqnsga2}; ALCARO: the mission-driven C2 architecture model \cite{wang2025alcaro}; the last two are re-implemented on the cell representation (Section~\ref{sec:res-external}). All four share the inference engine and validator, so every returned organization is certified.}",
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
