"""Organizational generation operator Psi and the structural validity test.

The manuscript replaces the four informal reconfiguration rules by an explicit
construction from a capability composition to a command-and-control
organization, together with seven structural constraints C1-C7 that the
construction must satisfy.  :func:`generate` implements the operator;
:func:`validate` is an independent checker used by the experiments to measure
how often a generated organization is structurally valid.

Organization tuple (Section IV-A)
--------------------------------
O = (E, T_cmd, A, F, Pi, rho) where
  E     finite set of organizational entities;
  T_cmd parent map (command tree), root = joint command node;
  A     authority relation induced by T_cmd and the authority level of the
        decision cells hosted by each entity;
  F     information-flow relation, one directed channel per command edge;
  Pi    cell -> platform assignment respecting platform capacity;
  rho   role assignment (commander, staff, execution element) implied by E.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .interface import CompositionCheck, InterfaceGraph, check_composition
from .model import Cell, Platform

# ---------------------------------------------------------------------------
# Structural constraints
# ---------------------------------------------------------------------------
V_SINGLE_PARENT = "C1_single_parent"
V_ACYCLIC = "C2_acyclic"
V_SPAN = "C3_span"
V_AUTHORITY = "C4_authority_monotone"
V_CMD_INFO = "C5_cmd_info_consistent"
V_CAPACITY = "C6_platform_capacity"
V_COVERAGE = "C7_cell_coverage"
V_LINK = "C8_link_participation"
V_ROOT_AUTH = "C1_root_authority"

# Outcome of the most recent call to generate().
LAST_STATUS = {"status": "valid", "reason": ""}
PSI_COUNTS = {"valid": 0, "infeasible": 0, "timeout": 0, "construction": 0}
ASSIGN_STATS = {"nodes": 0, "max": 0, "calls": 0}
CMD_NODE_LIMIT = 20000   # budget for the commander assignment search


@dataclass
class HStruct:
    """Structural hyper-parameters H_struct of the organization."""

    k_max: int = 5
    depth_max: int = 3
    level_max: int = 3
    conn_tau_ms: float = 260.0


@dataclass
class Entity:
    eid: int
    level: int
    parent: int
    domain: str
    platform: str
    cells: List[int] = field(default_factory=list)
    kind: str = "command"      # 'root' | 'command' | 'component'
    domains: Tuple[str, ...] = ()   # demand domains this entity covers

    @property
    def domain_set(self) -> Tuple[str, ...]:
        return self.domains or (self.domain,)

    @property
    def is_root(self) -> bool:
        return self.parent < 0


@dataclass
class Organization:
    entities: List[Entity]
    root: int
    assignment: Dict[int, int]
    platform_of: Dict[int, str]
    info_edges: List[Tuple[int, int, float]]
    selected: int
    report: "StructReport"

    def command_edges(self) -> List[Tuple[int, int]]:
        return [(e.parent, e.eid) for e in self.entities if not e.is_root]

    def cell_set(self) -> int:
        return self.selected


@dataclass
class StructReport:
    valid: bool
    violations: List[str]
    n_entities: int
    depth: int
    max_span: int
    n_cells: int
    n_command_edges: int
    redundancy: float
    mean_info_latency: float
    cross_platform_share: float
    unresolved: int


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
_SUBTYPE_RANK = {"authority": 4, "coa": 3, "assessment": 2, "fusion": 1}


def _commander_key(c: Cell) -> Tuple[int, int, int]:
    return (_SUBTYPE_RANK.get(c.subtype, 0), c.level, -c.idx)


_COMPONENT = {
    "aircraft carrier": "surface", "guided-missile cruiser": "surface",
    "guided-missile destroyer": "surface", "attack submarine": "subsurface",
    "combat support ship": "logistics", "strike squadron": "air",
    "electronic-warfare squadron": "air", "antisubmarine squadron": "air",
    "airborne early-warning squadron": "air",
}

_LEVEL_OF_COMPONENT = {"surface": 1, "subsurface": 1, "air": 1, "logistics": 1}


def _path_latency(g: InterfaceGraph, s: int, t: int, allowed: int) -> float:
    if s == t:
        return 0.0
    return g.dijkstra(s, allowed).get(t, float("inf"))


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------
def generate(S: int, g: InterfaceGraph, cells: Sequence[Cell],
             platforms: Dict[str, Platform], h: Optional[HStruct] = None,
             check: Optional[CompositionCheck] = None) -> Optional[Organization]:
    """Psi: capability composition -> organization (Section IV-C, Algorithm 2).

    Returns ``None`` when the composition is not interface feasible or contains
    no authority cell.  The command tree has at most ``h.depth_max`` levels:
    joint command node -> functional command node -> force-component unit.
    """

    h = h or HStruct()
    chk = check or check_composition(S, g, cells)
    members = [i for i in range(len(cells)) if (S >> i) & 1]
    by_dom: Dict[str, List[int]] = {}
    for i in members:
        by_dom.setdefault(cells[i].domain, []).append(i)

    auth = [i for i in members if cells[i].subtype == "authority"]
    if not auth:
        # C1 requires kappa(r) to be an authority cell.  If Gamma has none, no
        # organization over it can satisfy C1, so this is a proof of
        # infeasibility, not a construction failure.
        LAST_STATUS["status"] = "infeasible"
        LAST_STATUS["reason"] = "no_authority"
        PSI_COUNTS["infeasible"] = PSI_COUNTS.get("infeasible", 0) + 1
        return None
    # The root commander must reach every selected cell, otherwise C8 cannot
    # hold for any organization over this composition (Proposition 3(a)).  The
    # choice is therefore restricted to authority cells with full reachability;
    # when none exists the composition is infeasible, and that is a proof, not a
    # construction failure.
    sens = g.mask(g.sensors) & S
    from_sensor = g.reach(sens, S) if sens else 0
    reaching = [i for i in auth if g.reach(1 << i, S) == S and (from_sensor >> i) & 1]
    if not reaching:
        LAST_STATUS["status"] = "infeasible"
        LAST_STATUS["reason"] = "no_root_reaches_all"
        PSI_COUNTS["infeasible"] = PSI_COUNTS.get("infeasible", 0) + 1
        return None
    auth = reaching
    top = max(cells[i].level for i in auth)

    # The root entity holds every authority cell at the maximal level, so those
    # cells cannot also serve as the decision cell of a functional entity.  A
    # candidate is admissible only when every demand domain keeps a decision
    # cell outside that reserved set, otherwise the domain could not have a
    # functional entity satisfying C7.
    demand_domains = sorted({cells[i].domain for i in members} - {"C2"})
    admissible = []
    for cand in [i for i in auth if cells[i].level == top]:
        # only the chosen commander is reserved, so a domain loses a candidate
        # only when the commander itself is its last decision cell
        ok = True
        for d in demand_domains:
            dec = [i for i in members if cells[i].tau == "D" and cells[i].domain == d]
            if dec and all(i == cand for i in dec):
                ok = False
                break
        if ok:
            admissible.append(cand)
    if not admissible:
        LAST_STATUS["status"] = "infeasible"
        LAST_STATUS["reason"] = "reserved_decision_cells"
        PSI_COUNTS["infeasible"] = PSI_COUNTS.get("infeasible", 0) + 1
        return None
    root_cells = [i for i in admissible]
    # The joint command node sits on the carrier when one is available.
    root_cells.sort(key=lambda i: (0 if platforms[cells[i].platform].kind == "aircraft carrier" else 1,
                                   cells[i].idx))
    r_star = root_cells[0]   # the root commander is this cell, not a re-ranking

    entities: List[Entity] = []
    counter = [0]

    def new_entity(level: int, parent: int, domain: str, platform: str,
                   cids: Sequence[int], kind: str) -> Entity:
        e = Entity(counter[0], level, parent, domain, platform, list(cids), kind, (domain,))
        counter[0] += 1
        entities.append(e)
        return e

    assignment: Dict[int, int] = {}
    # The joint core keeps the chosen commander and the C2-domain authority
    # cells; authority cells that carry a demand-domain label are left for that
    # domain's functional entity, so reserving the commander cannot strip a
    # domain of its decision cell.
    joint_cells = [r_star] + [i for i in auth
                              if i != r_star and cells[i].level == top
                              and cells[i].domain == "C2"]
    root = new_entity(h.level_max, -1, "C2", cells[r_star].platform,
                      joint_cells, "root")
    for i in joint_cells:
        assignment[i] = root.eid
    reserved = {r_star}

    # ---- functional command nodes --------------------------------------
    domain_ent: Dict[str, Entity] = {}
    for dom in sorted(by_dom):
        if dom == "C2":
            continue
        d_cells = [i for i in by_dom[dom] if cells[i].tau == "D" and i not in reserved]
        if not d_cells:
            continue
        cmd = max(d_cells, key=lambda i: _commander_key(cells[i]))
        ent = new_entity(h.level_max - 1, root.eid, dom, cells[cmd].platform,
                         d_cells, "command")
        domain_ent[dom] = ent
        for i in d_cells:
            assignment[i] = ent.eid

    # Lower-level authority cells command the functional node on their own
    # platform when one exists, otherwise they join the joint command node.
    for i in auth:
        if i in assignment:
            continue
        target = None
        for ent in domain_ent.values():
            if ent.platform == cells[i].platform and not any(
                    cells[j].subtype == "authority" for j in ent.cells):
                target = ent
                break
        if target is None and domain_ent:
            target = min(domain_ent.values(), key=lambda e: len(e.cells))
        target = target or root
        target.cells.append(i)
        assignment[i] = target.eid

    # ---- execution cells -> force-component units -----------------------
    for i in members:
        if cells[i].tau != "E" or i in assignment:
            continue
        ent = domain_ent.get(cells[i].domain)
        if ent is None:
            # No functional command node for this domain: the element is
            # commanded directly by the joint node (e.g. the support ship).
            ent = root
        elif not ent.cells:
            ent = root
        comp = _COMPONENT.get(platforms[cells[i].platform].kind, "surface")
        child = None
        for e in entities:
            if e.parent == ent.eid and e.kind == "component" and e.domain == comp:
                child = e
                break
        if child is None:
            child = new_entity(1, ent.eid, comp, cells[i].platform, [], "component")
        child.cells.append(i)
        assignment[i] = child.eid

    # ---- coordination cells --------------------------------------------
    # Rule R3 (Algorithm 2): the command-relationship, synchronisation and
    # conflict-resolution cells form the joint coordination layer.  A cell at
    # authority level 3 is hosted by the joint command node; one at level <= 2
    # is hosted by the functional or component node on the same platform.
    # Information-flow cells are transport assets and are attached to the node
    # that holds the corresponding platform segment, which keeps the path to
    # the parent node short.
    for i in members:
        if cells[i].tau != "C" or i in assignment:
            continue
        c = cells[i]
        if c.subtype == "info_flow":
            same = [e for e in entities if e.platform == c.platform]
            target = min(same, key=lambda e: (e.level, -len(e.cells))) if same else root
        elif c.level >= h.level_max:
            target = root
        else:
            same = [e for e in entities
                    if e.platform == c.platform and not e.is_root and e.kind == "command"]
            if not same:
                same = [e for e in entities if e.platform == c.platform and not e.is_root]
            target = min(same, key=lambda e: -len(e.cells)) if same else root
        assignment[i] = target.eid
        target.cells.append(i)

    # ---- span control ---------------------------------------------------
    for _pass in range(8 * max(1, len(entities))):
        children: Dict[int, List[Entity]] = {}
        for e in entities:
            if not e.is_root:
                children.setdefault(e.parent, []).append(e)
        over = [pid for pid, kids in children.items() if len(kids) > h.k_max]
        if not over:
            break
        pid = max(over, key=lambda p: len(children[p]))
        kids = children[pid]
        by_level: Dict[int, List[Entity]] = {}
        for e in kids:
            by_level.setdefault(e.level, []).append(e)
        pool = None
        for lv in sorted(by_level, reverse=True):
            if len(by_level[lv]) >= 2:
                pool = by_level[lv]
                break
        if pool is None:
            break
        a = min(pool, key=lambda e: len(e.cells))
        pool.remove(a)
        b = min(pool, key=lambda e: len(e.cells))
        pool.remove(b)
        merged_kind = "command" if a.kind == "command" and b.kind == "command" else "component"
        comp = new_entity(a.level, pid, a.domain, a.platform,
                          a.cells + b.cells, merged_kind)
        comp.domains = tuple(sorted(set(a.domain_set) | set(b.domain_set)))
        for e in entities:
            if e.parent in (a.eid, b.eid):
                e.parent = comp.eid
        for i in comp.cells:
            assignment[i] = comp.eid
        entities.remove(a)
        entities.remove(b)

    # ---- platform assignment (Pi) --------------------------------------
    # Hardware cells stay on their host.  Software cells are packed into the
    # residual capacities by the exact packer, so Psi only reports a C6
    # violation when the composition is genuinely not packable.
    from .objectives import pack_try

    platform_of: Dict[int, str] = {}
    used: Dict[str, float] = {}
    movable: List[int] = []
    for ent in entities:
        for i in ent.cells:
            c = cells[i]
            if c.deployable:
                movable.append(i)
            else:
                platform_of[i] = c.platform
                used[c.platform] = used.get(c.platform, 0.0) + c.load

    pids = [pid for pid, p in platforms.items() if p.alive]
    caps = [max(0.0, platforms[pid].cap - used.get(pid, 0.0)) for pid in pids]
    items = [cells[i].load for i in movable]
    assign, pack_status = pack_try(items, caps)
    if assign is None:
        LAST_STATUS["status"] = ("timeout" if pack_status == "timeout" else "infeasible")
        LAST_STATUS["reason"] = "packing"
        PSI_COUNTS[LAST_STATUS["status"]] = PSI_COUNTS.get(LAST_STATUS["status"], 0) + 1
        return None
    for k, i in enumerate(movable):
        platform_of[i] = pids[assign[k]]

    # ---- command realisation: complete assignment over the tree ---------
    # The commander of an entity must be a decision cell that its parent's
    # commander can reach.  Choosing the highest-ranked candidate greedily is
    # not complete: a lower-ranked cell may be the only one that keeps the
    # subtree assignable.  The assignment is therefore a backtracking search.
    # It is complete because, once a commander is fixed, the subtrees of an
    # entity are independent, so no cross-subtree constraint is lost.
    by_eid = _by_eid(entities)
    commander: Dict[int, int] = {}
    commander[root.eid] = r_star

    # parent-first order of every non-root entity; component entities take their
    # parent's commander and therefore do not branch
    order: List[int] = []
    frontier = [root.eid]
    while frontier:
        nxt: List[int] = []
        for eid in frontier:
            for e in entities:
                if e.parent == eid:
                    order.append(e.eid)
                    nxt.append(e.eid)
        frontier = nxt

    info_edges: List[Tuple[int, int, float]] = []
    budget = {"nodes": 0}
    dist_cache: Dict[Tuple[int, int], Dict[int, float]] = {}

    def search(k: int, plan: List[Tuple[int, int, float]]) -> bool:
        """Assign entities order[k:]; complete enumeration of the candidate space."""

        if k == len(order):
            return True
        eid = order[k]
        ent = by_eid[eid]
        pc = commander[ent.parent]
        if ent.kind == "component":
            commander[eid] = pc                 # inherits, no branching
            plan.append((eid, pc, 0.0))
            if search(k + 1, plan):
                return True
            plan.pop()
            return False
        key = (eid, pc)
        dist = dist_cache.get(key)
        if dist is None:
            dist = g.dijkstra(pc, S)
            dist_cache[key] = dist
        cands = [c for c in sorted(ent.cells, key=lambda i: _commander_key(cells[i]), reverse=True)
                 if c == pc or c in dist]
        for c in cands:
            budget["nodes"] += 1
            if budget["nodes"] > CMD_NODE_LIMIT:
                raise TimeoutError
            commander[eid] = c
            plan.append((eid, c, 0.0 if c == pc else dist[c]))
            if search(k + 1, plan):
                return True
            plan.pop()
        return False

    ASSIGN_STATS["calls"] = ASSIGN_STATS.get("calls", 0) + 1
    plan: List[Tuple[int, int, float]] = []
    try:
        ok = search(0, plan)
    except TimeoutError:
        LAST_STATUS["status"] = "timeout"
        LAST_STATUS["reason"] = "commander"
        PSI_COUNTS["timeout"] = PSI_COUNTS.get("timeout", 0) + 1
        return None
    ASSIGN_STATS["nodes"] = ASSIGN_STATS.get("nodes", 0) + budget["nodes"]
    ASSIGN_STATS["max"] = max(ASSIGN_STATS.get("max", 0), budget["nodes"])
    if not ok:
        LAST_STATUS["status"] = "construction"
        LAST_STATUS["reason"] = "commander"
        PSI_COUNTS["construction"] = PSI_COUNTS.get("construction", 0) + 1
        return None
    for eid, c, latency in plan:
        commander[eid] = c
        info_edges.append((by_eid[eid].parent, eid, latency))

    LAST_STATUS["status"] = "valid"
    LAST_STATUS["reason"] = ""
    PSI_COUNTS["valid"] = PSI_COUNTS.get("valid", 0) + 1
    tmp = Organization(entities, root.eid, assignment, platform_of, info_edges, S,
                       StructReport(True, [], 0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0))
    tmp.report = validate(tmp, g, cells, platforms, h, S)
    return tmp


def _by_eid(entities: Sequence[Entity]) -> Dict[int, Entity]:
    return {e.eid: e for e in entities}


# ---------------------------------------------------------------------------
# Validation (independent of the construction)
# ---------------------------------------------------------------------------
def validate(O: Organization, g: InterfaceGraph, cells: Sequence[Cell],
             platforms: Dict[str, Platform], h: Optional[HStruct] = None,
             S: Optional[int] = None) -> StructReport:
    """Check C1-C7 and compute structural metrics."""

    h = h or HStruct()
    S = O.selected if S is None else S
    viol: List[str] = []
    ents = O.entities
    by_eid = _by_eid(ents)
    roots = [e for e in ents if e.is_root]

    if len(roots) != 1:
        viol.append(V_SINGLE_PARENT)
    root = roots[0] if roots else None
    for e in ents:
        if not e.is_root and by_eid.get(e.parent) is None:
            viol.append(V_SINGLE_PARENT)
            break

    if root is not None and root.cells:
        rc = max(root.cells, key=lambda i: _commander_key(cells[i]))
        if cells[rc].subtype != "authority":
            viol.append(V_ROOT_AUTH)

    depth = 0
    for e in ents:
        d, cur, seen = 0, e, set()
        while not cur.is_root:
            if cur.eid in seen or d > len(ents):
                viol.append(V_ACYCLIC)
                break
            seen.add(cur.eid)
            nxt = by_eid.get(cur.parent)
            if nxt is None:
                break
            cur = nxt
            d += 1
        depth = max(depth, d + 1)
    if depth > h.depth_max:
        viol.append(V_ACYCLIC)

    span: Dict[int, int] = {}
    for e in ents:
        if not e.is_root:
            span[e.parent] = span.get(e.parent, 0) + 1
    max_span = max(span.values()) if span else 0
    if max_span > h.k_max:
        viol.append(V_SPAN)

    for e in ents:
        if e.is_root:
            continue
        p = by_eid.get(e.parent)
        if p is not None and p.level <= e.level:
            viol.append(V_AUTHORITY)
            break

    unresolved = 0
    lats: List[float] = []
    dist_cache: Dict[int, Dict[int, float]] = {}   # one computation per distinct commander
    for e in ents:
        if e.is_root:
            continue
        p = by_eid.get(e.parent)
        if p is None or not p.cells or not e.cells:
            unresolved += 1
            continue
        src = max(p.cells, key=lambda i: _commander_key(cells[i]))
        if e.kind == "component":
            # inherits its parent's commander, so the channel is internal
            lats.append(0.0)
            continue
        dst = max(e.cells, key=lambda i: _commander_key(cells[i]))
        if src == dst:
            lats.append(0.0)
            continue
        d = dist_cache.get(src)
        if d is None:
            d = g.dijkstra(src, S)
            dist_cache[src] = d
        if dst in d:
            lats.append(d[dst])
        else:
            unresolved += 1
    if unresolved:
        viol.append(V_CMD_INFO)

    load: Dict[str, float] = {}
    for i, pid in O.platform_of.items():
        c = cells[i]
        if pid not in platforms or not platforms[pid].alive:
            viol.append(V_CAPACITY)
            break
        load[pid] = load.get(pid, 0.0) + c.load
    if any(load.get(pid, 0.0) > platforms[pid].cap + 1e-9 for pid in load):
        viol.append(V_CAPACITY)

    assigned: Dict[int, int] = {}
    for e in ents:
        for i in e.cells:
            assigned[i] = assigned.get(i, 0) + 1
    for i in range(len(cells)):
        if (S >> i) & 1 and assigned.get(i, 0) != 1:
            viol.append(V_COVERAGE)
            break
    if any(not e.cells for e in ents if not e.is_root):
        viol.append(V_COVERAGE)
    # a functional entity must hold at least one decision cell
    for e in ents:
        if e.kind not in ("command", "root"):
            continue
        if not any(cells[i].tau == "D" for i in e.cells):
            viol.append(V_COVERAGE)
            break

    # C8: every selected cell participates in the communication network
    if root is not None and S:
        rc_cells = [i for i in root.cells if (S >> i) & 1]
        if not rc_cells:
            viol.append(V_LINK)
        else:
            rc = max(rc_cells, key=lambda i: _commander_key(cells[i]))
            if g.reach(1 << rc, S) != S:
                viol.append(V_LINK)
            sens = g.mask(g.sensors) & S
            dec = g.mask(g.decision) & S
            if sens and (dec & ~g.reach(sens, S)):
                viol.append(V_LINK)

    redundancy = _redundancy(O, g, S, cells)
    cross = _cross_platform_share(O, cells)
    n_cmd = sum(1 for e in ents if not e.is_root)

    return StructReport(
        valid=not viol, violations=sorted(set(viol)), n_entities=len(ents),
        depth=depth, max_span=max_span, n_cells=S.bit_count(),
        n_command_edges=n_cmd, redundancy=round(redundancy, 4),
        mean_info_latency=round(sum(lats) / len(lats), 2) if lats else 0.0,
        cross_platform_share=round(cross, 4), unresolved=unresolved,
    )


def _redundancy(O: Organization, g: InterfaceGraph, S: int, cells: Sequence[Cell]) -> float:
    """Share of command edges that survive removal of one coordination cell."""

    if not O.info_edges:
        return 1.0
    coord = [c.idx for c in cells if c.tau == "C" and (S >> c.idx) & 1]
    if not coord:
        return 0.0
    sample = coord[:6]
    survived, total = 0, 0
    by_eid = _by_eid(O.entities)
    for (u, v, _lat) in O.info_edges:
        pu, pv = by_eid.get(u), by_eid.get(v)
        if pu is None or pv is None or not pu.cells or not pv.cells:
            continue
        src = max(pu.cells, key=lambda i: _commander_key(cells[i]))
        dst = max(pv.cells, key=lambda i: _commander_key(cells[i]))
        for c in sample:
            total += 1
            if dst in g.dijkstra(src, S & ~(1 << c)):
                survived += 1
    return survived / total if total else 0.0


def _cross_platform_share(O: Organization, cells: Sequence[Cell]) -> float:
    if not O.entities:
        return 0.0
    n = sum(1 for e in O.entities
            if len({O.platform_of.get(i, cells[i].platform) for i in e.cells}) > 1)
    return n / len(O.entities)


# ---------------------------------------------------------------------------
# Structural distance between two organizations (Section IV-F)
# ---------------------------------------------------------------------------
def structural_change(O1: Optional[Organization], O2: Organization) -> float:
    """Normalised edit distance between two organizations.

    Weighted symmetric difference of (i) command relations, (ii) hosting
    relations and (iii) entity membership.  Range [0,1]; 1 means "nothing in
    common".
    """

    if O1 is None:
        return 1.0

    def _dist(a: set, b: set) -> float:
        u = a | b
        return (len(a ^ b) / len(u)) if u else 0.0

    rel = _dist(set(O1.command_edges()), set(O2.command_edges()))
    host = _dist(set(O1.platform_of.items()), set(O2.platform_of.items()))
    memb = _dist(set(O1.assignment.items()), set(O2.assignment.items()))
    return round(0.5 * rel + 0.2 * host + 0.3 * memb, 6)


def relation_change(O1: Optional[Organization], O2: Organization) -> float:
    """Share of command relations that changed (used for V_struct)."""

    if O1 is None:
        return 1.0
    e1 = set(O1.command_edges())
    e2 = set(O2.command_edges())
    u = e1 | e2
    return (len(e1 ^ e2) / len(u)) if u else 0.0

