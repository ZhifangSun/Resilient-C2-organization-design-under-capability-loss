"""Data model: capability cells, typed ports, platforms, and the CVBG inventory.

Design notes
------------
* A cell is the unit of composition.  It carries a five-indicator performance
  vector ``q`` from which the three-dimensional capability supply ``p`` is
  obtained through the explicit linear map of :func:`supply_vector`
  (Section III-C of the manuscript).
* Composition is decided on *directed typed ports*.  ``compat(i, j) == 1`` iff a
  cell ``i`` output port can legally feed a cell ``j`` input port.  The relation
  is not symmetric, which is the point of the interface model.
* Every cell is hosted on one platform.  Software cells (decision and
  coordination) are ``deployable``: they can be activated on any platform with
  spare capacity.  Hardware cells are bound to their host, so platform loss
  removes them (common-cause failure).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple

# ---------------------------------------------------------------------------
# Port vocabulary
# ---------------------------------------------------------------------------
# Data types exchanged between cells.
DT_ANY = 0
DT_RAW_TRACK = 1        # sensor plot / track
DT_FUSED_PICTURE = 2    # common operational picture
DT_THREAT = 3           # threat assessment
DT_COA = 4              # course of action
DT_CMD_ORDER = 5        # command / tasking order
DT_FIRE_MISSION = 6     # fire mission message
DT_ENGAGE_ORDER = 7     # engagement order
DT_TASK_REQ = 8         # coordination request
DT_TIMING = 9           # synchronisation message
DT_SUPPLY_REQ = 10      # logistics request
DT_STATUS = 11          # status / effect report

DT_NAME = {
    DT_ANY: "any", DT_RAW_TRACK: "raw_track", DT_FUSED_PICTURE: "fused_picture",
    DT_THREAT: "threat_assessment", DT_COA: "coa_plan", DT_CMD_ORDER: "command_order",
    DT_FIRE_MISSION: "fire_mission", DT_ENGAGE_ORDER: "engage_order",
    DT_TASK_REQ: "task_request", DT_TIMING: "timing", DT_SUPPLY_REQ: "supply_request",
    DT_STATUS: "status",
}

# Protocol stacks (bit flags).  Cells of the same platform generation share a
# stack; cross-generation transfer requires a dual-stack coordination cell.
P1 = 1 << 0   # carrier / cruiser baseline stack
P2 = 1 << 1   # destroyer stack
P3 = 1 << 2   # submarine stack
P4 = 1 << 3   # air-wing / logistics stack

PROTO_NAME = {P1: "S1", P2: "S2", P3: "S3", P4: "S4"}

# Ontology levels: 0 generic, 1 domain, 2 mission-specific.
ONTO_GENERIC = 0
ONTO_DOMAIN = 1
ONTO_MISSION = 2


@dataclass(frozen=True)
class Port:
    """A typed port.

    ``latency`` (output ports) is the per-message handling delay in
    milliseconds; ``deadline`` (input ports) is the freshness requirement.
    A link is admissible only if ``latency <= deadline``.
    """

    dtype: int
    protos: int
    onto: int
    lat_ms: float


@dataclass
class Cell:
    """A capability cell (Definition 1 of the manuscript)."""

    idx: int
    cid: str
    tau: str                 # 'D' | 'C' | 'E'
    subtype: str
    domain: str              # mission domain label
    platform: str            # default host platform
    level: int               # performance level L1..L3 (cube axis)
    group: str               # composability group G1..G4 (cube axis)
    q: Tuple[float, ...]     # (speed, accuracy, capacity, coverage, reliability)
    p: Tuple[float, float, float]   # (p_D, p_C, p_E) capability supply
    ins: Tuple[Port, ...]
    outs: Tuple[Port, ...]
    protos: int
    cost: float              # normalised resource cost in (0,1]
    time: float              # nominal response time, seconds
    load: float              # platform load units
    deployable: bool

    # -- convenience ------------------------------------------------------
    @property
    def is_software(self) -> bool:
        return self.tau in ("D", "C")


# ---------------------------------------------------------------------------
# Performance vector -> capability supply (Section III-C)
# ---------------------------------------------------------------------------
# Indicator order: (speed, accuracy, capacity, coverage, reliability).
# Each row gives the affine map used for one functional type.  Rows sum to the
# influence of the type on each of the three dimensions; secondary terms are
# deliberately small so that functional type remains the dominant carrier.
SUPPLY_MAP: Dict[str, Tuple[Tuple[float, ...], ...]] = {
    #            p_D (weights on q)                       p_C                          p_E
    "D": ((0.55, 0.30, 0.15, 0.00, 0.00), (0.10, 0.00, 0.00, 0.00, 0.10), (0.0, 0.0, 0.0, 0.0, 0.0)),
    "C": ((0.00, 0.10, 0.00, 0.00, 0.00), (0.00, 0.00, 0.30, 0.40, 0.30), (0.0, 0.0, 0.0, 0.05, 0.0)),
    "E": ((0.00, 0.05, 0.00, 0.00, 0.00), (0.0, 0.0, 0.0, 0.0, 0.0), (0.20, 0.30, 0.00, 0.35, 0.15)),
}

# Scale factors converting the unit-range indicator map into demand units.
# A cell with an average indicator vector supplies roughly 0.18 of the demand
# of one dimension, so a group of five to seven cells covers one dimension.
SUPPLY_SCALE = (0.32, 0.32, 0.32)


def supply_vector(tau: str, q: Sequence[float]) -> Tuple[float, float, float]:
    """Map the five-indicator vector ``q`` onto (p_D, p_C, p_E).

    Implements ``p_{c,j} = s_j * sum_k W[tau][j][k] * q_k`` with
    ``s = SUPPLY_SCALE``.  The map is linear, non-negative and monotone in
    ``q``; both properties are used in Proposition 3 of the manuscript.
    """

    rows = SUPPLY_MAP[tau]
    out = []
    for j in range(3):
        w = rows[j]
        val = sum(w[k] * q[k] for k in range(5)) * SUPPLY_SCALE[j]
        out.append(round(val, 6))
    return (out[0], out[1], out[2])


# ---------------------------------------------------------------------------
# Platforms
# ---------------------------------------------------------------------------
@dataclass
class Platform:
    pid: str
    kind: str
    domain: str
    cap: float          # simultaneous active load capacity
    alive: bool = True
    health: float = 1.0
    lat: float = 0.0    # nominal position (abstract)


CVBG_PLATFORMS: Tuple[Platform, ...] = (
    Platform("CVN-1", "aircraft carrier", "C2", 9.0),
    Platform("CG-1", "guided-missile cruiser", "ADA", 6.0),
    Platform("CG-2", "guided-missile cruiser", "ADA", 4.0),
    Platform("DDG-1", "guided-missile destroyer", "ASW", 5.0),
    Platform("DDG-2", "guided-missile destroyer", "ASW", 4.0),
    Platform("DDG-3", "guided-missile destroyer", "STK", 6.0),
    Platform("SSN-1", "attack submarine", "ASW", 2.0),
    Platform("SSN-2", "attack submarine", "ISR", 3.0),
    Platform("AOE-1", "combat support ship", "LOG", 3.0),
    Platform("VFA-1", "strike squadron", "STK", 5.0),
    Platform("VFA-2", "strike squadron", "STK", 4.0),
    Platform("VFA-3", "strike squadron", "STK", 4.0),
    Platform("VAQ-1", "electronic-warfare squadron", "EW", 1.0),
    Platform("VS-1", "antisubmarine squadron", "ASW", 1.0),
    Platform("VAW-1", "airborne early-warning squadron", "ISR", 1.0),
)

PLATFORM_BY_ID: Dict[str, Platform] = {p.pid: p for p in CVBG_PLATFORMS}


# ---------------------------------------------------------------------------
# Cell specification templates
# ---------------------------------------------------------------------------
# subtype -> (tau, domain, ins, outs, protos, load, deployable)
# ins/outs entries are (dtype, ontology, lat_ms).
_SPEC: Dict[str, dict] = {
    # ---- decision -----------------------------------------------------
    "fusion": dict(tau="D", ins=[(DT_RAW_TRACK, 1, 450.0)],
                   outs=[(DT_FUSED_PICTURE, 1, 150.0)], load=1.0, deployable=True,
                   domains=("ISR", "ADA", "ASW")),
    "assessment": dict(tau="D", ins=[(DT_FUSED_PICTURE, 1, 450.0)],
                       outs=[(DT_THREAT, 1, 200.0)], load=1.0, deployable=True,
                       domains=("ADA", "ASW", "STK")),
    "coa": dict(tau="D", ins=[(DT_THREAT, 1, 450.0), (DT_CMD_ORDER, 1, 500.0)],
                outs=[(DT_COA, 1, 250.0)], load=1.5, deployable=True,
                domains=("STK", "ADA", "ASW")),
    "authority": dict(tau="D", ins=[(DT_COA, 1, 450.0)],
                      outs=[(DT_CMD_ORDER, 1, 110.0), (DT_TASK_REQ, 1, 160.0)],
                      load=1.0, deployable=False,
                      domains=("C2", "C2", "C2", "C2", "C2")),
    # ---- coordination --------------------------------------------------
    "command_rel": dict(tau="C", ins=[(DT_CMD_ORDER, 1, 520.0), (DT_TASK_REQ, 1, 520.0)],
                        outs=[(DT_CMD_ORDER, 1, 150.0), (DT_FIRE_MISSION, 1, 200.0),
                              (DT_ENGAGE_ORDER, 1, 200.0), (DT_TASK_REQ, 1, 200.0),
                              (DT_SUPPLY_REQ, 1, 220.0)],
                        load=0.5, deployable=True, domains=("C2", "C2")),
    "info_flow": dict(tau="C", ins=[(DT_ANY, 1, 600.0)], outs=[(DT_ANY, 1, 300.0)],
                      load=0.5, deployable=True, domains=("C2", "C2")),
    "sync": dict(tau="C", ins=[(DT_TIMING, 1, 200.0), (DT_ANY, 1, 340.0)],
                 outs=[(DT_TIMING, 1, 100.0)], load=0.5, deployable=True,
                 domains=("C2",)),
    "conflict": dict(tau="C", ins=[(DT_TASK_REQ, 1, 400.0)], outs=[(DT_TASK_REQ, 1, 250.0)],
                     load=0.5, deployable=True, domains=("C2",)),
    # ---- execution -----------------------------------------------------
    "detection": dict(tau="E", ins=[(DT_CMD_ORDER, 1, 1000.0)],
                      outs=[(DT_RAW_TRACK, 1, 120.0)], load=1.0, deployable=False,
                      domains=("ISR", "ASW", "ADA")),
    "strike": dict(tau="E", ins=[(DT_FIRE_MISSION, 1, 700.0)],
                   outs=[(DT_STATUS, 1, 300.0)], load=2.0, deployable=False,
                   domains=("STK", "STK", "STK", "STK")),
    "defense": dict(tau="E", ins=[(DT_ENGAGE_ORDER, 1, 450.0)],
                    outs=[(DT_STATUS, 1, 250.0)], load=2.0, deployable=False,
                    domains=("ADA", "ADA", "ADA", "ADA", "ADA")),
    "support": dict(tau="E", ins=[(DT_SUPPLY_REQ, 1, 700.0)],
                    outs=[(DT_STATUS, 1, 400.0)], load=1.5, deployable=False,
                    domains=("LOG", "LOG")),
}

# (subtype, count) -- reproduces 17 decision / 14 coordination / 20 execution.
COMPOSITION: Tuple[Tuple[str, int], ...] = (
    ("fusion", 4), ("assessment", 3), ("coa", 5), ("authority", 5),
    ("command_rel", 4), ("info_flow", 4), ("sync", 3), ("conflict", 3),
    ("detection", 6), ("strike", 7), ("defense", 5), ("support", 2),
)

TAU_PREFIX = {"D": "D", "C": "C", "E": "E"}
SUBTYPE_CODE = {
    "fusion": "FU", "assessment": "SA", "coa": "CO", "authority": "AU",
    "command_rel": "CR", "info_flow": "IF", "sync": "SY", "conflict": "CF",
    "detection": "DT", "strike": "ST", "defense": "DF", "support": "SP",
}

# Hosting plan: subtype -> ordered hosts (cycled).
_HOSTS = {
    "fusion": ("CVN-1", "CG-1", "CG-2", "DDG-1"),
    "assessment": ("CVN-1", "CG-1", "DDG-2"),
    "coa": ("CVN-1", "CVN-1", "CG-1", "CG-2", "DDG-3"),
    "authority": ("CVN-1", "CVN-1", "CG-1", "CG-2", "DDG-2"),
    "command_rel": ("CVN-1", "CG-1", "DDG-1", "DDG-3"),
    "info_flow": ("CVN-1", "CG-1", "CG-2", "DDG-2"),
    "sync": ("CVN-1", "CG-1", "DDG-1"),
    "conflict": ("CVN-1", "CG-2", "DDG-3"),
    "detection": ("VAW-1", "VS-1", "SSN-1", "SSN-2", "VFA-1", "DDG-1"),
    "strike": ("VFA-1", "VFA-1", "VFA-2", "VFA-2", "VFA-3", "DDG-3", "SSN-2"),
    "defense": ("CG-1", "CG-2", "DDG-1", "DDG-2", "VFA-3"),
    "support": ("AOE-1", "AOE-1"),
}

# Performance level of a cell follows the generation of its host platform.
_LEVEL_BY_HOST = {
    "CVN-1": 3, "CG-1": 3, "CG-2": 3,
    "DDG-1": 2, "DDG-2": 2, "DDG-3": 2,
    "SSN-1": 2, "SSN-2": 2,
    "AOE-1": 1, "VFA-1": 2, "VFA-2": 2, "VFA-3": 2,
    "VAQ-1": 2, "VS-1": 2, "VAW-1": 2,
}

# Explicit authority levels: the joint command node is embarked on the carrier,
# the cruiser cells act as functional commanders, the destroyer cell as a
# tactical commander.
AUTHORITY_LEVEL = {
    "D-AU-01": 3, "D-AU-02": 3, "D-AU-03": 2, "D-AU-04": 2, "D-AU-05": 1,
}

# Composability group per host generation.
_HOST_GROUP = {
    "CVN-1": "G1", "CG-1": "G1", "CG-2": "G1",
    "DDG-1": "G2", "DDG-2": "G2", "DDG-3": "G2",
    "SSN-1": "G3", "SSN-2": "G3",
    "AOE-1": "G4", "VFA-1": "G4", "VFA-2": "G4", "VFA-3": "G4",
    "VAQ-1": "G4", "VS-1": "G4", "VAW-1": "G4",
}

_PROTO_BY_GROUP = {"G1": P1, "G2": P2, "G3": P3, "G4": P4}

# Dual-stack coordination cells create the inter-generation transport backbone.
_DUAL_STACK = {
    "C-IF-01": P1 | P2, "C-IF-02": P2 | P3, "C-IF-03": P1 | P4, "C-IF-04": P3 | P4,
    "C-CR-01": P1 | P2, "C-CR-02": P2 | P4, "C-CR-03": P1 | P3, "C-CR-04": P1 | P4,
    "C-SY-01": P1 | P2, "C-SY-02": P2 | P3, "C-SY-03": P1 | P4,
    "C-CF-01": P1 | P2, "C-CF-02": P2 | P3, "C-CF-03": P1 | P4,
}


def _clip(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if x < lo else hi if x > hi else x


def build_inventory(scale: float = 1.0, seed: int = 20260101,
                    drop_fraction: float = 0.0,
                    bridge_fraction: float = 1.0) -> List[Cell]:
    """Build the capability inventory.

    ``scale`` multiplies the number of cells of each subtype (used by the
    scaling experiments); ``drop_fraction`` removes cells at random to emulate
    an incomplete capability library.
    """

    import random

    rng = random.Random(seed)
    cells: List[Cell] = []
    idx = 0
    for subtype, base_n in COMPOSITION:
        spec = _SPEC[subtype]
        n = max(1, int(round(base_n * scale)))
        hosts = _HOSTS[subtype]
        domains = spec["domains"]
        for k in range(n):
            host = hosts[k % len(hosts)]
            group = _HOST_GROUP[host]
            cid = f"{TAU_PREFIX[spec['tau']]}-{SUBTYPE_CODE[subtype]}-{k + 1:02d}"
            protos = _DUAL_STACK.get(cid, _PROTO_BY_GROUP[group])
            if cid in _DUAL_STACK and rng.random() > bridge_fraction:
                # gateway degraded to a single-stack relay: fewer cross-
                # generation adjacencies, i.e. a sparser interface graph
                protos = _PROTO_BY_GROUP[group]
            # Indicator draw: level and subtype set the centre of the range.
            level = AUTHORITY_LEVEL.get(cid, _LEVEL_BY_HOST[host])
            centre = 0.34 + 0.11 * level
            spread = 0.10
            q = (
                _clip(rng.gauss(centre + 0.04, spread)),        # speed
                _clip(rng.gauss(centre + 0.02, spread)),        # accuracy
                _clip(rng.gauss(centre - 0.02, spread)),        # capacity
                _clip(rng.gauss(centre + 0.00, spread)),        # coverage
                _clip(rng.gauss(centre + 0.03, spread)),        # reliability
            )
            q = tuple(round(v, 4) for v in q)
            p = supply_vector(spec["tau"], q)
            ins = tuple(Port(d, protos, o, dl) for d, o, dl in spec["ins"])
            outs = tuple(Port(d, protos, o, lt) for d, o, lt in spec["outs"])
            cost = round(_clip(0.10 + 0.18 * level + 0.22 * q[2] + 0.10 * q[4], 0.05, 1.0), 4)
            time_c = round(2.0 + 26.0 * (1.0 - q[0]) + 10.0 * (1.0 - q[4]), 2)
            cells.append(Cell(
                idx=idx, cid=cid, tau=spec["tau"], subtype=subtype,
                domain=domains[k % len(domains)], platform=host,
                level=level, group=group, q=q, p=p, ins=ins, outs=outs,
                protos=protos, cost=cost, time=time_c, load=spec["load"],
                deployable=spec["deployable"],
            ))
            idx += 1

    if drop_fraction > 0.0:
        keep = max(3, int(round(len(cells) * (1.0 - drop_fraction))))
        chosen = sorted(rng.sample(range(len(cells)), keep))
        cells = [cells[i] for i in chosen]
        for i, c in enumerate(cells):
            c.idx = i
    return cells


def domain_of_authority(cell: Cell) -> str:
    """Authority cells define the command domains; others inherit a domain."""
    return cell.domain
