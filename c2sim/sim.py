"""Operational model: capability supply to missions, attainment, and timing.

A stage of the simulation is one detection-response cycle at an event.  The
organization is assessed by the capability it actually delivers to each active
mission, not by the objective value used during search.  This separation is what
lets the experiments attribute performance to a mechanism rather than to the
optimiser's internal scale.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .interface import InterfaceGraph
from .model import Cell, Platform
from .organization import (HStruct, Organization, _commander_key, generate,
                           relation_change, structural_change)
from .scenario import Mission

CONN_TAU_MS = 260.0     # latency scale of the connectivity factor
UNREACHABLE_CONN = 0.0


@dataclass
class Stage:
    stage: int
    t: float
    event: str
    demand: Tuple[float, float, float]
    n_active: int
    completion: float
    completion_by_dim: Tuple[float, float, float]
    response_time: float
    compute_s: float
    n_eval: int
    structural_change: float
    valid: bool
    violation_code: str
    utilization: float
    reconfig_cost: float
    executed: bool
    n_missions: int
    per_mission: Dict[str, float] = field(default_factory=dict)


@dataclass
class RunRecord:
    method: str
    scenario: str
    seed: int
    stages: List[Stage]
    weights: Tuple[float, float, float]
    theta: float
    wall_s: float

    # -- summaries --------------------------------------------------------
    def stage_completion(self, i: int) -> float:
        return self.stages[i].completion if i < len(self.stages) else float("nan")

    def mean_response(self, skip_zero: bool = True) -> float:
        vals = [s.response_time for s in self.stages[1:]
                if not (skip_zero and s.response_time <= 0.0)]
        return sum(vals) / len(vals) if vals else 0.0

    def mean_completion(self, from_stage: int = 1) -> float:
        vals = [s.completion for s in self.stages[from_stage:]]
        return sum(vals) / len(vals) if vals else float("nan")

    def validity_rate(self) -> float:
        vals = [1.0 if s.valid else 0.0 for s in self.stages[1:]]
        return sum(vals) / len(vals) if vals else float("nan")

    def mean_structural_change(self) -> float:
        vals = [s.structural_change for s in self.stages[1:]]
        return sum(vals) / len(vals) if vals else float("nan")

    def mean_utilization(self) -> float:
        vals = [s.utilization for s in self.stages[1:]]
        return sum(vals) / len(vals) if vals else float("nan")

    def total_compute(self) -> float:
        return sum(s.compute_s for s in self.stages)

    def mean_reconfig_cost(self) -> float:
        vals = [s.reconfig_cost for s in self.stages[1:] if s.executed]
        return sum(vals) / len(vals) if vals else 0.0

    def mean_net_benefit(self) -> float:
        vals = [s.reconfig_cost for s in self.stages[1:] if s.executed and s.reconfig_cost > 1e-9]
        return sum(vals) / len(vals) if vals else 0.0


# ---------------------------------------------------------------------------
# Supply and attainment
# ---------------------------------------------------------------------------
def _root_cell(org: Optional[Organization], active: int,
               cells: Sequence[Cell]) -> int:
    """The cell through which information reaches the command structure."""

    if org is not None:
        root_ent = next((e for e in org.entities if e.is_root), None)
        if root_ent is not None:
            alive = [i for i in root_ent.cells if (active >> i) & 1]
            if alive:
                return max(alive, key=lambda i: _commander_key(cells[i]))
    auth = [c.idx for c in cells
            if c.subtype == "authority" and (active >> c.idx) & 1]
    if auth:
        return max(auth, key=lambda i: (cells[i].level, -i))
    dec = [c.idx for c in cells if c.tau == "D" and (active >> c.idx) & 1]
    return max(dec, key=lambda i: _commander_key(cells[i])) if dec else -1


def _connectivity(root_cell: int, active: int,
                  graph: InterfaceGraph) -> Dict[int, float]:
    if root_cell < 0:
        return {}
    dist = graph.dijkstra(root_cell, active)
    return {i: (math.exp(-d / CONN_TAU_MS) if d is not None else 0.0)
            for i, d in dist.items() if d is not None}


def domain_supply(active: int, conn: Dict[int, float], cells: Sequence[Cell],
                  domains: Sequence[str]) -> Dict[str, Tuple[float, float, float]]:
    """Supply delivered to each functional demand domain.

    Cells whose domain is ``C2`` form a joint pool shared equally by all demand
    domains; all other cells contribute only to their own domain.  This is the
    same accounting rule the search objective uses, which keeps the design
    criterion and the measured attainment aligned.
    """

    nd = max(1, len(domains))
    acc: Dict[str, List[float]] = {d: [0.0, 0.0, 0.0] for d in domains}
    shared = [0.0, 0.0, 0.0]
    f = active
    while f:
        b = f & -f
        f ^= b
        i = b.bit_length() - 1
        cf = conn.get(i, 0.0)
        if cf <= 0.0:
            continue
        p = cells[i].p
        d = cells[i].domain
        if d in acc:
            acc[d][0] += p[0] * cf
            acc[d][1] += p[1] * cf
            acc[d][2] += p[2] * cf
        else:
            shared[0] += p[0] * cf
            shared[1] += p[1] * cf
            shared[2] += p[2] * cf
    for d in domains:
        for j in range(3):
            acc[d][j] += shared[j] / nd
    return {d: (v[0], v[1], v[2]) for d, v in acc.items()}


def assess(org: Optional[Organization], active: int, missions: Sequence[Mission],
           graph: InterfaceGraph, cells: Sequence[Cell],
           response_time: float) -> Tuple[float, Dict[str, float], Tuple[float, float, float]]:
    """Mission attainment under an organization.

    A mission draws on the capability delivered to its functional domain.  When
    several missions share a domain their capability is time-shared, with a
    contention factor that grows with the number of concurrent missions.
    """

    if not missions:
        return 0.0, {}, (0.0, 0.0, 0.0)
    domains = sorted({m.domain for m in missions})
    root = _root_cell(org, active, cells)
    conn = _connectivity(root, active, graph)
    sup = domain_supply(active, conn, cells, domains)

    by_dom: Dict[str, List[Mission]] = {}
    for m in missions:
        by_dom.setdefault(m.domain, []).append(m)

    # Structural factor: an organization that violates C1-C7 cannot be
    # executed as designed, and a functional node whose commander cell has been
    # lost loses part of its command effectiveness until the structure is
    # regenerated.
    rep = getattr(org, "report", None) if org is not None else None
    struct = 1.0
    lead: Dict[str, float] = {}
    if rep is not None:
        if not rep.valid:
            struct = max(0.70, 1.0 - 0.06 * len(rep.violations))
        for e in org.entities:
            if e.kind != "command":
                continue
            d_cells = [i for i in e.cells if cells[i].tau == "D"]
            if not d_cells:
                lead[e.domain] = 0.70
                continue
            cmd = max(d_cells, key=lambda i: _commander_key(cells[i]))
            lead[e.domain] = 1.0 if (active >> cmd) & 1 else 0.65

    q: Dict[str, float] = {}
    dims = [0.0, 0.0, 0.0]
    total_pri = sum(m.priority for m in missions) or 1.0
    weighted = 0.0
    for d, ms in by_dom.items():
        S = sup.get(d, (0.0, 0.0, 0.0))
        contention = 1.0 / (1.0 + 0.10 * (len(ms) - 1))
        for m in ms:
            s = [min(1.0, S[k] / m.demand[k]) if m.demand[k] > 0 else 1.0 for k in range(3)]
            over = max(0.0, response_time - m.deadline)
            T = math.exp(-over / max(2.0, 0.25 * m.deadline))
            qk = ((max(1e-9, s[0] * s[1] * s[2])) ** (1.0 / 3.0) * T
                  * contention * struct * lead.get(d, 0.85))
            q[m.mid] = qk
            weighted += m.priority * qk
            for k in range(3):
                dims[k] += s[k] * m.priority
    completion = weighted / total_pri
    dims = tuple(min(1.0, v / total_pri) for v in dims)
    return completion, q, dims


def calibrate_to_target(scenario, cells, platforms, h, target: float = 0.90,
                        iters: int = 4):
    """Calibrate mission requirements so a full-strength reference organization
    attains ``target`` mean completion.

    Returns a new scenario.  The reference is the largest capacity-feasible
    composition of the inventory, which is what the platforms can actually
    carry; the experiments then measure how far each design falls short of that
    reference as disturbances accumulate.
    """

    from dataclasses import replace as _replace

    from .interface import InterfaceGraph
    from .objectives import Problem, Weights
    from .organization import generate

    g = InterfaceGraph(cells)
    n = len(cells)
    full = (1 << n) - 1

    # largest capacity-feasible reference composition
    from .scenario import aggregate_demand
    try:
        pb = Problem(cells, g, platforms, aggregate_demand(list(scenario.missions)),
                     Weights(), h)
    except Exception:
        pb = None
    mask = full
    if pb is not None:
        for _ in range(n):
            ok, _peak = pb.capacity_ok(mask)
            if ok:
                break
            movable = [i for i in range(n) if (mask >> i) & 1 and cells[i].deployable]
            if not movable:
                movable = [i for i in range(n) if (mask >> i) & 1]
            movable.sort(key=lambda i: (sum(cells[i].p)) / (cells[i].cost + 0.05))
            mask &= ~(1 << movable[0])
    org = generate(mask, g, cells, platforms, h)
    if org is None:
        return scenario

    missions = list(scenario.missions)
    total_scale = 1.0
    for _ in range(iters):
        comp, _, _ = assess(org, mask, missions, g, cells, 0.0)
        if comp <= 1e-6:
            break
        k = comp / target
        if abs(k - 1.0) < 0.01:
            break
        total_scale *= k
        missions = [_replace(m, demand=tuple(round(min(0.60, max(0.02, d * k)), 4)
                                            for d in m.demand)) for m in missions]
    evs = []
    for ev in scenario.events:
        if ev.kind == "new_mission":
            p = dict(ev.payload)
            if "missions" in p:
                p["missions"] = [_replace(m, demand=tuple(round(min(0.60, max(0.02, d * total_scale)), 4)
                                                          for d in m.demand)) for m in p["missions"]]
            elif "mission" in p:
                m = p["mission"]
                p["mission"] = _replace(m, demand=tuple(round(min(0.60, max(0.02, d * total_scale)), 4)
                                                        for d in m.demand))
            evs.append(_replace(ev, payload=p))
        else:
            evs.append(ev)
    return _replace(scenario, missions=missions, events=evs)


# ---------------------------------------------------------------------------
# Simulation driver
# ---------------------------------------------------------------------------
def demand_structure(missions: Sequence[Mission]):
    """Per-domain requirement and priority weight.

    Missions that share a functional domain are time-shared, so the domain is
    sized to its largest requirement rather than to the sum, and its priority
    is the largest mission priority in that domain.
    """

    acc: Dict[str, List[float]] = {}
    pri: Dict[str, float] = {}
    for m in missions:
        row = acc.setdefault(m.domain, [0.0, 0.0, 0.0])
        for j in range(3):
            row[j] = max(row[j], m.demand[j])
        pri[m.domain] = max(pri.get(m.domain, 0.0), m.priority)
    domains = sorted(acc)
    return domains, {d: (v[0], v[1], v[2]) for d, v in acc.items()}, pri


class State:
    def __init__(self, cells: Sequence[Cell], platforms: Dict[str, Platform],
                 graph: InterfaceGraph, missions: Sequence[Mission],
                 active: int, h: HStruct):
        self.cells = list(cells)
        self.platforms = platforms
        self.graph = graph
        self.missions = list(missions)
        self.active = active
        self.h = h
        self.time = 0.0
        self.org: Optional[Organization] = None
        self.plan_mask = 0
        self.resp = 0.0

    def rebuild_graph(self, lat_factor: float = 1.0) -> None:
        self.graph = InterfaceGraph(self.cells, lat_factor)

    def demand(self) -> Tuple[float, float, float]:
        from .scenario import aggregate_demand
        return aggregate_demand(self.missions)


def run_scenario(method, scenario, cells, platforms, h, seed: int = 0,
                 lat_factor: float = 1.0) -> RunRecord:
    """Run one method over one scenario.

    ``cells`` and ``platforms`` must already be scenario-specific copies.
    """

    import copy
    import time as _time

    t_start = _time.perf_counter()
    cells = [copy.deepcopy(c) for c in cells]
    platforms = {k: copy.copy(v) for k, v in platforms.items()}
    graph = InterfaceGraph(cells, lat_factor)
    active = (1 << len(cells)) - 1
    state = State(cells, platforms, graph, scenario.missions, active, h)
    method.bind(state)

    stages: List[Stage] = []
    plan = method.initial(state)
    state.org, state.plan_mask, state.resp = plan.org, plan.mask, 0.0

    completion, per_mission, dims = assess(plan.org, plan.mask & state.active,
                                           state.missions, state.graph,
                                           state.cells, 0.0)
    stages.append(Stage(0, 0.0, "initial", state.demand(), plan.mask.bit_count(),
                        completion, dims, 0.0, plan.compute_s, plan.n_eval, 0.0,
                        plan.org.report.valid if plan.org else False,
                        ",".join(plan.org.report.violations) if plan.org else "no_org",
                        plan.mask.bit_count() / max(1, state.active.bit_count()),
                        0.0, False, len(state.missions), per_mission))

    prev_org = plan.org
    prev_mask = plan.mask
    for k, ev in enumerate(scenario.events, start=1):
        from .scenario import apply_event
        state.time = ev.t
        if ev.kind == "comm":
            state.rebuild_graph(float(ev.payload.get("factor", 1.0)))
        state.missions, state.active = apply_event(
            ev, state.missions, state.platforms, state.cells, state.active)
        plan = method.respond(state, ev)
        resp = plan.response_time
        stage_completion, per_mission, dims = assess(
            plan.org, plan.mask & state.active, state.missions, state.graph,
            state.cells, resp)
        chg = structural_change(prev_org, plan.org) if plan.org else 1.0
        rel = relation_change(prev_org, plan.org) if plan.org else 1.0
        cost = self_edit_cost(prev_mask, plan.mask, rel)
        stages.append(Stage(
            k, ev.t, ev.label or ev.kind, state.demand(), plan.mask.bit_count(),
            stage_completion, dims, resp, plan.compute_s, plan.n_eval, chg,
            plan.org.report.valid if plan.org else False,
            ",".join(plan.org.report.violations) if plan.org else "no_org",
            plan.mask.bit_count() / max(1, state.active.bit_count()),
            cost, plan.executed, len(state.missions), per_mission))
        state.org, state.plan_mask, state.resp = plan.org, plan.mask, resp
        prev_org, prev_mask = plan.org, plan.mask

    wall = _time.perf_counter() - t_start
    wobj = getattr(method, "weights", None)
    w = wobj.as_tuple() if hasattr(wobj, "as_tuple") else (0.25, 0.10, 0.65)
    theta = getattr(method, "theta", 0.15)
    return RunRecord(method.name, scenario.sid, seed, stages, w, theta, wall)


def self_edit_cost(prev_mask: int, new_mask: int, relation_share: float,
                   l1: float = 0.6, l2: float = 0.4) -> float:
    """Reconfiguration cost: cell edits plus changed command relations."""

    n = max(1, prev_mask.bit_count() + new_mask.bit_count())
    cell_share = (prev_mask ^ new_mask).bit_count() / n
    return round(l1 * cell_share + l2 * relation_share, 6)
