# Standalone recent-method baseline (no proposed-system machinery)

This is the protocol used for Table 8 after the objection that the earlier
common-engine comparison gave external methods the proposed system's repair,
validator and generation machinery. The earlier protocol is documented in
`recent_method_baselines.md` and kept only as a common-engine objective ablation.

## Principle

Only the scenario, the inventory, the missions/events and the *post-hoc* scoring
are shared. The external method's search does not call:

- the proposed repair operator (`Problem.repair`),
- demand-guided initialisation (`demand_guided_seed`),
- the Ψ generator (`organization.generate`) inside its loop, or
- the validator (`organization.validate`) inside its loop.

The returned composition mask is evaluated once after the search by the same Ψ,
validator and assessment as every other method. No seed-specific parameter was
chosen with the result.

## PGQ (standalone PGQNSGA-II model) — the only numerical external baseline in Table 8

- Source: X. Wang and Y. Cao, Aerospace 11(12):1003, 2024, doi:10.3390/aerospace11121003 (open access).
- Source model: three objectives (overall effectiveness, command-and-control
  performance, execution performance); mission/payload constraints; population
  50, 200 generations, crossover 0.9, mutation 0.1, θmax=0.05π, θmin=0.01π.
- Implementation: three objectives = priority-weighted effectiveness
  (`Problem.evaluate(mask).eff`) and the min-over-domain coordination/execution
  coverage (`Evaluation.coverage[1], coverage[2]`); feasibility = the problem's
  interface/capacity/coverage violations (`Evaluation.violations`), handled by
  constraint-domination; random uniform initialisation; standard NSGA-II
  rank/crowding, crossover and bit-flip mutation.
- Not transported: the quantum chromosome (amplitudes on the MAV/UAV relation
  matrices RE1/RE2) and the preference-guided quantum gate; those variables have
  no counterpart in a capability-cell composition mask. The search is therefore
  a classical NSGA-II over the published objective model and parameters.
- Search budget: 50 × 200 = 10,000 evaluations per solve; four stages = 40,200
  per run.
- 30 paired seeds: completion 0.873 (proposed 0.891); paired difference +0.018
  (95% CI [0.012, 0.024], p_Holm = 4.1e-6, d_z = 1.03); validity 97.8% (28/30
  runs valid at every stage); wall clock 24.9 s (proposed 38.4 s).

## ALCARO — excluded from the numeric comparison

- Source: J.-w. Wang, Q. Zhang, C.-s. Pan, J. Supercomputing 81:330, 2025,
  doi:10.1007/s11227-024-06768-5. The full text is not open access; only the
  abstract was available (no objective formulas, weights or parameter values).
- The abstract-level objective uses mission matching, a collaborative connection
  degree and invulnerability. On the common composition representation the latter
  two are organization-level quantities: computing them requires generating and
  validating the organization, i.e. the proposed Ψ/validator. That would put the
  proposed machinery back inside the external search.
- For this reason ALCARO is **not** in Table 8 and no numeric ALCARO comparison is
  reported in the paper; it is discussed as related work only. (An earlier
  abstract-level reconstruction run, using Ψ-level collaboration and redundancy
  terms, is kept in `results/raw/standalone_ALCAROo.csv` for the record but is
  not part of the paper's comparison.)
- Whether an organization-independent proxy for its criteria exists is left to
  future work; using one would be another mapping assumption.

## Files

- `c2sim/standalone_baselines.py`: `PGQStandalone`, `ALCAROStandalone` (the
  latter is the excluded exploratory reconstruction).
- `c2sim/runner.py`: registers `PGQo`, `ALCAROo`.
- `scripts/run_standalone_pgq.py`, `scripts/run_standalone_alcaro.py`.
- `results/raw/standalone_PGQo.csv`, `results/raw/standalone_ALCAROo.csv`.
- `scripts/build_external_table.py`: reads only `standalone_PGQo` for Table 8.

## What is not claimed

This is still a *re-implementation*, not the authors' code. For PGQ the
objective model and published parameter settings are implemented, but the
quantum/preference operator is not; the row should not be read as the original
authors' reported performance. ND and PM are **not** included in the numerical
comparison: our implementations of both share the proposed engine and validator,
so under the same standalone requirement they are not eligible; they are cited as
literature context only. Their earlier same-engine numbers remain only as an
internal objective ablation in `recent_method_baselines.md`.
