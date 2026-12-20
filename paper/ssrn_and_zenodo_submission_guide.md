---
title: "SSRN Working Paper & Zenodo Release Runbook"
intent: "Step-by-step publication checklist for creating the separate GitHub replication repository, reserving and depositing the Zenodo archive, stamping the Zenodo DOI into the SSRN Working Paper PDF, and back-stamping the SSRN Abstract ID."
type: "reference"
status: "active"
skills_applied:
  - "preprint-replication-packager"
last_updated: "2026-12-20"
---

# SSRN Working Paper & Zenodo Release Guide

## Step 1: Upload Separate GitHub Replication Repo (`Gate 7A`)

The standalone replication bundle (`../freight-settlement-replication/`) contains only public-safe artifacts (`paper/`, `replication/`, `src/fcdg/`, `tests/`, `data/raw/`, `data/finops/`, `docs/`, `artifacts/schemas/`, `artifacts/sweeps/`, `CITATION.cff`, `.zenodo.json`, `LICENSE`, `pyproject.toml`, `uv.lock`, and `README.md`) with zero internal planning or machine-path leaks.

```bash
cd ../freight-settlement-replication
git init -b main
git add .
git commit -m "feat: initial v1.0.0 open-science replication package"
git remote add origin https://github.com/kumarshaz/freight-settlement-replication.git
git push -u origin main
```

## Step 2: Reserve Zenodo DOI, Stamp Metadata, & Upload Clean `.zip` (`Gate 7B`)

1. Reserve a new DOI on Zenodo (`New upload` → `Reserve DOI`) using metadata pre-filled in `.zenodo.json` (`creator: Kumar, Shashi Nath`, ORCID `0009-0001-2864-4241`, `upload_type: dataset`, `license: apache-2.0`).
2. Stamp the reserved DOI into `CITATION.cff`, `.zenodo.json`, `README.md`, `paper/manuscript.md`, and the compiled SSRN PDF, and rebuild the clean-root Zenodo `.zip`:

```bash
# Run from freight-settlement root after replacing XXXXXXX with your reserved Zenodo DOI suffix:
uv run --with matplotlib --with numpy python scripts/build_figures_and_pdf.py \
  --zenodo-doi 10.5281/zenodo.XXXXXXX
uv run python scripts/package_preprint_replication.py \
  --standalone \
  --target-dir ../freight-settlement-replication \
  --execute \
  --version v1.0.0 \
  --zenodo-doi 10.5281/zenodo.XXXXXXX \
  --build-zip
```

3. Upload `../freight-settlement-replication/dist/freight-settlement-replication-v1.0.0.zip` to Zenodo and publish, then tag `v1.0.0` on GitHub (`git tag v1.0.0 && git push origin v1.0.0`).

## Step 3: Clean-Room Verification PR (`Gate 7D`)

In a clean branch `verify/v1.0.0-replication-evidence` on the separate replication repo, run `python3 replication/verify.py --write-report` (or add `--recompute` to regenerate the full `270,000`-transaction `seed=42` sweep), verify `replication/VERIFICATION_REPORT.md` matches every SHA-256 digest, and open a PR documenting third-party reproducibility.

## Step 4: Submit SSRN Working Paper & Back-Stamp Abstract ID (`Gate 7E`)

- **Title:** `Bi-Temporal Shadow Settlement and Compliant Accessorial Creep: A Design-Science Architecture for Noisy Freight Accounts Payable`
- **Author & ORCID:** `Shashi Nath Kumar` (`Independent Researcher`, `0009-0001-2864-4241`)
- **Upload File:** `paper/Bi_Temporal_Shadow_Settlement_SSRN_Working_Paper.pdf`
- **Keywords:** `transportation finance; freight accounts payable; bi-temporal accounting; double-entry subledger; accessorial creep; anytime-valid e-detectors; empirical Bayes; hexagonal architecture; design science research; cyber-physical telemetry`
- **JEL Classifications:** `C14`, `C88`, `L91`, `M41`
- **Suggested SSRN eJournals:** Operations Research / Supply Chain Management, Accounting Information Systems, Financial Economics / Corporate Finance, Information Systems / Software Engineering
- Once SSRN assigns an Abstract ID (`YYYYYYY`), re-compile the PDF with `--zenodo-doi 10.5281/zenodo.XXXXXXX --ssrn-id YYYYYYY` and update `README.md`, `CITATION.cff`, and `paper/README.md` via `docs(citation): add SSRN Abstract ID YYYYYYY`.
