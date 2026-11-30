"""Regenerate the main comparison tables on the 300-seed sample.

Produces tab_main300.tex and tab_stats300.tex in the same format as the
thirty-seed tables, so the manuscript only has to change the include paths.
"""

from __future__ import annotations

import csv
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from c2sim import stats      # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ROWS = list(csv.DictReader((ROOT / "results" / "raw" / "main300.csv").open(encoding="utf-8")))
ORDER = ("SD", "RBA", "RD", "SDMRE")

by = {}
for r in ROWS:
    by.setdefault(r["method"], {})[int(r["seed"])] = r
seeds = sorted(set.intersection(*[set(by[m]) for m in ORDER]))
print("seeds:", len(seeds))


def col(method, key):
    return [float(by[method][s][key]) for s in seeds]


def pm(vals):
    return f"${statistics.mean(vals):.3f}\\!\\pm\\!{statistics.stdev(vals):.3f}$"


lines = [
    r"\begin{tabular}{lcccccc}",
    r"\toprule",
    r"Method & After E1 & After E2 & After E3 & Mean & Response & Valid \\",
    r"\midrule",
]
for m in ORDER:
    e1, e2, e3 = col(m, "comp1"), col(m, "comp2"), col(m, "comp3")
    mean = [statistics.mean([a, b, c]) for a, b, c in zip(e1, e2, e3)]
    resp = statistics.mean(col(m, "response_mean"))
    valid = 100.0 * statistics.mean(col(m, "validity_rate"))
    resp_tex = "---" if m == "SD" else f"{resp:.2f}"
    lines.append(f"{m} & {pm(e1)} & {pm(e2)} & {pm(e3)} & ${statistics.mean(mean):.3f}$ & "
                 f"{resp_tex} & ${valid:.1f}\\%$ \\\\")
lines += [r"\bottomrule", r"\end{tabular}"]
(ROOT / "results" / "tables" / "tab_main300.tex").write_text(
    "\n".join(lines) + "\n", encoding="utf-8")

ref = [statistics.mean([float(by["SDMRE"][s]["comp1"]),
                        float(by["SDMRE"][s]["comp2"]),
                        float(by["SDMRE"][s]["comp3"])]) for s in seeds]
ps, diffs_all = {}, {}
for m in ("SD", "RBA", "RD"):
    other = [statistics.mean([float(by[m][s]["comp1"]), float(by[m][s]["comp2"]),
                              float(by[m][s]["comp3"])]) for s in seeds]
    d = [a - b for a, b in zip(ref, other)]
    diffs_all[m] = d
    ps[m] = stats.paired_t(ref, other)["p"]
order = sorted(ps, key=lambda k: ps[k])
holm, running = {}, 0.0
for i, m in enumerate(order):
    running = max(running, min(1.0, ps[m] * (len(order) - i)))
    holm[m] = running

lines = [
    r"\begin{tabular}{lcccccc}",
    r"\toprule",
    r"Comparison & $\Delta$ mean & 95\% CI & $t_{\mathrm{pair}}$ & $p_{\mathrm{pair}}$ & $p_{\mathrm{Holm}}$ & $d_z$ \\",
    r"\midrule",
]


def sci(p):
    if p == 0:
        return "$0$"
    exp = int(f"{p:.1e}".split("e")[1])
    mant = p / 10 ** exp
    return f"${mant:.1f}\\times10^{{{exp}}}$"


for m in ("SD", "RBA", "RD"):
    d = diffs_all[m]
    lo, hi = stats.bootstrap_ci(d, seed=11)
    t = stats.paired_t(ref, [a - b for a, b in zip(ref, d)])
    tval = statistics.mean(d) / (statistics.stdev(d) / len(d) ** 0.5)
    lines.append(f"SDMRE vs {m} & ${statistics.mean(d):.4f}$ & "
                 f"$[{lo:.4f},{hi:.4f}]$ & ${tval:.1f}$ & {sci(ps[m])} & "
                 f"{sci(holm[m])} & ${t['dz']:.2f}$ \\\\")
lines += [r"\bottomrule", r"\end{tabular}"]
(ROOT / "results" / "tables" / "tab_stats300.tex").write_text(
    "\n".join(lines) + "\n", encoding="utf-8")

for m in ("SD", "RBA", "RD"):
    print(f"{m}: diff={statistics.mean(diffs_all[m]):.4f} p={ps[m]:.2e} "
          f"p_holm={holm[m]:.2e} dz={stats.paired_t(ref, [a - b for a, b in zip(ref, diffs_all[m])])['dz']:.2f}")
print("wrote tab_main300.tex and tab_stats300.tex")
