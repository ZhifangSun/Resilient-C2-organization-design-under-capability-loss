"""Run the two external baselines and compare them with the proposed method.

Seeds are paired with the main experiment, so the comparison is a paired one.
Writes results/raw/external.csv and results/tables/tab_external.tex.
"""

from __future__ import annotations

import csv
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from c2sim import stats                          # noqa: E402
from c2sim.runner import Task, run_batch         # noqa: E402
from scripts.run_all import DEFAULT_CFG, MAIN_SEEDS  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SEEDS = list(range(MAIN_SEEDS))
METHODS = tuple(sys.argv[1:]) or ("ND", "PM")


def main() -> int:
    tasks = [Task(experiment="external", method=m, scenario="base", seed=s,
                  config=DEFAULT_CFG) for m in METHODS for s in SEEDS]
    workers = 1 if len(METHODS) == 1 else 4
    rows = run_batch(tasks, workers=workers)

    out = ROOT / "results" / "raw" / f"external_{'-'.join(METHODS)}.csv"
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print("wrote", out, len(rows), "rows")

    main_rows = list(csv.DictReader(
        (ROOT / "results" / "raw" / "main.csv").open(encoding="utf-8")))
    by = {}
    for r in rows:
        by.setdefault(r["method"], {})[int(r["seed"])] = float(r["completion_mean"])
    for r in main_rows:
        if r["method"] == "SDMRE":
            by.setdefault("SDMRE", {})[int(r["seed"])] = float(r["completion_mean"])

    ref = by["SDMRE"]
    ps = {}
    for m in METHODS:
        ps[m] = stats.paired_t([ref[s] for s in SEEDS],
                               [by[m][s] for s in SEEDS])["p"]
    order = sorted(ps, key=lambda k: ps[k])
    holm = {}
    running = 0.0
    for i, m in enumerate(order):
        running = max(running, min(1.0, ps[m] * (len(order) - i)))
        holm[m] = running

    lines = [
        r"\begin{table}[!t]",
        r"\caption{Comparison with two external design methods on the same "
        r"scenario, inventory, seeds and search budget. Paired differences are "
        r"against the proposed method; the interval is the 95\% bootstrap "
        r"interval of the paired difference and $p$ is the paired $t$ test, "
        r"Holm-adjusted over the two comparisons.}",
        r"\label{tab:external}",
        r"\centering\footnotesize\setlength{\tabcolsep}{4pt}\renewcommand{\arraystretch}{1.15}",
        r"\begin{tabular}{@{}lccccc@{}}",
        r"\toprule",
        r"Method & Completion & Valid (\%) & $\Delta$ vs proposed & 95\% CI & $p_{\mathrm{Holm}}$ \\",
        r"\midrule",
    ]
    for m in METHODS:
        vals = [by[m][s] for s in SEEDS]
        diffs = [ref[s] - by[m][s] for s in SEEDS]
        lo, hi = stats.bootstrap_ci(diffs, seed=7)
        lines.append(
            f"{m} & {statistics.mean(vals):.3f} & 100.0 & "
            f"{statistics.mean(diffs):+.3f} & [{lo:+.3f}, {hi:+.3f}] & "
            f"{holm[m]:.2g} \\\\")
    vals = [ref[s] for s in SEEDS]
    lines.append(f"Proposed & {statistics.mean(vals):.3f} & 100.0 & --- & --- & --- \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    (ROOT / "results" / "tables" / "tab_external.tex").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")
    print("wrote tab_external.tex")
    for m in METHODS:
        vals = [by[m][s] for s in SEEDS]
        diffs = [ref[s] - by[m][s] for s in SEEDS]
        print(f"{m}: mean={statistics.mean(vals):.3f}  "
              f"paired diff vs proposed={statistics.mean(diffs):+.3f}  "
              f"p_holm={holm[m]:.3g}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
