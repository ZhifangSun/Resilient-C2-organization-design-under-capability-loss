"""Data figures in the vivid-figure-skill style, drawn from the run records.

The four panels are adapted from the recipe cards
  basic.grouped_bar  -> event comparison
  basic.line         -> robustness, scale, budget
and read ``results/raw/*.csv`` directly, so the figures and the tables
cannot disagree.

Palette: the manuscript's own series colours (the paper already fixed them in
Figure 1), rendered through the skill's light-fill / dark-edge convention.

Run with the bundled interpreter and PYTHONPATH cleared:

    python make_vivid_figures.py
"""

from __future__ import annotations

import csv
import statistics
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import FuncFormatter, LogLocator

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from _utils.plot_utils import setup_style, _lighten, _save  # noqa: E402

setup_style(language="en")

# The recipes are drawn on a larger canvas and scaled down in the document; here
# the figures are drawn at their final physical width, so the type scale is set
# for a 7.16 in / 3.45 in canvas instead of the recipe default.
import matplotlib as mpl
mpl.rcParams.update({
    "font.size": 6.4, "axes.labelsize": 6.8, "axes.titlesize": 7.2,
    "xtick.labelsize": 6.0, "ytick.labelsize": 6.0, "legend.fontsize": 6.0,
    "axes.linewidth": 0.6, "xtick.major.width": 0.5, "ytick.major.width": 0.5,
    "xtick.major.size": 2.0, "ytick.major.size": 2.0,
})

RAW_CANDIDATES = [HERE.parents[2] / "results" / "raw",
                 HERE.parents[2] / "c2adapt" / "results" / "raw",
                 HERE.parents[3] / "c2adapt" / "results" / "raw"]
RAW = next((p for p in RAW_CANDIDATES if p.exists()), RAW_CANDIDATES[0])
OUT = HERE

# manuscript series colours, same as Figure 1 and the TikZ tables
SERIES = {
    "SD": "#1F77B4",
    "RBA": "#FF7F0E",
    "RD": "#2CA02C",
    "SDMRE": "#9467BD",
    "NSGA-II": "#AD7527",
    "greedy": "#297E77",
}
ORDER = ["SD", "RBA", "RD", "SDMRE"]
MARK = {"SD": "s", "RBA": "^", "RD": "D", "SDMRE": "o",
        "NSGA-II": "s", "greedy": "^"}


def rows(name):
    p = RAW / f"{name}.csv"
    with p.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def style_axes(ax, grid_axis="y"):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_linewidth(0.6)
        ax.spines[s].set_color("#4A4A4A")
    ax.grid(True, axis=grid_axis, color="#000000", alpha=0.06, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.tick_params(width=0.6, color="#4A4A4A")


# --------------------------------------------------------------------- events
def fig_events():
    rs = rows("main")
    fig, axes = plt.subplots(1, 2, figsize=(7.16, 2.55))
    x = np.arange(3)
    width = 0.19

    ax = axes[0]
    ax.axhspan(0, 1.05, color=SERIES["SD"], alpha=0.03, zorder=0)
    for i, m in enumerate(ORDER):
        mean = [statistics.mean(float(r[f"comp{k}"]) for r in rs if r["method"] == m)
                for k in (1, 2, 3)]
        sd = [statistics.stdev(float(r[f"comp{k}"]) for r in rs if r["method"] == m)
              for k in (1, 2, 3)]
        off = (i - len(ORDER) / 2 + 0.5) * width
        ax.bar(x + off + 0.012, mean, width, color="#CCCCCC", alpha=0.10, zorder=1)
        ax.bar(x + off, mean, width, yerr=sd, capsize=2.5,
               color=_lighten(SERIES[m], 0.55), edgecolor=SERIES[m],
               linewidth=0.9, error_kw={"elinewidth": 0.8, "ecolor": "#555555"},
               label=m, zorder=2)
    for k, xx in enumerate(x):
        best = max(ORDER, key=lambda m: statistics.mean(
            float(r[f"comp{k+1}"]) for r in rs if r["method"] == m))
        yy = statistics.mean(float(r[f"comp{k+1}"]) for r in rs if r["method"] == best)
        ax.annotate("best", (xx + (ORDER.index(best) - 1.5) * width, yy + 0.035),
                    ha="center", fontsize=5.6, color=SERIES[best])
    ax.set_xticks(x, ["E1", "E2", "E3"])
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("mission completion")
    ax.set_title("mission completion (higher is better)", fontsize=7.4, pad=3)
    style_axes(ax)
    ax.legend(frameon=False, fontsize=6.2, ncol=4, loc="lower center",
              bbox_to_anchor=(0.5, -0.30), handlelength=1.4, columnspacing=1.0)

    ax = axes[1]
    for m in ORDER[1:]:
        mean = [statistics.mean(float(r[f"resp{k}"]) for r in rs if r["method"] == m)
                for k in (1, 2, 3)]
        sd = [statistics.stdev(float(r[f"resp{k}"]) for r in rs if r["method"] == m)
              for k in (1, 2, 3)]
        i = ORDER.index(m)
        off = (i - 1.5) * width
        ax.bar(x + off, mean, width, yerr=sd, capsize=2.5,
               color=_lighten(SERIES[m], 0.55), edgecolor=SERIES[m],
               linewidth=0.9, error_kw={"elinewidth": 0.8, "ecolor": "#555555"},
               zorder=2)
    ax.text(0.03, 0.96, "static design: no reconfiguration", transform=ax.transAxes,
            fontsize=5.8, color="#666666", va="top")
    ax.set_xticks(x, ["E1", "E2", "E3"])
    ax.set_ylim(0, 1.9)
    ax.set_ylabel("response time (sim. units)")
    ax.set_title("reconfiguration response time (lower is better)", fontsize=7.4, pad=3)
    style_axes(ax)

    fig.tight_layout(w_pad=1.6)
    _save(fig, str(OUT / "fig_events.pdf"))
    plt.close(fig)


# ------------------------------------------------------------- robustness
def fig_robust():
    import json
    rs = rows("robustness")
    levels = [10, 20, 30, 40, 50]
    summary = json.loads((HERE.parents[2] / "c2adapt" / "results" / "summary.json")
                         .read_text(encoding="utf-8"))
    tests = summary["robustness_tests"]

    fig, axes = plt.subplots(1, 2, figsize=(7.16, 2.45),
                             gridspec_kw={"width_ratios": [1.32, 1]})

    ax = axes[0]
    for m in ORDER:
        mean, sd = [], []
        for lv in levels:
            v = [float(r["completion_final"]) for r in rs
                 if r["method"] == m and abs(float(r["capacity_loss"]) * 100 - lv) < 1e-6]
            mean.append(statistics.mean(v))
            sd.append(statistics.stdev(v))
        ax.errorbar(levels, mean, yerr=sd, color=SERIES[m], marker=MARK[m],
                    markersize=3.0, linewidth=1.1, elinewidth=0.7, capsize=2.0,
                    label=m, zorder=3)
    ax.set_xlabel("capability removed (%)")
    ax.set_ylabel("mission completion")
    ax.set_ylim(0.30, 0.95)
    ax.set_title("completion against capability loss", fontsize=7.2, pad=3)
    style_axes(ax)
    ax.legend(frameon=False, fontsize=6.0, ncol=4, loc="lower left",
              handlelength=1.4, columnspacing=1.0)

    ax = axes[1]
    diffs = [tests[str(lv / 100)]["diff"] if str(lv / 100) in tests
             else tests[f"{lv/100:.1f}"]["diff"] for lv in levels]
    los, his = [], []
    for lv in levels:
        d = tests.get(str(lv / 100)) or tests.get(f"{lv/100:.1f}")
        los.append(d["lo"])
        his.append(d["hi"])
    ax.axhline(0, color="#666666", linestyle="--", linewidth=0.7, zorder=1)
    ax.errorbar(levels, diffs, yerr=[np.array(diffs) - np.array(los),
                                     np.array(his) - np.array(diffs)],
                fmt="o", color=SERIES["SDMRE"], ecolor=SERIES["SDMRE"],
                elinewidth=0.9, capsize=2.5, markersize=3.2, zorder=3)
    ax.set_xlabel("capability removed (%)")
    ax.set_ylabel("paired difference (SDMRE $-$ RBA)")
    ax.set_title("paired difference, 95% interval", fontsize=7.2, pad=3)
    ax.set_ylim(-0.015, 0.026)
    ax.set_yticks([-0.010, -0.005, 0.0, 0.005, 0.010, 0.015, 0.020, 0.025])
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:+.3f}"))
    ax.text(0.04, 0.06, "no level survives Holm correction", transform=ax.transAxes,
            fontsize=5.8, color="#666666")
    style_axes(ax)

    fig.tight_layout(w_pad=1.8)
    _save(fig, str(OUT / "fig_robust.pdf"))
    plt.close(fig)


# ---------------------------------------------------------------------- scale
def fig_scale():
    rs = rows("scale2")
    fig, ax = plt.subplots(figsize=(3.45, 2.45))
    for m in ("SD", "SDMRE"):
        cells = sorted({int(float(r["n_cells"])) for r in rs if r["method"] == m})
        med, p25, p75 = [], [], []
        for c in cells:
            v = [float(r["wall_s"]) for r in rs
                 if r["method"] == m and int(float(r["n_cells"])) == c]
            med.append(np.median(v))
            p25.append(np.percentile(v, 25))
            p75.append(np.percentile(v, 75))
        ax.fill_between(cells, p25, p75, color=SERIES[m], alpha=0.16, linewidth=0)
        ax.plot(cells, med, color=SERIES[m], marker="o", markersize=3.2,
                linewidth=1.1, label=m, zorder=3)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ticks = [26, 40, 51, 76, 102, 153]
    ax.set_xticks(ticks)
    ax.set_xticklabels([str(t) for t in ticks])
    ax.minorticks_off()
    ax.set_xlabel("capability cells")
    ax.set_ylabel("run time per scenario (s)")
    ax.text(0.97, 0.06, "crossover near 100 cells", transform=ax.transAxes,
            fontsize=5.8, color="#666666", ha="right", va="bottom")
    style_axes(ax, grid_axis="both")
    ax.legend(frameon=False, fontsize=6.2, loc="upper left", handlelength=1.4)
    ax.yaxis.set_major_locator(LogLocator(base=10, numticks=5))
    fig.tight_layout()
    _save(fig, str(OUT / "fig_scale.pdf"))
    plt.close(fig)


# --------------------------------------------------------------------- budget
def fig_budget():
    rs = rows("budget")
    fig, ax = plt.subplots(figsize=(3.45, 2.45))
    for m in ("SDMRE", "NSGA-II", "greedy"):
        subset = [r for r in rs if r["method"] == m]
        pops = sorted({int(float(r["pop"])) for r in subset})
        xs = [statistics.mean(sum(float(r[f"neval{k}"]) for k in range(4))
                              for r in subset if int(float(r["pop"])) == p) for p in pops]
        ys = [statistics.mean(float(r["completion_mean"]) for r in subset
                              if int(float(r["pop"])) == p) for p in pops]
        ax.plot(xs, ys, color=SERIES[m], marker=MARK[m], markersize=3.2,
                linewidth=1.1, label=m, zorder=3)
    ax.axvspan(2000, 16000, color="#000000", alpha=0.035, zorder=0)
    ax.text(0.04, 0.10, "no further gain", transform=ax.transAxes,
            fontsize=5.8, color="#666666")
    ax.set_xscale("log")
    ax.set_xticks([100, 1000, 3000, 10000])
    ax.set_xticklabels(["100", "1k", "3k", "10k"])
    ax.minorticks_off()
    ax.set_xlabel("objective evaluations")
    ax.set_ylabel("mission completion")
    ax.set_ylim(0.860, 0.893)
    style_axes(ax, grid_axis="both")
    ax.legend(frameon=False, fontsize=5.8, loc="lower right", handlelength=1.3,
              labelspacing=0.3, borderaxespad=0.6)
    fig.tight_layout()
    _save(fig, str(OUT / "fig_budget.pdf"))
    plt.close(fig)


if __name__ == "__main__":
    fig_events()
    fig_robust()
    fig_scale()
    fig_budget()
    print("vivid figures written to", OUT)
