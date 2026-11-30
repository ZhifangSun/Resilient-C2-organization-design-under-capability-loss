"""Run every experiment reported in the manuscript.

Usage
-----
    python scripts/run_all.py                 # all experiments
    python scripts/run_all.py main ablation    # selected experiments
    python scripts/run_all.py --workers 10     # override parallelism

Each experiment writes ``results/raw/<name>.csv`` plus a manifest, so the paper
tables can be regenerated with ``scripts/make_tables.py`` without re-simulating.
"""

from __future__ import annotations

import os
import sys

# The search iterates over sets of cell ids in a few places, so the result of a
# run depends on the hash seed.  Pin it, and re-exec once so that it takes
# effect before any module is imported.
if os.environ.get("PYTHONHASHSEED") != "0":
    os.environ["PYTHONHASHSEED"] = "0"
    os.execv(sys.executable, [sys.executable] + sys.argv)

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from c2sim.runner import (RESULTS, Task, run_batch, write_csv, write_manifest)

DEFAULT_CFG = {"pop": 60, "gens": 120, "alpha": 0.25, "beta": 0.10,
               "gamma": 0.65, "theta": 0.05, "eta_benefit": 0.10,
               "eta_learn": 0.35, "mu_theta": 0.02}

MAIN_SEEDS = 30
ABL_SEEDS = 12
CONC_SEEDS = 12
ROB_SEEDS = 12


def tasks_main() -> list:
    out = []
    for m in ("SD", "RBA", "RD", "SDMRE"):
        for s in range(MAIN_SEEDS):
            out.append(Task("main", m, "base", s, config=DEFAULT_CFG))
    return out


def tasks_concurrent() -> list:
    out = []
    for scen in ("C1", "C2", "C3", "C4", "C5", "C6"):
        for m in ("SD", "RBA", "RD", "SDMRE"):
            for s in range(CONC_SEEDS):
                out.append(Task("concurrent", m, scen, s, config=DEFAULT_CFG))
    return out


def tasks_robustness() -> list:
    out = []
    for loss in (0.10, 0.20, 0.30, 0.40, 0.50):
        for m in ("SD", "RBA", "RD", "SDMRE"):
            for s in range(ROB_SEEDS):
                out.append(Task("robustness", m, "loss", s, capacity_loss=loss,
                                config=DEFAULT_CFG))
    return out


def tasks_representation() -> list:
    """Representation ablation: platform-centric vs capability-cell, both static."""
    out = []
    for m in ("SD", "SDcell"):
        for s in range(ABL_SEEDS + 5):
            out.append(Task("ab_representation", m, "base", s, config=DEFAULT_CFG))
    return out


def tasks_mechanism() -> list:
    """Mechanism ablation on the sequential and the coupled scenario."""
    variants = {
        "full": {},
        "no_feedback": {"feedback": False, "label": "SDMRE-w/o-feedback"},
        "no_hysteresis": {"hysteresis": False, "label": "SDMRE-w/o-hysteresis"},
        "no_min_reconfig": {"min_reconfig": False, "label": "SDMRE-w/o-min-edit"},
        "legacy_interface": {"interface": "legacy", "label": "SDMRE-legacy-interface"},
        "no_repair": {"repair": False, "label": "SDMRE-w/o-repair"},
        "no_feasible_init": {"feasible_init": False, "label": "SDMRE-w/o-feasible-init"},
    }
    out = []
    for scen in ("base", "C4"):
        for key, flags in variants.items():
            for s in range(ABL_SEEDS):
                out.append(Task("ab_mechanism", "SDMRE", scen, s, flags=flags,
                                config=DEFAULT_CFG))
    return out


def tasks_algorithm() -> list:
    searches = {"ga": ({}, ABL_SEEDS),
                "stdga": ({"search": "stdga", "label": "standard GA"}, ABL_SEEDS),
                "nsga2": ({"search": "nsga2", "label": "NSGA-II"}, ABL_SEEDS),
                "greedy": ({"search": "greedy", "label": "greedy"}, ABL_SEEDS)}
    out = []
    for key, (flags, nseeds) in searches.items():
        cfg = dict(DEFAULT_CFG)
        for s in range(nseeds):
            out.append(Task("ab_algorithm", "SDMRE", "base", s, flags=flags,
                            config=cfg))
    return out


def tasks_scale() -> list:
    out = []
    for scale in (0.5, 0.8, 1.0, 1.5, 2.0, 3.0, 4.0):
        for m in ("SD", "RBA", "SDMRE"):
            for s in range(3):
                out.append(Task("scale", m, f"scale{int(scale*100):04d}", s,
                                scale=scale, config=DEFAULT_CFG))
    return out


def tasks_scale_density() -> list:
    out = []
    for bf in (1.0, 0.75, 0.50, 0.25):
        for m in ("RBA", "SDMRE"):
            for s in range(8):
                out.append(Task("scale_density", m, "base", s,
                                bridge_fraction=bf, config=DEFAULT_CFG))
    return out


def tasks_scale_missions() -> list:
    out = []
    for extra in (0, 2, 4, 8):
        for m in ("RBA", "SDMRE"):
            for s in range(8):
                out.append(Task("scale_missions", m, "base", s,
                                mission_scale=1 + extra, config=DEFAULT_CFG))
    return out




def tasks_budget() -> list:
    """Completion against the evaluation budget, for the three searches."""
    out = []
    for pop, gens in ((20, 40), (40, 80), (60, 120), (80, 150), (100, 200)):
        for key, flags in (("ga", {}),
                           ("nsga2", {"search": "nsga2", "label": "NSGA-II"}),
                           ("greedy", {"search": "greedy", "label": "greedy"})):
            for s in range(6):
                out.append(Task("budget", "SDMRE", "base", s, flags=flags,
                                budget=(pop, gens), config=DEFAULT_CFG))
    return out


def tasks_difficulty() -> list:
    """Ordering of the methods across calibrated task difficulty."""
    out = []
    for target in (0.75, 0.85, 0.95, 1.05):
        for m in ("SD", "RBA", "SDMRE"):
            for s in range(6):
                out.append(Task("difficulty", m, "base", s, target=target,
                                config=DEFAULT_CFG))
    return out


def tasks_coord() -> list:
    """Coordination bottleneck: the requirement in dimension C is scaled up."""
    out = []
    for stress in (1.0, 1.8, 2.6):
        for m in ("SD", "RBA", "SDMRE"):
            for s in range(6):
                out.append(Task("coord", m, "base", s, coord_stress=stress,
                                config=DEFAULT_CFG))
    return out




def tasks_density_legacy() -> list:
    """Density sweep with the legacy interface condition, as a contrast."""
    out = []
    for bf in (1.0, 0.75, 0.50, 0.25):
        for s in range(8):
            out.append(Task("density_legacy", "SDMRE", "base", s,
                            bridge_fraction=bf,
                            flags={"interface": "legacy", "label": "SDMRE-legacy"},
                            config=DEFAULT_CFG))
    return out


def tasks_scale2() -> list:
    """Scaling with 12 inventories per size up to 76 cells and 20 at 102 and 153."""
    plan = {0.5: 12, 0.8: 12, 1.0: 12, 1.5: 12, 2.0: 20, 3.0: 20}
    out = []
    for scale, n in plan.items():
        for m in ("SD", "SDMRE"):
            for s in range(n):
                out.append(Task("scale2", m, f"scale{int(scale*100):04d}", s,
                                scale=scale, config=DEFAULT_CFG))
    return out

EXPERIMENTS = {
    "main": tasks_main,
    "concurrent": tasks_concurrent,
    "robustness": tasks_robustness,
    "ab_representation": tasks_representation,
    "ab_mechanism": tasks_mechanism,
    "ab_algorithm": tasks_algorithm,
    "scale": tasks_scale,
    "scale_density": tasks_scale_density,
    "scale_missions": tasks_scale_missions,
    "budget": tasks_budget,
    "difficulty": tasks_difficulty,
    "coord": tasks_coord,
    "density_legacy": tasks_density_legacy,
    "scale2": tasks_scale2,
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="*", default=[])
    ap.add_argument("--workers", type=int, default=10)
    args = ap.parse_args()

    names = args.names or list(EXPERIMENTS)
    raw = RESULTS / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    summary = {}
    for name in names:
        if name not in EXPERIMENTS:
            print(f"unknown experiment {name}")
            continue
        t0 = time.perf_counter()
        print(f"[{name}] building tasks ...", flush=True)
        tasks = EXPERIMENTS[name]()
        print(f"[{name}] {len(tasks)} runs on {args.workers} workers", flush=True)
        rows = run_batch(tasks, workers=args.workers)
        write_csv(raw / f"{name}.csv", rows)
        elapsed = time.perf_counter() - t0
        write_manifest(RESULTS / f"{name}.manifest.json", {
            "experiment": name,
            "n_runs": len(rows),
            "elapsed_s": round(elapsed, 1),
            "config": DEFAULT_CFG,
            "task_count": len(tasks),
        })
        summary[name] = {"runs": len(rows), "elapsed_s": round(elapsed, 1)}
        print(f"[{name}] done in {elapsed:.0f}s", flush=True)

    write_manifest(RESULTS / "run_all.summary.json",
                   {"experiments": summary, "config": DEFAULT_CFG})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
