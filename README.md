# Artifact for "Resilient command-and-control organization design under capability loss"

This archive contains the simulator, the experiment drivers, the raw per-run records,
the analysis code and the figure sources for the manuscript. Every number, table and
figure in the paper is produced from the files released here; nothing is transcribed by
hand.

## Contents

```
c2sim/                  the simulator (standard library only)
  model.py              capability cells, platforms, inventory generator
  interface.py          directed typed port algebra, reachability
  objectives.py         supply, packing, coverage, capacity repair
  organization.py       generation operator, eight structural constraints, validator
  search.py             greedy constructor, genetic search, NSGA-II
  scenario.py           scenario and mission definitions, calibration
  sim.py                assess(), calibrate_to_target(), run_scenario()
  baselines.py          static design, rule-based adaptation, robust design, SDMRE
  external_baselines.py Levchuk-style normative design (ND), Peng-style measurement (PM)
  recent_baselines.py   re-implemented recent models: PGQ (PGQNSGA-II), ALCARO
  standalone_baselines.py standalone PGQNSGA-II model; abstract-level ALCARO reconstruction
  reliability.py        failure-scenario enumeration, organizational availability
  stats.py              paired t, bootstrap interval, Cohen's d_z, Holm correction
  runner.py             task definition, single run, batch runner

scripts/                experiment drivers and analysis (see the tables below)
tests/                  unit tests for the packing counterexample and the span control

results/raw/            one CSV per experiment, one row per run
results/summary.json    every statistic quoted in the text
results/tables/         the LaTeX tables included by the manuscript
results/figures/data/   the data files read by the pgfplots figures
results/case_study.csv  the case-study indicators, per stage
results/case_organization.csv  the entity list returned in the case study
results/reliability.csv the availability experiment
results/robustness_margins.json, results/replicated_dz.json  derived quantities
results/*.manifest.json Python version, platform, CPU count and SHA-256 of each module

manuscript_figures/     TikZ fragments, the vector figure PDFs and their generator
```

## Environment

Python 3.10 or newer; the simulator, the analysis and the audits use the standard
library only. No package needs to be installed to reproduce any table or statistic.
The vector versions of Figures 5 to 9 are produced by
`manuscript_figures/vivid/make_vivid_figures.py`, which additionally needs
`matplotlib` and `numpy`.

```bash
python --version          # 3.10 or newer
cd c2adapt-artifact
```

## Quick start: reproduce every table from the released records

This path does not run the simulator; it reads `results/raw/*.csv` and rewrites
`results/tables/` and `results/summary.json`. It takes about ten seconds.

```bash
python scripts/analyze.py
python scripts/smoke_run.py     # one run, about 20 s: checks that the simulator itself works
```

To check that the manuscript's numbers still match the records, pass the manuscript
source to the two audits below, which compare the text with the data.
`verify_tables.py` needs only the released records.

```bash
python scripts/verify_tables.py                       # cell-by-cell check against the raw CSV
python scripts/check_numbers.py manuscript.tex        # decimals in the text vs the records
python scripts/scan_text_quality.py manuscript.tex    # repetition and vagueness audit
```

## Reproducing the experiments from scratch

Each experiment is a named task in `scripts/run_all.py`. Runs are seeded and
deterministic; the seed list is `0..N-1` per experiment, with `N` given below.

```bash
python scripts/run_all.py main --workers 8          # 300 seeds x 4 methods, about 1.5 h on 8 cores
python scripts/run_all.py ab_representation ab_mechanism ab_algorithm --workers 8
python scripts/run_all.py robustness scale budget --workers 8
```

| Experiment key | What it produces | Seeds |
| --- | --- | --- |
| `main` | Table 13, Table 14, Figure 5 | 300 |
| `ab_representation` | Table 15 | 30 |
| `ab_mechanism` | Tables 16 and 17 | 12 |
| `ab_algorithm` | Table 18 | 6 |
| `robustness` | Table 19, Figure 6, and the capability-loss sweep | 12 |
| `concurrent` | Table 20 | 12 |
| `difficulty` | Table 21 | 6 |
| `coord` | Table 22 | 6 |
| `scale` | Table 23, Figure 7 | 12 to 20 |
| `density_legacy`, `scale_density`, `scale_missions` | Tables 24 and 25 | 8 to 12 |
| `budget` | Table 26, Figure 9 | 6 |

The three experiments added in revision are driven separately:

```bash
python scripts/run_reliability.py                   # Table 27, Figure 8 (about 8 min)
python scripts/run_external.py ND                   # Levchuk-style baseline, 30 seeds (1 min)
python scripts/run_pm_slice.py 0 30                 # Peng-style baseline, 30 seeds (15 min)
python scripts/build_external_table.py              # Table 8 from standalone PGQ and ALCARO runs
python scripts/run_standalone_pgq.py                # standalone PGQNSGA-II, 30 seeds (about 2 min on 8 workers)
python scripts/run_standalone_alcaro.py             # abstract-level ALCARO reconstruction, 30 seeds
python scripts/run_recent_external.py              # superseded common-engine objective ablation
python scripts/make_main_tables_300.py              # Tables 13 and 14 from main300.csv
python scripts/analyze_300.py                       # the 300-seed comparison, same records
```

Table 8 compares the proposed system with two recent models run standalone (PGQ and
ALCARO), plus the proposed/static reference, on the same thirty seeds. ND and PM are NOT
included in the numerical comparison: our implementations of both share the proposed
engine and validator, so they are cited as literature context only. PGQ is a standalone
re-implementation of the PGQNSGA-II objective model and published parameters (no proposed
system's repair, demand-guided initialisation, generator or validator inside its search).
ALCARO is an abstract-level reconstruction (full text not open access); its two
organization-level criteria (collaborative connection degree, invulnerability) are
evaluated with the shared Psi/validator, allowed because those criteria are defined on an
organization, not a bare mask. See reference_data/standalone_method_baselines.md and
reference_data/recent_method_baselines.md (the superseded common-engine ablation). The
scenario's public-data grounding is documented in reference_data/public_data_grounding.md.

## Data dictionary

`results/raw/<experiment>.csv` has one row per run. The columns used by the analysis
are:

| Column | Meaning |
| --- | --- |
| `method` | `SD`, `RBA`, `RD`, `SDMRE`, `ND` or `PM` |
| `scenario`, `seed` | scenario name and the seed that generated the instance |
| `comp0`..`comp3` | mean mission completion at the initial design and after each event |
| `completion_mean` | priority-weighted mean over the post-event stages |
| `response_mean` | mean reconfiguration response time (simulation units) |
| `validity_rate` | share of responses whose organization satisfies C1--C8 |
| `structural_change_mean`, `reconfig_cost_mean` | the structural indicators of Section V |
| `wall_s`, `compute_total` | wall-clock and in-simulation computation time |
| `capacity_loss`, `mission_scale`, `bridge_fraction`, `n_cells` | the sweep parameters |

`results/summary.json` holds the same statistics aggregated, grouped by experiment, and
is what the text quotes. `results/*.manifest.json` records the environment in which the
runs were produced, with a SHA-256 fingerprint of every module.

## Case study

```bash
python scripts/dump_case_org.py        # writes results/case_study.csv and case_organization.csv
python scripts/make_case_figure.py     # writes the TikZ source of Figure 4
```

## Figures

| Figure | Source |
| --- | --- |
| 1 framework, 2 capability cube, 3 loop | TikZ in `manuscript_figures/` |
| 4 command tree before/after | `scripts/make_case_figure.py` |
| 5 event comparison, 6 robustness, 7 scale, 9 budget | `manuscript_figures/vivid/make_vivid_figures.py` from `results/raw/` |
| 8 organizational availability | `scripts/make_reliability_figure.py` from `results/reliability.csv` |

## Notes and limitations

The study is a simulation. The scenario, the inventory generator and the calibration
rule are deterministic and released, so the results are reproducible but conditional on
them: a different platform catalogue would change the interface density and with it the
value of the directed interface condition. The response times are modelled, not measured,
and capability learning (loop L4) is not implemented.

Two comparisons are reported as null results rather than as advantages, and the code
that produces them is included so that they can be checked: the feedback and hysteresis
channels do not separate at any tested level, and under capability loss no level survives
Holm correction.

## License and contact

The code is released for review and reuse with attribution. Correspondence:
Dongsheng Yang, School of Management, Jinan University, Guangzhou 510632, China,
yangdongsheng@jnu.edu.cn.
