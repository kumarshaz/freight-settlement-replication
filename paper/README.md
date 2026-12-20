---
title: "Paper Directory & SSRN Working-Paper Build Guide"
intent: "Documents the canonical manuscript source (manuscript.md + references.bib), 300-DPI publication figures, deterministic PDF compilation commands, and pending Zenodo/SSRN citation metadata."
type: "index"
status: "active"
skills_applied:
  - "manuscript-drafter"
  - "preprint-replication-packager"
last_updated: "2026-12-20"
---

# Paper Directory (`paper/`)

Canonical source files and publication build artifacts for ***"Bi-Temporal Shadow Settlement and Compliant Accessorial Creep: A Design-Science Architecture for Noisy Freight Accounts Payable"***.

- **Author:** Shashi Nath Kumar, Independent Researcher ([ORCID: `0009-0001-2864-4241`](https://orcid.org/0009-0001-2864-4241))
- **Zenodo DOI:** Pending reservation (`10.5281/zenodo.XXXXXXX`)
- **SSRN Abstract ID:** Pending submission
- **Canonical Source:** [`manuscript.md`](manuscript.md) paired 1:1 with [`references.bib`](references.bib) (`47` verified entries)
- **Compiled Preprint PDF:** `Bi_Temporal_Shadow_Settlement_SSRN_Working_Paper.pdf`
- **Publication Figures:** `figures/` (`4` deterministic 300-DPI Okabe-Ito PNG figures generated from canonical sweep JSONs)
- **Release Runbook:** [`ssrn_and_zenodo_submission_guide.md`](ssrn_and_zenodo_submission_guide.md)

## Deterministic Figure & PDF Compilation

```bash
# 1. Regenerate 300-DPI figures and compile draft SSRN Working Paper PDF (headless Chromium, STIX serif):
uv run --with matplotlib --with numpy python scripts/build_figures_and_pdf.py --compile-pdf

# 2. Stamp reserved Zenodo DOI and assigned SSRN Abstract ID (Gate 7B / 7E):
uv run --with matplotlib --with numpy python scripts/build_figures_and_pdf.py \
  --zenodo-doi 10.5281/zenodo.XXXXXXX \
  --ssrn-id YYYYYYY

# 3. Optional Pandoc + XeLaTeX build (run from the source repository when pandoc and TeX Live are installed):
pandoc paper/manuscript.md \
  --from=markdown \
  --template=templates/ssrn-elsevier/template.tex \
  --citeproc \
  --bibliography=paper/references.bib \
  --pdf-engine=xelatex \
  -o paper/Bi_Temporal_Shadow_Settlement_SSRN_Working_Paper.pdf
```
