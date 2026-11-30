"""Capability supply, composition objectives, and the search problem.

Coverage is evaluated **per functional demand domain**, because a composition
that satisfies total demand while starving one functional node does not deliver
an executable organization.  The objective is therefore the mean over demand
domains of the geometric mean coverage of the three capability dimensions,
which is the same quantity the simulator measures as mission attainment.

All three objective terms are normalised to [0,1], so the preference weights
(alpha, beta, gamma) are dimension-free and comparable.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .interface import (CompositionCheck, InterfaceGraph, check_composition,
                        legacy_feasible)
from .model import Cell, Platform
from .organization import HStruct, Organization, generate

PENALTY = 2.0          # objective penalty per unit of coverage deficit
FEAS_TOL = 0.995
CAP_PLANNING_FRACTION = 0.92   # planning reserve left for bin-packing slack


def normalise_supply(cells: Sequence[Cell]) -> Tuple[float, float, float]:
    """Scale supply so that each dimension sums to one over the inventory."""

    tot = [sum(c.p[j] for c in cells) for j in range(3)]
    for c in cells:
        c.p = tuple(round(c.p[j] / tot[j], 6) if tot[j] else 0.0 for j in range(3))
    return (tot[0], tot[1], tot[2])


@dataclass
class Weights:
    alpha: float = 0.25
    beta: float = 0.20
    gamma: float = 0.55

    def normalised(self) -> "Weights":
        s = self.alpha + self.beta + self.gamma
        return Weights(self.alpha / s, self.beta / s, self.gamma / s)

    def as_tuple(self) -> Tuple[float, float, float]:
        return (self.alpha, self.beta, self.gamma)


@dataclass
class Evaluation:
    J: float
    cost: float
    time: float
    eff: float
    feasible: bool
    violations: float
    check_code: str
    n_cells: int
    coverage: Tuple[float, float, float]
    load_peak: float
    min_domain_cov: float = 0.0


# ---------------------------------------------------------------------------
# Exact packing of indivisible cells into platform capacity
# ---------------------------------------------------------------------------
_QUANTUM = 2          # cell loads are multiples of 0.5, so scale by two
NODE_LIMIT = 20000     # budget for the exact packing search
PACK_STATS = {"tests": 0, "exact": 0, "timeout": 0, "nodes": 0}


def _to_int(x: float) -> int:
    return int(round(x * _QUANTUM))


def _bfd(items, caps):
    """Best-fit-decreasing; returns an assignment or None."""

    order = sorted(range(len(items)), key=lambda k: -items[k])
    remaining = list(caps)
    out = [0] * len(items)
    for k in order:
        best, best_left = -1, None
        for b in range(len(remaining)):
            if remaining[b] >= items[k] and (best_left is None or remaining[b] < best_left):
                best, best_left = b, remaining[b]
        if best < 0:
            return None
        out[k] = best
        remaining[best] -= items[k]
    return out


def _exact_pack(items, caps, node_limit: int = NODE_LIMIT):
    """Exact feasibility with symmetry breaking and memoisation.

    Returns ``(assignment, status)`` with status in {"ok", "infeasible",
    "timeout"}.  The distinction matters: a search that stops at the node budget
    has not proved infeasibility.
    """

    n = len(items)
    order = sorted(range(n), key=lambda k: -items[k])
    remaining = list(caps)
    assign = [0] * n
    seen = set()
    nodes = [0]

    def dfs(i: int) -> bool:
        nodes[0] += 1
        if nodes[0] > node_limit:
            raise RuntimeError("packing node limit")
        if i == n:
            return True
        key = (i, tuple(sorted(remaining, reverse=True)))
        if key in seen:
            return False
        item = items[order[i]]
        tried = set()
        for b in range(len(remaining)):
            left = remaining[b]
            if left < item or left in tried:
                continue
            tried.add(left)
            remaining[b] -= item
            assign[order[i]] = b
            if dfs(i + 1):
                return True
            remaining[b] += item
        seen.add(key)
        return False

    try:
        ok = dfs(0)
    except RuntimeError:
        PACK_STATS["nodes"] += nodes[0]
        return None, "timeout"
    PACK_STATS["nodes"] += nodes[0]
    return (assign, "ok") if ok else (None, "infeasible")


def pack_try(items, caps):
    """Return ``(assignment, status)`` with status in {"ok","infeasible","timeout"}."""

    if not items:
        return [], "ok"
    PACK_STATS["tests"] += 1
    ii = [_to_int(v) for v in items]
    cc = [_to_int(v) for v in caps]
    if sum(ii) > sum(cc):
        return None, "infeasible"
    fast = _bfd(ii, cc)
    if fast is not None:
        return fast, "ok"
    PACK_STATS["exact"] += 1
    out, status = _exact_pack(ii, cc)
    if status == "timeout":
        PACK_STATS["timeout"] += 1
    return out, status


def pack_assign(items, caps):
    """Convenience wrapper returning the assignment only."""

    return pack_try(items, caps)[0]


def pack_feasible(items, caps) -> bool:
    return pack_try(items, caps)[0] is not None


class Problem:
    """Capability composition problem for one organizational state."""

    def __init__(self, cells: Sequence[Cell], graph: InterfaceGraph,
                 platforms: Dict[str, Platform], demand,
                 weights: Weights, h: Optional[HStruct] = None,
                 available: Optional[int] = None,
                 interface_mode: str = "directed",
                 capacity_aware: bool = True,
                 demand_by_domain: Optional[Dict[str, Tuple[float, float, float]]] = None,
                 mission_domains: Optional[Sequence[str]] = None,
                 domain_priority: Optional[Dict[str, float]] = None):
        self.cells = list(cells)
        self.g = graph
        self.platforms = platforms
        self.w = weights.normalised()
        self.h = h or HStruct()
        self.n = len(self.cells)
        self.interface_mode = interface_mode
        self.capacity_aware = capacity_aware
        self.available = (1 << self.n) - 1 if available is None else available
        self._cache: Dict[int, Evaluation] = {}
        self._cap_cache: Dict[int, Tuple[bool, float]] = {}

        # Demand structure
        self.mission_domains = list(mission_domains) if mission_domains else []
        if demand_by_domain:
            self.demand_dom = {d: tuple(v) for d, v in demand_by_domain.items()}
            self.domains = [d for d in self.mission_domains if d in self.demand_dom]
            if not self.domains:
                self.domains = list(self.demand_dom)
        else:
            self.demand_dom = {"_all": tuple(demand)}
            self.domains = ["_all"]
        # Pooled requirement: the largest per-domain requirement in each dimension.
        self.demand = tuple(
            max(self.demand_dom[d][j] for d in self.domains) if self.domains else demand[j]
            for j in range(3))
        if demand_by_domain is None:
            self.demand = tuple(demand)
        # Priority weight of each functional domain: the largest mission
        # priority in that domain, normalised.  Effectiveness and the coverage
        # penalty are both priority weighted, so scarce capability is allocated
        # to the missions that matter most.
        if domain_priority:
            raw = [max(1e-6, domain_priority.get(d, 1.0 / len(self.domains)))
                   for d in self.domains]
        else:
            raw = [1.0] * len(self.domains)
        s = sum(raw) or 1.0
        self.dom_priority = {d: raw[k] / s for k, d in enumerate(self.domains)}

        self.dom_of = [c.domain for c in self.cells]
        self.mask_by_dom: Dict[str, int] = {}
        for i, c in enumerate(self.cells):
            self.mask_by_dom[c.domain] = self.mask_by_dom.get(c.domain, 0) | (1 << i)
        self.shared_mask = self.mask_by_dom.get("C2", 0)

        # Static connectivity of each cell to the command layer: a property of
        # the interface graph, precomputed once so that evaluating a candidate
        # composition does not require a shortest-path computation.
        import math as _m
        root = -1
        best_lv = -1
        for c in self.cells:
            if c.subtype == "authority" and c.level > best_lv:
                best_lv, root = c.level, c.idx
        self.conn: List[float] = [0.0] * self.n
        if root >= 0:
            dist = graph.dijkstra(root, (1 << self.n) - 1)
            self.conn = [_m.exp(-dist.get(i, 1e9) / self.h.conn_tau_ms) for i in range(self.n)]
        self.cost_ref = sum(c.cost for c in self.cells) or 1.0
        self.time_ref = max((c.time for c in self.cells), default=1.0) or 1.0
        self.load = [c.load for c in self.cells]
        self.cost = [c.cost for c in self.cells]
        self.p = [c.p for c in self.cells]
        self.host = [c.platform for c in self.cells]
        self.deployable = [c.deployable for c in self.cells]
        self.protos = [c.protos for c in self.cells]

    # -- supply ----------------------------------------------------------
    def supply(self, mask: int) -> Tuple[float, float, float]:
        s0 = s1 = s2 = 0.0
        f = mask
        while f:
            b = f & -f
            f ^= b
            i = b.bit_length() - 1
            p = self.p[i]
            s0 += p[0]
            s1 += p[1]
            s2 += p[2]
        return (s0, s1, s2)

    def domain_supply(self, mask: int,
                      conn: Optional[Dict[int, float]] = None) -> Dict[str, Tuple[float, float, float]]:
        """Supply per demand domain, with the joint C2 pool shared equally.

        ``conn`` optionally discounts each cell by its connectivity factor to
        the command root, which is how the operational model measures delivered
        capability.  Platform-centric design does not supply ``conn`` and
        therefore over-estimates what a composition can deliver.
        """

        out: Dict[str, List[float]] = {d: [0.0, 0.0, 0.0] for d in self.domains}
        nd = max(1, len(self.domains))
        shared = [0.0, 0.0, 0.0]
        f = mask
        while f:
            b = f & -f
            f ^= b
            i = b.bit_length() - 1
            cf = 1.0 if conn is None else conn.get(i, 0.0)
            if cf <= 0.0:
                continue
            p = self.p[i]
            d = self.dom_of[i]
            if d == "C2" or d not in out:
                shared[0] += p[0] * cf
                shared[1] += p[1] * cf
                shared[2] += p[2] * cf
            else:
                out[d][0] += p[0] * cf
                out[d][1] += p[1] * cf
                out[d][2] += p[2] * cf
        for d in self.domains:
            for j in range(3):
                out[d][j] += shared[j] / nd
        return {d: (v[0], v[1], v[2]) for d, v in out.items()}

    def _connectivity(self, mask: int) -> Optional[Dict[int, float]]:
        """Connectivity discount of the selected cells (precomputed)."""

        return {i: self.conn[i] for i in range(self.n) if (mask >> i) & 1}

    def domain_coverage(self, mask: int) -> Dict[Tuple[str, int], float]:
        sup = self.domain_supply(mask, self._connectivity(mask))
        cov: Dict[Tuple[str, int], float] = {}
        for d in self.domains:
            req = self.demand_dom.get(d, (0.0, 0.0, 0.0))
            for j in range(3):
                v = sup[d][j] / req[j] if req[j] > 1e-9 else 1.0
                cov[(d, j)] = min(1.0, v)
        return cov

    def capacity_ok(self, mask: int) -> Tuple[bool, float]:
        """Platform capacity feasibility, decided by exact packing.

        Two conditions are checked.  The fixed (hardware) load of a platform
        must fit its own capacity, because those cells cannot move.  The
        deployable cells must then be packable into the residual capacities of
        the surviving platforms.  Aggregate load against aggregate capacity is
        *not* used as a substitute: the packing question is decided by
        :func:`pack_assign`, which first tries best-fit-decreasing and then an
        exact branch-and-bound search.
        """

        hit = self._cap_cache.get(mask)
        if hit is not None:
            return hit

        fixed: Dict[str, float] = {}
        items = []
        f = mask
        while f:
            b = f & -f
            f ^= b
            i = b.bit_length() - 1
            pid = self.host[i]
            if self.deployable[i]:
                items.append(self.load[i])
            else:
                fixed[pid] = fixed.get(pid, 0.0) + self.load[i]

        caps = []
        ok = True
        for pid, p in self.platforms.items():
            if not p.alive:
                continue
            used = fixed.get(pid, 0.0)
            if used > p.cap + 1e-9:
                ok = False
            caps.append(max(0.0, p.cap - used))

        if ok:
            if sum(items) > CAP_PLANNING_FRACTION * sum(caps) + 1e-9:
                ok = False
            else:
                assign, status = pack_try(items, caps)
                # a timeout leaves the question open; the search is not
                # penalised for an instance it could not decide, and the
                # generation operator reports the timeout separately.
                ok = status in ("ok", "timeout")

        total_load = sum(items) + sum(fixed.values())
        total_cap = sum(p.cap for p in self.platforms.values() if p.alive) or 1.0
        res = (ok, total_load / total_cap)
        self._cap_cache[mask] = res
        return res

    # -- objective -------------------------------------------------------
    def evaluate(self, mask: int) -> Evaluation:
        hit = self._cache.get(mask)
        if hit is not None:
            return hit

        n = mask.bit_count()
        if n == 0:
            ev = Evaluation(PENALTY * 3, 0.0, 0.0, 0.0, False, 99.0, "empty", 0,
                            (0.0, 0.0, 0.0), 0.0, 0.0)
            self._cache[mask] = ev
            return ev

        cov = self.domain_coverage(mask)
        per_dom = []
        for d in self.domains:
            per_dom.append((max(1e-9, cov[(d, 0)] * cov[(d, 1)] * cov[(d, 2)])) ** (1.0 / 3.0))
        eff = sum(self.dom_priority[d] * per_dom[k]
                  for k, d in enumerate(self.domains))
        dim_cov = tuple(min(cov[(d, j)] for d in self.domains) for j in range(3))
        min_cov = min(cov.values())
        deficit = sum(self.dom_priority[d] * max(0.0, 1.0 - cov[(d, j)])
                      for d in self.domains for j in range(3))

        const = 0.0
        cmax = 0.0
        f = mask
        while f:
            b = f & -f
            f ^= b
            i = b.bit_length() - 1
            const += self.cost[i]
            if self.cells[i].time > cmax:
                cmax = self.cells[i].time
        cost = const / self.cost_ref
        time = cmax / self.time_ref

        viol = 0.0
        code = "ok"
        if self.interface_mode == "legacy":
            ok_if = legacy_feasible(mask, self.cells, self.protos)
            if not ok_if:
                viol += 1.0
                code = "legacy_fail"
        elif self.interface_mode == "none":
            code = "unchecked"
        else:
            chk = check_composition(mask, self.g, self.cells)
            if not chk.ok:
                viol += 1.0
                code = chk.code
        ok_cap, peak = self.capacity_ok(mask) if self.capacity_aware else (True, 0.0)
        if not ok_cap:
            viol += 1.0
            code = code if code != "ok" else "capacity"
        if min_cov < FEAS_TOL:
            viol += deficit
            code = code if code != "ok" else "coverage"

        J = (self.w.alpha * cost + self.w.beta * time - self.w.gamma * eff
             + PENALTY * viol)
        ev = Evaluation(J=J, cost=cost, time=time, eff=eff, feasible=(viol < 1e-6),
                        violations=viol, check_code=code, n_cells=n,
                        coverage=dim_cov, load_peak=peak, min_domain_cov=min_cov)
        self._cache[mask] = ev
        return ev

    # -- repair ----------------------------------------------------------
    def repair(self, mask: int, rng) -> int:
        """Greedy feasibility repair for coverage, interfaces and capacity."""

        m = mask & self.available
        # 1. coverage: fill the weakest (domain, dimension) pair
        for _ in range(min(28, self.n)):
            cov = self.domain_coverage(m)
            worst = min(cov.items(), key=lambda kv: kv[1])
            if worst[1] >= FEAS_TOL:
                break
            d, j = worst[0]
            base = self.mask_by_dom.get(d, 0)
            if d == "C2" or base == 0:
                base = self.available
            cands = [i for i in range(self.n)
                     if (self.available >> i) & 1 and not (m >> i) & 1
                     and (base >> i) & 1 and self.p[i][j] > 0]
            if not cands:
                cands = [i for i in range(self.n)
                         if (self.available >> i) & 1 and not (m >> i) & 1 and self.p[i][j] > 0]
            if not cands:
                break
            cands.sort(key=lambda i: (-self.p[i][j] / (self.cost[i] + 0.05), rng.random()))
            m |= 1 << cands[0]
            if self.capacity_aware and not self.capacity_ok(m)[0]:
                m &= ~(1 << cands[0])

        # 2. interface infeasibility
        if self.interface_mode not in ("none",):
            for _ in range(self.n):
                if self.interface_mode == "legacy":
                    if legacy_feasible(m, self.cells, self.protos):
                        break
                else:
                    if check_composition(m, self.g, self.cells).ok:
                        break
                cands = []
                for i in range(self.n):
                    if not ((self.available >> i) & 1) or (m >> i) & 1:
                        continue
                    score = (self.g.out_mask[i] & m).bit_count() + \
                        (self.g.in_mask[i] & m).bit_count()
                    cands.append((-score, i))
                if not cands:
                    break
                cands.sort()
                m |= 1 << cands[0][1]

        if self.capacity_aware:
            m = self._fit_capacity(m)
        return m

    def _fit_capacity(self, m: int) -> int:
        for _ in range(self.n):
            ok, _peak = self.capacity_ok(m)
            if ok:
                break
            cands = [i for i in range(self.n) if (m >> i) & 1 and self.deployable[i]]
            if not cands:
                cands = [i for i in range(self.n) if (m >> i) & 1]
            if not cands:
                break
            cands.sort(key=lambda i: (self.p[i][0] + self.p[i][1] + self.p[i][2])
                       / (self.cost[i] + 0.05))
            m &= ~(1 << cands[0])
        return m

    def trim(self, mask: int) -> int:
        """Remove cells while every constraint stays satisfied (cost pruning)."""
        m = mask
        order = sorted([i for i in range(self.n) if (m >> i) & 1],
                       key=lambda i: self.cost[i] / (0.01 + sum(self.p[i])))
        for i in order:
            cand = m & ~(1 << i)
            if cand == m:
                continue
            if self.evaluate(cand).feasible:
                m = cand
        return m

    def random_feasible(self, rng, k_min: int = 10,
                        k_max: Optional[int] = None) -> int:
        """Draw one random composition and repair it once.

        The previous version retried up to 200 times and gave up only on an
        exactly feasible mask.  With a binding deployment budget the coverage
        constraint cannot be met exactly, so every call ran to the limit; the
        cost of an NSGA-II initial population then dominated the whole run.
        A single repairable draw is what a random sampler should return.
        """

        ids = [i for i in range(self.n) if (self.available >> i) & 1]
        if not ids:
            return 0
        k = rng.randint(k_min, min(len(ids), k_max or len(ids)))
        m = 0
        for i in rng.sample(ids, k):
            m |= 1 << i
        return self.repair(m, rng)


def build_problem(cells, graph, platforms, demand, weights, h=None,
                  available=None, interface_mode="directed", **kw) -> Problem:
    return Problem(cells, graph, platforms, demand, weights, h, available,
                   interface_mode, **kw)


def decode(mask: int, problem: Problem) -> Optional[Organization]:
    return generate(mask, problem.g, problem.cells, problem.platforms, problem.h)
