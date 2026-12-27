"""Standalone recent-method baselines on the shared carrier-strike-group scenario.

The earlier common-engine comparison (``recent_baselines.py``) shared the
proposed system's repair operator, Psi generation, validator and demand-guided
initialisation with the recent models.  This module removes the proposed
repair, demand-guided initialisation and feasibility machinery from their
searches:

* random initial population;
* no repair operator and no demand-guided initialisation;
* PGQ: three published objectives only (overall effectiveness, C2 performance,
  execution performance), read from the coverage of the mask, with
  constraint-domination on the problem's feasibility violations; no Psi
  generation and no validator inside the search;
* ALCARO: abstract-level reconstruction of mission matching, collaborative
  connection degree and invulnerability, equal weights.  Its two
  organization-level criteria (cross-platform share and structural redundancy)
  are read with the shared Psi/validator; that call scores objectives only and
  does not repair a candidate or enforce feasibility in the search;
* published parameter settings: PGQ pop 50, 200 generations, pc 0.9, pm 0.1;
  ALCARO 20 rabbits, 120 iterations.

Both methods return a composition mask.  The final score is computed post hoc
with the same Psi/validator/assessment used for every method.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .baselines import Plan, _CellMethod, _safe_org
from .organization import generate, validate
from .sim import assess
from .search import _crossover, _mutate


class PGQStandalone(_CellMethod):
    """PGQNSGA-II model/parameters run without the proposal's machinery."""

    name = "PGQ-o"
    POP = 50
    GENS = 200
    PC = 0.9
    PM = 0.1

    def bind(self, state):
        self.state = state

    # ---------------------------------------------------------------- evaluation
    def _eval(self, mask: int, pb, cache):
        hit = cache.get(mask)
        if hit is not None:
            return hit
        ev = pb.evaluate(mask)
        # Three published objectives, all maximised.  We read them from the
        # capability coverage that the problem definition supplies; there is no
        # Psi / validator call here.
        f = (ev.eff, ev.coverage[1], ev.coverage[2])
        out = (f, ev.violations)
        cache[mask] = out
        return out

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
            lo, hi = objs[order[0]][0][k], objs[order[-1]][0][k]
            if hi - lo < 1e-12:
                continue
            for t in range(1, len(order) - 1):
                dist[order[t]] += (objs[order[t + 1]][0][k] - objs[order[t - 1]][0][k]) / (hi - lo)
        return dist

    def _select(self, pop, objs, n_keep):
        fronts = self._fronts(objs)
        keep = []
        for f in fronts:
            if len(keep) + len(f) <= n_keep:
                keep.extend(f)
            else:
                c = self._crowding(f, objs)
                rest = sorted(f, key=lambda i: -c.get(i, 0.0))
                keep.extend(rest[:n_keep - len(keep)])
                break
        return keep

    # ------------------------------------------------------------------- search
    def _search(self, state):
        t0 = time.perf_counter()
        pb = self._problem(state, available=state.active, interface_mode="directed")
        rng = random.Random(self.seed * 131 + 17)
        n = pb.n
        cache: Dict[int, tuple] = {}

        def random_mask():
            # uniform quantum superposition -> random bits; force non-empty
            m = rng.getrandbits(n)
            if m == 0:
                m = 1 << rng.randrange(n)
            return m

        pop = [random_mask() for _ in range(self.POP)]
        # de-duplicate exactly as a population initialiser would; replace repeats
        seen = set(pop)
        while len(seen) < self.POP:
            m = random_mask()
            if m not in seen:
                seen.add(m)
                pop.append(m)
        pop = pop[:self.POP]
        objs = [self._eval(m, pb, cache) for m in pop]
        evals = len(pop)

        for _gen in range(self.GENS):
            fronts = self._fronts(objs)
            rank = {i: r for r, f in enumerate(fronts) for i in f}
            crowd = {i: 0.0 for i in range(len(pop))}
            for f in fronts:
                crowd.update(self._crowding(f, objs))
            order = sorted(range(len(pop)), key=lambda i: (rank.get(i, 99), -crowd.get(i, 0.0)))
            mates = [pop[i] for i in order]

            children = []
            while len(children) < self.POP:
                ia = rng.randrange(max(2, self.POP // 2))
                ib = rng.randrange(max(2, self.POP // 2))
                c1, c2 = _crossover(mates[ia], mates[ib], rng, self.PC, n)
                c1 = _mutate(c1, self.PM, n, rng)
                c2 = _mutate(c2, self.PM, n, rng)
                children.append(c1)
                if len(children) < self.POP:
                    children.append(c2)
            child_objs = [self._eval(m, pb, cache) for m in children]
            evals += len(children)
            merged = pop + children
            merged_objs = objs + child_objs
            keep = self._select(merged, merged_objs, self.POP)
            pop = [merged[i] for i in keep]
            objs = [merged_objs[i] for i in keep]

        fronts = self._fronts(objs)
        front = fronts[0]
        feasible = [i for i in front if objs[i][1] <= 1e-12] or front
        lo = [min(objs[i][0][k] for i in feasible) for k in range(3)]
        hi = [max(objs[i][0][k] for i in feasible) for k in range(3)]
        best_i, best_d = feasible[0], float("inf")
        for i in feasible:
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
        org, rep, comp = self._realise(mask, state)
        self.plan_mask, self.org = mask, org
        return Plan(mask, org, 0.0, wall, evals, False)

    def respond(self, state, ev) -> Plan:
        mask, evals, wall = self._search(state)
        org, rep, comp = self._realise(mask, state)
        self.plan_mask, self.org = mask, org
        return Plan(mask, org, 0.0, wall, evals, org is not None)

    def _realise(self, mask, state):
        """Post-hoc evaluation only: generate + validate the returned mask."""
        org = generate(mask, state.graph, state.cells, state.platforms, self.cfg.h)
        if org is None:
            return None, None, 0.0
        rep = validate(org, state.graph, state.cells, state.platforms, self.cfg.h)
        comp = assess(org, mask & state.active, state.missions, state.graph,
                      state.cells, 0.0)[0]
        return org, rep, comp

class ALCAROStandalone(PGQStandalone):
    """ALCARO objective / ARO search, abstract-level reconstruction.

    The published paper is not open access.  We use its abstract-level model:
    mission matching + collaborative connection degree + invulnerability,
    equal weights.  The latter two are organization-level criteria read with
    the shared Psi/validator (cross-platform share, structural redundancy);
    this scores candidates only.  No repair, no demand-guided initialisation
    and no feasibility-enforcing validator is used in the search.
    """

    name = "ALCARO-o"
    POP = 20
    GENS = 120

    def bind(self, state):
        self.state = state

    def _score(self, mask, state, pb, cache):
        hit = cache.get(mask)
        if hit is not None:
            return hit
        ev = pb.evaluate(mask)
        org, rep, comp = self._realise(mask, state)
        if org is None or rep is None:
            val = -1.0 - 5.0 * ev.violations
        else:
            val = ((ev.eff + rep.cross_platform_share + rep.redundancy) / 3.0
                   - 5.0 * ev.violations)
        cache[mask] = val
        return val

    @staticmethod
    def _to_mask(x):
        m = 0
        for i, v in enumerate(x):
            if v > 0.5:
                m |= 1 << i
        return m

    @staticmethod
    def _levy(n, rng, beta=1.5):
        import math
        sigma = (math.gamma(1 + beta) * math.sin(math.pi * beta / 2)
                 / (math.gamma((1 + beta) / 2) * beta
                    * 2 ** ((beta - 1) / 2))) ** (1.0 / beta)
        u = [rng.gauss(0, 1) for _ in range(n)]
        v = [rng.gauss(0, 1) for _ in range(n)]
        return [sigma * a / (abs(b) ** (1.0 / beta) + 1e-12) for a, b in zip(u, v)]

    def _search(self, state):
        import math, random, time
        t0 = time.perf_counter()
        pb = self._problem(state, available=state.active, interface_mode="directed")
        rng = random.Random(self.seed * 197 + 29)
        n = pb.n
        cache = {}
        xs = [[rng.random() for _ in range(n)] for _ in range(self.POP)]
        vals = []
        for x in xs:
            vals.append(self._score(self._to_mask(x), state, pb, cache))
        best_m = self._to_mask(xs[0])
        best_val = max(vals)
        evals = self.POP
        w_max, w_min = 0.85, 0.15
        for t in range(1, self.GENS + 1):
            w = w_max - (w_max - w_min) * (t - 1) / max(1, self.GENS - 1)
            for i in range(self.POP):
                r = rng.random()
                A = 4.0 * (1.0 - t / self.GENS) * math.log(1.0 / max(r, 1e-9))
                x = xs[i]
                if A > 1.0:
                    j = rng.randrange(self.POP - 1)
                    if j >= i:
                        j += 1
                    xj = xs[j]
                    r2 = rng.random()
                    L = (math.e - math.exp(-(1.0 / max(r2, 1e-6)) ** 2)) * math.sin(2 * math.pi * r2)
                    k_sub = max(1, int(rng.random() * n))
                    dims = rng.sample(range(n), k_sub)
                    y = list(x)
                    for k in dims:
                        y[k] = (xj[k] + L * (x[k] - xj[k])
                                + round(0.5 * (0.05 + rng.random())) * rng.gauss(0, 1))
                else:
                    H = (self.GENS - t + 1) / self.GENS * rng.gauss(0, 1)
                    k = rng.randrange(n)
                    y = list(x)
                    y[k] = x[k] + H * x[k]
                    r4 = rng.random()
                    y = [x[k] + r4 * (y[k] - x[k]) for k in range(n)]
                y = [w * x[k] + (1.0 - w) * y[k] for k in range(n)]
                if rng.random() < 0.25:
                    step = self._levy(n, rng)
                    scale = 0.02 * (1.0 - t / self.GENS)
                    y = [y[k] + scale * step[k] for k in range(n)]
                if rng.random() < 0.20:
                    z = rng.random(); z = 4.0 * z * (1.0 - z)
                    y = [min(1.0, max(0.0, (1.0 - y[k]) * 0.5 + 0.5 * z)) for k in range(n)]
                y = [min(1.0, max(0.0, v)) for v in y]
                m = self._to_mask(y)
                v = self._score(m, state, pb, cache)
                evals += 1
                if v > vals[i]:
                    xs[i] = list(y); vals[i] = v
                if v > best_val:
                    best_val, best_m = v, m
        wall = time.perf_counter() - t0
        return best_m, evals, wall

    def initial(self, state):
        from .baselines import Plan
        mask, evals, wall = self._search(state)
        org, rep, comp = self._realise(mask, state)
        self.plan_mask, self.org = mask, org
        return Plan(mask, org, 0.0, wall, evals, False)

    def respond(self, state, ev):
        from .baselines import Plan
        mask, evals, wall = self._search(state)
        org, rep, comp = self._realise(mask, state)
        self.plan_mask, self.org = mask, org
        return Plan(mask, org, 0.0, wall, evals, org is not None)
