"""Analyse the raw run records and emit LaTeX tables plus a JSON summary.

Every number that appears in Section VII is produced here from
``results/raw/*.csv``; nothing is transcribed by hand.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from c2sim import stats

RAW = ROOT / "results" / "raw"
OUT = ROOT / "results"
TAB = OUT / "tables"

METHOD_LABEL = {
    "SD": "SD",
    "SDcell": "Cell-static",
    "RBA": "RBA",
    "RD": "RD",
    "SDMRE": "SDMRE",
    "SDMRE-w/o-feedback": "SDMRE-w/o-feedback",
    "SDMRE-w/o-hysteresis": "SDMRE-w/o-hysteresis",
    "SDMRE-w/o-min-edit": "SDMRE w/o warm start",
    "SDMRE-legacy-interface": "SDMRE-legacy-iface",
    "SDMRE-w/o-repair": "SDMRE-w/o-repair",
    "SDMRE-w/o-feasible-init": "SDMRE-w/o-feas.init",
    "standard GA": "Standard GA",
    "NSGA-II": "NSGA-II",
    "greedy": "Greedy",
    "random": "Random",
}


def load(name: str):
    path = RAW / f"{name}.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def f(row, key, default=float("nan")):
    try:
        return float(row[key])
    except (KeyError, TypeError, ValueError):
        return default


def group(rows, key):
    out = defaultdict(list)
    for r in rows:
        out[r[key]].append(r)
    return out


def series(rows, key):
    vals = [f(r, key) for r in rows]
    return [v for v in vals if not (isinstance(v, float) and math.isnan(v))]


def fmt(v, nd=3):
    return f"{v:.{nd}f}"


def fmt_p(p):
    """Report the computed p value; very small values in scientific notation."""
    if p < 1e-3:
        e = int(math.floor(math.log10(max(p, 1e-300))))
        m = p / (10.0 ** e)
        return f"${m:.1f}\\times10^{{{e}}}$"
    return f"{p:.4f}"


# ---------------------------------------------------------------------------
# Main comparison
# ---------------------------------------------------------------------------
def analyse_main():
    rows = load("main")
    if not rows:
        return None
    by = group(rows, "method")
    order = [m for m in ("SD", "RBA", "RD", "SDMRE") if m in by]
    res = {}
    for m in order:
        rs = by[m]
        res[m] = {
            "n": len(rs),
            "comp": [stats.summarise(series(rs, f"comp{k}")) for k in (1, 2, 3)],
            "resp_ev": [stats.summarise(series(rs, f"resp{k}")) for k in (1, 2, 3)],
            "comp_mean": stats.summarise(series(rs, "completion_mean")),
            "comp_final": stats.summarise(series(rs, "completion_final")),
            "resp": stats.summarise(series(rs, "response_mean")),
            "valid": stats.summarise(series(rs, "validity_rate")),
            "chg": stats.summarise(series(rs, "structural_change_mean")),
            "util": stats.summarise(series(rs, "utilization_mean")),
            "execed": sum(f(r, "exec1", 0) + f(r, "exec2", 0) + f(r, "exec3", 0) for r in rs),
            "wall": stats.summarise(series(rs, "wall_s")),
        }
    # significance against SDMRE
    comps = {}
    for m in order:
        comps[m] = series(by[m], "completion_mean")
    tests = []
    for m in order:
        if m == "SDMRE":
            continue
        a, b = comps["SDMRE"], comps[m]
        pt = stats.paired_t(a, b)
        wx = stats.wilcoxon(a, b)
        d = stats.cliffs_delta(a, b)
        ci = stats.bootstrap_ci(stats.paired_diff(a, b)) if len(a) == len(b) else (float("nan"),) * 2
        tests.append({"against": m, "diff": stats.mean(a) - stats.mean(b),
                      "ci": ci, "t": pt["t"], "p": pt["p"], "p_wilcoxon": wx["p"],
                      "dz": pt["dz"], "cliff": d, "label": stats.effect_label(d)})
    adj = stats.holm([t["p"] for t in tests])
    for t, pa in zip(tests, adj):
        t["p_holm"] = pa
    return {"methods": res, "tests": tests, "order": order}


def table_main(main):
    if not main:
        return
    order = main["order"]
    lines = [r"\begin{tabular}{lcccccc}", r"\toprule",
             r"Method & After E1 & After E2 & After E3 & Mean & Response & Valid \\",
             r"\midrule"]
    for m in order:
        d = main["methods"][m]
        cells = []
        for k in range(3):
            s = d["comp"][k]
            cells.append(f"${fmt(s['mean'])}\\!\\pm\\!{fmt(s['sd'])}$")
        resp = d["resp"]["mean"]
        resp_s = "---" if m == "SD" else f"{fmt(resp,2)}"
        lines.append(f"{METHOD_LABEL[m]} & " + " & ".join(cells) +
                     f" & ${fmt(d['comp_mean']['mean'])}$ & {resp_s} & "
                     f"${fmt(100*d['valid']['mean'],1)}\\%$ \\\\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (TAB / "tab_main.tex").write_text("\n".join(lines), encoding="utf-8")


def table_stats(main):
    if not main:
        return
    lines = [r"\begin{tabular}{lcccccc}", r"\toprule",
             r"Comparison & $\Delta$ mean & 95\% CI & $t_{\mathrm{pair}}$ & $p_{\mathrm{pair}}$ & $p_{\mathrm{Holm}}$ & $d_z$ \\",
             r"\midrule"]
    for t in main["tests"]:
        lines.append(
            f"SDMRE vs {METHOD_LABEL[t['against']]} & ${fmt(t['diff'],4)}$ & "
            f"$[{fmt(t['ci'][0],4)},{fmt(t['ci'][1],4)}]$ & ${fmt(t['t'],2)}$ & "
            f"{fmt_p(t['p'])} & {fmt_p(t['p_holm'])} & ${fmt(t['dz'],2)}$ \\\\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (TAB / "tab_stats.tex").write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# Concurrent disturbances
# ---------------------------------------------------------------------------
SCEN_LABEL = {
    "C1": "C1 dual platform loss",
    "C2": "C2 mission surge",
    "C3": "C3 link degradation",
    "C4": "C4 coupled",
    "C5": "C5 command-node loss",
    "C6": "C6 incomplete library",
}


def analyse_concurrent():
    rows = load("concurrent")
    if not rows:
        return None
    by_s = group(rows, "scenario")
    out = {}
    for s in sorted(by_s):
        by_m = group(by_s[s], "method")
        out[s] = {}
        for m in ("SD", "RBA", "RD", "SDMRE"):
            if m not in by_m:
                continue
            rs = by_m[m]
            out[s][m] = {
                "comp": stats.summarise(series(rs, "completion_mean")),
                "valid": stats.summarise(series(rs, "validity_rate")),
                "resp": stats.summarise(series(rs, "response_mean")),
                "final": stats.summarise(series(rs, "completion_final")),
            }
        a = series(by_m.get("SDMRE", []), "completion_mean")
        b = series(by_m.get("RBA", []), "completion_mean")
        if a and b:
            w = stats.welch_t(a, b)
            out[s]["vs_rba"] = {"diff": stats.mean(a) - stats.mean(b), "p": w["p"],
                                "cliff": stats.cliffs_delta(a, b)}
    return out


def table_concurrent(conc):
    if not conc:
        return
    lines = [r"\begin{tabular}{lcccc}", r"\toprule",
             r"Scenario & SD & RBA & RD & SDMRE \\", r"\midrule"]
    for s in sorted(k for k in conc if k.startswith("C")):
        d = conc[s]
        cells = []
        for m in ("SD", "RBA", "RD", "SDMRE"):
            cells.append(fmt(d[m]["comp"]["mean"]) if m in d else "---")
        lines.append(f"{SCEN_LABEL.get(s, s)} & " + " & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (TAB / "tab_concurrent.tex").write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# Robustness under capability loss
# ---------------------------------------------------------------------------
def analyse_robustness():
    rows = load("robustness")
    if not rows:
        return None
    by_l = group(rows, "capacity_loss")
    out = {}
    for lv in sorted(by_l, key=float):
        by_m = group(by_l[lv], "method")
        out[float(lv)] = {m: stats.summarise(series(by_m[m], "completion_final"))
                          for m in ("SD", "RBA", "RD", "SDMRE") if m in by_m}
    slopes = {}
    for m in ("SD", "RBA", "RD", "SDMRE"):
        xs, ys = [], []
        for lv, d in out.items():
            if m in d:
                xs.append(lv)
                ys.append(d[m]["mean"])
        if len(xs) >= 2:
            n = len(xs)
            mx, my = sum(xs) / n, sum(ys) / n
            num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
            den = sum((x - mx) ** 2 for x in xs)
            slopes[m] = num / den if den else 0.0
    return {"levels": out, "slopes": slopes}


def table_robust(rob):
    if not rob:
        return
    levels = sorted(rob["levels"])
    order = ("SD", "RBA", "RD", "SDMRE")
    lines = [r"\begin{tabular}{l" + "c" * len(levels) + "c}", r"\toprule",
             "Method & " + " & ".join(f"{int(100*lv)}\\%" for lv in levels) + r" & Slope \\",
             r"\midrule"]
    for m in order:
        cells = [fmt(rob["levels"][lv][m]["mean"]) if m in rob["levels"][lv] else "---"
                 for lv in levels]
        lines.append(f"{METHOD_LABEL[m]} & " + " & ".join(cells) +
                     f" & ${fmt(rob['slopes'].get(m, float('nan')),2)}$ \\\\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (TAB / "tab_robust.tex").write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# Ablations
# ---------------------------------------------------------------------------
def analyse_ablation(name, order=None, scenario=None):
    rows = load(name)
    if scenario is not None:
        rows = [r for r in rows if r.get("scenario") == scenario]
    if not rows:
        return None
    by = group(rows, "method")
    order = order or sorted(by)
    out = {}
    for m in order:
        if m not in by:
            continue
        rs = by[m]
        out[m] = {
            "comp_mean": stats.summarise(series(rs, "completion_mean")),
            "comp_final": stats.summarise(series(rs, "completion_final")),
            "valid": stats.summarise(series(rs, "validity_rate")),
            "chg": stats.summarise(series(rs, "structural_change_mean")),
            "resp": stats.summarise(series(rs, "response_mean")),
            "cost": stats.summarise(series(rs, "reconfig_cost_mean")),
            "util": stats.summarise(series(rs, "utilization_mean")),
            "wall": stats.summarise(series(rs, "wall_s")),
            "n": len(rs),
        }
    return out


def table_ablation(path, data, order, cols=("comp_mean", "valid", "chg", "resp")):
    if not data:
        return
    heads = {"comp_mean": "Completion", "valid": "Valid", "chg": "$\\Delta_{\\mathrm{struct}}$",
             "resp": "Response", "cost": "Reconfig. cost", "util": "Utilisation",
             "wall": "Wall (s)", "comp_final": "Final completion"}
    lines = [r"\begin{tabular}{l" + "c" * len(cols) + "}", r"\toprule",
             "Variant & " + " & ".join(heads[c] for c in cols) + r" \\", r"\midrule"]
    for m in order:
        if m not in data:
            continue
        d = data[m]
        cells = []
        for c in cols:
            v = d[c]["mean"]
            if c == "valid":
                cells.append(f"${fmt(100*v,1)}\\%$")
            elif c in ("resp", "cost"):
                cells.append(fmt(v, 2))
            elif c == "wall":
                cells.append(fmt(v, 1))
            else:
                cells.append(f"{fmt(v)} $\\pm$ {fmt(d[c]['sd'])}")
        lines.append(f"{METHOD_LABEL.get(m, m)} & " + " & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (TAB / path).write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# Scaling
# ---------------------------------------------------------------------------
def analyse_scale():
    name = "scale2" if (RAW / "scale2.csv").exists() else "scale"
    rows = load(name)
    if not rows:
        return None
    by = group(rows, "method")
    out = {}
    for m in ("SD", "RBA", "SDMRE"):
        if m not in by:
            continue
        per = group(by[m], "n_cells")
        pts = []
        for n in sorted(per, key=int):
            rs = per[n]
            walls = sorted(float(r["wall_s"]) for r in rs)
            hits = sum(1 for r in rs if float(r["validity_rate"]) > 0.999)
            timeouts = sum(int(float(r.get("psi_timeout", 0) or 0)) for r in rs)
            pack_to = sum(int(float(r.get("pack_timeout", 0) or 0)) for r in rs)
            pts.append({
                "n_cells": int(n), "n_runs": len(rs), "valid_hits": hits,
                "psi_timeouts": timeouts, "pack_timeouts": pack_to,
                "median": stats.quantile(walls, 0.5),
                "p95": stats.quantile(walls, 0.95),
                "wall": stats.summarise(walls),
                "comp": stats.summarise(series(rs, "completion_mean")),
            })
        xs = [math.log(p["n_cells"]) for p in pts]
        ys = [math.log(max(1e-6, p["median"])) for p in pts]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        den = sum((x - mx) ** 2 for x in xs)
        out[m] = {"points": pts, "exponent": num / den if den else 0.0}
    return out


def table_scale(sc):
    if not sc:
        return
    methods = [m for m in ("SD", "SDMRE") if m in sc]
    sizes = sorted({p["n_cells"] for m in methods for p in sc[m]["points"]})
    maps = {m: {p["n_cells"]: p for p in sc[m]["points"]} for m in methods}
    head = r"Cells & " + " & ".join(
        f"\\multicolumn{{3}}{{c}}{{{METHOD_LABEL[m]}}}" for m in methods) + r" \\"
    sub = r"\cmidrule(lr){2-4}" * 1
    lines = [r"\begin{tabular}{r" + "c" * (3 * len(methods)) + "}", r"\toprule", head]
    lines.append(r"\cmidrule(lr){2-4}" + (r"\cmidrule(lr){5-7}" if len(methods) > 1 else ""))
    lines.append(r"\multicolumn{1}{c}{} & " + " & ".join(
        r"median (s) & p95 (s) & valid" for _ in methods) + r" \\")
    lines.append(r"\midrule")
    for n in sizes:
        cells = [str(n)]
        for m in methods:
            p = maps[m].get(n)
            if p is None:
                cells += ["---"] * 3
            else:
                cells += [fmt(p["median"], 1), fmt(p["p95"], 1),
                          f"{int(p['valid_hits'])}/{int(p['n_runs'])}"]
        lines.append(" & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (TAB / "tab_scale.tex").write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# Scaling with interface density and mission count
# ---------------------------------------------------------------------------
def analyse_knob(name, key):
    rows = load(name)
    if not rows:
        return None
    by_m = group(rows, "method")
    out = {}
    for m in by_m:
        per = group(by_m[m], key)
        out[m] = {float(k): stats.summarise(series(v, "completion_mean"))
                  for k, v in per.items()}
    return out


def table_knob(path, data, key_label, cap=1.0, extra=None, extra_label="legacy"):
    if not data:
        return
    methods = [m for m in ("SD", "RBA", "RD", "SDMRE") if m in data]
    levels = sorted(next(iter(data.values())))
    lines = [r"\begin{tabular}{l" + "c" * len(levels) + "}", r"\toprule",
             key_label + " & " + " & ".join(fmt(lv, 2) for lv in levels) + r" \\",
             r"\midrule"]
    for m in methods:
        cells = []
        for lv in levels:
            v = data[m].get(lv)
            if v is None:
                cells.append("---")
            elif "sd" in v:
                cells.append(f"{fmt(v['mean'])} $\\pm$ {fmt(v['sd'])}")
            else:
                cells.append(fmt(v["mean"]))
        lines.append(f"{METHOD_LABEL.get(m, m)} & " + " & ".join(cells) + r" \\")
    if extra:
        cells = []
        for lv in levels:
            v = extra.get(lv)
            cells.append(f"{fmt(v['mean'])} $\\pm$ {fmt(v['sd'])}" if v else "---")
        lines.append(f"{extra_label} & " + " & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (TAB / path).write_text("\n".join(lines), encoding="utf-8")




# ---------------------------------------------------------------------------
# Budget sweep and difficulty sweep
# ---------------------------------------------------------------------------
def analyse_budget():
    rows = load("budget")
    if not rows:
        return None
    out = {}
    for m in sorted({r["method"] for r in rows}):
        rs_all = [r for r in rows if r["method"] == m]
        per = group(rs_all, "pop")
        pts = []
        for pop in sorted(per, key=int):
            rs = per[pop]
            evals = stats.mean([sum(float(r[f"neval{k}"]) for k in range(4)) for r in rs])
            pts.append({"pop": int(pop), "gens": int(float(rs[0]["gens"])),
                        "evals": evals,
                        "comp": stats.summarise(series(rs, "completion_mean")),
                        "wall": stats.summarise(series(rs, "wall_s"))})
        out[m] = {"points": pts}
    return out


def table_budget(bud):
    if not bud:
        return
    methods = [m for m in ("SDMRE", "NSGA-II", "greedy") if m in bud]
    pts = bud[methods[0]]["points"]
    lines = [r"\begin{tabular}{lcccc}", r"\toprule",
             r"Budget $(N_p,G_{\max})$ & Evaluations & " +
             " & ".join(methods) + r" \\", r"\midrule"]
    for k, p in enumerate(pts):
        cells = []
        for m in methods:
            q = bud[m]["points"][k] if k < len(bud[m]["points"]) else None
            cells.append(f"{fmt(q['comp']['mean'])} $\\pm$ {fmt(q['comp']['sd'])}" if q else "---")
        lines.append(f"$({p['pop']},{p['gens']})$ & ${int(round(p['evals']))}$ & " + " & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (TAB / "tab_budget.tex").write_text("\n".join(lines), encoding="utf-8")


def analyse_difficulty():
    rows = load("difficulty")
    if not rows:
        return None
    out = {}
    for m in ("SD", "RBA", "SDMRE"):
        rs = [r for r in rows if r["method"] == m]
        if not rs:
            continue
        per = group(rs, "target")
        out[m] = {float(k): stats.summarise(series(v, "completion_mean"))
                  for k, v in per.items()}
    return out


def table_difficulty(dif):
    if not dif:
        return
    levels = sorted(next(iter(dif.values())))
    methods = [m for m in ("SD", "RBA", "SDMRE") if m in dif]
    lines = [r"\begin{tabular}{l" + "c" * len(levels) + "}", r"\toprule",
             r"Calibration target & " + " & ".join(fmt(lv, 2) for lv in levels) + r" \\",
             r"\midrule"]
    for m in methods:
        cells = [f"{fmt(dif[m][lv]['mean'])} $\\pm$ {fmt(dif[m][lv]['sd'])}" if lv in dif[m] else "---"
                 for lv in levels]
        lines.append(f"{METHOD_LABEL.get(m, m)} & " + " & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (TAB / "tab_difficulty.tex").write_text("\n".join(lines), encoding="utf-8")




def analyse_coord():
    rows = load("coord")
    if not rows:
        return None
    out = {}
    for m in ("SD", "RBA", "SDMRE"):
        rs = [r for r in rows if r["method"] == m]
        if not rs:
            continue
        per = group(rs, "coord_stress")
        out[m] = {float(k): stats.summarise(series(v, "completion_mean"))
                  for k, v in per.items()}
    return out


def table_coord(coord):
    if not coord:
        return
    levels = sorted(next(iter(coord.values())))
    methods = [m for m in ("SD", "RBA", "SDMRE") if m in coord]
    lines = [r"\begin{tabular}{l" + "c" * len(levels) + "}", r"\toprule",
             r"Coordination stress & " + " & ".join(fmt(lv, 1) for lv in levels) + r" \\",
             r"\midrule"]
    for m in methods:
        cells = [f"{fmt(coord[m][lv]['mean'])} $\\pm$ {fmt(coord[m][lv]['sd'])}" if lv in coord[m] else "---"
                 for lv in levels]
        lines.append(f"{METHOD_LABEL.get(m, m)} & " + " & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    (TAB / "tab_coord.tex").write_text("\n".join(lines), encoding="utf-8")




# ---------------------------------------------------------------------------
# Inventory properties and a representative run
# ---------------------------------------------------------------------------
def inventory_block():
    from c2sim.interface import InterfaceGraph
    from c2sim.model import build_inventory
    cells = build_inventory()
    g = InterfaceGraph(cells)
    return {
        "n_cells": len(cells),
        "directed_density": g.density(),
        "undirected_share": g.undirected_share(),
        "n_edges": g.n_edges,
    }


def case_block():
    rows = load("main")
    if not rows:
        return None
    cand = [r for r in rows if r["method"] == "SDMRE"]
    if not cand:
        return None
    r = cand[0]
    return {
        "seed": int(float(r["seed"])),
        "comp": [float(r[f"comp{k}"]) for k in (0, 1, 2, 3)],
        "resp": [float(r[f"resp{k}"]) for k in (0, 1, 2, 3)],
        "chg": [float(r[f"chg{k}"]) for k in (0, 1, 2, 3)],
        "cost": [float(r[f"cost{k}"]) for k in (0, 1, 2, 3)],
        "n": [int(float(r[f"n{k}"])) for k in (0, 1, 2, 3)],
    }




def analyse_density_legacy():
    rows = load("density_legacy")
    if not rows:
        return None
    per = group(rows, "bridge_fraction")
    return {float(k): stats.summarise(series(v, "completion_mean"))
            for k, v in per.items()}




def analyse_robustness_tests():
    """Paired SDMRE-vs-RBA test at each loss level."""

    rows = load("robustness")
    if not rows:
        return None
    by_level = group(rows, "capacity_loss")
    out = {}
    for lv, rs in by_level.items():
        per_seed = {}
        for r in rs:
            per_seed.setdefault(r["seed"], {})[r["method"]] = float(r["completion_final"])
        pairs = [(d["SDMRE"], d.get("RBA")) for d in per_seed.values()
                 if "SDMRE" in d and d.get("RBA") is not None]
        if len(pairs) < 3:
            continue
        a = [p[0] for p in pairs]
        b = [p[1] for p in pairs]
        t = stats.paired_t(a, b)
        d = stats.paired_diff(a, b)
        lo, hi = stats.bootstrap_ci(d, seed=11)
        out[str(lv)] = {"diff": stats.mean(d), "p": t["p"], "lo": lo, "hi": hi,
                        "dz": t["dz"], "n": len(pairs)}
    if not out:
        return None
    # Holm across the levels
    ordered = sorted(out.items(), key=lambda kv: kv[1]["p"])
    m = len(ordered)
    for i, (k, v) in enumerate(ordered):
        out[k]["p_holm"] = min(1.0, max(v["p"] * (m - i), out[ordered[i - 1][0]]["p_holm"] if i else 0.0))
    return out


def main() -> int:
    TAB.mkdir(parents=True, exist_ok=True)
    summary = {}
    summary["inventory"] = inventory_block()
    dl = analyse_density_legacy()
    if dl:
        summary["density_legacy"] = dl
    main_res = analyse_main()
    if main_res:
        summary["main"] = main_res
        table_main(main_res)
        table_stats(main_res)
    conc = analyse_concurrent()
    if conc:
        summary["concurrent"] = conc
        table_concurrent(conc)
    rob = analyse_robustness()
    if rob:
        summary["robustness"] = rob
        table_robust(rob)
    rt = analyse_robustness_tests()
    if rt:
        summary["robustness_tests"] = rt
    rep = analyse_ablation("ab_representation", ["SD", "SDcell", "SDMRE"])
    if rep:
        summary["ab_representation"] = rep
        table_ablation("tab_rep.tex", rep, ["SD", "SDcell", "SDMRE"],
                       ("comp_mean", "valid", "chg", "resp"))
    order = ["SDMRE", "SDMRE-w/o-feedback", "SDMRE-w/o-hysteresis",
             "SDMRE-w/o-min-edit", "SDMRE-legacy-interface", "SDMRE-w/o-repair",
             "SDMRE-w/o-feasible-init"]
    for scen, path in (("base", "tab_mech.tex"), ("C4", "tab_mech_c4.tex")):
        mech = analyse_ablation("ab_mechanism", scenario=scen)
        if mech:
            summary["ab_mechanism_" + scen] = mech
            table_ablation(path, mech, [m for m in order if m in mech],
                           ("comp_mean", "valid", "chg", "cost"))
    alg = analyse_ablation("ab_algorithm")
    if alg:
        summary["ab_algorithm"] = alg
        order = ["SDMRE", "standard GA", "NSGA-II", "greedy", "random"]
        order = [m for m in order if m in alg]
        table_ablation("tab_alg.tex", alg, order,
                       ("comp_mean", "valid", "wall"))
    sc = analyse_scale()
    if sc:
        summary["scale"] = sc
        table_scale(sc)
    dens = analyse_knob("scale_density", "bridge_fraction")
    if dens:
        summary["scale_density"] = dens
        table_knob("tab_density.tex", dens, r"Bridge fraction",
                   extra=summary.get("density_legacy"),
                   extra_label="SDMRE (legacy)")
    miss = analyse_knob("scale_missions", "mission_scale")
    if miss:
        summary["scale_missions"] = miss
        table_knob("tab_missions.tex", miss, r"Mission multiplier")

    bud = analyse_budget()
    if bud:
        summary["budget"] = bud
        table_budget(bud)
    co = analyse_coord()
    if co:
        summary["coord"] = co
        table_coord(co)
    dif = analyse_difficulty()
    if dif:
        summary["difficulty"] = dif
        table_difficulty(dif)

    cb = case_block()
    if cb:
        summary["case"] = cb

    def clean(o):
        if isinstance(o, dict):
            return {str(k): clean(v) for k, v in o.items()}
        if isinstance(o, list):
            return [clean(v) for v in o]
        if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
            return None
        return o

    (OUT / "summary.json").write_text(json.dumps(clean(summary), indent=2), encoding="utf-8")
    print("wrote", OUT / "summary.json")
    print("tables:", sorted(p.name for p in TAB.glob("*.tex")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
