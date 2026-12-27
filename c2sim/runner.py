"""Experiment orchestration: task definition, parallel execution, raw data.

Every run writes one row per stage plus one summary row, so the raw data can be
re-analysed without the simulator.  Runs are independent and seeded, which makes
the whole study reproducible from ``scripts/run_all.py``.
"""

from __future__ import annotations

import copy
import csv
import hashlib
import json
import os
import platform
import random
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from .baselines import (Config, RobustDesign, RuleBased, SDMRE, StaticCellDesign,
                        StaticDesign)
from .model import PLATFORM_BY_ID, build_inventory
from .objectives import normalise_supply
from .organization import HStruct
from .scenario import (Scenario, base_scenario, calibrate_scenario,
                       concurrent_scenarios, scale_scenario)
from .sim import calibrate_to_target, run_scenario

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"


# ---------------------------------------------------------------------------
# Task definition
# ---------------------------------------------------------------------------
@dataclass
class Task:
    experiment: str
    method: str
    scenario: str
    seed: int
    scale: float = 1.0
    capacity_loss: float = 0.0
    bridge_fraction: float = 1.0
    mission_scale: float = 1.0
    target: float = 1.00
    coord_stress: float = 1.0
    budget: tuple = ()
    flags: Dict[str, object] = field(default_factory=dict)
    config: Dict[str, object] = field(default_factory=dict)


def _cfg(config: Optional[dict]) -> Config:
    c = Config()
    if config:
        for k, v in config.items():
            if hasattr(c, k):
                setattr(c, k, v)
    return c


def make_method(name: str, cfg: Config, seed: int, flags: Optional[dict] = None):
    f = dict(flags or {})
    if name == "SD":
        return StaticDesign(cfg, seed=seed)
    if name == "SDcell":
        return StaticCellDesign(cfg, seed=seed)
    if name == "RBA":
        return RuleBased(cfg, seed=seed)
    if name == "RD":
        return RobustDesign(cfg, seed=seed)
    if name == "ND":
        from .external_baselines import NormativeDesign
        return NormativeDesign(cfg, seed=seed)
    if name == "PM":
        from .external_baselines import MeasurementDesign
        return MeasurementDesign(cfg, seed=seed)
    if name == "PGQ":
        from .recent_baselines import PGQNSGA2
        return PGQNSGA2(cfg, seed=seed)
    if name == "ALCARO":
        from .recent_baselines import ALCARO
        return ALCARO(cfg, seed=seed)
    if name == "PGQo":
        from .standalone_baselines import PGQStandalone
        return PGQStandalone(cfg, seed=seed)
    if name == "ALCAROo":
        from .standalone_baselines import ALCAROStandalone
        return ALCAROStandalone(cfg, seed=seed)
    if name == "SDMRE":
        return SDMRE(cfg, seed=seed,
                     use_feedback=bool(f.get("feedback", True)),
                     use_hysteresis=bool(f.get("hysteresis", True)),
                     use_min_reconfig=bool(f.get("min_reconfig", True)),
                     use_feasible_init=bool(f.get("feasible_init", True)),
                     use_repair=bool(f.get("repair", True)),
                     interface_mode=str(f.get("interface", "directed")),
                     search=str(f.get("search", "ga")),
                     label=f.get("label") or "SDMRE")
    raise ValueError(name)


def _build_scenario(task: Task, cells) -> Scenario:
    if task.scenario.startswith("C") and task.scenario != "C6":
        base = next(s for s in concurrent_scenarios() if s.sid == task.scenario)
    elif task.scenario == "C6":
        base = next(s for s in concurrent_scenarios() if s.sid == "C6")
    elif task.scenario == "base":
        base = base_scenario()
    elif task.scenario.startswith("scale"):
        base = scale_scenario(task.scale)
    elif task.scenario.startswith("loss"):
        base = base_scenario()
    else:
        raise ValueError(task.scenario)
    return calibrate_scenario(base, cells)


def _expand_missions(scen: Scenario, extra: int) -> Scenario:
    from dataclasses import replace
    base = list(scen.missions)
    doms = [m.domain for m in base]
    new = []
    for k in range(extra):
        src = base[k % len(base)]
        new.append(replace(src, mid=f"M{len(base)+k+1}",
                           name=f"{src.name} (concurrent {k+1})",
                           priority=max(0.06, src.priority * 0.55),
                           demand=tuple(round(v * 0.8, 4) for v in src.demand)))
    return replace(scen, missions=base + new)


def _stress_coordination(scen: Scenario, factor: float) -> Scenario:
    """Raise the coordination requirement by ``factor`` on every mission."""

    from dataclasses import replace
    ms = [replace(m, demand=(m.demand[0], round(min(0.60, m.demand[1] * factor), 4), m.demand[2]))
          for m in scen.missions]
    evs = []
    for ev in scen.events:
        if ev.kind == "new_mission":
            p = dict(ev.payload)
            if "mission" in p:
                m = p["mission"]
                p["mission"] = replace(m, demand=(m.demand[0], round(min(0.60, m.demand[1] * factor), 4), m.demand[2]))
            evs.append(replace(ev, payload=p))
        else:
            evs.append(ev)
    return replace(scen, missions=ms, events=evs)


def _jitter(scen: Scenario, rng) -> Scenario:
    """Per-seed perturbation of the scenario.

    A repetition is a different operational instance, not a repeat of the same
    instance: event timing, mission requirements and the inventory draw all vary
    with the seed.  Without this, a non-adaptive method would return the same
    value in every repetition and the reported dispersion would be zero.
    """
    from dataclasses import replace
    ms = [replace(m, demand=tuple(round(min(0.60, max(0.015, d * rng.uniform(0.94, 1.06))), 4)
                                  for d in m.demand),
                  priority=max(0.05, m.priority * rng.uniform(0.95, 1.05)))
          for m in scen.missions]
    evs = []
    for ev in scen.events:
        p = dict(ev.payload)
        if ev.kind == "new_mission":
            if "mission" in p:
                m = p["mission"]
                p["mission"] = replace(m, demand=tuple(
                    round(min(0.60, max(0.015, d * rng.uniform(0.94, 1.06))), 4) for d in m.demand))
            elif "missions" in p:
                p["missions"] = [replace(m, demand=tuple(
                    round(min(0.60, max(0.015, d * rng.uniform(0.94, 1.06))), 4) for d in m.demand))
                    for m in p["missions"]]
        t = ev.t * rng.uniform(0.92, 1.08)
        evs.append(replace(ev, t=round(t, 1), payload=p))
    return replace(scen, missions=ms, events=evs)


def run_task(task: Task) -> Dict[str, object]:
    """Execute one run and return a flat result record."""

    cfg = _cfg(task.config)
    t_start = time.perf_counter()
    rng = random.Random(task.seed * 7919 + 13)

    cells = build_inventory(scale=task.scale, seed=20260101 + 101 * task.seed,
                            drop_fraction=0.0,
                            bridge_fraction=task.bridge_fraction)
    normalise_supply(cells)
    plats = {k: copy.copy(v) for k, v in PLATFORM_BY_ID.items()}

    scen = _build_scenario(task, cells)
    if task.mission_scale > 1.0:
        scen = _expand_missions(scen, int(round(task.mission_scale)))

    # Capability loss: remove a random subset of the inventory at t=0.
    if task.capacity_loss > 0:
        keep = [i for i in range(len(cells)) if rng.random() >= task.capacity_loss]
        cells = [cells[i] for i in keep]
        for i, c in enumerate(cells):
            c.idx = i
        normalise_supply(cells)
        scen = _build_scenario(task, cells)
    if task.mission_scale > 1.0:
        scen = _expand_missions(scen, int(round(task.mission_scale)))

    scen = calibrate_to_target(scen, cells, plats, cfg.h, target=task.target)
    scen = _jitter(scen, rng)
    if task.coord_stress != 1.0:
        scen = _stress_coordination(scen, task.coord_stress)
    if task.budget:
        cfg.pop, cfg.gens = int(task.budget[0]), int(task.budget[1])
    from .objectives import PACK_STATS
    from .organization import PSI_COUNTS, ASSIGN_STATS
    ASSIGN_STATS.update({"nodes": 0, "max": 0, "calls": 0})
    PSI_COUNTS.update({"infeasible": 0, "timeout": 0, "valid": 0})
    PACK_STATS.update({"tests": 0, "exact": 0, "timeout": 0, "nodes": 0})
    method = make_method(task.method, cfg, task.seed, task.flags)
    rec = run_scenario(method, scen, cells, plats, cfg.h, seed=task.seed)

    row: Dict[str, object] = {
        "experiment": task.experiment,
        "method": rec.method,
        "scenario": task.scenario,
        "seed": task.seed,
        "scale": task.scale,
        "bridge_fraction": task.bridge_fraction,
        "mission_scale": task.mission_scale,
        "capacity_loss": task.capacity_loss,
        "n_cells": len(cells),
        "n_missions": len(scen.missions),
        "wall_s": round(rec.wall_s, 4),
        "sim_wall_s": round(time.perf_counter() - t_start, 4),
        "alpha": round(rec.weights[0], 4),
        "beta": round(rec.weights[1], 4),
        "gamma": round(rec.weights[2], 4),
        "theta": round(rec.theta, 4),
        "pop": int(cfg.pop),
        "gens": int(cfg.gens),
        "target": float(task.target),
        "coord_stress": float(task.coord_stress),
        "pack_tests": PACK_STATS["tests"],
        "pack_exact": PACK_STATS["exact"],
        "pack_timeout": PACK_STATS["timeout"],
        "pack_nodes": PACK_STATS["nodes"],
        "psi_infeasible": PSI_COUNTS["infeasible"],
        "psi_timeout": PSI_COUNTS["timeout"],
        "assign_nodes": ASSIGN_STATS["nodes"],
        "assign_max": ASSIGN_STATS["max"],
    }
    # per-stage columns
    for s in rec.stages:
        k = s.stage
        row[f"n{k}"] = s.n_active
        row[f"comp{k}"] = round(s.completion, 6)
        row[f"resp{k}"] = round(s.response_time, 4)
        row[f"valid{k}"] = int(s.valid)
        row[f"viol{k}"] = s.violation_code
        row[f"chg{k}"] = round(s.structural_change, 6)
        row[f"cost{k}"] = round(s.reconfig_cost, 6)
        row[f"util{k}"] = round(s.utilization, 6)
        row[f"exec{k}"] = int(s.executed)
        row[f"neval{k}"] = s.n_eval
        row[f"cput{k}"] = round(s.compute_s, 4)
        row[f"dimD{k}"] = round(s.completion_by_dim[0], 6)
        row[f"dimC{k}"] = round(s.completion_by_dim[1], 6)
        row[f"dimE{k}"] = round(s.completion_by_dim[2], 6)
        for mid, q in s.per_mission.items():
            row[f"q_{mid}_{k}"] = round(q, 6)
    row["n_stages"] = len(rec.stages)
    row["completion_mean"] = round(rec.mean_completion(), 6)
    row["completion_final"] = round(rec.stage_completion(len(rec.stages) - 1), 6)
    row["response_mean"] = round(rec.mean_response(), 4)
    row["validity_rate"] = round(rec.validity_rate(), 4)
    row["structural_change_mean"] = round(rec.mean_structural_change(), 6)
    row["utilization_mean"] = round(rec.mean_utilization(), 6)
    row["compute_total"] = round(rec.total_compute(), 4)
    row["reconfig_cost_mean"] = round(rec.mean_reconfig_cost(), 6)
    return row


# ---------------------------------------------------------------------------
# Batch execution
# ---------------------------------------------------------------------------
def run_batch(tasks: Sequence[Task], workers: int = 8,
              progress: bool = True) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    total = len(tasks)
    done = 0
    t0 = time.perf_counter()
    if workers <= 1:
        for t in tasks:
            rows.append(run_task(t))
            done += 1
            if progress and done % 20 == 0:
                print(f"  {done}/{total} runs, {time.perf_counter()-t0:.0f}s", flush=True)
        return rows
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(run_task, t): t for t in tasks}
        for fut in as_completed(futs):
            rows.append(fut.result())
            done += 1
            if progress and done % max(1, total // 10) == 0:
                print(f"  {done}/{total} runs, {time.perf_counter()-t0:.0f}s", flush=True)
    return rows


def write_csv(path: Path, rows: Sequence[Dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    keys: List[str] = []
    seen = set()
    for r in rows:
        for k in r:
            if k not in seen:
                seen.add(k)
                keys.append(k)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def write_manifest(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(payload)
    payload.setdefault("generated_at", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    payload.setdefault("python", sys.version.split()[0])
    payload.setdefault("platform", platform.platform())
    payload.setdefault("machine", platform.machine())
    payload.setdefault("cpu_count", os.cpu_count())
    payload.setdefault("code_sha256", code_fingerprint())
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def code_fingerprint() -> Dict[str, str]:
    out = {}
    for p in sorted((ROOT / "c2sim").glob("*.py")):
        out[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    return out
