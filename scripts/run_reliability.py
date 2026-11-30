"""Measure organizational availability and expected completion under platform failure.

The deployed organization of each method is captured from its own run, together
with the state that run used, so the failure scenarios are evaluated on exactly
the missions and inventory of the experiment.  Every subset of the 14
platform-hosting cells is enumerated, and the two responses of the manuscript
are compared: keep the structure and accept the loss, or rebuild it.

Outputs
    results/reliability.csv
    results/tables/tab_reliability.tex
"""

from __future__ import annotations

import csv
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import c2sim.baselines as B                              # noqa: E402
from c2sim.model import PLATFORM_BY_ID                   # noqa: E402
from c2sim.organization import HStruct                   # noqa: E402
from c2sim.reliability import evaluate                   # noqa: E402
from c2sim.runner import Task, run_task                  # noqa: E402
from scripts.run_all import DEFAULT_CFG                  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
LEVELS = (0.01, 0.02, 0.05, 0.10, 0.20)
METHODS = ("SD", "SDMRE")

captured = {}


def capture(cls, key):
    orig = cls.initial

    def patched(self, state):
        plan = orig(self, state)
        captured[key] = (plan, state)
        return plan

    cls.initial = patched


capture(B.SDMRE, "SDMRE")
capture(B.StaticDesign, "SD")

rows = []
for method in METHODS:
    run_task(Task(experiment="reliability", method=method, scenario="base",
                  seed=0, config=DEFAULT_CFG))
    plan, state = captured[method]
    g, cells, missions = state.graph, state.cells, state.missions

    builder = B.SDMRE(B.Config(), seed=0)
    builder.bind(state)
    pb = builder._problem(state, available=(1 << len(cells)) - 1)

    t0 = time.perf_counter()
    for p in LEVELS:
        pt = evaluate(plan.org, pb, cells, PLATFORM_BY_ID, missions, g, p,
                      HStruct(), min_prob=1e-7)
        rows.append({
            "method": method, "p": p, "availability": round(pt.a_rebuild, 4),
            "er_retain": round(pt.er_retain, 4), "er_rebuild": round(pt.er_rebuild, 4),
            "n_scenarios": pt.n_scenarios,
        })
        print(f"{method:6s} p={p:.2f}  A_O={pt.a_rebuild:.3f}  "
              f"E[R] retain={pt.er_retain:.3f}  E[R] rebuild={pt.er_rebuild:.3f}  "
              f"({pt.n_scenarios} scenarios)", flush=True)
    print(f"  elapsed {time.perf_counter() - t0:.1f}s", flush=True)

out = ROOT / "results" / "reliability.csv"
with out.open("w", newline="", encoding="utf-8") as fh:
    writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
print("wrote", out)

lines = [
    r"\begin{table}[!t]",
    r"\caption{Organizational availability $A_O$ and expected mission completion "
    r"$E[R]$ under independent platform failure at rate $p$, over every failure "
    r"scenario of the 14 platform-hosting cells. \emph{Retain} keeps the deployed "
    r"organization and drops the failed cells; \emph{rebuild} selects a composition "
    r"on the surviving cells and certifies the organization built from it.}",
    r"\label{tab:reliability}",
    r"\centering\footnotesize\setlength{\tabcolsep}{4pt}\renewcommand{\arraystretch}{1.15}",
    r"\begin{tabular}{@{}llccc@{}}",
    r"\toprule",
    r"Method & $p$ & $A_O$ & $E[R]$ retain & $E[R]$ rebuild \\",
    r"\midrule",
]
for row in rows:
    lines.append(
        f"{row['method']} & {row['p']:.2f} & {row['availability']:.3f} & "
        f"{row['er_retain']:.3f} & {row['er_rebuild']:.3f} \\\\")
lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
(ROOT / "results" / "tables" / "tab_reliability.tex").write_text(
    "\n".join(lines) + "\n", encoding="utf-8")
print("wrote tab_reliability.tex")
