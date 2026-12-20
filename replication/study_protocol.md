---
title: "Frozen Confirmatory Study Protocol — Flagship Track A (`fcdg-harness` v0.2.0)"
intent: "Separates Gate 5A Calibration & Diagnostic Benchmarking (seed=42, 270,000 tx, Phase 7 moat remediation) from the frozen Gate 5B Held-Out Monte Carlo Confirmatory Protocol (seeds 101..120 pure-null H0 & stress regimes including stress_boundary_continuous, 5-seed misspecification sensitivity, Baseline 2c, and calibrated CUSUM/EWMA/FPR-matched ML baselines), locking pinned SHA-256 open-data anchors and non-peeking invariants."
type: "study-protocol"
status: "frozen"
skills_applied:
  - "empirical-methodologist"
  - "peer-review-simulator"
last_updated: "2026-12-19"
---

# Confirmatory Study Protocol — Flagship Track A (`fcdg-harness` v0.2.0)

> [!NOTE]
> **Design-Science Calibration vs. Held-Out Monte Carlo Stability Split:** This frozen protocol cleanly partitions **Gate 5A Calibration & Diagnostic Discovery (`seed = 42`, `270,000` transactions, including Phase 7 double-entry subledger, causal online `e-BH`, and de-mirrored simulator hardening)** from the pre-registered **Gate 5B Held-Out Monte Carlo Stability Protocol (`seeds 101..120`, `1,200,000` US FTL shipments across `2` pure-null $H_0$ + `4` adversarial stress regimes + `5`-seed misspecification sensitivity + `Baseline 2c` + calibrated `CUSUM`/`EWMA`/FPR-matched ML baselines)**. All algorithmic hyperparameters calibrated during Gate 5A (`seed = 42`) are **locked and frozen** prior to executing Gate 5B held-out seeds; any newly discovered pattern outside this specification MUST be labeled **Post-Hoc / Exploratory Finding**.

---

## 1. Guiding Research Inquiries (`RQ1`–`RQ3`) & Design-Science Scope Posture

Authoritative wording and interdisciplinary positioning reside in [`docs/RESEARCH_FOUNDATION_AND_LOCKED_RQS.md`](../docs/RESEARCH_FOUNDATION_AND_LOCKED_RQS.md) §0 & §2:
- **Design-Science & Interdisciplinary Moat:** Transportation financial outcomes and strong Hexagonal software architecture form a unified flagship thesis across `RQ1`–`RQ3` rather than separate tracks; Cloud GPU FinOps serves strictly as a compact appendix interface-portability check.
- **`RQ1`:** Bi-temporal shadow settlement and balanced double-entry voucher Pareto frontier (`STP %`, False-Positive Exception Rate, Month-End Accrual Variance, Symmetric `AP Voucher Var ($)`, `Post-OCR Var ($)`, Bilateral `Dispute Admin ($)` at `$35/exception` with `$25/$50` sensitivity, and `Unrecovered Leakage ($)`) under calibrated sensor noise (`8%` WMS dropout, `±12m` bounded and unbounded Gaussian skew, continuous `120m` dwell cliffs, `1.5%` paper lumpers, `-SUBDUP` split/subset rebills) and post-close telemetry lag vs. `Baseline 2b` (header ERP), `Baseline 2c` (line-level TMS), and `Isolation Forest` (`Baseline 3`).
- **`RQ2`:** Method-of-Moments Beta-Binomial Empirical Bayes (`z_scale=1.0` when `tau^2=0`) + causal online polynomial-restarting Shiryaev-Roberts Binomial `e-Detectors` (`e-BH` / `e-Bonferroni`) + shipper-vs.-carrier peer attribution over heterogeneous `Vendor × Facility` streams (`{4%, 10%, 22%}` contracted baselines), step-change Wald/KL lower bound $N_{\min}^{\text{KL}}$ vs. operational scaling (`~3.35x–4.39x`), `Average Detection Delay (ADD)` / `135d` right-censored `ADD`, and hierarchical vendor rollup below $N_{\min}^{\text{KL}}$.
- **`RQ3`:** Unilateral double-entry conservation, SHA-256 hash-chaining, and cumulative vouchered-dollar invariants vs. consortium DLT boundaries (11-row matrix including warmup-period poisoning, adaptive sub-$N_{\min}^{\text{KL}}$ adversaries, broker sub-contract opacity, and uncommitted verbal spot addenda) and zero-infrastructure Hexagonal Ports & Adapters reuse (`DomainPackAnchorPort` / `SyntheticEventStreamPort`).
- **v0.2.0 Operational Scope Boundaries:** Live-load/live-unload FTL shipments with multi-stop facility-grouped dwell accounting under immutable tender-locked `RateContractSnapshot`s and secondary OCR `DISPUTE_CLEARANCE` (excluding drop-and-hook trailer pools, multi-stop milk-run / LTL cost proration, factoring/QuickPay float subledgers, and routing-guide waterfall compliance).

---

## 2. Frozen Pinned Open-Data Anchors & Parametric Framing (SHA-256 Verified)

1. **U.S. FTL Domain Pack (`data/raw/provenance_manifest.json`):**
   - `fmcsa_census_active_truckload.csv` (`2,500` active interstate carriers anchored within FMCSA 2024's `787,189` active USDOT carrier universe)
   - `bts_faf5_domestic_truck_od.csv` + `FAF5_metadata.xlsx` (`2,500` stratified FAF5.7.1 corridors — `500` per band across `5` distance bands and `7` EIA PADDs)
   - `eia_psw18vwall.xls` (`1,705` weekly rows covering all `26` Mondays of `2025-H1`)
   - `empirical_detention_and_regulatory_benchmarks.json` (`ATRI Sept 2024`, `DOT OIG CR-2018-019`, `49 CFR Parts 377–378`)
2. **Appendix Cloud / AI GPU FinOps Domain Pack (`data/finops/provenance_manifest.json`):**
   - `eia_ice_electric_2025final.xlsx` (`1,269` authentic U.S. wholesale electricity hub-day records across `7` hubs, preserving negative CAISO SP15 renewable curtailment LMPs down to `-$5.23/MWh`)
   - `finops_focus_and_lbnl_benchmarks.json` (`FinOps FOCUS 1.0`, `LBNL Dec 2024` Report `LBNL-2001637`)
   - `gpu_providers.csv` and `cluster_workload_queues.csv` (synthetic reference catalogs bounded to public GPU rates and LBNL PUE figures)
   - **Portability Framing:** Domain Pack B executes strictly as a compact **appendix architectural and interface-portability check** (`supports_paper_lumper_receipts=False`, `2m` VPC heartbeat jitter, zero truck paper-lumper artifacts)—not an empirical survey of real-world cloud billing fault incidence rates.
3. **Parametric Stress Classification:** Sensor dropout (`8%`), clock skew (`±12m` bounded and unbounded Gaussian), continuous `[40, 120]m / [121, 320]m` dwell cliffs, un-digitized paper lumpers (`1.5%`), and `{4%, 10%, 22%}` contracted detention settlement baselines are **calibrated parametric stress assumptions** (not raw fault frequencies extracted directly from federal datasets).

---

## 3. Gate 5A: Calibration & Diagnostic Benchmark (`seed = 42`, `270,000` Transactions)

Reproduced deterministically via `uv run python -m fcdg.cli run-sweep --seed 42 --num-shipments 10000 --duration-days 180` (`artifacts/validation_report.md`, `artifacts/sweeps/sweep_summary.json`):
1. **Seven US FTL Regimes (`7 × 10,000 = 70,000` shipments):** `LOW`, `MEDIUM`, `HIGH`, `STRESS_NOISE`, `STRESS_SUBTLE_DRIFT`, `STRESS_HETEROGENEOUS`, and de-mirrored **`STRESS_BOUNDARY_CONTINUOUS`** (continuous `120m` dwell cliff, unbounded Gaussian clock skew, non-oracle `[dock_in_id]` claims on dropped `DOCK_OUT`, compound faults, and `-SUBDUP` split/subset rebills), evaluated across `7` systems (`Baseline 1`, `Baseline 2`, `Baseline 2b`, `Baseline 2c`, `Baseline 3`, `Proposed SUT v1`, `Proposed SUT v2`).
2. **`5k → 40k` Cohort-Density Phase Transition (`150,000` shipments):** Multi-scale sweeps quantifying the gap between the step-change lower bound $N_{\min}^{\text{KL}}$ (`53` / `81` loads) and full-recall operational density (`3.35x` at `20k` subtle / `4.39x` at `40k` heterogeneous), plus the `10k` subtle power-vs.-safety trade-off (`40.0%` causal online `SR e-BH` vs. `80.0%` rolling fixed-horizon Bonferroni and `20.0%` calibrated `CUSUM`/`EWMA`).
3. **`75`-Lane & `25`-Lane Sparse Rollup & Localization Boundary (`30,000` shipments):** `75`-lane multi-lane vendor creep (`0/5 → 3/5` at `5k`, `0/5 → 5/5` at `10k` via `hierarchical_vendor_rollup=True`) alongside zero pooling gain on `25`-lane single-lane localized creep (`1/5 → 1/5` at `5k`, `2/5 → 2/5` at `10k`).
4. **Appendix Cloud GPU FinOps Interface Check (`2 × 10,000 = 20,000` reservations):** `STRESS_NOISE` & `STRESS_HETEROGENEOUS` (`FINOPS_PROFILE`, paperless `2m` heartbeat jitter) confirming zero-core-change portability (`0.00%` FPR, `$786.25` / `$0.00` net variance, `Class D F1 = 1.000`).

### Frozen Calibrated Hyperparameters (Locked Post-Phase 7 prior to Gate 5B)
- **Plane 1 (`SUT v2`):** `allow_geofence_fallback=True`, `geofence_yard_buffer_min=32`, `dwell_clock_tolerance_min=12`, exact `Decimal` `$0.00` overbill / `$1.00` favorable underbill tolerance (`5190_PURCHASE_PRICE_VARIANCE`), cumulative vouchered-dollar `SHORT_PAY_PENDING` conservation, secondary OCR `DISPUTE_CLEARANCE`, balanced 5-account double-entry `AccrualLedger` with SHA-256 hash chaining, bilateral dispute unit cost `$35` (`$25/$50` sensitivity).
- **Plane 2 (`Plane2DriftEngine`):** `detector_mode="e_bh"`, `baseline_mode="facility_stratified"`, `horizon_mode="online_anytime"`, causal online `e-BH` stopping at `first_triggered_utc`, polynomial mixture prior `b=5.0, eps=0.90` ($\sum_{t=1}^\infty w_t \approx 0.916 < 1$), `family_wise_alpha=0.10`, `min_cohort_shipments=20`, `warmup_days=30` with matured receipt horizon `mat_buffer_days = min(28.0, max(2.0, p90_lag))`, Cochran-$Q$ dispersion guard (`z_scale=1.0` when `tau^2=0`), Morris `n_eff = n_f / max(0.25, w_f)`, `eb_uncertainty_z=1.25`, `rollup_kl_multiplier=1.0`, `rollup_kl_target_uplift=0.115`, and peer-rate attribution (`carrier_moral_hazard` / `facility_congestion` / `mixed`).

---

## 4. Gate 5B: Held-Out Monte Carlo Confirmatory Protocol (`seeds 101..120` & Calibrated SPC/ML)

All Gate 5B evaluations run strictly with **frozen Gate 5A hyperparameters** (zero parameter tuning on held-out seeds), executed via `uv run python -m fcdg.cli run-confirmatory --seeds 101-120 --num-shipments 10000 --duration-days 180`:

1. **20 Held-Out Seed Confirmatory Sweep (`seeds 101..120`, `10,000` loads/run, `180` days, `1,200,000` US FTL shipments):**
   - **Pure-Null $H_0$ Regimes (`drift_cohort_size = 0`, `pure_null_homogeneous` & `pure_null_heterogeneous`):** Quantifies unconditional finite-warmup null FWER (`95%` Wilson CI) and FDR of `MoM-EB + Wilson(z_u=1.25) + causal online SR e-Detector / e-BH` and `e-Bonferroni` across `20` independent seeds (`Recall` / `F1` / `ADD` reported as `N/A`, never `0.0`).
   - **Out-of-Sample Stress Regimes (`stress_noise`, `stress_subtle_drift`, `stress_heterogeneous`, `stress_boundary_continuous`):** Evaluates multi-seed distributions (`mean`, exact Student-$t$ 95% CIs clipped to domain bounds, and `median [IQR]`) for Class C Recall, Precision, F1, `ADD` (days post-onset), `135d` right-censored `ADD`, Pre-Detection Class C Exposure (`$`), STP %, FPR %, `AP Voucher Var ($)`, `Dispute Admin ($)`, and `Unrecovered Leakage ($)`.
2. **5-Seed Misspecification & Pareto Sensitivity Suite (`seeds 101..105`):**
   - **Clock-Skew Misspecification:** Fixed `SUT v2` (`dwell_clock_tolerance_min=12, geofence_yard_buffer_min=32`) under `telemetry_clock_skew_max_min ∈ {6, 12, 20, 30}` on `STRESS_NOISE`;
   - **Geofence Yard-Buffer Pareto Curve:** `geofence_yard_buffer_min ∈ {15, 24, 32, 45}` on canonical `STRESS_NOISE` (`±12m` skew);
   - **FPR-Matched vs. Fixed `Baseline 3` ML Comparator:** Fixed `Baseline3IsolationForestAP(anomaly_score_threshold=0.60)` vs. causal `Baseline3IsolationForestAP(target_fpr=0.015)` on `STRESS_NOISE` and `LOW` (`STP %`, `FPR %`, Class B F1, Class C F1, Unrecovered Leakage `$`).
   - *Scope Boundary Notes:* Warmup-Period Poisoning is verified via unit boundary test (`test_plane2_warmup_poisoning_boundary_s2`); temporal autocorrelation / clustered weather bursts and elevated WMS dropouts (`> 8%`) are documented as explicit threats to validity / post-v0.2.0 extensions.
3. **Competitive Sequential SPC & Multiplicity Comparators on Held-Out `SUT v2` `AUTO_APPROVED` Streams:**
   - Head-to-head benchmarking on the exact `AUTO_APPROVED` streams across `seeds 101..120` comparing `7` monitors (`e_value=None` on non-`e`-process SPC charts):
     - **Exact-Binomial Dynamic Bonferroni** (`MoM Facility-EB`, `alpha = 0.05`),
     - **Anytime-Valid `SR e-Detector` + `e-Bonferroni`** (`MoM Facility-EB`, `alpha = 0.05`) & **`e-BH`** (`alpha = 0.10`),
     - **Page (1954) Binomial LLR CUSUM** (`h = ln(M / 0.05)` AND **Horizon-Calibrated Siegmund `FWER = 0.05`**), and
     - **Roberts (1959) Bernoulli EWMA Control Chart** (`lambda = 0.08, L = 3.0` AND **Cornish-Fisher Multiplicity-Calibrated `FWER = 0.05`**).

---

## 5. Non-Peeking, Determinism, & Ledger Invariants

- All monetary/rate fields enforce frozen Pydantic v2 models (`frozen=True`) and exact `Decimal` arithmetic (`ROUND_HALF_UP` to `$0.01`); Python `float` inputs are rejected.
- All simulation RNGs are locally seeded (`random.Random(seed)`), logged in `manifest.json`, and strictly isolated from `ground_truth_labels.jsonl` (only `src/fcdg/evaluator.py` scores against ground truth).
- Gate 5A canonical outputs resolve to [`artifacts/validation_report.md`](../artifacts/validation_report.md) and [`artifacts/sweeps/sweep_summary.json`](../artifacts/sweeps/sweep_summary.json); Gate 5B held-out outputs resolve to [`artifacts/confirmatory_report.md`](../artifacts/confirmatory_report.md) and [`artifacts/sweeps/multiseed_confirmatory.json`](../artifacts/sweeps/multiseed_confirmatory.json). Zero local machine user-home path leaks are permitted in any artifact or script.
