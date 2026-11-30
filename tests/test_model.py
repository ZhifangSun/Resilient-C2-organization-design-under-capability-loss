"""Regression tests for the two results the review found incorrect.

Run with:  python -m unittest discover -s tests
"""

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from c2sim.interface import InterfaceGraph
from c2sim.model import PLATFORM_BY_ID, build_inventory
from c2sim.objectives import normalise_supply, pack_assign, pack_feasible
from c2sim.organization import HStruct, Organization, generate, validate



def reference_mask(cells, graph, plats, h=None):
    """Largest capacity-feasible composition that the operator accepts."""

    from c2sim.objectives import Problem, Weights
    h = h or HStruct()
    n = len(cells)
    mask = (1 << n) - 1
    pb = Problem(cells, graph, plats, [(0.05, 0.05, 0.05)] * 5, Weights(), h)
    for _ in range(n):
        org = generate(mask, graph, cells, plats, h)
        if org is not None:
            return mask, org
        ok, _ = pb.capacity_ok(mask)
        movable = [i for i in range(n) if (mask >> i) & 1 and cells[i].deployable]
        if not movable:
            break
        if not ok:
            movable.sort(key=lambda i: sum(cells[i].p) / (cells[i].cost + 0.05))
            mask &= ~(1 << movable[0])
        else:
            mask &= ~(1 << movable[-1])
    return mask, generate(mask, graph, cells, plats, h)


class TestPacking(unittest.TestCase):
    def test_review_counterexample_is_infeasible(self):
        # cap 5 + 5, loads 4 + 4 + 2: aggregate fits, no allocation exists
        self.assertFalse(pack_feasible([4.0, 4.0, 2.0], [5.0, 5.0]))

    def test_feasible_allocation_is_found(self):
        a = pack_assign([4.0, 4.0, 1.0, 1.0], [5.0, 5.0])
        self.assertIsNotNone(a)
        load = [0.0, 0.0]
        for item, b in zip([4.0, 4.0, 1.0, 1.0], a):
            load[b] += item
        self.assertTrue(all(v <= 5.0 + 1e-9 for v in load))

    def test_half_unit_items(self):
        self.assertTrue(pack_feasible([0.5] * 20, [3.5, 3.5, 3.5]))
        self.assertFalse(pack_feasible([2.0, 2.0, 2.0], [3.0, 3.0]))


class TestOrganization(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cells = build_inventory()
        normalise_supply(cells)
        cls.cells = cells
        cls.graph = InterfaceGraph(cells)
        cls.plats = {k: copy.copy(v) for k, v in PLATFORM_BY_ID.items()}
        cls.full = (1 << len(cells)) - 1
        cls.mask, _ = reference_mask(cells, cls.graph, cls.plats)

    def test_span_control_preserves_constraints(self):
        """For every k_max the produced tree must satisfy C1--C4, C7 and C8."""
        for k_max in (5, 4, 3, 2):
            org = generate(self.mask, self.graph, self.cells, self.plats,
                           HStruct(k_max=k_max))
            self.assertIsNotNone(org, f"k_max={k_max} failed")
            rep = org.report
            bad = [v for v in rep.violations if v != "C6_platform_capacity"]
            self.assertEqual(bad, [], f"k_max={k_max} produced {bad}")
            self.assertLessEqual(rep.max_span, k_max)

    def test_commander_reachability(self):
        org = generate(self.mask, self.graph, self.cells, self.plats, HStruct())
        self.assertIsNotNone(org)
        self.assertGreater(org.report.n_entities, 3)
        self.assertLessEqual(org.report.depth, 3)

    def test_full_inventory_is_reported_not_crashed(self):
        from c2sim.organization import LAST_STATUS
        org = generate(self.full, self.graph, self.cells, self.plats, HStruct())
        self.assertIsNone(org)
        self.assertIn(LAST_STATUS["status"], ("infeasible", "timeout", "construction"))


if __name__ == "__main__":
    unittest.main()

class TestLinkParticipation(unittest.TestCase):
    """C8 must reject an organization that keeps C1--C7 but leaves a cell isolated."""

    @classmethod
    def setUpClass(cls):
        cells = build_inventory()
        normalise_supply(cells)
        cls.cells = cells
        cls.graph = InterfaceGraph(cells)
        cls.plats = {k: copy.copy(v) for k, v in PLATFORM_BY_ID.items()}
        cls.full = (1 << len(cells)) - 1

    def _isolated_cell(self, mask):
        """A cell in ``mask`` that no other cell of ``mask`` can reach."""

        for c in range(len(self.cells)):
            if self.cells[c].subtype in ("authority",):
                continue
            if not (self.graph.predecessors(c) & mask):
                return c
        return None

    def test_isolated_cell_is_rejected(self):
        """A selected cell that nothing in the composition reaches must fail C8.

        The organization is the one the operator produced; only the selected set
        is changed, by dropping every cell that had an edge into one target cell.
        C1--C5, C6 and C7 are untouched, so a failure here isolates C8.
        """

        mask, org = reference_mask(self.cells, self.graph, self.plats)
        if org is None:
            self.skipTest("no feasible reference composition")

        target = None
        for c in range(len(self.cells)):
            if not (mask >> c) & 1:
                continue
            if self.cells[c].subtype == "authority":
                continue
            if self.graph.predecessors(c) & mask:
                target = c
                break
        if target is None:
            self.skipTest("no cell with an incoming edge")

        feeders = self.graph.predecessors(target) & mask
        reduced = mask & ~feeders
        broken = Organization(copy.deepcopy(org.entities), org.root, dict(org.assignment),
                              dict(org.platform_of), list(org.info_edges), reduced, org.report)

        rep = validate(broken, self.graph, self.cells, self.plats, HStruct())
        self.assertIn("C8_link_participation", rep.violations)

    def test_c8_holds_for_generated_organizations(self):
        mask, org = reference_mask(self.cells, self.graph, self.plats)
        if org is None:
            self.skipTest("no feasible reference composition")
        self.assertNotIn("C8_link_participation", org.report.violations)

class TestRootReservation(unittest.TestCase):
    """A second maximal-level authority cell in the root's domain must not be
    reserved, otherwise the operator would report infeasibility for a feasible
    composition."""

    @classmethod
    def setUpClass(cls):
        cls.cells = build_inventory()
        normalise_supply(cls.cells)
        cls.plats = {k: copy.copy(v) for k, v in PLATFORM_BY_ID.items()}

    def test_second_authority_cell_stays_with_its_domain(self):
        from c2sim.interface import InterfaceGraph

        cells = copy.deepcopy(self.cells)
        ada = [i for i, c in enumerate(cells) if c.tau == "D" and c.domain == "ADA"]
        self.assertGreaterEqual(len(ada), 2)
        for i in ada[:2]:
            cells[i].subtype = "authority"
            cells[i].level = 3

        graph = InterfaceGraph(cells)
        mask, _ = reference_mask(cells, graph, self.plats)
        org = generate(mask, graph, cells, self.plats, HStruct())
        self.assertIsNotNone(org, "a feasible composition was reported infeasible")
        self.assertTrue(org.report.valid)

        root = next(e for e in org.entities if e.is_root)
        reserved = [i for i in root.cells if cells[i].tau == "D"]
        self.assertTrue(reserved, "the root must keep a decision cell")
        # every demand domain keeps a decision cell of its own
        for e in org.entities:
            if e.kind != "command":
                continue
            self.assertTrue(any(cells[i].tau == "D" for i in e.cells),
                            f"entity {e.eid} lost its decision cell")
