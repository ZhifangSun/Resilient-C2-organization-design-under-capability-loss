"""Two external baselines for the comparison the reviewers asked for.

``ND``  Levchuk-style normative design: a two-phase construction, mission
        planning over platforms followed by a command structure, with no
        metaheuristic.  Phase 1 covers the demand with whole platforms and
        penalises platform-to-platform coupling, which is the quantity the
        normative model minimises.  Phase 2 realises the command tree with the
        same operator every other method uses, so the difference is in the
        selection rule, not in the structure builder.

``PM``  Peng-style measurement-driven design: a genetic search over
        compositions that maximises an organizational measure instead of the
        weighted objective J.  The measure is completion minus a coordination
        penalty (cross-platform share of information) and a latency penalty, so
        the method optimises what a C2 measurement framework would score.

Both run on the same problem instance, with the same platform inventories and
the same event sequence as the other methods.
"""

from __future__ import annotations

import random
from typing import Dict, List, Optional, Sequence, Tuple

from .baselines import Plan, _CellMethod
from .interface import InterfaceGraph
from .model import Cell, Platform
from .organization import HStruct, Organization, generate, validate
from .sim import assess


class _Design(_CellMethod):
    """Shared scoring for the two external baselines."""

    def _problem_config(self, state):
        return self.cfg

    def _realise(self, mask: int, state):
        org = generate(mask, state.graph, state.cells, state.platforms, self.cfg.h)
        if org is None:
            return None, None, 0.0
        rep = validate(org, state.graph, state.cells, state.platforms, self.cfg.h)
        comp = assess(org, mask & state.active, state.missions, state.graph,
                      state.cells, 0.0)[0]
        return org, rep, comp

    @staticmethod
    def _plat_suite(cells: Sequence[Cell]) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for c in cells:
            out[c.platform] = out.get(c.platform, 0) | (1 << c.idx)
        return out

    @staticmethod
    def _coverage(pb, mask: int) -> Tuple[float, float]:
        """Return (demand covered, load) of a composition."""

        got = [0.0, 0.0, 0.0]
        load = 0.0
        for i in range(pb.n):
            if (mask >> i) & 1:
                for j in range(3):
                    got[j] += pb.p[i][j]
                load += pb.cost[i]
        covered = sum(min(got[j] / max(pb.demand[j], 1e-9), 1.0) for j in range(3)) / 3.0
        return covered, load


class NormativeDesign(_Design):
    """Levchuk-style two-phase normative design."""

    name = "ND"

    def initial(self, state) -> Plan:
        pb = self._problem(state, interface_mode="directed")
        mask, plat_count = self._phase1(pb, state, state.active)
        org, rep, comp = self._realise(mask, state)
        self.plan_mask, self.org = mask, org
        return Plan(mask, org, 0.0, 0.0, plat_count, False)

    def respond(self, state, ev) -> Plan:
        pb = self._problem(state, available=state.active, interface_mode="directed")
        mask, plat_count = self._phase1(pb, state, state.active)
        org, rep, comp = self._realise(mask, state)
        self.plan_mask, self.org = mask, org
        resp = 0.0 if org is None else min(1.0, 0.02 * plat_count)
        return Plan(mask, org, resp, 0.0, plat_count, org is not None)

    # -------------------------------------------------------------- phase one
    def _phase1(self, pb, state, available: int) -> Tuple[int, int]:
        """Cover the demand with whole platforms, penalising coupling.

        The score of a platform is its marginal coverage per unit of load,
        discounted by the number of platforms it must talk to.  The loop stops
        when the demand is covered; a repair pass then adds the cells needed for
        interface feasibility.
        """

        suite = self._plat_suite(state.cells)
        plats = [pid for pid, m in suite.items() if m & available]
        if not plats:
            return 0, 0

        degree = {}
        for pid in plats:
            cells = [c for c in state.cells if c.platform == pid]
            deg = 0
            for c in cells:
                deg += bin(state.graph.successors(c.idx) & available).count("1")
            degree[pid] = 1.0 + 0.05 * deg

        chosen: List[str] = []
        mask = 0
        covered = 0.0
        while True:
            cov_now, _ = self._coverage(pb, mask)
            if cov_now >= 0.999:
                break
            best, best_gain = None, 0.0
            for pid in plats:
                if pid in chosen:
                    continue
                cand = mask | (suite[pid] & available)
                cov, load = self._coverage(pb, cand)
                gain = (cov - cov_now) / (load * degree[pid] + 1e-6)
                if gain > best_gain:
                    best, best_gain = pid, gain
            if best is None:
                break
            chosen.append(best)
            mask |= suite[best] & available
        mask = pb.repair(mask, random.Random(self.seed))
        return mask, len(chosen)


class MeasurementDesign(_Design):
    """Peng-style measurement-driven design over compositions."""

    name = "PM"

    POP = 16
    GENS = 150

    def initial(self, state) -> Plan:
        mask, evals, wall = self._search(state)
        org, rep, comp = self._realise(mask, state)
        self.plan_mask, self.org = mask, org
        return Plan(mask, org, 0.0, wall, evals, False)

    def respond(self, state, ev) -> Plan:
        mask, evals, wall = self._search(state)
        org, rep, comp = self._realise(mask, state)
        self.plan_mask, self.org = mask, org
        changes = 0 if self.org is None else 1
        return Plan(mask, org, min(1.0, 0.02 * evals / 100.0), wall, evals, org is not None)

    # --------------------------------------------------------------- objective
    def _score(self, mask: int, state, cache) -> float:
        if mask in cache:
            return cache[mask]
        org, rep, comp = self._realise(mask, state)
        if org is None or not rep.valid:
            cache[mask] = -1.0
            return -1.0
        # Peng-style measure: completion, minus coordination and latency costs
        value = (comp
                 - 0.05 * rep.cross_platform_share
                 - 0.0005 * rep.mean_info_latency)
        cache[mask] = value
        return value

    def _search(self, state):
        import time

        rng = random.Random(self.seed)
        pb = self._problem(state, available=state.active, interface_mode="directed")
        cache: Dict[int, float] = {}
        t0 = time.perf_counter()

        seeds = []
        g = 0
        for _ in range(self.POP):
            g = pb.repair(g | (1 << rng.randrange(pb.n)), rng) if pb.n else 0
            seeds.append(pb.repair(g, rng))
        pop = list(dict.fromkeys(seeds))
        evals = 0
        best, best_val = pop[0], -9.0
        for gen in range(self.GENS):
            scored = []
            for m in pop:
                v = self._score(m, state, cache)
                evals += 1
                scored.append((v, m))
                if v > best_val:
                    best, best_val = m, v
            scored.sort(reverse=True)
            elite = [m for _, m in scored[: max(2, self.POP // 4)]]
            pop = list(elite)
            while len(pop) < self.POP:
                a = rng.choice(elite)
                b = rng.choice(elite)
                child = a
                diff = a ^ b
                for i in range(pb.n):
                    if (diff >> i) & 1 and rng.random() < 0.5:
                        child ^= 1 << i
                for _ in range(rng.randint(0, 2)):
                    i = rng.randrange(pb.n)
                    child ^= 1 << i
                pop.append(pb.repair(child, rng))
        wall = time.perf_counter() - t0
        return best, evals, wall
