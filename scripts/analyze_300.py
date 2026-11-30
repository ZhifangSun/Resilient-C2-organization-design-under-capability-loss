"""Analyse the 300-seed replication and emit the updated comparison table.

Works on whatever rows the sweep has produced so far: the sample is the set of
seeds for which every method is present.  Reports the mean with its bootstrap
interval, the paired difference against the proposed method with its interval,
Cohen's d_z and the Holm-adjusted p value.
"""

from __future__ import annotations

import csv
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from c2sim import stats      # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CSV = ROOT / "results" / "raw" / "main300.csv"
ORDER = ("SD", "RBA", "RD", "SDMRE")


def main() -> int:
    rows = list(csv.DictReader(CSV.open(encoding="utf-8")))
    by = {}
    for r in rows:
        # later rows overwrite duplicates from repeated slices
        by.setdefault(r["method"], {})[int(r["seed"])] = r
    seeds = sorted(set.intersection(*[set(v) for v in by.values()])) \
        if all(m in by for m in ORDER) else []
    if not seeds:
        counts = {m: len(by.get(m, {})) for m in ORDER}
        print("incomplete sample:", counts)
        return 0
    print(f"paired seeds: {len(seeds)}")

    ref = [float(by["SDMRE"][s]["completion_mean"]) for s in seeds]
    ps = {}
    for m in ("SD", "RBA", "RD"):
        other = [float(by[m][s]["completion_mean"]) for s in seeds]
        ps[m] = stats.paired_t(ref, other)["p"]
    order = sorted(ps, key=lambda k: ps[k])
    holm, running = {}, 0.0
    for i, m in enumerate(order):
        running = max(running, min(1.0, ps[m] * (len(order) - i)))
        holm[m] = running

    lines = [
        r"\begin{table}[!t]",
        r"\caption{Mission completion over the replicated sample: mean with its "
        r"bootstrap interval, paired difference against the proposed method with "
        r"its interval, standardized effect and Holm-adjusted $p$.}",
        r"\label{tab:main-replicated}",
        r"\centering\scriptsize\setlength{\tabcolsep}{3pt}\renewcommand{\arraystretch}{1.15}",
        r"\begin{tabular}{@{}lccccc@{}}",
        r"\toprule",
        r"Method & Completion & 95\% CI & $\Delta$ vs proposed & $d_z$ & $p_{\mathrm{Holm}}$ \\",
        r"\midrule",
    ]
    for m in ORDER:
        vals = [float(by[m][s]["completion_mean"]) for s in seeds]
        lo, hi = stats.bootstrap_ci(vals, seed=11)
        if m == "SDMRE":
            lines.append(f"Proposed & {statistics.mean(vals):.3f} & "
                         f"[{lo:.3f}, {hi:.3f}] & --- & --- & --- \\\\")
        else:
            diffs = [ref[i] - vals[i] for i in range(len(seeds))]
            dlo, dhi = stats.bootstrap_ci(diffs, seed=13)
            dz = stats.paired_t(ref, vals)["dz"]
            lines.append(f"{m} & {statistics.mean(vals):.3f} & [{lo:.3f}, {hi:.3f}] & "
                         f"{statistics.mean(diffs):+.3f} [{dlo:+.3f}, {dhi:+.3f}] & "
                         f"{dz:.2f} & {holm[m]:.2g} \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    (ROOT / "results" / "tables" / "tab_main_replicated.tex").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")

    for m in ORDER:
        vals = [float(by[m][s]["completion_mean"]) for s in seeds]
        print(f"{m:6s} n={len(vals):3d} mean={statistics.mean(vals):.3f} "
              f"sd={statistics.stdev(vals):.3f}")
    print("wrote tab_main_replicated.tex")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
