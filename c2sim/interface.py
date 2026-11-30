"""Directed interface compatibility and composition feasibility.

The manuscript replaces the original symmetric condition
``iota(ci) & iota(cj) != empty`` by a directed, typed relation

    Compat(ci, cj) = 1  <=>  exists an output port o of ci and an input port i
                             of cj such that
                               (a) o.dtype and i.dtype are type-compatible,
                               (b) o.protos & i.protos != 0,
                               (c) |o.onto - i.onto| <= 1,
                               (d) o.lat_ms <= i.deadline.

A composition is *interface feasible* only if the induced directed graph admits
the three reachability structures required by a command-and-control cycle.
That is the property Proposition 2 (soundness of Psi) relies on, and the
property the old symmetric condition cannot supply.
"""

from __future__ import annotations

from typing import Dict, List, Sequence, Tuple

from .model import Cell, DT_ANY, Port

# Reachability classes -------------------------------------------------------
REACH_OK = "ok"
REACH_NO_ROOT = "no_root"
REACH_ISOLATED = "isolated_cell"
REACH_NO_CONTROL = "e_unreachable"
REACH_NO_INFO = "d_unreachable"
REACH_CMD_DISCONNECTED = "cmd_disconnected"


def port_compatible(o: Port, i: Port) -> bool:
    """Conditions (a)-(d) of the directed compatibility relation.

    ``o.lat_ms`` is the output handling delay and ``i.lat_ms`` the input
    freshness deadline; both roles share one field in :class:`~c2sim.model.Port`.
    """
    if o.dtype != DT_ANY and i.dtype != DT_ANY and o.dtype != i.dtype:
        return False
    if not (o.protos & i.protos):
        return False
    if abs(o.onto - i.onto) > 1:
        return False
    if o.lat_ms > i.lat_ms:
        return False
    return True


def cell_compatible(a: Cell, b: Cell, lat_factor: float = 1.0) -> bool:
    """True iff some output port of ``a`` can feed some input port of ``b``.

    ``lat_factor`` multiplies the output handling delay, which models link
    degradation: deadlines are fixed, so a degraded link may cease to be
    admissible.
    """
    for o in a.outs:
        for i in b.ins:
            if o.dtype != DT_ANY and i.dtype != DT_ANY and o.dtype != i.dtype:
                continue
            if not (o.protos & i.protos):
                continue
            if abs(o.onto - i.onto) > 1:
                continue
            if o.lat_ms * lat_factor > i.lat_ms:
                continue
            return True
    return False


def edge_latency(a: Cell, b: Cell, lat_factor: float = 1.0) -> float:
    """Best (minimum) latency over all admissible port pairs of a -> b."""
    best = float("inf")
    for o in a.outs:
        for i in b.ins:
            if o.dtype != DT_ANY and i.dtype != DT_ANY and o.dtype != i.dtype:
                continue
            if not (o.protos & i.protos):
                continue
            if abs(o.onto - i.onto) > 1:
                continue
            if o.lat_ms * lat_factor <= i.lat_ms and o.lat_ms * lat_factor < best:
                best = o.lat_ms * lat_factor
    return best


class InterfaceGraph:
    """Precomputed directed compatibility graph over an inventory."""

    def __init__(self, cells: Sequence[Cell], lat_factor: float = 1.0):
        self.cells = list(cells)
        self.lat_factor = float(lat_factor)
        n = len(self.cells)
        self.n = n
        self.out_mask: List[int] = [0] * n   # successors
        self.in_mask: List[int] = [0] * n    # predecessors
        self.lat: List[Dict[int, float]] = [dict() for _ in range(n)]
        edges = 0
        for i, a in enumerate(self.cells):
            for j, b in enumerate(self.cells):
                if i == j:
                    continue
                if cell_compatible(a, b, self.lat_factor):
                    self.out_mask[i] |= 1 << j
                    self.in_mask[j] |= 1 << i
                    self.lat[i][j] = edge_latency(a, b, self.lat_factor)
                    edges += 1
        self.n_edges = edges
        # Roots: authority cells (they carry command authority), highest level first.
        self.authority = [c.idx for c in self.cells if c.subtype == "authority"]
        self.sensors = [c.idx for c in self.cells if c.subtype == "detection"]
        self.decision = [c.idx for c in self.cells if c.tau == "D"]
        self.coord = [c.idx for c in self.cells if c.tau == "C"]
        self.execution = [c.idx for c in self.cells if c.tau == "E"]
        self.cmd_core = [c.idx for c in self.cells if c.tau in ("D", "C")]

    # -- basic graph operations ------------------------------------------
    def successors(self, i: int) -> int:
        return self.out_mask[i]

    def predecessors(self, i: int) -> int:
        return self.in_mask[i]

    def mask(self, ids: Sequence[int]) -> int:
        m = 0
        for i in ids:
            m |= 1 << i
        return m

    def reach(self, sources: int, allowed: int) -> int:
        """Cells reachable from ``sources`` using only cells in ``allowed``."""
        seen = sources & allowed
        frontier = seen
        out = self.out_mask
        while frontier:
            nxt = 0
            f = frontier
            while f:
                b = f & -f
                f ^= b
                nxt |= out[b.bit_length() - 1]
            frontier = nxt & allowed & ~seen
            if not frontier:
                break
            seen |= frontier
        return seen

    def reach_inv(self, sources: int, allowed: int) -> int:
        """Cells that can reach ``sources`` using only cells in ``allowed``."""
        seen = sources & allowed
        frontier = seen
        pred = self.in_mask
        while frontier:
            nxt = 0
            f = frontier
            while f:
                b = f & -f
                f ^= b
                nxt |= pred[b.bit_length() - 1]
            frontier = nxt & allowed & ~seen
            if not frontier:
                break
            seen |= frontier
        return seen

    def hops_from(self, source: int, allowed: int) -> Dict[int, int]:
        """Unweighted hop distance from ``source`` within ``allowed``."""
        dist = {source: 0}
        frontier = 1 << source
        seen = frontier
        d = 0
        while frontier:
            d += 1
            nxt = 0
            f = frontier
            while f:
                b = f & -f
                f ^= b
                nxt |= self.out_mask[b.bit_length() - 1]
            frontier = nxt & allowed & ~seen
            if not frontier:
                break
            seen |= frontier
            f = frontier
            while f:
                b = f & -f
                f ^= b
                dist[b.bit_length() - 1] = d
        return dist

    def dijkstra(self, source: int, allowed: int) -> Dict[int, float]:
        """Minimum cumulative latency from ``source`` within ``allowed``."""
        import heapq

        dist: Dict[int, float] = {source: 0.0}
        pq = [(0.0, source)]
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist.get(u, float("inf")):
                continue
            for v, w in self.lat[u].items():
                if not (allowed >> v) & 1:
                    continue
                nd = d + w
                if nd < dist.get(v, float("inf")):
                    dist[v] = nd
                    heapq.heappush(pq, (nd, v))
        return dist

    def density(self) -> float:
        n = self.n
        return self.n_edges / (n * (n - 1)) if n > 1 else 0.0

    def undirected_share(self) -> float:
        """Fraction of unordered pairs with at least one admissible direction."""
        n = self.n
        if n < 2:
            return 0.0
        pairs = 0
        seen = 0
        for i in range(n):
            for j in range(i + 1, n):
                if ((self.out_mask[i] >> j) & 1) or ((self.out_mask[j] >> i) & 1):
                    pairs += 1
        return pairs / (n * (n - 1) / 2.0)


class CompositionCheck:
    """Result of the interface-feasibility test on a selected cell set."""

    __slots__ = ("ok", "code", "root", "control_reach", "info_reach",
                 "isolated", "dist", "n_cells")

    def __init__(self):
        self.ok = False
        self.code = REACH_NO_ROOT
        self.root = -1
        self.control_reach = 0
        self.info_reach = 0
        self.isolated = 0
        self.dist: Dict[int, float] = {}
        self.n_cells = 0


def check_composition(S: int, g: InterfaceGraph, cells: Sequence[Cell]) -> CompositionCheck:
    """Test the five interface conditions I1-I5 on the selected set ``S``.

    I1  no isolated cell (an admissible path exists into or out of every cell);
    I2  every execution cell is reachable from an authority cell;
    I3  every decision cell is reachable from a detection cell;
    I4  the decision/coordination subgraph is reachable from the root authority;
    I5  the root authority cell is reachable from at least one detection cell.
    """

    r = CompositionCheck()
    n_cells = S.bit_count()
    r.n_cells = n_cells
    if n_cells == 0:
        r.code = REACH_NO_ROOT
        return r

    # Root: highest-level authority cell inside S (tie -> lowest index).
    root = -1
    best = -1
    for c in cells:
        if c.subtype == "authority" and ((S >> c.idx) & 1):
            if c.level > best:
                best = c.level
                root = c.idx
    if root < 0:
        r.code = REACH_NO_ROOT
        return r
    r.root = root

    # I1: no isolated cell.
    isolated = 0
    f = S
    while f:
        b = f & -f
        f ^= b
        i = b.bit_length() - 1
        if not ((g.out_mask[i] | g.in_mask[i]) & S & ~(1 << i)):
            isolated += 1
    r.isolated = isolated
    if isolated:
        r.code = REACH_ISOLATED
        return r

    exec_mask = g.mask(g.execution) & S
    dec_mask = g.mask(g.decision) & S
    sens_mask = g.mask(g.sensors) & S
    cmd_mask = g.mask(g.cmd_core) & S

    # I2: control reachability of execution cells.
    ctrl = g.reach(1 << root, S)
    r.control_reach = ctrl
    if exec_mask & ~ctrl:
        r.code = REACH_NO_CONTROL
        return r

    # I3: information reachability of decision cells.
    info = g.reach(sens_mask, S) if sens_mask else 0
    r.info_reach = info
    if dec_mask & ~info:
        r.code = REACH_NO_INFO
        return r

    # I4: command core reachable from the root.
    if cmd_mask & ~ctrl:
        r.code = REACH_CMD_DISCONNECTED
        return r

    # I5: root informed by some sensor.
    if not ((1 << root) & info):
        r.code = REACH_NO_INFO
        return r

    r.dist = g.dijkstra(root, S)
    r.ok = True
    r.code = REACH_OK
    return r


def legacy_feasible(S: int, cells: Sequence[Cell], protos=None) -> bool:
    """The original symmetric condition, kept for the representation ablation.

    True iff every pair of selected cells shares at least one protocol stack,
    i.e. the pairs have "some common interface information".  This is the
    condition the previous manuscript used.  It ignores direction, data type
    and timing, hence it is necessary but not sufficient for a connectable
    composition -- which is the point of Proposition 1.  The pairwise test is
    executed on precomputed integer masks so that it stays cheap inside a
    search loop.
    """

    ids = [i for i in range(len(cells)) if (S >> i) & 1]
    if len(ids) < 2:
        return True
    if protos is None:
        protos = [c.protos for c in cells]
    for a in range(len(ids)):
        pa = protos[ids[a]]
        for b in range(a + 1, len(ids)):
            if not (pa & protos[ids[b]]):
                return False
    return True
