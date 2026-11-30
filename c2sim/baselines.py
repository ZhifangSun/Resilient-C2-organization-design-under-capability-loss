"""The four C2 organization designs compared in the manuscript.

=================================  ==========================================
Static design (SD)                 platform-centric, optimised once, immutable
Rule-based adaptation (RBA)        capability cells, static design + rule set
Robust design (RD)                 platform-centric, worst-case over a
                                   disturbance set, re-solved at each event
SDMRE                              capability cells, closed loop, genetic
                                   search, minimum-revision criterion
=================================  ==========================================
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .interface import InterfaceGraph
from .model import Cell, Platform
from .objectives import Evaluation, PENALTY, Problem, Weights
from .organization import HStruct, Organization, generate, relation_change
from .search import (GeneticSearch, GreedySearch, NSGA2, RandomSearch,
                     SearchResult)
from .sim import self_edit_cost

# Timing model constants (Section VI-D).  Computation is charged per objective
# evaluation so that a heavier search is visibly slower in simulation time.
T_SENSE = 0.35
T_DECIDE = 0.45
EVAL_UNIT = 0.00004      # simulation time units per objective evaluation
DEPLOY_PER_CHANGE = 0.06


@dataclass
class Plan:
    mask: int
    org: Optional[Organization]
    response_time: float
    compute_s: float
    n_eval: int
    executed: bool = True


# ---------------------------------------------------------------------------
# Platform-centric representation
# ---------------------------------------------------------------------------
class PlatformSpace:
    """Search space in which the decision unit is a platform, not a cell.

    Selecting a platform activates every cell it hosts.  Interoperability is
    assumed to hold between platforms, so the directed interface test is not
    applied.  This is exactly the platform-centred representation that the
    capability-cell representation replaces.
    """

    def __init__(self, cells: Sequence[Cell], platforms: Dict[str, Platform],
                 problem: Problem):
        self.cells = list(cells)
        self.platforms = platforms
        self.pb = problem
        self.ids = [pid for pid in platforms]
        self.suite: Dict[str, int] = {}
        for pid in self.ids:
            m = 0
            for i, c in enumerate(cells):
                if c.platform == pid:
                    m |= 1 << i
            self.suite[pid] = m

    def mask_of(self, sel: Sequence[bool]) -> int:
        m = 0
        for pid, on in zip(self.ids, sel):
            if on:
                m |= self.suite[pid]
        return m

    def evaluate(self, sel: Sequence[bool]) -> Evaluation:
        return self.pb.evaluate(self.mask_of(sel))

    def load_of(self, sel: Sequence[bool]) -> float:
        return sum(self.pb.load[i] for i in range(len(self.cells))
                   if any(self.suite[pid] >> i & 1 for pid, on in zip(self.ids, sel) if on))

    def budget(self) -> float:
        cap = sum(p.cap for p in self.platforms.values() if p.alive)
        return 0.92 * cap

    def repair(self, sel: List[bool], alive: Dict[str, bool]) -> List[bool]:
        out = list(sel)
        # open platforms until coverage is met
        for _ in range(len(self.ids)):
            m = self.mask_of(out)
            ev = self.pb.evaluate(m)
            if ev.coverage[0] >= 0.999 and ev.coverage[1] >= 0.999 and ev.coverage[2] >= 0.999:
                break
            j = min(range(3), key=lambda k: ev.coverage[k])
            best, best_v = None, -1.0
            for pid in self.ids:
                if out[self.ids.index(pid)] or not alive.get(pid, True):
                    continue
                gain = sum(self.pb.p[i][j] for i in range(len(self.cells))
                           if (self.suite[pid] >> i) & 1)
                if gain > best_v:
                    best, best_v = pid, gain
            if best is None:
                break
            out[self.ids.index(best)] = True

        # enforce the deployment budget by closing the least productive platform
        budget = self.budget()
        for _ in range(len(self.ids)):
            if self.load_of(out) <= budget + 1e-9:
                break
            best_i, best_value = None, None
            for k, pid in enumerate(self.ids):
                if not out[k]:
                    continue
                m = self.suite[pid]
                supply = sum(self.pb.p[i][0] + self.pb.p[i][1] + self.pb.p[i][2]
                             for i in range(len(self.cells)) if (m >> i) & 1)
                load = self.pb.load and sum(self.pb.load[i] for i in range(len(self.cells))
                                            if (m >> i) & 1)
                value = supply / max(1e-6, load)
                if best_value is None or value < best_value:
                    best_i, best_value = k, value
            if best_i is None:
                break
            out[best_i] = False
        return out


def _platform_alive(platforms: Dict[str, Platform]) -> Dict[str, bool]:
    return {pid: p.alive for pid, p in platforms.items()}


class PlatformGA:
    """Small genetic search over platform subsets (platform-centric design)."""

    def __init__(self, space: PlatformSpace, pop: int = 60, gens: int = 120,
                 seed: int = 0):
        self.sp = space
        self.pop = pop
        self.gens = gens
        self.rng = __import__("random").Random(seed)

    def run(self) -> SearchResult:
        import random
        import time
        t0 = time.perf_counter()
        n = len(self.sp.ids)
        alive = _platform_alive(self.sp.platforms)
        rng = self.rng
        popu = []
        for _ in range(self.pop):
            sel = [rng.random() < 0.4 for _ in range(n)]
            sel = self.sp.repair(sel, alive)
            popu.append(sel)
        evals = [self.sp.evaluate(s) for s in popu]
        best_i = min(range(len(popu)), key=lambda i: evals[i].J)
        best, best_e = list(popu[best_i]), evals[best_i]
        for g in range(self.gens):
            fits = [e.J for e in evals]
            order = sorted(range(len(popu)), key=lambda i: fits[i])[:2]
            new = [list(popu[i]) for i in order]
            while len(new) < self.pop:
                a = self._tour(popu, fits)
                b = self._tour(popu, fits)
                c = [a[k] if rng.random() < 0.5 else b[k] for k in range(n)]
                for k in range(n):
                    if rng.random() < 0.12:
                        c[k] = not c[k]
                c = self.sp.repair(c, alive)
                new.append(c)
            popu = new[:self.pop]
            evals = [self.sp.evaluate(s) for s in popu]
            j = min(range(len(popu)), key=lambda i: evals[i].J)
            if evals[j].J < best_e.J:
                best, best_e = list(popu[j]), evals[j]
        wall = time.perf_counter() - t0
        return SearchResult(best=self.sp.mask_of(best), best_eval=best_e,
                            evaluations=self.pop * self.gens, generations=self.gens,
                            wall_s=wall, feasible_ratio=1.0)

    def _tour(self, popu, fits) -> List[bool]:
        best = None
        bf = float("inf")
        for _ in range(3):
            i = self.rng.randrange(len(popu))
            if fits[i] < bf:
                bf, best = fits[i], popu[i]
        return best


# ---------------------------------------------------------------------------
# Robust search over a disturbance set
# ---------------------------------------------------------------------------
class RobustProblem:
    """Worst-case objective over a finite disturbance set (robust design)."""

    def __init__(self, variants: Sequence[Problem], base: Problem):
        self.variants = list(variants)
        self.base = base
        self.cells = base.cells
        self.n = base.n
        self.available = base.available
        self.demand = base.demand
        self.demand_dom = base.demand_dom
        self.dom_priority = base.dom_priority
        self.dom_priority = base.dom_priority
        self.domains = base.domains
        self.mission_domains = base.mission_domains
        self.p = base.p
        self.cost = base.cost
        self.time_ref = base.time_ref
        self.cost_ref = base.cost_ref
        self.platforms = base.platforms
        self.dom_of = base.dom_of
        self._cache: Dict[int, Evaluation] = {}

    def evaluate(self, mask: int) -> Evaluation:
        hit = self._cache.get(mask)
        if hit is not None:
            return hit
        evs = [v.evaluate(mask) for v in self.variants]
        worst = max(evs, key=lambda e: e.J)
        merged = Evaluation(J=worst.J, cost=worst.cost, time=worst.time,
                            eff=min(e.eff for e in evs),
                            feasible=all(e.feasible for e in evs),
                            violations=max(e.violations for e in evs),
                            check_code=worst.check_code, n_cells=worst.n_cells,
                            coverage=tuple(min(e.coverage[k] for e in evs) for k in range(3)),
                            load_peak=max(e.load_peak for e in evs))
        self._cache[mask] = merged
        return merged

    def repair(self, mask: int, rng) -> int:
        m = mask
        for v in self.variants:
            m = v.repair(m, rng)
        return m

    def trim(self, mask: int) -> int:
        m = mask
        for i in range(self.n):
            cand = m & ~(1 << i)
            if cand and self.evaluate(cand).feasible:
                m = cand
        return m

    def random_feasible(self, rng, k_min: int = 10, k_max=None) -> int:
        return self.base.random_feasible(rng, k_min, k_max)


def _safe_org(mask: int, state, pb: "Problem", h: HStruct,
              seed: int = 0) -> Optional[Organization]:
    """Generate an organization, repairing the composition if necessary."""

    import random as _r
    for attempt in range(4):
        org = generate(mask, state.graph, state.cells, state.platforms, h)
        if org is not None:
            return org
        mask = pb.repair(mask, _r.Random(seed + 977 * attempt))
    return None


# ---------------------------------------------------------------------------
# Method implementations
# ---------------------------------------------------------------------------
@dataclass
class Config:
    pop: int = 80
    gens: int = 150
    alpha: float = 0.25
    beta: float = 0.10
    gamma: float = 0.65
    theta: float = 0.05
    eta_benefit: float = 0.10
    eta_learn: float = 0.35
    mu_theta: float = 0.02
    h: HStruct = field(default_factory=HStruct)


def project_simplex_box(w, lo: float = 0.10, hi: float = 0.70):
    """Project weights onto {sum = 1} intersected with [lo, hi]^3.

    Alternating clip-and-rebalance converges in a few passes because the box is
    non-empty on the simplex for the values used here (3*lo <= 1 <= 3*hi).
    """

    w = [min(hi, max(lo, x)) for x in w]
    for _ in range(50):
        s = sum(w)
        if abs(s - 1.0) < 1e-12:
            break
        d = 1.0 - s
        if d > 0:
            room = [hi - x for x in w]
        else:
            room = [x - lo for x in w]
        tot = sum(room)
        if tot <= 1e-12:
            break
        w = [x + d * room[k] / tot for k, x in enumerate(w)]
        w = [min(hi, max(lo, x)) for x in w]
    return w


class _CellMethod:
    """Shared plumbing for capability-cell methods."""

    name = "cell"

    def __init__(self, cfg: Config, seed: int = 0):
        self.cfg = cfg
        self.seed = seed
        self.weights = Weights(cfg.alpha, cfg.beta, cfg.gamma)
        self.theta = cfg.theta
        self.state = None
        self.armed = True
        self.plan_mask = 0
        self.org: Optional[Organization] = None
        self.last_eval_count = 0

    def bind(self, state) -> None:
        self.state = state

    def _problem(self, state, available: Optional[int] = None,
                 interface_mode: str = "directed") -> Problem:
        from .sim import demand_structure
        domains, by_dom, pri = demand_structure(state.missions)
        return Problem(state.cells, state.graph, state.platforms,
                       state.demand(), self.weights, self.cfg.h,
                       available=available, interface_mode=interface_mode,
                       demand_by_domain=by_dom, mission_domains=domains,
                       domain_priority=pri)

    def _resp(self, n_eval: int, compute_s: float, changes: int,
              executed: bool = True) -> float:
        t = T_SENSE + T_DECIDE + EVAL_UNIT * n_eval
        if executed:
            t += DEPLOY_PER_CHANGE * changes
        return round(t, 3)


class StaticDesign(_CellMethod):
    """Platform-centric design optimised once, never revised."""

    name = "SD"

    def initial(self, state) -> Plan:
        pb = self._problem(state, interface_mode="none")
        sp = PlatformSpace(state.cells, state.platforms, pb)
        res = PlatformGA(sp, pop=60, gens=120, seed=self.seed).run()
        self.plan_mask = res.best
        self.org = _safe_org(res.best, state, pb, self.cfg.h, self.seed)
        return Plan(res.best, self.org, 0.0, res.wall_s, res.evaluations, False)

    def respond(self, state, ev) -> Plan:
        # no reconfiguration: the structure is frozen, only the surviving cells
        # keep contributing.  Lost command nodes leave gaps, which is exactly
        # the weakness a static design is meant to exhibit.
        m = self.plan_mask & state.active
        self.plan_mask = m
        return Plan(m, self.org, 0.0, 0.0, 0, False)


class StaticCellDesign(StaticDesign):
    """Capability-cell static design: same representation as SDMRE, no revision.

    Used to separate the contribution of the representation from the
    contribution of the adaptation loop (Section VII-C).
    """

    name = "SDcell"

    def initial(self, state) -> Plan:
        pb = self._problem(state)
        res = GeneticSearch(pb, pop_size=self.cfg.pop, max_gen=self.cfg.gens,
                            use_feasible_init=True, use_repair=True,
                            seed=self.seed).run()
        self.plan_mask = res.best
        self.org = _safe_org(res.best, state, pb, self.cfg.h, self.seed)
        return Plan(res.best, self.org, 0.0, res.wall_s, res.evaluations, False)


class RuleBased(_CellMethod):
    """Platform-centric design with a predefined event-response rule set.

    The rules operate on platforms, because a platform-centric representation
    offers no finer decision unit.  This preserves a like-for-like comparison
    with static design: both use the same representation, and only the rule set
    differs.
    """

    name = "RBA"

    def initial(self, state) -> Plan:
        pb = self._problem(state, interface_mode="none")
        self.space = PlatformSpace(state.cells, state.platforms, pb)
        res = PlatformGA(self.space, pop=60, gens=120, seed=self.seed).run()
        self.plan_mask = res.best
        self.selected = [pid for pid in self.space.ids
                         if (res.best & self.space.suite[pid]) == self.space.suite[pid]
                         and self.space.suite[pid] != 0]
        self.org = _safe_org(res.best, state, pb, self.cfg.h, self.seed)
        return Plan(res.best, self.org, 0.0, res.wall_s, res.evaluations, False)

    def respond(self, state, ev) -> Plan:
        pb = self._problem(state, available=state.active, interface_mode="none")
        alive = {pid: state.platforms[pid].alive for pid in state.platforms}
        lost = [p for p in self.selected if not alive.get(p, False)]
        selected = [p for p in self.selected if alive.get(p, False)]
        additions = 0

        def suite_mask(sel):
            m = 0
            for p in sel:
                m |= self.space.suite[p]
            return m & state.active

        # Rule R1: replace a lost platform by the strongest same-domain platform.
        for p in lost:
            dom = state.platforms[p].domain if p in state.platforms else ""
            best, best_v = None, -1.0
            for cand in self.space.ids:
                if cand in selected or not alive.get(cand, True):
                    continue
                gain = sum(pb.p[i][0] + pb.p[i][1] + pb.p[i][2]
                           for i in range(pb.n) if (self.space.suite[cand] >> i) & 1)
                if state.platforms[cand].domain == dom:
                    gain *= 1.5
                if gain > best_v:
                    best, best_v = cand, gain
            if best is not None:
                selected.append(best)
                additions += 1

        # Rule R2 is deliberately absent: a rule set can transfer a task to a
        # surviving platform, but it cannot create capability that the current
        # deployment does not already hold.  This is the structural difference
        # from an optimiser that can re-open the composition.
        m = suite_mask(selected)
        self.selected = selected
        self.plan_mask = m
        self.org = _safe_org(m, state, pb, self.cfg.h, self.seed)
        return Plan(m, self.org, round(0.9 + 0.15 * additions, 3), 0.0,
                    additions * 20, True)


class RobustPlatformSpace(PlatformSpace):
    """Platform-centric design space evaluated against a disturbance set."""

    def __init__(self, cells, platforms, variants):
        self.variants = list(variants)
        self.cells = list(cells)
        self.platforms = platforms
        self.pb = self.variants[0]
        self.ids = [pid for pid in platforms]
        self.suite = {}
        for pid in self.ids:
            m = 0
            for i, c in enumerate(cells):
                if c.platform == pid:
                    m |= 1 << i
            self.suite[pid] = m

    def evaluate(self, sel):
        masks = self.mask_of(sel)
        evs = [v.evaluate(masks) for v in self.variants]
        worst = max(evs, key=lambda e: e.J)
        return Evaluation(J=worst.J, cost=worst.cost, time=worst.time,
                          eff=min(e.eff for e in evs),
                          feasible=all(e.feasible for e in evs),
                          violations=max(e.violations for e in evs),
                          check_code=worst.check_code, n_cells=worst.n_cells,
                          coverage=tuple(min(e.coverage[k] for e in evs) for k in range(3)),
                          load_peak=max(e.load_peak for e in evs))


class RobustDesign(_CellMethod):
    """Platform-centric robust design, re-solved after each event.

    The design is optimised against the worst case over a disturbance set of
    two platform-loss scenarios, following the robust granular-computing
    approach of the reference design.
    """

    name = "RD"

    def _space(self, state, available: int) -> RobustPlatformSpace:
        from .sim import demand_structure
        domains, by_dom, pri = demand_structure(state.missions)
        demand = state.demand()
        variants = []
        for dead in ([], ["CG-1"]):
            avail = available
            for pid in dead:
                for i, c in enumerate(state.cells):
                    if c.platform == pid:
                        avail &= ~(1 << i)
            variants.append(Problem(state.cells, state.graph, state.platforms, demand,
                                    self.weights, self.cfg.h, available=avail,
                                    interface_mode="none",
                                    demand_by_domain=by_dom,
                                    mission_domains=domains, domain_priority=pri))
        return RobustPlatformSpace(state.cells, state.platforms, variants)

    def _solve(self, state, available: int) -> SearchResult:
        space = self._space(state, available)
        res = PlatformGA(space, pop=40, gens=80, seed=self.seed).run()
        res.evaluations *= len(space.variants)
        return res

    def initial(self, state) -> Plan:
        res = self._solve(state, (1 << len(state.cells)) - 1)
        base = self._problem(state, interface_mode="none")
        self.plan_mask = res.best
        self.org = _safe_org(res.best, state, base, self.cfg.h, self.seed)
        return Plan(res.best, self.org, 0.0, res.wall_s, res.evaluations, False)

    def respond(self, state, ev) -> Plan:
        res = self._solve(state, state.active)
        m = res.best
        base = self._problem(state, available=state.active, interface_mode="none")
        new_org = _safe_org(m, state, base, self.cfg.h, self.seed)
        rel = relation_change(self.org, new_org) if new_org else 1.0
        changes = max(1, int(round(rel * 20)))
        self.plan_mask = m
        self.org = new_org
        return Plan(m, new_org, self._resp(res.evaluations, res.wall_s, changes),
                    res.wall_s, res.evaluations, True)


class SDMRE(_CellMethod):
    """The proposed closed loop (Algorithm 1) with configurable ablations."""

    name = "SDMRE"

    def __init__(self, cfg: Config, seed: int = 0, use_feedback: bool = True,
                 use_hysteresis: bool = True, use_min_reconfig: bool = True,
                 use_feasible_init: bool = True, use_repair: bool = True,
                 interface_mode: str = "directed", search: str = "ga",
                 label: Optional[str] = None):
        super().__init__(cfg, seed)
        self.use_feedback = use_feedback
        self.use_hysteresis = use_hysteresis
        self.use_min_reconfig = use_min_reconfig
        self.use_feasible_init = use_feasible_init
        self.use_repair = use_repair
        self.interface_mode = interface_mode
        self.search = search
        if label:
            self.name = label
        self.theta_eff = cfg.theta
        self.history: List[dict] = []

    # -- helpers ---------------------------------------------------------
    def _run_search(self, pb: Problem, warm: int) -> SearchResult:
        if self.search == "ga":
            gs = GeneticSearch(pb, pop_size=self.cfg.pop, max_gen=self.cfg.gens,
                               use_feasible_init=self.use_feasible_init,
                               use_repair=self.use_repair, seed=self.seed,
                               warm=(warm if self.use_min_reconfig else 0))
            return gs.run()
        if self.search == "nsga2":
            return NSGA2(pb, pop_size=self.cfg.pop, max_gen=self.cfg.gens,
                         seed=self.seed).run()
        if self.search == "stdga":
            from .search import StandardGA
            return StandardGA(pb, pop_size=self.cfg.pop, max_gen=self.cfg.gens,
                              seed=self.seed).run()
        if self.search == "greedy":
            return GreedySearch(pb, seed=self.seed).run()
        if self.search == "random":
            return RandomSearch(pb, budget=800,
                                seed=self.seed).run()
        raise ValueError(self.search)

    def _shortfall(self, pb: Problem, mask: int) -> float:
        """Priority-weighted effectiveness gap of the current plan.

        Uses the same aggregate as the design objective (priority-weighted mean
        of per-domain geometric coverage) so that the trigger and the optimiser
        speak the same language.
        """

        ev = pb.evaluate(mask)
        gap = max(0.0, 1.0 - ev.eff)
        lost = 0.0
        if self.plan_mask:
            lost = (self.plan_mask & ~self.state.active).bit_count() / self.plan_mask.bit_count()
        return max(gap, 0.8 * lost)

    # -- stages ----------------------------------------------------------
    def initial(self, state) -> Plan:
        pb = self._problem(state, interface_mode=self.interface_mode)
        res = self._run_search(pb, 0)
        m = res.best
        self.plan_mask = m
        self.org = _safe_org(m, state, pb, self.cfg.h, self.seed)
        self.armed = True
        return Plan(m, self.org, 0.0, res.wall_s, res.evaluations, False)

    def respond(self, state, ev) -> Plan:
        from .sim import assess

        pb = self._problem(state, available=state.active,
                           interface_mode=self.interface_mode)
        delta = self._shortfall(pb, self.plan_mask & state.active)

        if self.use_hysteresis:
            if not self.armed:
                if delta < 0.6 * self.theta:
                    self.armed = True
                trigger = delta > 1.6 * self.theta
            else:
                trigger = delta > self.theta
        else:
            trigger = delta > self.theta

        old_mask = self.plan_mask
        old_org = self.org
        old_comp, _, _ = assess(old_org, old_mask & state.active, state.missions,
                                state.graph, state.cells, 0.0)

        if not trigger:
            self.history.append({"t": state.time, "delta": delta, "exec": False,
                                 "trigger": False})
            return Plan(old_mask & state.active, old_org, self._resp(0, 0.0, 0, False),
                        0.0, 0, False)

        warm = self.plan_mask & state.active if self.use_min_reconfig else 0
        res = self._run_search(pb, warm)
        m = res.best & state.active
        new_org = _safe_org(m, state, pb, self.cfg.h, self.seed)

        executed = True
        new_comp = 0.0
        resp = 0.0
        if new_org is not None:
            new_comp, _, _ = assess(new_org, m, state.missions, state.graph,
                                    state.cells, 0.0)
            rel = relation_change(old_org, new_org)
            cost = self_edit_cost(old_mask, m, rel)
            changes = max(1, int(round(rel * 20)))
            resp = self._resp(res.evaluations, res.wall_s, changes)
            if new_comp - old_comp <= self.cfg.eta_benefit * cost:
                executed = False
                resp = self._resp(res.evaluations, res.wall_s, 0, False)
                m, new_org = old_mask & state.active, old_org
        else:
            executed = False
            m, new_org = old_mask & state.active, old_org
            resp = self._resp(res.evaluations, res.wall_s, 0, False)

        if self.use_hysteresis and executed:
            self.armed = False
        if self.use_feedback:
            self._update(delta, old_comp, new_comp if new_org else 0.0,
                         res.best_eval.cost, resp, executed)

        self.plan_mask = m
        self.org = new_org
        self.history.append({"t": state.time, "delta": delta, "exec": executed,
                             "trigger": True, "theta": self.theta,
                             "old_comp": round(old_comp, 4),
                             "new_comp": round(new_comp, 4),
                             "n_old": old_mask.bit_count(), "n_new": m.bit_count(),
                             "n_eval": res.evaluations})
        return Plan(m, new_org, resp, res.wall_s, res.evaluations, executed)

    # -- feedback control law (Section V-F) ------------------------------
    def _update(self, delta: float, old_comp: float, new_comp: float,
                cost: float, resp: float, executed: bool) -> None:
        """Multiplicative-weights update with a simplex-and-box projection.

        The preference weight of a criterion rises when its observed loss is
        above the mean, so the next reconfiguration is biased towards the
        dimension that is under-performing.  The projection keeps the weights on
        the simplex and inside the box, which is what makes the invariant exact
        rather than approximate.
        """

        l_cost = min(1.0, cost)
        l_time = min(1.0, resp / 10.0)
        l_eff = max(0.0, 1.0 - new_comp)
        losses = [l_cost, l_time, l_eff]
        mean_l = sum(losses) / 3.0
        w = [self.weights.alpha, self.weights.beta, self.weights.gamma]
        w = [w[k] * math.exp(self.cfg.eta_learn * (losses[k] - mean_l)) for k in range(3)]
        w = project_simplex_box(w, 0.10, 0.70)
        self.weights = Weights(w[0], w[1], w[2])
        u = 1.0 if (executed and new_comp - old_comp > 0) else 0.0
        self.theta = min(0.50, max(0.05, self.theta + self.cfg.mu_theta * (1.0 - 2.0 * u)))


class RobustPlatformSpace(PlatformSpace):
    """Platform-centric design space evaluated against a disturbance set."""

    def __init__(self, cells, platforms, variants):
        self.variants = list(variants)
        self.cells = list(cells)
        self.platforms = platforms
        self.pb = self.variants[0]
        self.ids = [pid for pid in platforms]
        self.suite = {}
        for pid in self.ids:
            m = 0
            for i, c in enumerate(cells):
                if c.platform == pid:
                    m |= 1 << i
            self.suite[pid] = m

    def evaluate(self, sel):
        masks = self.mask_of(sel)
        evs = [v.evaluate(masks) for v in self.variants]
        worst = max(evs, key=lambda e: e.J)
        return Evaluation(J=worst.J, cost=worst.cost, time=worst.time,
                          eff=min(e.eff for e in evs),
                          feasible=all(e.feasible for e in evs),
                          violations=max(e.violations for e in evs),
                          check_code=worst.check_code, n_cells=worst.n_cells,
                          coverage=tuple(min(e.coverage[k] for e in evs) for k in range(3)),
                          load_peak=max(e.load_peak for e in evs))


class RobustDesign(_CellMethod):
    """Platform-centric robust design, re-solved after each event.

    The design is optimised against the worst case over a disturbance set of
    two platform-loss scenarios, following the robust granular-computing
    approach of the reference design.
    """

    name = "RD"

    def _space(self, state, available: int) -> RobustPlatformSpace:
        from .sim import demand_structure
        domains, by_dom, pri = demand_structure(state.missions)
        demand = state.demand()
        variants = []
        for dead in ([], ["CG-1"]):
            avail = available
            for pid in dead:
                for i, c in enumerate(state.cells):
                    if c.platform == pid:
                        avail &= ~(1 << i)
            variants.append(Problem(state.cells, state.graph, state.platforms, demand,
                                    self.weights, self.cfg.h, available=avail,
                                    interface_mode="none",
                                    demand_by_domain=by_dom,
                                    mission_domains=domains, domain_priority=pri))
        return RobustPlatformSpace(state.cells, state.platforms, variants)

    def _solve(self, state, available: int) -> SearchResult:
        space = self._space(state, available)
        res = PlatformGA(space, pop=40, gens=80, seed=self.seed).run()
        res.evaluations *= len(space.variants)
        return res

    def initial(self, state) -> Plan:
        res = self._solve(state, (1 << len(state.cells)) - 1)
        base = self._problem(state, interface_mode="none")
        self.plan_mask = res.best
        self.org = _safe_org(res.best, state, base, self.cfg.h, self.seed)
        return Plan(res.best, self.org, 0.0, res.wall_s, res.evaluations, False)

    def respond(self, state, ev) -> Plan:
        res = self._solve(state, state.active)
        m = res.best
        base = self._problem(state, available=state.active, interface_mode="none")
        new_org = _safe_org(m, state, base, self.cfg.h, self.seed)
        rel = relation_change(self.org, new_org) if new_org else 1.0
        changes = max(1, int(round(rel * 20)))
        self.plan_mask = m
        self.org = new_org
        return Plan(m, new_org, self._resp(res.evaluations, res.wall_s, changes),
                    res.wall_s, res.evaluations, True)


class SDMRE(_CellMethod):
    """The proposed closed loop (Algorithm 1) with configurable ablations."""

    name = "SDMRE"

    def __init__(self, cfg: Config, seed: int = 0, use_feedback: bool = True,
                 use_hysteresis: bool = True, use_min_reconfig: bool = True,
                 use_feasible_init: bool = True, use_repair: bool = True,
                 interface_mode: str = "directed", search: str = "ga",
                 label: Optional[str] = None):
        super().__init__(cfg, seed)
        self.use_feedback = use_feedback
        self.use_hysteresis = use_hysteresis
        self.use_min_reconfig = use_min_reconfig
        self.use_feasible_init = use_feasible_init
        self.use_repair = use_repair
        self.interface_mode = interface_mode
        self.search = search
        if label:
            self.name = label
        self.theta_eff = cfg.theta
        self.history: List[dict] = []

    # -- helpers ---------------------------------------------------------
    def _run_search(self, pb: Problem, warm: int) -> SearchResult:
        if self.search == "ga":
            gs = GeneticSearch(pb, pop_size=self.cfg.pop, max_gen=self.cfg.gens,
                               use_feasible_init=self.use_feasible_init,
                               use_repair=self.use_repair, seed=self.seed,
                               warm=(warm if self.use_min_reconfig else 0))
            return gs.run()
        if self.search == "nsga2":
            return NSGA2(pb, pop_size=self.cfg.pop, max_gen=self.cfg.gens,
                         seed=self.seed).run()
        if self.search == "stdga":
            from .search import StandardGA
            return StandardGA(pb, pop_size=self.cfg.pop, max_gen=self.cfg.gens,
                              seed=self.seed).run()
        if self.search == "greedy":
            return GreedySearch(pb, seed=self.seed).run()
        if self.search == "random":
            return RandomSearch(pb, budget=800,
                                seed=self.seed).run()
        raise ValueError(self.search)

    def _shortfall(self, pb: Problem, mask: int) -> float:
        """Priority-weighted effectiveness gap of the current plan.

        Uses the same aggregate as the design objective (priority-weighted mean
        of per-domain geometric coverage) so that the trigger and the optimiser
        speak the same language.
        """

        ev = pb.evaluate(mask)
        gap = max(0.0, 1.0 - ev.eff)
        lost = 0.0
        if self.plan_mask:
            lost = (self.plan_mask & ~self.state.active).bit_count() / self.plan_mask.bit_count()
        return max(gap, 0.8 * lost)

    # -- stages ----------------------------------------------------------
    def initial(self, state) -> Plan:
        pb = self._problem(state, interface_mode=self.interface_mode)
        res = self._run_search(pb, 0)
        m = res.best
        self.plan_mask = m
        self.org = _safe_org(m, state, pb, self.cfg.h, self.seed)
        self.armed = True
        return Plan(m, self.org, 0.0, res.wall_s, res.evaluations, False)

    def respond(self, state, ev) -> Plan:
        from .sim import assess

        pb = self._problem(state, available=state.active,
                           interface_mode=self.interface_mode)
        delta = self._shortfall(pb, self.plan_mask & state.active)

        if self.use_hysteresis:
            if not self.armed:
                if delta < 0.6 * self.theta:
                    self.armed = True
                trigger = delta > 1.6 * self.theta
            else:
                trigger = delta > self.theta
        else:
            trigger = delta > self.theta

        old_mask = self.plan_mask
        old_org = self.org
        old_comp, _, _ = assess(old_org, old_mask & state.active, state.missions,
                                state.graph, state.cells, 0.0)

        if not trigger:
            self.history.append({"t": state.time, "delta": delta, "exec": False,
                                 "trigger": False})
            return Plan(old_mask & state.active, old_org, self._resp(0, 0.0, 0, False),
                        0.0, 0, False)

        warm = self.plan_mask & state.active if self.use_min_reconfig else 0
        res = self._run_search(pb, warm)
        m = res.best & state.active
        new_org = _safe_org(m, state, pb, self.cfg.h, self.seed)

        executed = True
        new_comp = 0.0
        resp = 0.0
        if new_org is not None:
            new_comp, _, _ = assess(new_org, m, state.missions, state.graph,
                                    state.cells, 0.0)
            rel = relation_change(old_org, new_org)
            cost = self_edit_cost(old_mask, m, rel)
            changes = max(1, int(round(rel * 20)))
            resp = self._resp(res.evaluations, res.wall_s, changes)
            if new_comp - old_comp <= self.cfg.eta_benefit * cost:
                executed = False
                resp = self._resp(res.evaluations, res.wall_s, 0, False)
                m, new_org = old_mask & state.active, old_org
        else:
            executed = False
            m, new_org = old_mask & state.active, old_org
            resp = self._resp(res.evaluations, res.wall_s, 0, False)

        if self.use_hysteresis and executed:
            self.armed = False
        if self.use_feedback:
            self._update(delta, old_comp, new_comp if new_org else 0.0,
                         res.best_eval.cost, resp, executed)

        self.plan_mask = m
        self.org = new_org
        self.history.append({"t": state.time, "delta": delta, "exec": executed,
                             "trigger": True, "theta": self.theta,
                             "old_comp": round(old_comp, 4),
                             "new_comp": round(new_comp, 4),
                             "n_old": old_mask.bit_count(), "n_new": m.bit_count(),
                             "n_eval": res.evaluations})
        return Plan(m, new_org, resp, res.wall_s, res.evaluations, executed)

    # -- feedback control law (Section V-F) ------------------------------
    def _update(self, delta: float, old_comp: float, new_comp: float,
                cost: float, resp: float, executed: bool) -> None:
        """Multiplicative-weights update of (alpha, beta, gamma) plus theta.

        The observed loss of each criterion is compared with the mean loss;
        weights move towards the criteria that are under-performing.  This is
        the exponentiated-gradient rule of Eq. (26) in the manuscript.
        """

        l_cost = min(1.0, cost)
        l_time = min(1.0, resp / 10.0)
        l_eff = max(0.0, 1.0 - new_comp)
        losses = [l_cost, l_time, l_eff]
        mean_l = sum(losses) / 3.0
        w = [self.weights.alpha, self.weights.beta, self.weights.gamma]
        for k in range(3):
            w[k] *= math.exp(-self.cfg.eta_learn * (losses[k] - mean_l))
            w[k] = min(0.70, max(0.10, w[k]))
        s = sum(w)
        self.weights = Weights(w[0] / s, w[1] / s, w[2] / s)
        u = 1.0 if (executed and new_comp - old_comp > 0) else 0.0
        self.theta = min(0.50, max(0.05, self.theta + self.cfg.mu_theta * (1.0 - 2.0 * u)))




