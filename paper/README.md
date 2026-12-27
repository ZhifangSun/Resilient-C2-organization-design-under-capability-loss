# ESWA manuscript source and submission documents

**Title:** A knowledge-based configuration system for mission-critical system-of-systems architectures under element loss: typed capability cells and certifying inference

**Authors:** Zhifang Sun, Dongsheng Yang (corresponding), Lingtong Liao, Qi Liang, Tian Zhou, Junjie Ma

This folder is the current source package for the manuscript prepared for *Expert Systems with Applications*. The compiled paper is `cas-dc-sample.pdf` (17 pages); the LaTeX source is `cas-dc-sample.tex`.

## Folder contents

```
cas-dc-sample.tex        main manuscript (Elsevier CAS double-column template)
cas-dc-sample.pdf        compiled manuscript
cas-dc-sample.bbl        compiled bibliography (for rebuilding without bibtex)
cas-dc.cls, cas-common.sty, cas-model2-names.bst, elsarticle-num-names.bst
references.bib, references_ress.bib
build_eswa.py            pdflatex -> bibtex -> pdflatex x2 driver
highlights_eswa.txt      plain-text highlights
tables_eswa/             the eight tables used in the manuscript
figures/                 TikZ fragments, vivid vector figure PDFs and their data/generator
submission_files/        cover letter, title page, highlights, declaration of interest, ORCID information
```

The eight manuscript tables are: Table 1 rule base; Table 2 the four answers; Table 3 case study; Table 4 public-data grounding; Table 5 main comparison; Table 6 ablation; Table 7 availability; Table 8 recent-method comparison. Figure sources correspond to Figures 1--11: Figures 1--6 and 11 are TikZ/vector fragments in `figures/`; Figures 7--10 are the `figures/vivid/fig_*.pdf` files generated from `../results/raw/*.csv` by `figures/vivid/make_vivid_figures.py`.

## Build

From this folder (requires a TeX installation with `pdflatex` and `bibtex`):

```bash
python build_eswa.py
```

The build reports 17 pages, 49 references, 8 tables, 11 figures, 0 undefined references and 0 errors. Two overfull boxes remain from the CAS template/one table and are documented in the migration log; they do not affect readability.

## Submission documents

`submission_files/` contains editable DOCX and PDF versions of:

- `Cover_Letter_ESWA` (one page, signed by the corresponding author on behalf of all authors)
- `Title_Page_ESWA` (one page: authors, affiliations, corresponding author, e-mail addresses, keywords, CRediT, funding, competing-interest statement, data availability)
- `Highlights_ESWA` (five bullets, 83/76/80/81/71 characters including spaces; also plain text)
- `Declaration_of_Interest_ESWA` (one page, standard Elsevier statement, funding, signature block)
- `ORCID_Information_ESWA` (one page; see status below)

See `submission_files/README_submission_files.md` for details and the ORCID status.

**ORCID note.** No ORCID iDs were contained in the manuscript source or prior submission files. The ORCID document lists three provisional matches found in the public ORCID registry by name and Jinan University affiliation (Zhifang Sun, Lingtong Liao, Tian Zhou) and marks them "Confirm"; the other three authors (Dongsheng Yang, Qi Liang, Junjie Ma) are `[To be supplied]`. Confirm the provisional matches and fill the remaining fields before submitting the ORCID document. This is the only outstanding author-input item in the submission package.

## Data and code

The simulator, experiment drivers, raw records, analysis code and audit scripts are in the repository root (`../c2sim`, `../scripts`, `../results`, `../reference_data`, `../tests`). The current main comparison (Table 5) comes from `../results/raw/main300.csv` (300 paired seeds); the recent-method comparison (Table 8) comes from `../results/raw/standalone_PGQo.csv` and `standalone_ALCAROo.csv` (30 paired seeds). See the root `README.md` for commands.
