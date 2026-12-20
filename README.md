# Bi-Temporal Shadow Settlement & Compliant Accessorial Creep (`fcdg-harness`)

**A Design Science Research Framework Uniting Transportation Financial Outcomes & Hexagonal Software Architecture — Grounded in US Full Truckload (FTL) Freight Open Data**

`freight-settlement` (`fcdg-harness` v0.2.0) is a zero-infrastructure-bloat, 100% deterministic **Python 3.12 Engineering, Simulation, & Empirical Research Workspace** spanning **Transportation Finance** and **Software Systems Architecture**.

> **Repository Visibility & Three-Repo Export Topology:** `freight-settlement` is the **strictly private canonical source repository** (retained privately with full research history forever). All public artifacts are exported one-way as clean, zero-history snapshots: (1) **`freight-settlement-replication`** (public frozen archival bundle → Zenodo DOI [`10.5281/zenodo.25465496`](https://doi.org/10.5281/zenodo.25465496) → IEEE DataPort → cited by *IEEE T-ITS*) and (2) **`fcdg-validator`** (planned clean public Apache-2.0 repo, wheel, and `< 60s` Docker CLI emitting JSON/Markdown audit reports — zero API keys, zero research clutter — cited by *IEEE IT Professional* and vendor outreach).

It investigates—and provides a reusable **Hexagonal (Ports & Adapters)** reference engine with balanced double-entry hash-chained voucher clearing to solve—two structural failures in B2B contract-to-telemetry transportation settlement:
1. **Noisy Bi-Temporal Settlement Friction & Rebill Fraud (Plane 1):** Resolving warehouse scan dropouts (`8%` missing `DOCK_OUT`), sensor clock skew (`±12 min` bounded and unbounded Gaussian), continuous `120m` dwell cliffs, un-digitized paper receipts (`1.5%`, cleared via secondary OCR `DISPUTE_CLEARANCE`), `49 CFR § 377.205` supplemental invoices, adversarial `-SUBDUP` split/subset post-short-pay rebills, and post-close out-of-order telematics (`YYYY-MM` fiscal immutability) without consortium blockchains.
2. **The Statelessness Blind Spot & Compliant Accessorial Creep (Plane 2):** Detecting gradual cohort-level surcharge escalation (`4% → 16%+`) across $M$ structurally heterogeneous, low-base-rate `Vendor × Facility` streams (`4%` dry-van to `22%` refrigerated baselines) using zero-magic-constant **Method-of-Moments Beta-Binomial Empirical Bayes** priors paired with causal online **Anytime-Valid Shiryaev-Roberts Binomial `e-Detectors` (`e-BH`)**, **Shipper Facility Congestion vs. Carrier Moral Hazard** attribution, and the **Wald/KL Minimum Cohort Sizing Law ($N_{\min}^{\text{KL}}$)**.

---

## 1. Architecture Overview

```mermaid
flowchart LR
    accTitle: Dual-Plane Bi-Temporal Settlement and Cohort Drift Architecture
    accDescr: Hexagonal architecture connecting SHA-256 pinned open-data domain packs and seeded adversarial stream generators to Plane 1 Bi-Temporal Shadow Settlement (double-entry subledger) and Plane 2 Anytime-Valid Cohort Drift Governance.

    subgraph Pack["1. Pluggable Domain Pack (US FTL Flagship)"]
        FMCSA["FMCSA Census<br/>(2,500 Active Carriers)"]
        FAF["BTS FAF5.7.1<br/>(2,500 Stratified O-D Lanes)"]
        EIA["U.S. EIA Diesel<br/>(1,705 Rows · 14,847 PADD-Wks)"]
        ATRI["ATRI 2024 & 49 CFR<br/>(Sector Dwell & Billing Rules)"]
    end

    subgraph Sim["2. Adversarial Stream Simulator (Seeded)"]
        World["Immutable Contracts<br/>(RateContractSnapshot)"]
        Tele["Bi-Temporal Telemetry<br/>(Dropouts, Skew, Post-Close)"]
        Claims["Multi-Stage Claims<br/>(Faults A-D + Split/Subdups)"]
    end

    subgraph Core["3. Reusable Dual-Plane Control Engine (`src/fcdg/`)"]
        Shadow["ShadowInvoice Builder<br/>(Facility Dwell / ELD Fallback)"]
        Plane1["Plane 1: 4-Way Matcher<br/>(Dollar-Conserving SHORT_PAY)"]
        Ledger["Double-Entry AccrualLedger<br/>(5 Accounts + SHA-256 Chain)"]
        Plane2["Plane 2: MoM-EB + SR e-BH<br/>(Attribution & ADD Monitoring)"]
    end

    subgraph Eval["4. Multi-Baseline Evaluator"]
        Bench["B1 (2-Way) · B2 (3-Way) · B2b (ERP)<br/>B2c (Line-Level TMS) · B3 (IF) · SUT v1/v2"]
    end

    FMCSA & FAF & EIA & ATRI --> World
    World --> Tele & Shadow
    Tele --> Shadow & Ledger
    World --> Claims
    Claims --> Plane1
    Shadow --> Plane1
    Plane1 --> Ledger & Plane2
    Ledger & Plane2 --> Bench
```

---

## 2. Design-Science Inquiries & Headline Empirical Findings (`270,000` Transactions)

Full results are reproducible in [`artifacts/validation_report.md`](artifacts/validation_report.md), [`artifacts/sweeps/sweep_summary.json`](artifacts/sweeps/sweep_summary.json), [`artifacts/confirmatory_report.md`](artifacts/confirmatory_report.md), and [`artifacts/sweeps/multiseed_confirmatory.json`](artifacts/sweeps/multiseed_confirmatory.json):

- **`RQ1` (Sensor-Imperfection Pareto Frontier & Subledger Economics):** Under `STRESS_NOISE` (`8%` WMS `DOCK_OUT` dropouts, `±12m` clock skew, `1.5%` paper lumpers, `30%` `49 CFR § 377.205` supplemental `DET` bills), header-keyed `Baseline 2b` (`(SCAC, BOL)`) false-rejects supplemental bills (`Class D1` Precision `0.574`, `FPR = 4.95%`, `Net Var = $51,660.21`, `Dispute Admin = $35,000.00`). Line-level TMS `Baseline 2c` (`(SCAC, BOL, ChargeCodes)`) resolves supplemental bills (`D1 F1 = 1.000`, `FPR = 4.25%`, `Net Var = $34,386.46`, `Dispute Admin = $32,655.00`), yet on de-mirrored **`STRESS_BOUNDARY_CONTINUOUS`** (continuous `120m` dwell cliff, unbounded Gaussian skew, non-oracle `[dock_in_id]` claims, compound faults, and `-SUBDUP` split/subset rebills) stateless `Baseline 2c` misses `46%` of subset duplicates (`D1 Recall = 0.540`, **`$256,439.24` leakage**, `AP Voucher Var = $219,934.53`, `Dispute Admin = $40,985.00`). **Bi-Temporal Shadow Settlement (`SUT v2`)** holds **`Class D F1 = 1.000`** (`0` closed-period mutations, balanced 5-account double-entry trial balance, valid SHA-256 hash chain) across all `7` FTL regimes, holding `STRESS_BOUNDARY_CONTINUOUS` leakage to **`$383.75`** (`99.85%` below `Baseline 2c`, `FPR = 3.16%`, `AP Voucher Var = $29,588.46`, `Dispute Admin = $31,710.00`) and `STRESS_NOISE` to `STP = 91.27%`, `FPR = 1.48%`, `$24,622.50` pre-OCR net variance (**`$487.50` post-OCR**), `AP Voucher Var = $27,421.09`, `Dispute Admin = $25,025.00`, and `$377.50` leakage (`49.30%–99.98%` gross month-end variance compression across all reactive baselines). Meanwhile, `Baseline 3` (`Isolation Forest`) starves carrier cash with `$775,849.89–$1,134,441.18` AP voucher variance across clean/noise/subtle/heterogeneous regimes (`$411,736.29` leakage on `STRESS_NOISE`; `F1 = 0.440 -> 0.145` when calibrated to `target_fpr=0.015`).
- **`RQ2` (Compliant Accessorial Creep, Attribution, $N_{\min}^{\text{KL}}$, & Sparse Rollup):** Causal online `SR e-BH` (`FDR = 0.10`) with matured warmup MoM-EB (`z_scale=1.0` when `tau^2=0`), Cochran-$Q$ collapse, and shipper-vs.-carrier peer attribution lifts `seed=42` `STRESS_SUBTLE_DRIFT` recall to **`40.0%` (`2/5`, `0` FPs, `126.9d` ADD)** and tags `STRESS_BOUNDARY_CONTINUOUS` `FAC-472-20` alerts as `facility_congestion` / `mixed`. Across **`20` held-out seeds (`101..120`, `1,200,000` confirmatory shipments)**, `SUT v2` (`SR e-BH, alpha=0.10`) tracks nominal FDR with **`0.050` / `0.150`** empirical null FWER (`SR e-Bonferroni, alpha=0.05`: **`0.000` / `0.050`**), matching horizon-calibrated `Page CUSUM (Siegmund)` (`0.000` / `0.050`) and `Roberts EWMA (Cornish-Fisher)` (`0.000` / `0.050`), whereas unadjusted `Exact-Binomial Bonferroni` (`0.300` / `0.350`), uncalibrated `Page CUSUM` (`0.050` / `0.300`), and unadjusted `Roberts EWMA` (`1.000` / `1.000`) inflate false alarms. Density sweeps (`5k → 40k`) confirm `100.0%` recall at `3.35x–4.39x` $N_{\min}^{\text{KL}}$ (`79.9d` subtle / `81.0d` heterogeneous ADD); `75`-lane sparse vendor rollup rescues fragmented creep (`0/5 → 3/5` at `5k`, `0/5 → 5/5` at `10k`, `F1 = 0.909`, `97.6d` ADD) while `25`-lane localized creep shows zero pooling gain (`1/5 → 1/5` at `5k`, `2/5 → 2/5` at `10k`).
- **`RQ3` (Unilateral Subledger Sufficiency & Appendix Interface Portability):** Proves balanced double-entry clearing, SHA-256 hash chaining, `0` closed-period mutations, and `$0.00` net variance on clean/heterogeneous regimes unilaterally; demarcates where external multi-party registries/DLT *are* required (double-factoring, collusive dual-sensor spoofing, broker sub-contract opacity, uncommitted verbal spot addenda); and confirms zero-core-change interface reuse via an **appendix Cloud / AI GPU FinOps pack** (`20,000` reservations anchored in 2025 U.S. EIA wholesale electricity hubs including negative CAISO SP15 curtailment LMPs, `2m` VPC heartbeat jitter, and `0` paper lumpers — `0.00%` FPR, `$786.25` / `$0.00` net variance, `Class C F1 = 1.000` on `STRESS_NOISE` / `0.000` at `10k` sparse `40×25` `STRESS_HETEROGENEOUS`).

---

## 3. Quickstart (`uv` + Python 3.12)

```bash
# Install locked environment
uv sync

# Run JSON Schema export (13 schemas), strict mypy, ruff lint, and 38 tests
uv run python -m fcdg.cli export-schemas
uv run mypy --strict src tests
uv run ruff check src tests scripts
uv run pytest -v

# Execute full 270,000-transaction Gate 5A calibration sweep (seed=42)
uv run python -m fcdg.cli run-sweep --seed 42 --num-shipments 10000 --duration-days 180

# Execute held-out 20-seed Gate 5B confirmatory + misspecification suite (seeds 101..120)
uv run python -m fcdg.cli run-confirmatory --seeds 101-120 --num-shipments 10000 --duration-days 180
```

---

## 4. Repository & Documentation Map

> **Locked Publication Stack:** `GitHub → Zenodo → IEEE DataPort` (frozen archival benchmark `freight-settlement-replication` + SR `e-detector` engine) → ***IEEE Transactions on Intelligent Transportation Systems (T-ITS)*** (formal proofs, `RQ1`/`RQ2` Pareto & ablations) → ***IEEE IT Professional*** (non-overlapping executive/architectural synthesis: unilateral conservation invariants vs. DLT in brownfield 3PL ecosystems) + clean public **`fcdg-validator`** repo/Docker CLI (`< 60s`, zero API keys, `audit_report.json`/`.md`, `fcdg audit-demo` + BYOD `fcdg validate`) → external critique with freight-audit vendors, 3PL leaders, and supply-chain faculty.

| Path | Description |
| :--- | :--- |
| [`src/fcdg/`](src/fcdg/) | Core Hexagonal engine, frozen schemas, 5-source FTL loader, double-entry `AccrualLedger`, appendix FinOps pack (`finops_pack.py`), generator, baselines (`B1–B3` incl. `B2c`), and evaluator |
| [`tests/`](tests/) | `38` deterministic TDD invariant, federal calibration, double-entry ledger, multi-stop dwell, `-SUBDUP` rebill, `e-BH`, calibrated `CUSUM/EWMA`, `KL` sizing, hierarchical rollup, leakage, confirmatory, & FinOps tests |
| [`data/raw/`](data/raw/) | `5` SHA-256 pinned US FTL open-data & regulatory anchors (`FMCSA`, `BTS FAF5`, `U.S. EIA`, `ATRI 2024 / DOT OIG / 49 CFR`) |
| [`data/finops/`](data/finops/) | `4` SHA-256 pinned appendix Cloud GPU FinOps anchors (`U.S. EIA 2025 Wholesale Electricity`, `FinOps FOCUS 1.0 / LBNL 2024`, reference catalogs) |
| [`artifacts/validation_report.md`](artifacts/validation_report.md) | Canonical `270,000`-transaction Gate 5A empirical validation tables & SHA-256 manifests |
| [`artifacts/confirmatory_report.md`](artifacts/confirmatory_report.md) | Held-out `20`-seed (`101..120`) confirmatory FWER/FDR/CI/ADD & `5`-seed misspecification sensitivity tables |
| [`paper/`](paper/README.md) | Canonical SSRN working paper [`manuscript.md`](paper/manuscript.md), verified `47`-entry [`references.bib`](paper/references.bib), compiled PDF, 300-DPI `figures/`, [`ssrn_and_zenodo_submission_guide.md`](paper/ssrn_and_zenodo_submission_guide.md), and Gate 6 [`pre_draft_cohesion_review.md`](paper/pre_draft_cohesion_review.md) (`CLEARED`) |
| [`docs/RESEARCH_FOUNDATION_AND_LOCKED_RQS.md`](docs/RESEARCH_FOUNDATION_AND_LOCKED_RQS.md) | Design-Science narrative, `RQ1`–`RQ3`, double-entry & `e-BH` math, attribution, & 11-row threat-model matrix |
| [`docs/LITERATURE_AND_POSITIONING.md`](docs/LITERATURE_AND_POSITIONING.md) | Verified 2018–2026 citations (`47` entries, DOIs/arXiv IDs/statutes), competitor gap matrix, & target journal positioning |
| [`docs/FRAMEWORK_REUSE_GUIDE.md`](docs/FRAMEWORK_REUSE_GUIDE.md) | Cross-domain adaptation guide (`DomainPackAnchorPort` + appendix FinOps interface check) |
| [`docs/THREAD_DECISION_AND_EVOLUTION_LOG.md`](docs/THREAD_DECISION_AND_EVOLUTION_LOG.md) | Chronological engineering/scientific decision log from V&V Gates 1–5 through Phase 7 moat remediation + Gate 7 blueprint |
| [`scripts/`](scripts/) | Open-data SHA-256 provenance builders (`build_provenance_and_pin_faf.py`, `build_finops_provenance.py`), Empirical Integrity Gate (`verify_empirical_integrity.py`), and snapshot archival (`archive_results.py`) tools |
| [`replication/`](replication/) | Single-command Mode B verification runner (`verify.py`), `datasets_manifest.toml`, `DATASETS.md`, `VERIFICATION_REPORT.md`, and canonical results |
