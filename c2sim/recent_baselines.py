"""Recent public C2-architecture optimisation models, re-implemented as external baselines.

Two recent methods from the C2-design literature are added to the external
comparison:

``PGQ``  the three-objective architecture model of Wang and Cao (2024),
         ``An Optimization Method for Manned/Unmanned Aerial Vehicle
         Collaborative Operation System Architecture Based on PGQNSGA-II``.
         The published model maximises overall system effectiveness,
         command-and-control performance and system execution performance
         under mission/payload constraints.  On our representation the three
         objectives become (i) the priority-weighted effectiveness delivered by
         the composition, (ii) the priority-weighted coordination-dimension
         coverage, and (iii) the priority-weighted execution-dimension coverage.
         The model is solved with the same NSGA-II engine and a knee point of
         the first Pareto front (minimum normalised Euclidean distance to the
         ideal point, as in the original paper).  The paper's quantum /
         preference-guided operator is tied to its MAV/UAV relation-matrix
         chromosome and is not portable to a capability-cell mask; what is
         re-implemented is its objective and constraint model.

``ALCARO``  the mission-driven C2 architecture model of Wang et al. (2025),
         ``Optimization method of C2 system architecture based on ALCARO``.
         The published model rewards combat-mission matching, a collaborative
         connection degree and invulnerability.  On our representation mission
         matching is the priority-weighted effectiveness, the collaborative
         connection degree is the share of entities whose cells span more than
         one platform, and invulnerability is the structural redundancy of the
         command network.  The ALCARO metaheuristic (artificial rabbit
         optimisation with adaptive inertia weight, Levy flight and chaotic
         opposite-based learning) is a continuous population method; here a
         position is thresholded to a composition mask.

Both baselines use the same inference engine, validator and feasibility repair
as the other methods, so every returned organisation is certified.  They are
intended as recent-method reference points, not as claims of exact
reproduction of the original implementations.
"""

from __future__ import annotations

import math
import random
import time
from typing import Dict, List, Optional, Sequence, Tuple

from .baselines import Plan
from .external_baselines import _Design


def _weighted(pb, cov, j: int) -> float:
    """Priority-weighted mean coverage of dimension ``j`` (0=D, 1=C, 2=E)."""
    return sum(pb.dom_priority[d] * cov[(d, j)] for d in pb.domains)


# ===========================================================================
# PGQNSGA-II model: three-objective architecture optimisation
# ===========================================================================
class PGQNSGA2(_Design):
    """Recent multi-objective architecture model (Wang & Cao 2024)."""

    name = "PGQ"
    POP = 20
    GENS = 120
    PC = 0.85
    PM = 0.10

    # ------------------------------------------------------------------ search
    def _objectives(self, mask: int, state, pb, cache):
        """Return ((f1, f2, f3), violations) with all objectives maximised."""
        hit = cache.get(mask)
        if hit is not None:
            return hit
        org, rep, _comp = self._realise(mask, state)
        viol = 0 if (org is not None and rep is not None and rep.valid) else 1
        ev = pb.evaluate(mask)
        cov = pb.domain_coverage(mask)
        f = (ev.eff, _weighted(pb, cov, 1), _weighted(pb, cov, 2))
        if viol:
            f = (-1.0, -1.0, -1.0)
        cache[mask] = (f, viol)
        return cache[mask]

    @staticmethod
    def _dominates(a, b) -> bool:
        (fa, va), (fb, vb) = a, b
        if va != vb:
            return va < vb
        better = False
        for x, y in zip(fa, fb):
            if x < y - 1e-12:
                return False
            if x > y + 1e-12:
                better = True
        return better

    def _fronts(self, objs):
        n = len(objs)
        S = [[] for _ in range(n)]
        nd = [0] * n
        fronts = [[]]
        for p in range(n):
            for q in range(n):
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
            order = sorted(front, key=lambda i: objs[i][0][k])
            dist[order[0]] = dist[order[-1]] = float("inf")
            lo = objs[order[0]][0][k]
            hi = objs[order[-1]][0][k]
            if hi - lo < 1e-12:
                continue
            for t in range(1, len(order) - 1):
                dist[order[t]] += (objs[order[t + 1]][0][k]
                                   - objs[order[t - 1]][0][k]) / (hi - lo)
        return dist

    def _select_idx(self, pop, objs, n_keep):
        fronts = self._fronts(objs)
        keep: List[int] = []
        for f in fronts:
            if len(keep) + len(f) <= n_keep:
                keep.extend(f)
            else:
                c = self._crowding(f, objs)
                rest = sorted(f, key=lambda i: -c.get(i, 0.0))
                keep.extend(rest[:n_keep - len(keep)])
                break
        return keep

    def _search(self, state):
        from .search import _crossover, _mutate, demand_guided_seed

        t0 = time.perf_counter()
        pb = self._problem(state, available=state.active, interface_mode="directed")
        rng = random.Random(self.seed * 131 + 17)
        cache: Dict[int, tuple] = {}

        pop: List[int] = []
        for k in range(self.POP):
            if k % 2 == 0:
                m = demand_guided_seed(pb, rng, True)
            else:
                m = pb.random_feasible(rng)
                m = pb.repair(m, rng)
            pop.append(m)
        # de-duplicate while keeping the population size
        while len(set(pop)) < self.POP:
            pop.append(pb.repair(pb.random_feasible(rng), rng))
        objs = [self._objectives(m, state, pb, cache) for m in pop]
        evals = len(pop)

        for _gen in range(self.GENS):
            fronts = self._fronts(objs)
            rank = {i: r for r, f in enumerate(fronts) for i in f}
            crowd = {i: 0.0 for i in range(len(pop))}
            for f in fronts:
                crowd.update(self._crowding(f, objs))
            order = sorted(range(len(pop)), key=lambda i: (rank.get(i, 99), -crowd.get(i, 0.0)))
            mates = [pop[i] for i in order]

            children: List[int] = []
            while len(children) < self.POP:
                ia = rng.randrange(max(2, self.POP // 2))
                ib = rng.randrange(max(2, self.POP // 2))
                a, b = mates[ia], mates[ib]
                c1, c2 = _crossover(a, b, rng, self.PC, pb.n)
                c1 = _mutate(c1, self.PM, pb.n, rng)
                c2 = _mutate(c2, self.PM, pb.n, rng)
                children.append(pb.repair(c1, rng))
                if len(children) < self.POP:
                    children.append(pb.repair(c2, rng))

            child_objs = [self._objectives(m, state, pb, cache) for m in children]
            evals += len(children)
            merged = pop + children
            merged_objs = objs + child_objs
            keep = self._select_idx(merged, merged_objs, self.POP)
            pop = [merged[i] for i in keep]
            objs = [merged_objs[i] for i in keep]

        # Knee point of the first Pareto front: minimum normalised Euclidean
        # distance to the ideal point (the preference point of the paper).
        fronts = self._fronts(objs)
        front = fronts[0]
        feas = [i for i in front if objs[i][1] == 0] or front
        lo = [min(objs[i][0][k] for i in feas) for k in range(3)]
        hi = [max(objs[i][0][k] for i in feas) for k in range(3)]
        best_i, best_d = feas[0], float("inf")
        for i in feas:
            d = 0.0
            for k in range(3):
                span = hi[k] - lo[k]
                v = (hi[k] - objs[i][0][k]) / span if span > 1e-12 else 0.0
                d += v * v
            if d < best_d:
                best_i, best_d = i, d
        best = pop[best_i] & state.active
        wall = time.perf_counter() - t0
        return best, evals, wall

    # ---------------------------------------------------------------- lifecycle
    def initial(self, state) -> Plan:
        mask, evals, wall = self._search(state)
        org, rep, _comp = self._realise(mask, state)
        if org is None:
            org = self._fallback(state)
        self.plan_mask, self.org = mask, org
        return Plan(mask, org, 0.0, wall, evals, False)

    def respond(self, state, ev) -> Plan:
        mask, evals, wall = self._search(state)
        org, rep, _comp = self._realise(mask, state)
        if org is None:
            org = self._fallback(state)
        self.plan_mask, self.org = mask, org
        resp = min(1.0, 0.02 * evals / 100.0)
        return Plan(mask, org, resp, wall, evals, org is not None)

    def _fallback(self, state):
        from .baselines import _safe_org
        pb = self._problem(state, available=state.active)
        rng = random.Random(self.seed + 1)
        for _ in range(8):
            m = pb.random_feasible(rng)
            org = _safe_org(m, state, pb, self.cfg.h, self.seed)
            if org is not None:
                self.plan_mask = m
                return org
        return None


# ===========================================================================
# ALCARO model: mission-driven architecture optimisation
# ===========================================================================
class ALCARO(_Design):
    """Recent mission-driven C2-architecture model (Wang et al. 2025).

    The continuous artificial-rabbit position is thresholded into a cell
    composition (bit = position > 0.5) and repaired with the same feasibility
    repair as every other method.  The objective follows the published terms:
    mission matching, collaborative connection degree and invulnerability.
    """

    name = "ALCARO"
    POP = 20
    GENS = 120

    # Equal weight on the three published terms after mapping each to [0, 1].
    W_MISSION = 1.0 / 3.0
    W_COLLAB = 1.0 / 3.0
    W_INVULN = 1.0 / 3.0

    def _score(self, mask: int, state, pb, cache):
        hit = cache.get(mask)
        if hit is not None:
            return hit
        org, rep, _comp = self._realise(mask, state)
        if org is None or rep is None or not rep.valid:
            val = (-1.0, 0)
            cache[mask] = val
            return val
        ev = pb.evaluate(mask)
        value = (self.W_MISSION * ev.eff
                 + self.W_COLLAB * rep.cross_platform_share
                 + self.W_INVULN * rep.redundancy)
        cache[mask] = (value, 1)
        return cache[mask]

    @staticmethod
    def _to_mask(x: Sequence[float]) -> int:
        m = 0
        for i, v in enumerate(x):
            if v > 0.5:
                m |= 1 << i
        return m

    @staticmethod
    def _levy(n: int, rng, beta: float = 1.5) -> List[float]:
        # Mantegna's algorithm for a symmetric Levy stable step.
        sigma = (math.gamma(1 + beta) * math.sin(math.pi * beta / 2)
                 / (math.gamma((1 + beta) / 2) * beta
                    * 2 ** ((beta - 1) / 2))) ** (1.0 / beta)
        u = [rng.gauss(0, 1) for _ in range(n)]
        v = [rng.gauss(0, 1) for _ in range(n)]
        return [sigma * a / (abs(b) ** (1.0 / beta) + 1e-12) for a, b in zip(u, v)]

    def _search(self, state):
        from .search import demand_guided_seed

        t0 = time.perf_counter()
        pb = self._problem(state, available=state.active, interface_mode="directed")
        rng = random.Random(self.seed * 197 + 29)
        n = pb.n
        cache: Dict[int, tuple] = {}

        # Positions x in [0,1]^n; the mask is the 0.5 threshold.  Start half of
        # the population from demand-guided compositions so the search does
        # not spend its whole budget below the coverage frontier.
        xs: List[List[float]] = []
        for k in range(self.POP):
            if k % 2 == 0:
                m = demand_guided_seed(pb, rng, True)
                xs.append([0.8 if (m >> i) & 1 else 0.2 for i in range(n)])
            else:
                xs.append([rng.random() for _ in range(n)])

        def evaluate_x(x):
            m = pb.repair(self._to_mask(x), rng)
            val, _ok = self._score(m, state, pb, cache)
            return m, val

        best_m = None
        best_val = -9.0
        vals = []
        for x in xs:
            m, v = evaluate_x(x)
            vals.append(v)
            if v > best_val:
                best_m, best_val = m, v
        evals = self.POP

        w_max, w_min = 0.85, 0.15
        for t in range(1, self.GENS + 1):
            w = w_max - (w_max - w_min) * (t - 1) / max(1, self.GENS - 1)
            for i in range(self.POP):
                # Energy factor: exploration (detour foraging) while A > 1,
                # exploitation (random hiding) afterwards.
                r = rng.random()
                A = 4.0 * (1.0 - t / self.GENS) * math.log(1.0 / max(r, 1e-9))
                x = xs[i]
                if A > 1.0:
                    j = rng.randrange(self.POP - 1)
                    if j >= i:
                        j += 1
                    xj = xs[j]
                    r2 = rng.random()
                    L = (math.e - math.exp(-(1.0 / max(r2, 1e-6)) ** 2)) * math.sin(
                        2.0 * math.pi * r2)
                    R = L
                    # c: a random subset of coordinates is moved
                    k_sub = max(1, int(rng.random() * n))
                    dims = rng.sample(range(n), k_sub)
                    y = list(x)
                    for k in dims:
                        y[k] = (xj[k] + R * (x[k] - xj[k])
                                + round(0.5 * (0.05 + rng.random())) * rng.gauss(0, 1))
                else:
                    # Random hiding: build a burrow along a random dimension,
                    # then move a fraction of the way into it.
                    H = (self.GENS - t + 1) / self.GENS * rng.gauss(0, 1)
                    k = rng.randrange(n)
                    y = list(x)
                    y[k] = x[k] + H * x[k]
                    r4 = rng.random()
                    y = [x[k] + r4 * (y[k] - x[k]) for k in range(n)]

                # Adaptive inertia weight.
                y = [w * x[k] + (1.0 - w) * y[k] for k in range(n)]

                # Levy flight perturbation (ALCARO addition).
                if rng.random() < 0.25:
                    step = self._levy(n, rng)
                    scale = 0.02 * (1.0 - t / self.GENS)
                    y = [y[k] + scale * step[k] for k in range(n)]

                # Chaotic opposite-based learning (ALCARO addition): logistic
                # map, then evaluate the opposite point; keep the better one.
                if rng.random() < 0.20:
                    z = rng.random()
                    z = 4.0 * z * (1.0 - z)
                    y = [min(1.0, max(0.0, (1.0 - y[k]) * 0.5 + 0.5 * z)) for k in range(n)]

                y = [min(1.0, max(0.0, v)) for v in y]
                m, v = evaluate_x(y)
                evals += 1
                if v > vals[i]:
                    xs[i] = list(y)
                    vals[i] = v
                if v > best_val:
                    best_m, best_val = m, v

        wall = time.perf_counter() - t0
        return best_m, evals, wall

    # ---------------------------------------------------------------- lifecycle
    def initial(self, state) -> Plan:
        mask, evals, wall = self._search(state)
        org, rep, _comp = self._realise(mask, state)
        if org is None:
            org = self._fallback(state)
        self.plan_mask, self.org = mask, org
        return Plan(mask, org, 0.0, wall, evals, False)

    def respond(self, state, ev) -> Plan:
        mask, evals, wall = self._search(state)
        org, rep, _comp = self._realise(mask, state)
        if org is None:
            org = self._fallback(state)
        self.plan_mask, self.org = mask, org
        resp = min(1.0, 0.02 * evals / 100.0)
        return Plan(mask, org, resp, wall, evals, org is not None)

    def _fallback(self, state):
        from .baselines import _safe_org
        pb = self._problem(state, available=state.active)
        rng = random.Random(self.seed + 1)
        for _ in range(8):
            m = pb.random_feasible(rng)
            org = _safe_org(m, state, pb, self.cfg.h, self.seed)
            if org is not None:
                self.plan_mask = m
                return org
        return None
