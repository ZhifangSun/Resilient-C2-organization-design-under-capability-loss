# Recent-method external baselines — first (common-engine) protocol — SUPERSEDED

> **Superseded for Table 8.** After the objection that sharing the proposed
> system's repair, validator and generation machinery gave the external methods
> the proposal's advantages, the comparison was re-run standalone; see
> `standalone_method_baselines.md`. This file is kept as the record of the
> earlier common-engine objective-model comparison only.

Two recent public C2-architecture-optimisation models are added to the external
comparison as `PGQ` and `ALCARO`. They are re-implementations of the **published
objective/constraint model on the capability-cell representation**, not ports of
the authors' code. The original encodings (MAV/UAV relation matrices; C2-unit
collaboration graph) have no counterpart in our problem, so the operator-level
details are not reproduced; the search budget, need for the same Ψ engine,
validator and repair, and reporting of the same assessment metrics are matched.

Sources
- X. Wang and Y. Cao, "An Optimization Method for Manned/Unmanned Aerial Vehicle
  Collaborative Operation System Architecture Based on PGQNSGA-II", Aerospace
  11(12):1003, 2024, doi:10.3390/aerospace11121003 (open access).
- J.-w. Wang, Q. Zhang and C.-s. Pan, "Optimization method of C2 system
  architecture based on ALCARO", Journal of Supercomputing 81:330, 2025,
  doi:10.1007/s11227-024-06768-5 (abstract and published description).

## PGQ (Wang & Cao 2024)

Published model: constrain the architecture to satisfy mission-activity and
payload requirements; maximise three objectives — overall system effectiveness,
command-and-control performance (performance / decision load), and system
execution performance (execution performance / communication load). Solve with
a preference-guided quantum NSGA-II and select the solution at minimum
Euclidean distance from the ideal point.

Mapping used here:
- decision variable: cell-composition mask over the 51-cell inventory;
- objective 1, overall system effectiveness: priority-weighted effectiveness
  `ev.eff` (geometric mean of D/C/E coverage per demand domain);
- objective 2, C2 performance: priority-weighted coordination-dimension
  coverage;
- objective 3, execution performance: priority-weighted execution-dimension
  coverage;
- constraints: interface feasibility, platform capacity, coverage and the
  eight structural rules (through the shared repair / Ψ / validator);
- solver: 3-objective NSGA-II (pop 20, 120 generations), knee point of the first
  Pareto front by normalised distance to the ideal point;
- budget: about 2400 evaluations per solve, comparable to PM (~9550 over the
  four stages).

Not reproduced: the quantum chromosome (amplitudes over relation matrices
RE1/RE2) and the preference-guided quantum gate. These encode MAV/UAV
collaboration/command matrices that do not exist in the cell representation.

## ALCARO (Wang et al. 2025)

Published model: a mission-driven C2 system architecture optimisation model
with a collaborative connection degree and an invulnerability criterion, solved
with an improved artificial rabbit optimisation algorithm (adaptive inertia
weight, Lévy flight and chaotic opposite-based learning; ALCARO).

Mapping used here:
- decision variable: thresholded continuous position (cell composition);
- mission matching: priority-weighted effectiveness `ev.eff`;
- collaborative connection degree: `report.cross_platform_share` (share of
  entities whose cells span more than one platform);
- invulnerability: `report.redundancy` (share of command edges that survive
  removal of one coordination cell);
- objective: equal weights on the three [0,1]-bounded terms;
- solver: 20 rabbits, 120 iterations, artificial-rabbit detour-foraging /
  random-hiding updates, adaptive inertia weight, Lévy flight and chaotic
  opposite-based learning, greedy selection; positions clipped to [0,1] and
  thresholded at 0.5 before repair;
- budget: about 2400 evaluations per solve.

Not reproduced: exact formulas/parameter values of the published ALCARO
operators (only the abstract-level description was accessible); the equal
weighting is a transparent choice because the paper's weights are not stated in
the accessible description.

## Files

- `c2sim/recent_baselines.py`: `PGQNSGA2`, `ALCARO` classes.
- `c2sim/runner.py`: `make_method` registers `PGQ` and `ALCARO`.
- `scripts/run_recent_external.py`: runs 30 paired seeds on the base
  (public-data-grounded CSG) scenario and writes
  `results/raw/external_PGQ.csv`, `results/raw/external_ALCARO.csv`.
- `scripts/build_external_table.py`: rebuilds `tab_external.tex` with all four
  external methods.

## Caveat

These are **model-level re-implementations**. The comparison is fair as a
reference point for objective models in the same composition space, not as a
claim about the original methods' performance in their original settings.


## Results on the base scenario (30 paired seeds)

| Method | Completion | Delta vs proposal | 95% CI | p_Holm | Valid |
|---|---:|---:|---|---:|---:|
| ND | 0.845 | +0.045 | [+0.039, +0.052] | 1.4e-13 | 100% |
| PM | 0.893 | -0.003 | [-0.005, -0.001] | 0.0052 | 100% |
| PGQ | 0.895 | -0.004 | [-0.006, -0.003] | 1.8e-4 | 100% |
| ALCARO | 0.820 | +0.070 | [+0.062, +0.079] | 2.4e-15 | 100% |
| Proposed | 0.891 | -- | -- | -- | 100% |
| Static | 0.793 | -- | -- | -- | 100% |

PGQ wall clock: 158.9 s mean (proposal 38.4 s); ALCARO 111.5 s. All use 30 seeds
0--29 and the same base scenario/inventory.
