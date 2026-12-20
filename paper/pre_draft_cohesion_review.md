---
title: "Peer Review / Gate 6 Cohesion Audit: Bi-Temporal Shadow Settlement & Compliant Accessorial Creep (fcdg-harness v0.2.0)"
intent: "Audits Design Science scope, authorial positioning, mathematical rigor, empirical parity (270,000 Gate 5A + 1,200,000 Gate 5B shipments), 47:47 citation verification, boundary honesty, and pre-draft Gate 6 readiness before manuscript drafting."
type: "peer-review"
status: "active"
skills_applied:
  - "peer-review-simulator"
last_updated: "2026-12-19"
---

# Peer Review / Gate 6 Cohesion Audit: Bi-Temporal Shadow Settlement & Compliant Accessorial Creep (`fcdg-harness` v0.2.0)

**Target Positioning:** Open-ended **Design Science Research (`Hevner et al., 2004`)** program uniting **Transportation Financial Outcomes** and **Strong Hexagonal Software Architecture** (`src/fcdg/ports.py`, balanced double-entry hash-chained voucher clearing), suited for *IEEE Transactions on Engineering Management*, *Decision Support Systems*, *IEEE Software*, or *Journal of Systems and Software* without splitting or narrowing its intellectual core. Cloud GPU FinOps sits strictly as a compact **appendix interface-portability check**.  
**Cohesion Verdict / Overall Recommendation:** **`CLEARED (PROCEED TO FIRST DRAFT)`** *(Pending final user sign-off on manuscript drafting; explicit **Zone 2 $\to$ Zone 3 Human Approval Hard Stop** remains enforced prior to Gate 7 public replication export.)*

---

## 1. Executive Assessment & Locked Authorial Positioning

- **Interdisciplinary Moat Locked:** The deliberate moat of this program is the intersection of transportation financial settlement economics (`49 CFR Parts 377–378`, `49 U.S.C. §§ 13710(a)(3), 14101(b)`, ATRI dwell heterogeneity, EIA diesel indices, shipper-vs.-carrier detention attribution per `Cheng et al., 2025`, bilateral dispute admin cost, AP voucher variance, and agency moral hazard) and durable Hexagonal Ports & Adapters architecture (frozen `Decimal` contracts, balanced 5-account double-entry hash-chained subledger, cumulative vouchered-dollar clearing, facility-scoped multi-stop dwell, and secondary OCR `DISPUTE_CLEARANCE`). This positioning is locked in [`docs/RESEARCH_FOUNDATION_AND_LOCKED_RQS.md`](../docs/RESEARCH_FOUNDATION_AND_LOCKED_RQS.md) §0 and [`docs/LITERATURE_AND_POSITIONING.md`](../docs/LITERATURE_AND_POSITIONING.md).
- **Resolution of Pre-Manuscript Skeptic Remediation (Phase 7):** Every P0, P1, and P2 finding from the pre-manuscript skeptic peer review has been resolved in core code, de-mirrored simulator (`STRESS_BOUNDARY_CONTINUOUS`), fair commercial baselines (`Baseline 2c` line-level TMS + horizon/multiplicity-calibrated `CUSUM`/`EWMA`), full `270,000`-tx Gate 5A & `20`-seed (`1,200,000`-tx) Gate 5B regenerations, `38/38` automated tests, `47:47` BibTeX parity, and synchronized canonical documentation.

---

## 2. Strengths

1. **Fair Commercial TMS Baseline Contrast (`Baseline 2b` vs. `Baseline 2c` vs. `SUT v2`):**
   - Crediting modern line-level TMS deduplication (`Baseline 2c`: `(SCAC, BOL, ChargeCodes)`) resolves `STRESS_NOISE` supplemental `49 CFR § 377.205` bills (`Class D1 F1 = 1.000`, `FPR = 4.25%`, `Net Var = $34,386.46`, `Dispute Admin = $32,655.00`), whereas header-keyed `Baseline 2b` false-rejects them (`D1 P = 0.574`, `FPR = 4.95%`, `Net Var = $51,660.21`).
   - On de-mirrored **`STRESS_BOUNDARY_CONTINUOUS`** (continuous `120m` dwell cliff, unbounded Gaussian skew, non-oracle `[dock_in_id]` claims, compound faults, and `-SUBDUP` split/subset post-short-pay rebills), stateless `Baseline 2c` misses `46%` of subset duplicates (`D1 Recall = 0.540`), leaking **`$256,439.24`** (`AP Voucher Var = $219,934.53`, `Dispute Admin = $40,985.00`). **`SUT v2`** holds **`Class D F1 = 1.000`** (`0` closed-period mutations, balanced trial balance, valid SHA-256 hash chain) across all `7` FTL regimes, reducing `STRESS_BOUNDARY_CONTINUOUS` leakage by **`99.85%`** to **`$383.75`** (`FPR = 3.16%`, `Class B F1 = 0.686` [`0.986` recall], `AP Voucher Var = $29,588.46`, `Dispute Admin = $31,710.00`).
2. **Honest Causal Online `e-BH` Calibration vs. Horizon-Calibrated SPC (`seeds 101..120`):**
   - Switching to strictly causal online `e-BH` stopping (`first_triggered_utc`) with zero post-hoc peeking tracks nominal `FDR = 0.10`: across `20` held-out seeds ([`artifacts/confirmatory_report.md`](../artifacts/confirmatory_report.md)), `SUT v2` (`SR e-BH, alpha=0.10`) observes **`0.050` (`1/20`, `[0.009, 0.236]`)** and **`0.150` (`3/20`, `[0.052, 0.360]`)** empirical null FWER, while stricter `SR e-Bonferroni (alpha=0.05)` holds **`0.000` (`[0.000, 0.161]`)** and **`0.050` (`[0.009, 0.236]`)**—matching horizon-calibrated `Page CUSUM (Siegmund, FWER=0.05)` (`0.000 / 0.050`) and `Roberts EWMA (Cornish-Fisher, FWER=0.05)` (`0.000 / 0.050`), whereas unadjusted `Exact-Binomial Bonferroni` (`0.300 / 0.350`), uncalibrated `Page CUSUM` (`0.050 / 0.300`), and unadjusted `Roberts EWMA` (`1.000 / 1.000`) inflate false alarms.
   - Peer-rate attribution (`DriftAlert.attribution`) cleanly separates `carrier_moral_hazard` from `facility_congestion` / `mixed` (automatically tagging both `STRESS_BOUNDARY_CONTINUOUS` `FAC-472-20` alerts rather than blaming carriers).
3. **Full Double-Entry Financial Accounting & Causal Baseline 3 Comparison:**
   - Every regime verifies balanced 5-account double-entry clearing (`5100`, `2110`, `2010`, `2120`, `5190`), SHA-256 hash chaining, `AP Voucher Var ($)` (exposing `$775,849.89–$1,134,441.18` carrier-cash freeze distortion inside `Baseline 3` across clean/noise/subtle/heterogeneous regimes), `Dispute Admin ($)` (`$35/exception`, `$25/$50` sensitivity), secondary OCR `DISPUTE_CLEARANCE` (`$24,622.50 → $487.50` on `STRESS_NOISE`), `Class A Overbill Recall = 100.0%`, and `Pre-Detection Class C Exposure ($)`.
   - Causal FPR-matched `Baseline 3 (target_fpr=0.015)` collapses Class B F1 `0.440 → 0.145` (`STRESS_NOISE`, leakage `$398,463.09 → $489,883.58`) and `0.775 → 0.518` (`LOW`, leakage `$126,890.17 → $199,157.39`).

---

## 3. Critical Boundaries, Caveats, & Threat-Model Honesty

Reviewers must see the following non-negotiable disclosures preserved verbatim in the future manuscript:

1. **Conditional Martingale Proof vs. Plug-In Warmup & Late-Changepoint Prior Tax:** Supermartingale validity holds strictly conditional on $p_{0,f}^{\text{null}} \ge p_{0,f}^{\text{true}}$ and conditional arrival independence. Finite-warmup MoM-EB + Wilson (`z_u = 1.25`) is an empirically calibrated approximation; temporal/weather autocorrelation remains a stated threat to validity. The causal polynomial prior ($b=5.0, \epsilon=0.90, \sum w_k \approx 0.916 < 1$) imposes a `+14.84` nat late-changepoint tax at load `5,000` ($w_{5000} \approx 3.585 \times 10^{-7}$ vs. unit weight `1`; `+12.78` nats vs. $w_1 = 0.1273$).
2. **Operational Boundaries & Negative Results Disclosed:**
   - **Step-Change Bound vs. Ramp Overhead & Right-Censored `ADD`:** $N_{\min}^{\text{KL}}$ is a step-change lower bound; linear ramps + Wilson margin + polynomial weights require `3.35x–4.39x` post-warmup loads for full recall (`20k` subtle / `40k` heterogeneous), explaining `0.300` held-out recall at `10k` (`ADD = 129.190d`, `Censored ADD = 132.220d` subtle; `98.430d` / `124.910d` heterogeneous). Pure-null `Recall`/`F1`/`ADD` are properly reported as `N/A`.
   - **Irreducible Paper-Receipt Floor & Misspecification Pareto Curve:** On `STRESS_NOISE`, `SUT v2` faces `$24,622.50` pre-OCR net variance (`$487.50` post-OCR, `1.48%` FPR, `$377.50` yard-linger leakage; `$265.75` mean across `20` held-out seeds). Under misspecified clock skew (`±6m..±30m`), FPR degrades smoothly `1.47% → 4.34%` while holding `C F1 >= 0.840`; yard-buffer Pareto peaks at `32m` (`1.47%` FPR, `B F1 = 0.771`, `C F1 = 0.960`).
   - **Single-Lane Rollup Boundary (`25`-lane):** Fragmented `75`-lane vendor-wide creep rises `0/5 → 3/5` (`5k`) and `0/5 → 5/5` (`10k`, `F1 = 0.909`, `97.6d` ADD, `1` FP), whereas `25`-lane localized creep yields **zero pooling gain** (`1/5 → 1/5` at `5k`; `2/5 → 2/5` at `10k`).
   - **Warmup Poisoning & Operational Scope:** Unsupervised MoM-EB cannot detect chronic pre-existing inflation during warmup (`test_plane2_warmup_poisoning_boundary_s2`); v0.2.0 covers live-load/live-unload FTL shipments (with multi-stop facility-grouped dwell), leaving trailer pools, milk-run proration, factoring float, and routing-guide waterfalls to future modular extensions.
   - **De-Conflated Appendix FinOps Check:** Domain Pack B validates interface portability only (`2m` VPC heartbeat jitter, `0` paper lumpers, authentic negative CAISO SP15 `-$5.23/MWh` LMP, `0.00%` FPR, `$786.25` / `$0.00` net variance, `Class C F1 = 1.000` / `0.000` at sparse `10k` `40×25`), NOT empirical production GPU vendor billing fault distributions.

---

## 4. Gate 6 Eleven-Point Cohesion Checklist Audit

| # | Gate 6 Audit Criterion | Status | Canonical Evidence |
| :---: | :--- | :---: | :--- |
| 1 | **Artifact Presence** | **PASS** | [`docs/RESEARCH_FOUNDATION_AND_LOCKED_RQS.md`](../docs/RESEARCH_FOUNDATION_AND_LOCKED_RQS.md), [`docs/LITERATURE_AND_POSITIONING.md`](../docs/LITERATURE_AND_POSITIONING.md), [`docs/FRAMEWORK_REUSE_GUIDE.md`](../docs/FRAMEWORK_REUSE_GUIDE.md), [`docs/THREAD_DECISION_AND_EVOLUTION_LOG.md`](../docs/THREAD_DECISION_AND_EVOLUTION_LOG.md), [`artifacts/validation_report.md`](../artifacts/validation_report.md), [`artifacts/confirmatory_report.md`](../artifacts/confirmatory_report.md), [`artifacts/sweeps/sweep_summary.json`](../artifacts/sweeps/sweep_summary.json), [`artifacts/sweeps/multiseed_confirmatory.json`](../artifacts/sweeps/multiseed_confirmatory.json), , [`paper/references.bib`](references.bib) |
| 2 | **Cross-Document Consistency** | **PASS** | Unified `270,000` Gate 5A transaction accounting (`70k` across `7` FTL regimes + `150k` density + `30k` rollup + `20k` appendix FinOps) plus `20`-seed held-out Gate 5B (`1,200,000` shipments, `seeds 101..120`) & `5`-seed misspecification aligned across `README.md`, `docs/`, ``, and `artifacts/` |
| 3 | **Citation Verification Ledger** | **PASS** | `47:47` exact key/metadata parity between [`docs/LITERATURE_AND_POSITIONING.md`](../docs/LITERATURE_AND_POSITIONING.md) and [`paper/references.bib`](references.bib) (adding `Snodgrass 1985/2000`, `Hevner 2004`, `Cheng 2025`, `Kouvelis 2021`, `Wuttke 2013`, `49 U.S.C. §§ 13710(a)(3), 14101(b)`) |
| 4 | **Unsourced Numbers Check** | **PASS** | Sourced FMCSA count (`787,189` active carriers), CAISO negative LMP (`-$5.23/MWh`), bilateral `$35/exception` (`$25/$50` sensitivity), and explicit parametric stress disclosures |
| 5 | **Threat-Model & Boundaries** | **PASS** | 11-row matrix covering Classes `A–D2`, Warmup Poisoning, Adaptive Sub-$N_{\min}^{\text{KL}}$, Double-Factoring, Dual-Sensor Spoofing, Multi-Tier Broker Opacity, and Uncommitted Verbal Spot Addenda |
| 6 | **Code & Invariant Soundness** | **PASS** | `frozen=True` Pydantic v2 schemas (`13` exported schemas), `Decimal` (`ROUND_HALF_UP`), balanced 5-account double-entry hash-chained `AccrualLedger`, zero `ground_truth_labels` leakage, `random.Random(seed)` isolation, `38/38` tests passing |
| 7 | **Verified Gate 5B Outcomes** | **PASS** | Full deterministic Gate 5A (`seed=42`, `270k` tx) AND frozen held-out Gate 5B (`seeds 101..120`, `1.2M` tx) suites completed cleanly with zero non-finite values |
| 8 | **Multi-Axis Triangulation** | **PASS** | `7` FTL regimes (incl. de-mirrored `STRESS_BOUNDARY_CONTINUOUS`) + `5k → 40k` density scaling + `75`/`25`-lane sparse rollups + appendix FinOps interface check + `2` pure-null $H_0$ multi-seed regimes + clock-skew/yard-buffer misspecification |
| 9 | **Freeze Gate (`5A -> 5B`) & Post-Hoc** | **PASS** |  (`status: "frozen"`) matches the executed `seeds 101..120` held-out confirmatory & `seeds 101..105` misspecification/calibrated-SPC/ML suite 1:1 |
| 10 | **Canonical `.md` + `.bib` Hygiene** | **PASS** | [`paper/references.bib`](references.bib) (`47` entries) ready; zero `\begin{table` / raw LaTeX bleed in governance docs/reports; pandoc `.tex` templates staged in  |
| 11 | **Integrity Gate & Hard Stop** | **PASS** | Mechanical Integrity Gate (`verify_empirical_integrity.py --strict`) passes with `0` violations / `0` parity errors; Zone 2 $\to$ Zone 3 Human Hard Stop enforced prior to Gate 7 |

---

## 5. Integrity Gate & Actionable Guidance for First-Draft Assembly

1. **Drafting Structure (`paper/manuscript.md` + `paper/references.bib`):** Lead with the Design Science Research (`Hevner et al., 2004`) moat (transportation financial outcomes $\times$ Hexagonal architecture), present `Baseline 2b` vs. `Baseline 2c` vs. `SUT v2` honestly across both `STRESS_NOISE` and `STRESS_BOUNDARY_CONTINUOUS`, report balanced double-entry AP voucher & dispute-admin economics alongside post-OCR variance, contrast causal online `SR e-BH` / `e-Bonferroni` against horizon/multiplicity-calibrated `Page CUSUM` / `Roberts EWMA`, and keep Cloud GPU FinOps strictly in a compact appendix interface check.
2. **Pre-Replication Governance:** Do **not** execute `scripts/package_preprint_replication.py` for public Zenodo/SSRN/TechRxiv release until `paper/manuscript.md` passes Gate 6 draft review + `check_plagiarism.py --strict` and explicit human approval lifts the Zone 2 $\to$ Zone 3 hard stop.
