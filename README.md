# Knowledge-based configuration of mission-critical SoS architectures under element loss

Artifact, data, and manuscript source for

> **A knowledge-based configuration system for mission-critical system-of-systems architectures under element loss: typed capability cells and certifying inference**
>
> Manuscript prepared for *Expert Systems with Applications*

**Authors:** Zhifang Sun, Dongsheng Yang, Lingtong Liao, Qi Liang, Tian Zhou, Junjie Ma

**Corresponding author:** Dongsheng Yang, School of Public Management/Emergency Management, Jinan University, Guangzhou 510632, Guangdong, China; e-mail: ydsh_chsh@163.com

The manuscript is in `paper/` (`cas-dc-sample.pdf` and LaTeX source); the submission documents (cover letter, title page, highlights, declaration of interest, ORCID information) are in `paper/submission_files/`.

## Overview

Reconfiguring a mission-critical system-of-systems (SoS) architecture after the loss of an element is currently a manual exercise: the capability composition is checked element by element, while the command structure, authority relation, information channels and platform assignment are assembled by hand and not re-verified as a whole. The paper treats this as a knowledge-based configuration problem.

The system represents each capability as a cell with five typed port dimensions (direction, data type, protocol stack, semantic level, timing) and encodes eight structural rules (C1--C8: single root, bounded depth, bounded span, authority monotonicity, command--information consistency, platform hosting, cell coverage, link participation). Its inference engine composes cells, assigns commanders and packs platforms, and returns one of four answers: a verified architecture with a machine-checkable certificate, a proof of infeasibility with the violated rule set, a construction failure, or a bounded-time unknown. An independent validator recomputes all eight rules from the returned tuple.

Key results (current manuscript):

- **Main comparison (300 paired seeds):** mean completion 0.882 versus 0.861 (rule-based adaptation), 0.828 (robust design) and 0.786 (static design); every response contains a valid architecture, whereas 15.3% of robust-design responses are structurally invalid (Table 5).
- **Mechanism attribution:** feasibility repair, not the genetic search, carries the advantage; the representation's contribution is structural (Table 6).
- **Availability under independent platform failure:** exact enumeration gives organizational availability 0.919 when the platform failure rate reaches 0.20 (from 1.000 at 0.01) (Table 7, Figure 11).
- **Recent-method comparison (30 paired seeds):** proposed 0.891 versus 0.873 for the standalone PGQNSGA-II model and 0.781 for an abstract-level ALCARO reconstruction (Table 8).
- **Case study:** the architecture is rebuilt in a median of 28 s with unchanged command depth and span.

## Repository layout

```
paper/                    current ESWA manuscript and submission documents
  cas-dc-sample.pdf/.tex   compiled 17-page manuscript and LaTeX source
  tables_eswa/             the eight tables included in the manuscript
  figures/                 TikZ and vector figure sources, pgfplots data
  submission_files/        cover letter, title page, highlights, declaration, ORCID information
c2sim/                    simulator and inference engine (Python standard library only)
  model.py                capability cells, platforms, inventory generator
  interface.py            directed typed port algebra, reachability
  objectives.py           supply, packing, coverage, capacity repair
  organization.py         generation operator Psi, C1--C8, validator
  search.py               greedy constructor, genetic search, NSGA-II
  scenario.py             scenario and mission definitions, calibration
  sim.py                  assess(), calibrate_to_target(), run_scenario()
  baselines.py            static design, rule-based adaptation, robust design, SDMRE
  external_baselines.py   legacy ND/PM implementations (not in the paper's numeric comparison)
  recent_baselines.py     superseded common-engine recent-method ablation
  standalone_baselines.py PGQNSGA-II standalone model; abstract-level ALCARO reconstruction
  reliability.py          failure-scenario enumeration, organizational availability
  stats.py                paired t, bootstrap interval, Cohen's d_z, Holm correction
  runner.py               task definition, single run, batch runner
scripts/                  experiment drivers, analysis and audit scripts
tests/                    unit tests for the packing counterexample and span control
results/raw/              one CSV per experiment, one row per run
results/tables/           machine-generated table fragments
results/figures/data/     data read by the pgfplots figures
results/summary.json      aggregate statistics quoted in the text
results/reliability.csv   availability study
results/case_study.csv, case_organization.csv   case-study indicators and entities
reference_data/           public-data grounding, standalone protocol, superseded common-engine note
```

## Verify the released records

Python 3.10 or newer is sufficient for the simulator, analysis and audits (standard library only).

```bash
python -m unittest discover -s tests
python scripts/verify_tables.py
python scripts/check_numbers.py       # reads paper/cas-dc-sample.tex by default
python scripts/scan_text_quality.py   # reads paper/cas-dc-sample.tex by default
```

`verify_tables.py` performs 162 cell checks against the raw records. `check_numbers.py` compares every reported decimal in the ESWA manuscript with `results/summary.json`; the current manuscript has 115 distinct decimals and 0 unmatched.

Quick start on the simulator:

```bash
python scripts/smoke_run.py           # one run, about 20 s
python scripts/analyze.py             # rebuild results/tables and results/summary.json from raw CSVs
```

## Reproducing the experiments

All experiments are seeded and deterministic; a paired comparison uses the same seed across methods. The 300-seed main comparison is run in slices:

```bash
python scripts/run_main_sweep.py SD    --chunk 50 --workers 2
python scripts/run_main_sweep.py RBA   --chunk 50 --workers 2
python scripts/run_main_sweep.py RD    --chunk 50 --workers 2
python scripts/run_main_sweep.py SDMRE --chunk 50 --workers 2
python scripts/make_main_tables_300.py   # Table 5 from main300.csv
python scripts/analyze_300.py
```

`run_all.py main` is the 30-seed development comparison (`results/raw/main.csv`); the 300-seed main comparison uses `run_main_sweep.py` above and writes `results/raw/main300.csv`.

Other experiment families:

```bash
python scripts/run_all.py ab_representation ab_mechanism ab_algorithm
python scripts/run_all.py robustness concurrent difficulty coord
python scripts/run_all.py scale scale_density scale_missions budget density_legacy scale2
python scripts/run_reliability.py
```

The two recent-method baselines and the external table:

```bash
python scripts/run_standalone_pgq.py       # PGQNSGA-II model, 30 seeds
python scripts/run_standalone_alcaro.py    # abstract-level ALCARO reconstruction, 30 seeds
python scripts/build_external_table.py     # Table 8
```

The old common-engine comparisons (`run_external.py`, `run_pm_slice.py`, `run_recent_external.py`) are retained for transparency only. Their outputs are **not** used in the paper's numerical comparison; see `reference_data/`.

The scenario is a public-data-grounded simulation: the force roster follows the baseline carrier strike group of OPNAVINST 3501.316C (one CVN, two cruisers and three destroyers, two attack submarines, one fast combat support ship, three strike-fighter squadrons, one AEW squadron, one electronic-warfare squadron, one antisubmarine squadron), and the three-level hierarchy and five demand domains follow the public A2C2 setting. Cell indicators, loads, latencies, requirement thresholds and the failure-rate sweep are calibrated scenario parameters, not operational data. The source-to-parameter mapping is in `reference_data/public_data_grounding.md` and Table 4 of the manuscript.

## Table and figure map

| Output | Source in `paper/` | Underlying data in `results/` |
|---|---|---|
| Table 1 rule base | `tables_eswa/tab_rules.tex` | `c2sim/organization.py` (C1--C8) |
| Table 2 four answers | `tables_eswa/tab_answers.tex` | `c2sim/organization.py`, `c2sim/runner.py` |
| Table 3 case study | `tables_eswa/tab_case.tex` | `case_study.csv`, `case_organization.csv` |
| Table 4 public-data grounding | `tables_eswa/tab_grounding.tex` | `reference_data/public_data_grounding.md` |
| Table 5 main comparison | `tables_eswa/tab_main.tex` | `raw/main300.csv` |
| Table 6 ablation | `tables_eswa/tab_ablation.tex` | `raw/ab_representation.csv`, `ab_mechanism.csv`, `ab_algorithm.csv` |
| Table 7 availability | `tables_eswa/tab_reliability.tex` | `reliability.csv` |
| Table 8 recent-method comparison | `tables_eswa/tab_external.tex` | `raw/standalone_PGQo.csv`, `standalone_ALCAROo.csv` |

Figure sources are in `paper/figures/`: Figures 1--6 and 11 are TikZ/vector fragments; Figures 7--10 are vector PDFs produced from `results/raw/*.csv` by `paper/figures/vivid/make_vivid_figures.py` (`matplotlib` and `numpy` required). See `paper/figures/README.md`.

## External-method protocol

Table 8 compares the proposal with **two recent models run under a common standalone protocol**. Both start from a random population and neither uses the proposed repair operator or demand-guided initialisation. PGQ is guided only by the problem's coverage and feasibility evaluation and does not use the proposed generator or validator in its search. ALCARO is an abstract-level reconstruction (its full text is not open access); its two organization-level criteria (collaborative connection degree and invulnerability) are read with the shared Psi/validator, which is permitted because those criteria are defined on an organization rather than a bare composition mask. That call scores objective terms only; it does not repair candidates. The final score of both methods is computed post hoc with the same Psi/validator/assessment. Full protocol notes are in `reference_data/standalone_method_baselines.md`.

ND and PM are **not** in the numerical comparison: our implementations of both share the proposed engine and validator, so they are cited as literature context only. Their earlier same-engine numbers remain as an internal objective ablation in `reference_data/recent_method_baselines.md` and `results/raw/external_ND.csv`, `external_PM.csv`, `external_PGQ.csv`, `external_ALCARO.csv`.

## Data dictionary

`results/raw/<experiment>.csv` has one row per run. The main columns are:

| Column | Meaning |
|---|---|
| `method` | `SD`, `RBA`, `RD`, `SDMRE`, `PGQo`, `ALCAROo`; legacy exploratory methods (`ND`, `PM`, etc.) are also present |
| `scenario`, `seed` | scenario name and seed that generated the instance |
| `comp0`..`comp3` | mean completion at the initial design and after each event |
| `completion_mean` | priority-weighted mean over the post-event stages |
| `response_mean` | mean reconfiguration response time (simulation units) |
| `validity_rate` | share of responses whose organization satisfies C1--C8 |
| `structural_change_mean`, `reconfig_cost_mean` | structural indicators |
| `wall_s`, `compute_total` | wall-clock and in-simulation computation time |
| `capacity_loss`, `mission_scale`, `bridge_fraction`, `n_cells` | sweep parameters |

`results/summary.json` holds the aggregated statistics cited by the manuscript in the current released form. `results/*.manifest.json` records the Python version, platform, CPU count and SHA-256 fingerprints of the modules used to produce the records.

## Notes and limitations

The study is a simulation. The scenario, inventory generator and calibration rule are deterministic and released, so results are reproducible but conditional on them. Response times come from a latency model and wall-clock measurements of the Python prototype; capability learning (loop L4) is specified but not implemented. The evaluation uses one organizational family (a carrier strike group), and the certificate renderer has not been evaluated with human decision-makers. PGQ is re-implemented with a classical NSGA-II in place of the authors' quantum/preference operator; ALCARO is an abstract-level reconstruction because the full text is not open access; neither row is the original authors' implementation.

## License and contact

The code is released for review and reuse with attribution. Correspondence: Dongsheng Yang, School of Public Management/Emergency Management, Jinan University, Guangzhou 510632, Guangdong, China; e-mail: ydsh_chsh@163.com.
