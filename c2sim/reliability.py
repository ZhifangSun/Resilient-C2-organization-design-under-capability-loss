"""Organizational reliability layer on top of C1--C8.

A validated organization is structurally correct; this module turns that
correctness into a probability.  Platform failures are independent with
probability p; a failure scenario removes every cell hosted on a failed
platform.  Two responses are measured:

``retain``   the deployed organization is kept and the dead cells are dropped;
             completion is measured on what remains, without a validity gate.
``rebuild``  a composition is selected on the surviving cells by the shared
             greedy constructor, the operator builds the organization and the
             validator certifies it.

For each response the module reports

    A_O(p)   = sum_s Pr(s) * 1[rebuild certified]     organizational availability
    E[R](p)  = sum_s Pr(s) * completion under s       expected completion

The scenario space is the power set of the platform-hosting cells, enumerated
exactly for the 15-platform group and pruned below ``min_prob``.
"""

from __future__ import annotations

import itertools
import random
from dataclasses import dataclass
from typing import Dict, Iterable, Optional, Sequence

from .interface import InterfaceGraph
from .model import Cell, Platform
from .organization import HStruct, Organization, generate, validate
from .objectives import Problem
from .sim import assess


def cells_by_platform(cells: Sequence[Cell]) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for c in cells:
        out[c.platform] = out.get(c.platform, 0) | (1 << c.idx)
    return out


def greedy_select(pb: Problem, rng: Optional[random.Random] = None) -> int:
    """Demand-guided composition selection on the currently available cells.

    Three passes, one per capability dimension, take the cells with the highest
    supply per unit of load until the demand is met; the feasibility repair then
    fixes coverage, interfaces and capacity.  The selector is the same for every
    method, so the measurement isolates the operator and the inventory rather
    than the search.
    """

    rng = rng or random.Random(0)
    m = 0
    for j in range(3):
        cands = [i for i in range(pb.n)
                 if (pb.available >> i) & 1 and pb.p[i][j] > 0]
        cands.sort(key=lambda i: (-(pb.p[i][j] / (pb.cost[i] + 0.05)), rng.random()))
        got = 0.0
        for i in cands:
            if got >= pb.demand[j] and m:
                break
            m |= 1 << i
            got += pb.p[i][j]
    return pb.repair(m, rng)


@dataclass
class ReliabilityPoint:
    p: float
    a_rebuild: float
    er_retain: float
    er_rebuild: float
    n_scenarios: int


def enumerate_scenarios(platforms: Iterable[str], p: float,
                        min_prob: float = 1e-9):
    """Yield (failed platform tuple, probability) for scenarios above min_prob."""

    plats = list(platforms)
    n = len(plats)
    for k in range(n + 1):
        pr = p ** k * (1.0 - p) ** (n - k)
        if pr < min_prob:
            continue
        for combo in itertools.combinations(plats, k):
            yield combo, pr


def evaluate(org: Organization, pb: Problem, cells: Sequence[Cell],
             platforms: Dict[str, Platform], missions,
             g: InterfaceGraph, p: float,
             h: Optional[HStruct] = None,
             min_prob: float = 1e-7) -> ReliabilityPoint:
    """Enumerate the failure scenarios of one deployed organization."""

    h = h or HStruct()
    by_plat = cells_by_platform(cells)
    all_mask = (1 << len(cells)) - 1
    a_r = er_s = er_r = 0.0
    n = 0
    for failed, pr in enumerate_scenarios(by_plat, p, min_prob):
        n += 1
        active = all_mask
        for pid in failed:
            active &= ~by_plat.get(pid, 0)

        er_s += pr * assess(org, active, missions, g, cells, 0.0)[0]

        pb.available = active
        comp = greedy_select(pb) if active else 0
        new_org = generate(comp, g, cells, platforms, h) if comp else None
        ok = bool(new_org is not None and
                  validate(new_org, g, cells, platforms, h).valid)
        a_r += pr * (1.0 if ok else 0.0)
        if ok:
            er_r += pr * assess(new_org, comp & active, missions, g, cells, 0.0)[0]

        if n % 2000 == 0:
            pb._cache.clear()
    return ReliabilityPoint(p, a_r, er_s, er_r, n)
