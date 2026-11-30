"""Search algorithms over capability compositions.

The proposed search is a feasibility-aware genetic heuristic (Algorithm 3 of
the manuscript).  The module also implements the ablations and the alternative
optimisers required by the review: standard GA, NSGA-II, random search and a
greedy constructor.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .objectives import Evaluation, Problem


@dataclass
class SearchResult:
    best: int
    best_eval: Evaluation
    evaluations: int
    generations: int
    wall_s: float
    feasible_ratio: float
    history: List[float] = field(default_factory=list)
    front: List[Tuple[float, float, float]] = field(default_factory=list)


def _tournament(pop: Sequence[int], fitness: Sequence[float], k: int, rng) -> int:
    best = None
    best_f = float("inf")
    n = len(pop)
    for _ in range(k):
        i = rng.randrange(n)
        if fitness[i] < best_f:
            best_f = fitness[i]
            best = pop[i]
    return best if best is not None else pop[0]


def _crossover(a: int, b: int, rng, pc: float, n: int) -> Tuple[int, int]:
    if rng.random() >= pc:
        return a, b
    full = rng.getrandbits(n)
    return (a & ~full) | (b & full), (b & ~full) | (a & full)


def _mutate(m: int, pm: float, n: int, rng) -> int:
    out = m
    for i in range(n):
        if rng.random() < pm:
            out ^= 1 << i
    return out


def demand_guided_seed(pb: Problem, rng, use_repair: bool = True) -> int:
    """Greedy demand-guided construction used by both optimisers."""

    m = 0
    for j in range(3):
        target = pb.demand[j]
        cands = [i for i in range(pb.n) if (pb.available >> i) & 1 and pb.p[i][j] > 0]
        rng.shuffle(cands)
        cands.sort(key=lambda i: -(pb.p[i][j] / (pb.cost[i] + 0.05)))
        got = 0.0
        for i in cands:
            if got >= target:
                break
            m |= 1 << i
            got += pb.p[i][j]
    if not any(pb.cells[i].subtype == "authority" for i in range(pb.n) if (m >> i) & 1):
        for i in range(pb.n):
            if pb.cells[i].subtype == "authority" and (pb.available >> i) & 1:
                m |= 1 << i
                break
    return pb.repair(m, rng) if use_repair else m


class GeneticSearch:
    """Feasibility-aware genetic heuristic (the proposed optimiser)."""

    def __init__(self, problem: Problem, pop_size: int = 100, max_gen: int = 200,
                 pc: float = 0.85, pm_min: float = 0.02, pm_max: float = 0.15,
                 tournament: int = 3, elitism: int = 2, stall: int = 25,
                 use_feasible_init: bool = True, use_repair: bool = True,
                 adaptive_mutation: bool = True, seed: int = 0, warm: int = 0):
        self.pb = problem
        self.np = pop_size
        self.gmax = max_gen
        self.pc = pc
        self.pm_min = pm_min
        self.pm_max = pm_max
        self.k = tournament
        self.elitism = elitism
        self.stall = stall
        self.use_feasible_init = use_feasible_init
        self.use_repair = use_repair
        self.adaptive = adaptive_mutation
        self.rng = random.Random(seed)
        self.warm = warm

    # -- initialisation ---------------------------------------------------
    def _seed_demand_guided(self) -> int:
        return demand_guided_seed(self.pb, self.rng, self.use_repair)

    def _initial_population(self) -> List[int]:
        pb, rng = self.pb, self.rng
        pop = []
        if self.warm:
            # minimum-revision warm start: the incumbent plus nearby variants
            base = self.warm & pb.available
            pop.append(pb.repair(base, rng) if self.use_repair else base)
            for _ in range(3):
                m = _mutate(base, 0.04, pb.n, rng)
                pop.append(pb.repair(m, rng) if self.use_repair else m)
        if self.use_feasible_init:
            pop.append(self._seed_demand_guided())
            for _ in range(self.np // 2):
                m = self._seed_demand_guided()
                m = _mutate(m, 0.05, pb.n, rng)
                pop.append(pb.repair(m, rng) if self.use_repair else m)
        ids = [i for i in range(pb.n) if (pb.available >> i) & 1]
        while len(pop) < self.np:
            k = rng.randint(max(6, len(ids) // 4), max(8, len(ids) * 2 // 3))
            m = 0
            for i in rng.sample(ids, min(k, len(ids))):
                m |= 1 << i
            if self.use_repair:
                m = pb.repair(m, rng)
            pop.append(m)
        return pop[:self.np]

    # -- main loop --------------------------------------------------------
    def run(self) -> SearchResult:
        pb, rng = self.pb, self.rng
        t0 = time.perf_counter()
        pop = self._initial_population()
        evals = [pb.evaluate(m) for m in pop]
        n_eval = len(pop)
        best_i = min(range(len(pop)), key=lambda i: evals[i].J)
        best, best_e = pop[best_i], evals[best_i]
        history = [best_e.J]
        feasible = sum(1 for e in evals if e.feasible)
        stall = 0
        gen = 0
        for gen in range(1, self.gmax + 1):
            fits = [e.J for e in evals]
            newpop = []
            # elitism
            order = sorted(range(len(pop)), key=lambda i: fits[i])[:self.elitism]
            for i in order:
                newpop.append(pop[i])
            if self.adaptive:
                pm = self.pm_min + (self.pm_max - self.pm_min) * math.exp(-gen / self.gmax)
            else:
                pm = 0.10
            while len(newpop) < self.np:
                a = _tournament(pop, fits, self.k, rng)
                b = _tournament(pop, fits, self.k, rng)
                c1, c2 = _crossover(a, b, rng, self.pc, pb.n)
                c1 = _mutate(c1, pm, pb.n, rng)
                c2 = _mutate(c2, pm, pb.n, rng)
                if self.use_repair:
                    c1 = pb.repair(c1, rng)
                    c2 = pb.repair(c2, rng)
                newpop.append(c1)
                if len(newpop) < self.np:
                    newpop.append(c2)
            pop = newpop
            evals = [pb.evaluate(m) for m in pop]
            n_eval += len(pop)
            feasible += sum(1 for e in evals if e.feasible)
            j = min(range(len(pop)), key=lambda i: evals[i].J)
            if evals[j].J < best_e.J - 1e-12:
                best, best_e = pop[j], evals[j]
                stall = 0
            else:
                stall += 1
            history.append(best_e.J)
            if stall >= self.stall:
                break
        wall = time.perf_counter() - t0
        best = pb.trim(best)
        best_e = pb.evaluate(best)
        ratio = feasible / max(1, n_eval)
        return SearchResult(best=best, best_eval=best_e, evaluations=n_eval,
                            generations=gen, wall_s=wall, feasible_ratio=ratio,
                            history=history)


# ---------------------------------------------------------------------------
# Alternative optimisers
# ---------------------------------------------------------------------------
class StandardGA(GeneticSearch):
    """Textbook GA: random init, fixed mutation, penalty instead of repair."""

    def __init__(self, problem: Problem, pop_size: int = 100, max_gen: int = 200,
                 seed: int = 0):
        super().__init__(problem, pop_size, max_gen, pc=0.85,
                         pm_min=0.10, pm_max=0.10, tournament=3, elitism=1,
                         stall=10 ** 9, use_feasible_init=False,
                         use_repair=False, adaptive_mutation=False, seed=seed)


class GreedySearch:
    """Demand-guided greedy constructor plus 1-swap local search."""

    def __init__(self, problem: Problem, seed: int = 0):
        self.pb = problem
        self.rng = random.Random(seed)

    def run(self) -> SearchResult:
        pb, rng = self.pb, self.rng
        t0 = time.perf_counter()
        m = 0
        eval_count = 0
        for j in range(3):
            cands = [i for i in range(pb.n) if (pb.available >> i) & 1 and pb.p[i][j] > 0]
            cands.sort(key=lambda i: -(pb.p[i][j] / (pb.cost[i] + 0.05)))
            got = 0.0
            for i in cands:
                if got >= pb.demand[j] and m:
                    break
                m |= 1 << i
                got += pb.p[i][j]
        m = pb.repair(m, rng)
        cur = pb.evaluate(m)
        eval_count += 1
        improved = True
        passes = 0
        while improved and passes < 2:
            passes += 1
            improved = False
            ids = [i for i in range(pb.n) if (pb.available >> i) & 1]
            for i in list(ids):
                for op in ("add", "remove", "swap"):
                    cand = m
                    if op == "add":
                        if (m >> i) & 1:
                            continue
                        cand = m | (1 << i)
                    elif op == "remove":
                        if not (m >> i) & 1:
                            continue
                        cand = m & ~(1 << i)
                    else:
                        if (m >> i) & 1:
                            continue
                        out = rng.randrange(pb.n)
                        if not (m >> out) & 1:
                            continue
                        cand = (m & ~(1 << out)) | (1 << i)
                    cand = pb.repair(cand, rng)
                    ev = pb.evaluate(cand)
                    eval_count += 1
                    if ev.J < cur.J - 1e-12:
                        m, cur, improved = cand, ev, True
                        break
                if improved:
                    break
        wall = time.perf_counter() - t0
        return SearchResult(best=m, best_eval=cur, evaluations=eval_count,
                            generations=1, wall_s=wall, feasible_ratio=1.0)


class RandomSearch:
    """Random sampling of feasible compositions with the same evaluation budget."""

    def __init__(self, problem: Problem, budget: int = 20000, seed: int = 0):
        self.pb = problem
        self.budget = budget
        self.rng = random.Random(seed)

    def run(self) -> SearchResult:
        pb, rng = self.pb, self.rng
        t0 = time.perf_counter()
        best, best_e = None, None
        feas = 0
        for t in range(self.budget):
            m = pb.random_feasible(rng)
            ev = pb.evaluate(m)
            if ev.feasible:
                feas += 1
            if best_e is None or ev.J < best_e.J:
                best, best_e = m, ev
        wall = time.perf_counter() - t0
        return SearchResult(best=best, best_eval=best_e, evaluations=self.budget,
                            generations=0, wall_s=wall,
                            feasible_ratio=feas / max(1, self.budget))


class NSGA2:
    """NSGA-II over (cost, time, -effectiveness) with constraint domination.

    The final solution is the knee point of the first Pareto front, selected by
    minimum normalised distance to the ideal point, so that the multi-objective
    variant and the weighted-scalar variant can be compared on equal terms.
    """

    def __init__(self, problem: Problem, pop_size: int = 100, max_gen: int = 200,
                 pc: float = 0.85, pm: float = 0.1, seed: int = 0,
                 stall: int = 25):
        self.pb = problem
        self.np = pop_size
        self.gmax = max_gen
        self.pc = pc
        self.pm = pm
        self.rng = random.Random(seed)
        self.stall = stall

    def _objectives(self, m: int) -> Tuple[Tuple[float, float, float], int]:
        ev = self.pb.evaluate(m)
        return (ev.cost, ev.time, -ev.eff), ev.violations

    def _dominates(self, a, b) -> bool:
        (oa, va), (ob, vb) = a, b
        if va != vb:
            return va < vb
        better = False
        for x, y in zip(oa, ob):
            if x > y + 1e-12:
                return False
            if x < y - 1e-12:
                better = True
        return better

    def _fronts(self, pop, objs):
        S = [[] for _ in pop]
        nd = [0] * len(pop)
        fronts = [[]]
        for p in range(len(pop)):
            for q in range(len(pop)):
                if p == q:
                    continue
                if self._dominates(objs[p], objs[q]):
                    S[p].append(q)
                elif self._dominates(objs[q], objs[p]):
                    nd[p] += 1
            if nd[p] == 0:
                fronts[0].append(p)
        i = 0
        while fronts[i]:
            nxt = []
            for p in fronts[i]:
                for q in S[p]:
                    nd[q] -= 1
                    if nd[q] == 0:
                        nxt.append(q)
            i += 1
            fronts.append(nxt)
        return fronts[:-1]

    def _crowding(self, front, objs):
        dist = {i: 0.0 for i in front}
        if len(front) <= 2:
            for i in front:
                dist[i] = float("inf")
            return dist
        for k in range(3):
            front_sorted = sorted(front, key=lambda i: objs[i][0][k])
            dist[front_sorted[0]] = dist[front_sorted[-1]] = float("inf")
            lo = objs[front_sorted[0]][0][k]
            hi = objs[front_sorted[-1]][0][k]
            if hi - lo < 1e-12:
                continue
            for t in range(1, len(front_sorted) - 1):
                dist[front_sorted[t]] += (objs[front_sorted[t + 1]][0][k]
                                          - objs[front_sorted[t - 1]][0][k]) / (hi - lo)
        return dist

    def run(self) -> SearchResult:
        pb, rng = self.pb, self.rng
        t0 = time.perf_counter()
        pop = []
        for k in range(self.np):
            if k % 2 == 0:
                m = demand_guided_seed(pb, rng, True)
                if k:
                    m = _mutate(m, 0.05, pb.n, rng)
                    m = pb.repair(m, rng)
                pop.append(m)
            else:
                pop.append(pb.random_feasible(rng))
        objs = [self._objectives(m) for m in pop]
        n_eval = len(pop)
        best_J = min(pb.evaluate(m).J for m in pop)
        stall = 0
        gen = 0
        for gen in range(1, self.gmax + 1):
            fronts = self._fronts(pop, objs)
            rank = {}
            for r, f in enumerate(fronts):
                for i in f:
                    rank[i] = r
            crowd = {}
            for f in fronts:
                crowd.update(self._crowding(f, objs))
            order = sorted(range(len(pop)), key=lambda i: (rank.get(i, 999), -crowd.get(i, 0.0)))
            mates = [pop[i] for i in order]
            new = []
            while len(new) < self.np:
                a = mates[rng.randrange(len(mates))]
                b = mates[rng.randrange(len(mates))]
                c1, c2 = _crossover(a, b, rng, self.pc, pb.n)
                c1 = _mutate(c1, self.pm, pb.n, rng)
                c2 = _mutate(c2, self.pm, pb.n, rng)
                new.append(pb.repair(c1, rng))
                if len(new) < self.np:
                    new.append(pb.repair(c2, rng))
            merged = pop + new
            merged_obj = objs + [self._objectives(m) for m in new]
            n_eval += len(new)
            mf = self._fronts(merged, merged_obj)
            mc = {}
            for f in mf:
                mc.update(self._crowding(f, merged_obj))
            keep = []
            for f in mf:
                if len(keep) + len(f) <= self.np:
                    keep.extend(f)
                else:
                    rest = sorted(f, key=lambda i: -mc.get(i, 0.0))
                    keep.extend(rest[:self.np - len(keep)])
                    break
            pop = [merged[i] for i in keep]
            objs = [merged_obj[i] for i in keep]
            cur = min(pb.evaluate(m).J for m in pop)
            if cur < best_J - 1e-12:
                best_J, stall = cur, 0
            else:
                stall += 1
            if stall >= self.stall:
                break
        fronts = self._fronts(pop, objs)
        front = [(objs[i][0][0], objs[i][0][1], -objs[i][0][2]) for i in fronts[0]]
        # knee selection on the first front (feasible members preferred)
        feas = [i for i in fronts[0] if objs[i][1] == 0] or fronts[0]
        lo = [min(objs[i][0][k] for i in feas) for k in range(3)]
        hi = [max(objs[i][0][k] for i in feas) for k in range(3)]
        best_i, best_d = feas[0], float("inf")
        for i in feas:
            d = 0.0
            for k in range(3):
                span = hi[k] - lo[k]
                v = (objs[i][0][k] - lo[k]) / span if span > 1e-12 else 0.0
                d += v * v
            if d < best_d:
                best_i, best_d = i, d
        wall = time.perf_counter() - t0
        best = pop[best_i]
        return SearchResult(best=best, best_eval=pb.evaluate(best),
                            evaluations=n_eval, generations=self.gmax,
                            wall_s=wall, feasible_ratio=1.0, front=front)
