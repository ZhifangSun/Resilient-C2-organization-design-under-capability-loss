"""Scenario specification: missions, disturbance events, and scenario variants.

Requirement units
-----------------
Capability supply is normalised so that the whole inventory supplies 1.0 in
each dimension (``objectives.normalise_supply``).  A mission requirement of
0.40 in dimension D therefore means "40% of the group's total supply in that
dimension", which is the unit used throughout Section VI.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional, Sequence, Tuple

from .model import PLATFORM_BY_ID, Cell, Platform


@dataclass
class Mission:
    mid: str
    name: str
    domain: str            # domain label used to match a functional node
    priority: float
    demand: Tuple[float, float, float]
    deadline: float = 15.0  # time units available for reconfiguration

    def scaled(self, factor: float, priority: Optional[float] = None) -> "Mission":
        d = tuple(min(0.95, v * factor) for v in self.demand)
        return replace(self, demand=d,
                       priority=(self.priority if priority is None else priority))


@dataclass
class Event:
    t: float
    kind: str                      # priority | platform_fail | new_mission | comm | cell_loss
    payload: dict = field(default_factory=dict)
    label: str = ""


@dataclass
class Scenario:
    sid: str
    name: str
    missions: List[Mission]
    events: List[Event]
    comm_factor: float = 1.0       # latency multiplier applied from the event on
    cell_drop: float = 0.0         # fraction of the inventory removed at t=0
    seed: int = 0


# ---------------------------------------------------------------------------
# Baseline missions (five concurrent missions)
# ---------------------------------------------------------------------------
BASE_MISSIONS: Tuple[Mission, ...] = (
    Mission("M1", "Area air defence", "ADA", 0.30, (0.24, 0.20, 0.24), 12.0),
    Mission("M2", "Antisubmarine warfare", "ASW", 0.25, (0.19, 0.15, 0.23), 18.0),
    Mission("M3", "Land attack", "STK", 0.20, (0.14, 0.12, 0.20), 25.0),
    Mission("M4", "Surface strike", "STK", 0.13, (0.10, 0.11, 0.15), 20.0),
    Mission("M5", "Information warfare", "ISR", 0.12, (0.20, 0.11, 0.09), 15.0),
)


def aggregate_demand(missions: Sequence[Mission]) -> Tuple[float, float, float]:
    """Design requirement for a concurrently executed mission set.

    The composition is sized to the most demanding mission in each dimension,
    because all active missions share the same composition and a shortfall in
    any dimension limits every mission that needs it.  This replaces the
    previous priority-weighted average, which under-sized the composition.
    """

    return (max(m.demand[0] for m in missions),
            max(m.demand[1] for m in missions),
            max(m.demand[2] for m in missions))


def sequence_requirement(missions: Sequence[Mission]) -> Tuple[float, float, float]:
    """Aggregate requirement over all missions (for reporting only)."""

    n = max(1, len(missions))
    return (min(1.0, sum(m.demand[0] for m in missions)) if n > 1 else missions[0].demand[0],
            min(1.0, sum(m.demand[1] for m in missions)) if n > 1 else missions[0].demand[1],
            min(1.0, sum(m.demand[2] for m in missions)) if n > 1 else missions[0].demand[2])


def nominal_domain_supply(cells: Sequence[Cell]) -> Dict[str, Tuple[float, float, float]]:
    """Supply of each functional domain in an undegraded, fully active inventory.

    Cells whose domain is ``C2`` form a joint pool that is shared by all demand
    domains, exactly as in ``Problem.domain_supply``.  Including the pool here is
    what makes the calibrated coordination requirement comparable to the other
    two dimensions; excluding it (as an earlier version did) drives the
    coordination requirement to its lower bound and leaves that constraint
    untested.
    """

    domains = sorted({c.domain for c in cells if c.domain != "C2"})
    nd = max(1, len(domains))
    acc: Dict[str, List[float]] = {d: [0.0, 0.0, 0.0] for d in domains}
    shared = [0.0, 0.0, 0.0]
    for c in cells:
        p = c.p
        if c.domain in acc:
            for j in range(3):
                acc[c.domain][j] += p[j]
        else:
            for j in range(3):
                shared[j] += p[j]
    for d in domains:
        for j in range(3):
            acc[d][j] += shared[j] / nd
    return {d: (v[0], v[1], v[2]) for d, v in acc.items()}


def calibrate_missions(missions: Sequence[Mission], cells: Sequence[Cell],
                       base: float = 0.80, slope: float = 0.60
                       ) -> List[Mission]:
    """Set each mission requirement as a priority-dependent share of its domain.

    ``demand = (base + slope * priority) * nominal_domain_supply`` clipped to
    [0.02, 0.60].  A high-priority mission therefore demands almost the whole
    nominal domain capability, while a low-priority mission can be partially
    sacrificed -- which is the trade-off the adaptation mechanisms exploit.
    """

    sup = nominal_domain_supply(cells)
    n_dom = max(1, len({m.domain for m in missions}))
    out: List[Mission] = []
    for m in missions:
        s = sup.get(m.domain, (0.0, 0.0, 0.0))
        f = base + slope * m.priority
        d = tuple(round(min(0.60, max(0.005, f * s[j])), 4) for j in range(3))
        out.append(replace(m, demand=d))
    return out


def calibrate_scenario(scenario: Scenario, cells: Sequence[Cell]) -> Scenario:
    """Return a copy of ``scenario`` with calibrated mission requirements."""

    ms = calibrate_missions(scenario.missions, cells)
    evs = []
    for ev in scenario.events:
        if ev.kind == "new_mission":
            p = dict(ev.payload)
            if "missions" in p:
                p["missions"] = calibrate_missions(p["missions"], cells)
            elif "mission" in p:
                p["mission"] = calibrate_missions([p["mission"]], cells)[0]
            evs.append(replace(ev, payload=p))
        else:
            evs.append(ev)
    return replace(scenario, missions=ms, events=evs)


# ---------------------------------------------------------------------------
# Scenario library
# ---------------------------------------------------------------------------
def base_events() -> List[Event]:
    return [
        Event(20.0, "priority", {"mid": "M2", "factor": 1.35, "priority": 0.42},
              "E1 mission escalation"),
        Event(45.0, "platform_fail", {"platforms": ["CG-1"]}, "E2 platform loss"),
        Event(70.0, "new_mission",
              {"mission": Mission("M6", "Time-sensitive strike", "STK", 0.42,
                                  (0.14, 0.12, 0.24), 6.0)},
              "E3 time-sensitive target"),
    ]


def base_scenario(seed: int = 0) -> Scenario:
    return Scenario("base", "Sequential disturbance (E1-E3)",
                    list(BASE_MISSIONS), base_events(), seed=seed)


def concurrent_scenarios(seed: int = 0) -> List[Scenario]:
    """Concurrent and coupled disturbance scenarios (Section VI-F)."""

    out: List[Scenario] = []
    out.append(Scenario(
        "C1", "Two simultaneous platform losses", list(BASE_MISSIONS),
        [Event(30.0, "priority", {"mid": "M2", "factor": 1.10, "priority": 0.30}),
         Event(45.0, "platform_fail", {"platforms": ["CG-1", "DDG-2"]}, "dual loss")],
        seed=seed))
    out.append(Scenario(
        "C2", "Concurrent mission surge", list(BASE_MISSIONS),
        [Event(40.0, "new_mission",
               {"missions": [Mission("M6", "Time-sensitive strike", "STK", 0.30,
                                     (0.13, 0.11, 0.22), 6.0),
                             Mission("M7", "Wide-area surveillance", "ISR", 0.22,
                                     (0.18, 0.10, 0.08), 8.0),
                             Mission("M8", "Subsurface barrier", "ASW", 0.24,
                                     (0.18, 0.15, 0.22), 10.0)]},
               "mission surge")],
        seed=seed))
    out.append(Scenario(
        "C3", "Communication degradation", list(BASE_MISSIONS),
        [Event(35.0, "comm", {"factor": 1.6}, "link degradation")],
        seed=seed))
    out.append(Scenario(
        "C4", "Coupled platform loss and degradation", list(BASE_MISSIONS),
        [Event(30.0, "priority", {"mid": "M1", "factor": 1.15, "priority": 0.33}),
         Event(40.0, "comm", {"factor": 1.5}, "link degradation"),
         Event(50.0, "platform_fail", {"platforms": ["CG-1", "DDG-2"]}, "dual loss")],
        seed=seed))
    out.append(Scenario(
        "C5", "Command-node failure", list(BASE_MISSIONS),
        [Event(45.0, "cell_fail", {"cells": ["D-AU-01", "D-AU-02"]}, "joint node loss")],
        seed=seed))
    out.append(Scenario(
        "C6", "Incomplete capability library", list(BASE_MISSIONS),
        [Event(45.0, "platform_fail", {"platforms": ["DDG-2"]}, "platform loss")],
        cell_drop=0.30, seed=seed))
    return out


def scale_scenario(n_cells_scale: float, seed: int = 0) -> Scenario:
    """Base scenario instantiated on a scaled inventory."""

    return Scenario(f"scale{int(round(n_cells_scale * 100)):04d}",
                    "scaling study", list(BASE_MISSIONS),
                    [Event(20.0, "priority", {"mid": "M2", "factor": 1.18, "priority": 0.34}),
                     Event(45.0, "platform_fail", {"platforms": ["CG-1"]}),
                     Event(70.0, "new_mission",
                           {"mission": Mission("M6", "Time-sensitive strike", "STK", 0.42,
                                               (0.14, 0.12, 0.24), 6.0)})],
                    seed=seed)


# ---------------------------------------------------------------------------
# State mutation
# ---------------------------------------------------------------------------
def apply_event(ev: Event, missions: List[Mission], platforms: Dict[str, Platform],
                cells: Sequence[Cell], alive_mask: int) -> Tuple[List[Mission], int]:
    """Return (missions, available cell mask) after ``ev``."""

    ms = list(missions)
    mask = alive_mask
    if ev.kind == "priority":
        factor = ev.payload.get("factor", 1.10)
        pr = ev.payload.get("priority")
        ms = [m.scaled(factor, pr) if m.mid == ev.payload["mid"] else m for m in ms]
    elif ev.kind == "platform_fail":
        for pid in ev.payload["platforms"]:
            if pid in platforms:
                platforms[pid].alive = False
                platforms[pid].health = 0.0
            for c in cells:
                if c.platform == pid:
                    mask &= ~(1 << c.idx)
    elif ev.kind == "cell_fail":
        names = set(ev.payload["cells"])
        for c in cells:
            if c.cid in names:
                mask &= ~(1 << c.idx)
    elif ev.kind == "new_mission":
        if "missions" in ev.payload:
            ms.extend(ev.payload["missions"])
        else:
            ms.append(ev.payload["mission"])
    return ms, mask


def degrade_graph_spec(factor: float) -> float:
    """Latency multiplier used to rebuild the interface graph after an event."""

    return float(factor)
