---
title: "Gate 5 Empirical Validation Report (v2): EBFA & Dual-Plane FCDG Sweep"
intent: "Reports reproducible Precision, Recall, F1 (Classes A-D), STP %, False-Positive Exception Rate, Month-End Accrual Variance, Symmetric AP Voucher Variance, Bilateral Dispute Admin Cost, Average Detection Delay (ADD), and anytime-valid e-Process/e-BH + calibrated SPC ablations across 7 systems and clean/adversarial transportation settlement regimes."
type: "reference"
status: "active"
skills_applied:
  - "empirical-methodologist"
  - "research-scoper"
last_updated: "2026-12-20"
---

# Gate 5 Empirical Validation Report: EBFA & Dual-Plane FCDG (v2 Adversarial Hardened)

**Benchmark Configuration (v2 Adversarial Hardened):** `seed=42` | `10,000` US Truckload (FTL) shipments per regime (`70,000` total main-matrix shipments across `7` regimes; `270,000` total sweep transactions including `150,000` density phase-transition + `30,000` sparse-rollup + `20,000` FinOps cross-domain) | `180` days (`2025-01-01` to `2025-06-29`) | `50` FMCSA carriers | `25` BTS FAF5 O-D lanes | exact U.S. EIA weekly PADD diesel.

> [!NOTE]
> **Transportation Finance x Software Architecture Posture:** All figures below come verbatim from deterministic sweeps consuming identical immutable JSONL streams (zero hardcoded outcomes, zero label peeking). Alongside clean Low/Medium/High regimes, evaluates four adversarial stress regimes (`stress_noise`, `stress_subtle_drift`, `stress_heterogeneous`, and de-mirrored `stress_boundary_continuous`), five baselines (including `Baseline 2b Hardened ERP`, `Baseline 2c Line-Level TMS`, and `Baseline 3 ML Isolation Forest`), double-entry AP voucher & dispute-admin economics, Average Detection Delay (`ADD`, days post-onset), and anytime-valid `SR e-BH` vs. calibrated SPC.

---

## 1. Comparative Performance Matrix Across Clean & Adversarial Stress Regimes

Format for fault-class columns: `Precision / Recall / **F1**`. Class C is scored at the `Carrier x Facility` cohort level across all monitored cohorts; Class D combines D1 (duplicate blocking) and D2 (non-mutating open-period post-close telematics compensation).

### Low (~3% Clean Error Regime)

*Injected Faults:* Class A (Stale EIA FSC) = `124` (`94` overbills, `0` micro-underbills <= `$1.00`) | Class B (Unverified DET/LMP) = `113` | Class C Drifting Cohorts = `3` (`ALSM:FAC-489-02, CREN:FAC-061-05, HOHH:FAC-380-12`) | Class D1 Duplicates = `70` | Class D2 Post-Close `DOCK_OUT` = `297`.

| System | Class A (P/R/F1) | Class B (P/R/F1) | Class C Cohort (P/R/F1) | Class D (P/R/F1) | STP % | FP Exc. Rate | Gross Month-End Accrual Var ($) | Net Reconciled Var ($) | AP Voucher Var ($) | Dispute Admin ($) | Unrecovered Leakage ($) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline 1 (2-Way AP + 20% Sampling)** | 1.000 / 0.008 / **0.016** | 0.947 / 0.159 / **0.273** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `96.39%` | `3.46%` | `$196559.73` (`0.78%`) | `$191512.59` | `$191512.59` | `$12740.00` | `$192157.71` |
| **Baseline 2 (Stateless 3-Way Rule Engine)** | 1.000 / 0.492 / **0.659** | 0.548 / 0.761 / **0.637** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `97.84%` | `0.72%` | `$164543.15` (`0.65%`) | `$164543.15` | `$164543.15` | `$7630.00` | `$180218.27` |
| **Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup)** | 1.000 / 0.895 / **0.945** | 1.000 / 1.000 / **1.000** | 0.000 / 0.000 / **0.000** | 1.000 / 0.191 / **0.320** | `97.08%` | `0.00%` | `$15956.19` (`0.06%`) | `$630.83` | `$630.83` | `$7840.00` | `$14.29` |
| **Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup)** | 1.000 / 0.895 / **0.945** | 1.000 / 1.000 / **1.000** | 0.000 / 0.000 / **0.000** | 1.000 / 0.191 / **0.320** | `97.08%` | `0.00%` | `$15956.19` (`0.06%`) | `$630.83` | `$630.83` | `$7840.00` | `$14.29` |
| **Baseline 3 (ML Isolation Forest Per-Invoice Anomaly)** | 0.971 / 0.274 / **0.428** | 0.987 / 0.655 / **0.787** | 0.000 / 0.000 / **0.000** | 1.000 / 0.065 / **0.123** | `96.01%` | `2.77%` | `$61860.79` (`0.24%`) | `$48917.41` | `$1134441.18` | `$13230.00` | `$94084.90` |
| **Proposed SUT (EBFA + Dual-Plane FCDG)** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | `96.95%` | `0.00%` | `$5547.50` (`0.02%`) | `$0.00` | `$645.12` | `$8295.00` | `$0.00` |
| **Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH)** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | `96.95%` | `0.00%` | `$125.00` (`0.00%`) | `$0.00` | `$645.12` | `$8295.00` | `$0.00` |

### Medium (~8% Clean Error Regime)

*Injected Faults:* Class A (Stale EIA FSC) = `380` (`305` overbills, `0` micro-underbills <= `$1.00`) | Class B (Unverified DET/LMP) = `253` | Class C Drifting Cohorts = `3` (`ALSM:FAC-489-02, CREN:FAC-061-05, HOHH:FAC-380-12`) | Class D1 Duplicates = `176` | Class D2 Post-Close `DOCK_OUT` = `491`.

| System | Class A (P/R/F1) | Class B (P/R/F1) | Class C Cohort (P/R/F1) | Class D (P/R/F1) | STP % | FP Exc. Rate | Gross Month-End Accrual Var ($) | Net Reconciled Var ($) | AP Voucher Var ($) | Dispute Admin ($) | Unrecovered Leakage ($) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline 1 (2-Way AP + 20% Sampling)** | 1.000 / 0.024 / **0.046** | 0.983 / 0.229 / **0.372** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `96.12%` | `3.43%` | `$538678.96` (`2.15%`) | `$538678.96` | `$538678.96` | `$13825.00` | `$540963.44` |
| **Baseline 2 (Stateless 3-Way Rule Engine)** | 0.989 / 0.455 / **0.623** | 0.711 / 0.759 / **0.734** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `95.63%` | `0.78%` | `$496063.09` (`1.98%`) | `$496063.09` | `$496063.09` | `$15575.00` | `$514201.32` |
| **Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup)** | 1.000 / 0.903 / **0.949** | 1.000 / 1.000 / **1.000** | 0.000 / 0.000 / **0.000** | 1.000 / 0.264 / **0.418** | `92.41%` | `0.00%` | `$15512.61` (`0.06%`) | `$2244.15` | `$2244.15` | `$20860.00` | `$40.33` |
| **Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup)** | 1.000 / 0.903 / **0.949** | 1.000 / 1.000 / **1.000** | 0.000 / 0.000 / **0.000** | 1.000 / 0.264 / **0.418** | `92.41%` | `0.00%` | `$15512.61` (`0.06%`) | `$2244.15` | `$2244.15` | `$20860.00` | `$40.33` |
| **Baseline 3 (ML Isolation Forest Per-Invoice Anomaly)** | 0.955 / 0.168 / **0.286** | 0.978 / 0.712 / **0.824** | 0.000 / 0.000 / **0.000** | 1.000 / 0.088 / **0.163** | `95.42%` | `1.74%` | `$232784.50` (`0.93%`) | `$229185.54` | `$1016244.04` | `$14245.00` | `$262035.38` |
| **Proposed SUT (EBFA + Dual-Plane FCDG)** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | `92.05%` | `0.00%` | `$7877.50` (`0.03%`) | `$0.00` | `$2284.48` | `$22155.00` | `$0.00` |
| **Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH)** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | `92.05%` | `0.00%` | `$282.50` (`0.00%`) | `$0.00` | `$2284.48` | `$22155.00` | `$0.00` |

### High (~15% Clean Error Regime)

*Injected Faults:* Class A (Stale EIA FSC) = `624` (`476` overbills, `1` micro-underbills <= `$1.00`) | Class B (Unverified DET/LMP) = `499` | Class C Drifting Cohorts = `5` (`ALSM:FAC-489-02, CREN:FAC-061-05, HALB:FAC-363-10, HEAR:FAC-229-11, HOHH:FAC-380-12`) | Class D1 Duplicates = `320` | Class D2 Post-Close `DOCK_OUT` = `779`.

| System | Class A (P/R/F1) | Class B (P/R/F1) | Class C Cohort (P/R/F1) | Class D (P/R/F1) | STP % | FP Exc. Rate | Gross Month-End Accrual Var ($) | Net Reconciled Var ($) | AP Voucher Var ($) | Dispute Admin ($) | Unrecovered Leakage ($) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline 1 (2-Way AP + 20% Sampling)** | 1.000 / 0.026 / **0.050** | 0.924 / 0.170 / **0.288** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `95.52%` | `3.72%` | `$878269.00` (`3.50%`) | `$878269.00` | `$878269.00` | `$16170.00` | `$882416.98` |
| **Baseline 2 (Stateless 3-Way Rule Engine)** | 0.977 / 0.466 / **0.631** | 0.795 / 0.763 / **0.779** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `92.50%` | `0.92%` | `$806643.73` (`3.21%`) | `$806643.73` | `$806643.73` | `$27090.00` | `$829362.96` |
| **Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup)** | 1.000 / 0.925 / **0.961** | 1.000 / 1.000 / **1.000** | 0.000 / 0.000 / **0.000** | 1.000 / 0.291 / **0.451** | `86.47%` | `0.00%` | `$20140.79` (`0.08%`) | `$4095.69` | `$4095.69` | `$37660.00` | `$52.29` |
| **Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup)** | 1.000 / 0.925 / **0.961** | 1.000 / 1.000 / **1.000** | 0.000 / 0.000 / **0.000** | 1.000 / 0.291 / **0.451** | `86.47%` | `0.00%` | `$20140.79` (`0.08%`) | `$4095.69` | `$4095.69` | `$37660.00` | `$52.29` |
| **Baseline 3 (ML Isolation Forest Per-Invoice Anomaly)** | 0.825 / 0.083 / **0.151** | 0.954 / 0.535 / **0.685** | 0.000 / 0.000 / **0.000** | 1.000 / 0.062 / **0.117** | `94.94%` | `1.52%` | `$573084.89` (`2.28%`) | `$573084.89` | `$1022587.53` | `$15890.00` | `$602996.16` |
| **Proposed SUT (EBFA + Dual-Plane FCDG)** | 1.000 / 0.998 / **0.999** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | `86.03%` | `0.00%` | `$15532.50` (`0.06%`) | `$0.00` | `$4147.98` | `$39270.00` | `$0.00` |
| **Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH)** | 1.000 / 0.998 / **0.999** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | `86.03%` | `0.00%` | `$200.00` (`0.00%`) | `$0.00` | `$4147.98` | `$39270.00` | `$0.00` |

### Stress A: Cyber-Physical Telemetry Noise, Paper Lumpers & Supplemental Invoices

*Injected Faults:* Class A (Stale EIA FSC) = `341` (`192` overbills, `17` micro-underbills <= `$1.00`) | Class B (Unverified DET/LMP) = `248` | Class C Drifting Cohorts = `3` (`ALSM:FAC-489-02, CREN:FAC-061-05, HOHH:FAC-380-12`) | Class D1 Duplicates = `186` | Class D2 Post-Close `DOCK_OUT` = `492` | Supplemental `DET` Invoices = `138`.

| System | Class A (P/R/F1) | Class B (P/R/F1) | Class C Cohort (P/R/F1) | Class D (P/R/F1) | STP % | FP Exc. Rate | Gross Month-End Accrual Var ($) | Net Reconciled Var ($) | AP Voucher Var ($) | Dispute Admin ($) | Unrecovered Leakage ($) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline 1 (2-Way AP + 20% Sampling)** | 1.000 / 0.015 / **0.029** | 0.612 / 0.210 / **0.312** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `95.64%` | `3.95%` | `$532685.67` (`2.09%`) | `$532685.67` | `$532685.67` | `$15750.00` | `$540493.01` |
| **Baseline 2 (Stateless 3-Way Rule Engine)** | 0.968 / 0.352 / **0.516** | 0.454 / 0.790 / **0.577** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `94.62%` | `2.31%` | `$469622.02` (`1.84%`) | `$469622.02` | `$469622.02` | `$19425.00` | `$515159.36` |
| **Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup)** | 1.000 / 0.798 / **0.887** | 0.415 / 1.000 / **0.587** | 0.000 / 0.000 / **0.000** | 0.574 / 0.274 / **0.371** | `88.51%` | `4.95%` | `$59227.37` (`0.23%`) | `$51660.21` | `$51660.21` | `$35000.00` | `$33.38` |
| **Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup)** | 1.000 / 0.798 / **0.887** | 0.371 / 1.000 / **0.541** | 0.000 / 0.000 / **0.000** | 1.000 / 0.274 / **0.431** | `89.16%` | `4.25%` | `$48566.12` (`0.19%`) | `$34386.46` | `$34386.46` | `$32655.00` | `$33.38` |
| **Baseline 3 (ML Isolation Forest Per-Invoice Anomaly)** | 0.857 / 0.123 / **0.215** | 0.365 / 0.552 / **0.440** | 0.000 / 0.000 / **0.000** | 0.174 / 0.043 / **0.069** | `94.85%` | `3.39%` | `$353714.85` (`1.39%`) | `$353714.85` | `$775849.89` | `$17605.00` | `$411736.29` |
| **Proposed SUT (EBFA + Dual-Plane FCDG)** | 1.000 / 0.950 / **0.974** | 0.371 / 1.000 / **0.541** | 0.000 / 0.000 / **0.000** | 1.000 / 1.000 / **1.000** | `86.40%` | `6.74%` | `$33992.50` (`0.13%`) | `$29677.50` | `$34419.84` | `$42630.00` | `$0.00` |
| **Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH)** | 1.000 / 0.950 / **0.974** | 0.625 / 1.000 / **0.769** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | `91.27%` | `1.48%` | `$24622.50` (`0.10%`) | `$24622.50` | `$27421.09` | `$25025.00` | `$377.50` |

### Stress B: True Subtle Class C Creep (4% -> 16% Cap, 5 Drifting Cohorts)

*Injected Faults:* Class A (Stale EIA FSC) = `377` (`194` overbills, `20` micro-underbills <= `$1.00`) | Class B (Unverified DET/LMP) = `254` | Class C Drifting Cohorts = `5` (`ALSM:FAC-489-02, CREN:FAC-061-05, HALB:FAC-363-10, HEAR:FAC-229-11, HOHH:FAC-380-12`) | Class D1 Duplicates = `176` | Class D2 Post-Close `DOCK_OUT` = `497`.

| System | Class A (P/R/F1) | Class B (P/R/F1) | Class C Cohort (P/R/F1) | Class D (P/R/F1) | STP % | FP Exc. Rate | Gross Month-End Accrual Var ($) | Net Reconciled Var ($) | AP Voucher Var ($) | Dispute Admin ($) | Unrecovered Leakage ($) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline 1 (2-Way AP + 20% Sampling)** | 1.000 / 0.013 / **0.026** | 0.957 / 0.177 / **0.299** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `96.18%` | `3.45%` | `$550445.97` (`2.20%`) | `$550445.97` | `$550445.97` | `$13615.00` | `$553502.84` |
| **Baseline 2 (Stateless 3-Way Rule Engine)** | 0.977 / 0.337 / **0.501** | 0.736 / 0.768 / **0.751** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `96.12%` | `0.70%` | `$509712.33` (`2.03%`) | `$509712.33` | `$509712.33` | `$13825.00` | `$526849.20` |
| **Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup)** | 1.000 / 0.764 / **0.866** | 1.000 / 1.000 / **1.000** | 0.000 / 0.000 / **0.000** | 1.000 / 0.262 / **0.415** | `92.94%` | `0.00%` | `$17128.75` (`0.07%`) | `$3006.29` | `$3006.29` | `$18970.00` | `$50.58` |
| **Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup)** | 1.000 / 0.764 / **0.866** | 1.000 / 1.000 / **1.000** | 0.000 / 0.000 / **0.000** | 1.000 / 0.262 / **0.415** | `92.94%` | `0.00%` | `$17128.75` (`0.07%`) | `$3006.29` | `$3006.29` | `$18970.00` | `$50.58` |
| **Baseline 3 (ML Isolation Forest Per-Invoice Anomaly)** | 0.897 / 0.138 / **0.239** | 0.977 / 0.673 / **0.797** | 0.000 / 0.000 / **0.000** | 1.000 / 0.092 / **0.169** | `95.58%` | `1.76%` | `$219541.01` (`0.88%`) | `$219541.01` | `$1033758.70` | `$13580.00` | `$252865.43` |
| **Proposed SUT (EBFA + Dual-Plane FCDG)** | 1.000 / 0.947 / **0.973** | 1.000 / 1.000 / **1.000** | 1.000 / 0.800 / **0.889** | 1.000 / 1.000 / **1.000** | `92.27%` | `0.00%` | `$8187.50` (`0.03%`) | `$0.00` | `$3056.87` | `$21385.00` | `$0.00` |
| **Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH)** | 1.000 / 0.947 / **0.973** | 1.000 / 1.000 / **1.000** | 1.000 / 0.400 / **0.571** | 1.000 / 1.000 / **1.000** | `92.27%` | `0.00%` | `$272.50` (`0.00%`) | `$0.00` | `$3056.87` | `$21385.00` | `$0.00` |

### Stress C: ATRI-2024 Heterogeneous Facilities (Dry Van 4% / Cross-Dock 10% / Reefer 22%)

*Injected Faults:* Class A (Stale EIA FSC) = `376` (`195` overbills, `19` micro-underbills <= `$1.00`) | Class B (Unverified DET/LMP) = `248` | Class C Drifting Cohorts = `4` (`ALSM:FAC-489-02, CREN:FAC-061-05, HEAR:FAC-229-11, HOHH:FAC-380-12`) | Class D1 Duplicates = `178` | Class D2 Post-Close `DOCK_OUT` = `488`.

| System | Class A (P/R/F1) | Class B (P/R/F1) | Class C Cohort (P/R/F1) | Class D (P/R/F1) | STP % | FP Exc. Rate | Gross Month-End Accrual Var ($) | Net Reconciled Var ($) | AP Voucher Var ($) | Dispute Admin ($) | Unrecovered Leakage ($) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline 1 (2-Way AP + 20% Sampling)** | 1.000 / 0.011 / **0.021** | 0.982 / 0.214 / **0.351** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `95.47%` | `4.11%` | `$555748.85` (`2.21%`) | `$555748.85` | `$555748.85` | `$16135.00` | `$558822.58` |
| **Baseline 2 (Stateless 3-Way Rule Engine)** | 0.977 / 0.346 / **0.511** | 0.585 / 0.762 / **0.662** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `95.54%` | `1.32%` | `$502917.16` (`2.00%`) | `$502917.16` | `$502917.16` | `$15890.00` | `$533122.14` |
| **Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup)** | 1.000 / 0.774 / **0.873** | 1.000 / 1.000 / **1.000** | 0.000 / 0.000 / **0.000** | 1.000 / 0.267 / **0.422** | `92.96%` | `0.00%` | `$23485.49` (`0.09%`) | `$3025.61` | `$3025.61` | `$18865.00` | `$48.12` |
| **Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup)** | 1.000 / 0.774 / **0.873** | 1.000 / 1.000 / **1.000** | 0.000 / 0.000 / **0.000** | 1.000 / 0.267 / **0.422** | `92.96%` | `0.00%` | `$23485.49` (`0.09%`) | `$3025.61` | `$3025.61` | `$18865.00` | `$48.12` |
| **Baseline 3 (ML Isolation Forest Per-Invoice Anomaly)** | 0.882 / 0.160 / **0.270** | 0.976 / 0.657 / **0.785** | 0.000 / 0.000 / **0.000** | 1.000 / 0.113 / **0.202** | `95.92%` | `1.25%` | `$218246.41` (`0.87%`) | `$203479.13` | `$929845.63` | `$11900.00` | `$230747.38` |
| **Proposed SUT (EBFA + Dual-Plane FCDG)** | 1.000 / 0.950 / **0.974** | 1.000 / 1.000 / **1.000** | 0.182 / 0.500 / **0.267** | 1.000 / 1.000 / **1.000** | `92.31%` | `0.00%` | `$9627.50` (`0.04%`) | `$0.00` | `$3073.73` | `$21175.00` | `$0.00` |
| **Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH)** | 1.000 / 0.950 / **0.974** | 1.000 / 1.000 / **1.000** | 1.000 / 0.250 / **0.400** | 1.000 / 1.000 / **1.000** | `92.31%` | `0.00%` | `$287.50` (`0.00%`) | `$0.00` | `$3073.73` | `$21175.00` | `$0.00` |

### Stress D: De-Mirrored Continuous Boundary Dwell (120m Cliff), Gaussian Skew & Split/Subset Rebills

*Injected Faults:* Class A (Stale EIA FSC) = `353` (`191` overbills, `21` micro-underbills <= `$1.00`) | Class B (Unverified DET/LMP) = `281` | Class C Drifting Cohorts = `4` (`ALSM:FAC-489-02, CREN:FAC-061-05, HEAR:FAC-229-11, HOHH:FAC-380-12`) | Class D1 Duplicates = `248` | Class D2 Post-Close `DOCK_OUT` = `418` | Supplemental `DET` Invoices = `231`.

| System | Class A (P/R/F1) | Class B (P/R/F1) | Class C Cohort (P/R/F1) | Class D (P/R/F1) | STP % | FP Exc. Rate | Gross Month-End Accrual Var ($) | Net Reconciled Var ($) | AP Voucher Var ($) | Dispute Admin ($) | Unrecovered Leakage ($) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline 1 (2-Way AP + 20% Sampling)** | 1.000 / 0.025 / **0.050** | 0.513 / 0.210 / **0.298** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `95.29%` | `4.08%` | `$644812.48` (`2.56%`) | `$644812.48` | `$644812.48` | `$17290.00` | `$653399.69` |
| **Baseline 2 (Stateless 3-Way Rule Engine)** | 0.985 / 0.382 / **0.551** | 0.504 / 0.712 / **0.590** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `94.91%` | `1.97%` | `$595271.74` (`2.36%`) | `$595271.74` | `$595271.74` | `$18655.00` | `$632298.95` |
| **Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup)** | 1.000 / 0.753 / **0.860** | 0.356 / 1.000 / **0.525** | 0.000 / 0.000 / **0.000** | 0.518 / 0.372 / **0.433** | `85.49%` | `7.56%` | `$52945.63` (`0.21%`) | `$48067.89` | `$48067.89` | `$44520.00` | `$124.32` |
| **Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup)** | 1.000 / 0.753 / **0.860** | 0.305 / 1.000 / **0.468** | 0.000 / 0.000 / **0.000** | 1.000 / 0.201 / **0.335** | `87.55%` | `6.50%` | `$219934.53` (`0.87%`) | `$219934.53` | `$219934.53` | `$40985.00` | `$256439.24` |
| **Baseline 3 (ML Isolation Forest Per-Invoice Anomaly)** | 0.929 / 0.074 / **0.137** | 0.274 / 0.374 / **0.316** | 0.000 / 0.000 / **0.000** | 0.055 / 0.019 / **0.029** | `95.07%` | `3.95%` | `$555050.46` (`2.20%`) | `$555050.46` | `$233369.71` | `$17640.00` | `$601125.20` |
| **Proposed SUT (EBFA + Dual-Plane FCDG)** | 1.000 / 0.941 / **0.969** | 0.305 / 1.000 / **0.468** | 0.000 / 0.000 / **0.000** | 1.000 / 1.000 / **1.000** | `82.39%` | `10.33%` | `$28847.50` (`0.11%`) | `$25740.00` | `$36447.21` | `$55895.00` | `$57.50` |
| **Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH)** | 1.000 / 0.941 / **0.969** | 0.527 / 0.986 / **0.686** | 0.000 / 0.000 / **0.000** | 1.000 / 1.000 / **1.000** | `88.99%` | `3.16%` | `$20741.25` (`0.08%`) | `$20646.25` | `$29588.46` | `$31710.00` | `$383.75` |

---

## 2. Granular Class D Decomposition (Idempotency D1 vs. Post-Close Telematics D2)

*(Note: Reactive baselines report `0` closed-period mutations only because they drop `100%` of post-close `DOCK_OUT` events (`0.0%` coverage); EBFA handles `100.0%` of post-close telematics with `0` closed-period mutations.)*

| Regime | System | Class D1 Duplicate (P/R/F1) | Class D2 Late-Event Coverage % | Closed-Period Mutations |
| :--- | :--- | :---: | :---: | :---: |
| `LOW` | Baseline 1 (2-Way AP + 20% Sampling) | 0.000 / 0.000 / **0.000** | `0.0%` | `0` |
| `LOW` | Baseline 2 (Stateless 3-Way Rule Engine) | 0.000 / 0.000 / **0.000** | `0.0%` | `0` |
| `LOW` | Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup) | 1.000 / 1.000 / **1.000** | `0.0%` | `0` |
| `LOW` | Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup) | 1.000 / 1.000 / **1.000** | `0.0%` | `0` |
| `LOW` | Baseline 3 (ML Isolation Forest Per-Invoice Anomaly) | 1.000 / 0.343 / **0.511** | `0.0%` | `0` |
| `LOW` | Proposed SUT (EBFA + Dual-Plane FCDG) | 1.000 / 1.000 / **1.000** | `100.0%` | `0` |
| `LOW` | Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH) | 1.000 / 1.000 / **1.000** | `100.0%` | `0` |
| `MEDIUM` | Baseline 1 (2-Way AP + 20% Sampling) | 0.000 / 0.000 / **0.000** | `0.0%` | `0` |
| `MEDIUM` | Baseline 2 (Stateless 3-Way Rule Engine) | 0.000 / 0.000 / **0.000** | `0.0%` | `0` |
| `MEDIUM` | Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup) | 1.000 / 1.000 / **1.000** | `0.0%` | `0` |
| `MEDIUM` | Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup) | 1.000 / 1.000 / **1.000** | `0.0%` | `0` |
| `MEDIUM` | Baseline 3 (ML Isolation Forest Per-Invoice Anomaly) | 1.000 / 0.335 / **0.502** | `0.0%` | `0` |
| `MEDIUM` | Proposed SUT (EBFA + Dual-Plane FCDG) | 1.000 / 1.000 / **1.000** | `100.0%` | `0` |
| `MEDIUM` | Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH) | 1.000 / 1.000 / **1.000** | `100.0%` | `0` |
| `HIGH` | Baseline 1 (2-Way AP + 20% Sampling) | 0.000 / 0.000 / **0.000** | `0.0%` | `0` |
| `HIGH` | Baseline 2 (Stateless 3-Way Rule Engine) | 0.000 / 0.000 / **0.000** | `0.0%` | `0` |
| `HIGH` | Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup) | 1.000 / 1.000 / **1.000** | `0.0%` | `0` |
| `HIGH` | Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup) | 1.000 / 1.000 / **1.000** | `0.0%` | `0` |
| `HIGH` | Baseline 3 (ML Isolation Forest Per-Invoice Anomaly) | 1.000 / 0.212 / **0.350** | `0.0%` | `0` |
| `HIGH` | Proposed SUT (EBFA + Dual-Plane FCDG) | 1.000 / 1.000 / **1.000** | `100.0%` | `0` |
| `HIGH` | Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH) | 1.000 / 1.000 / **1.000** | `100.0%` | `0` |
| `STRESS_NOISE` | Baseline 1 (2-Way AP + 20% Sampling) | 0.000 / 0.000 / **0.000** | `0.0%` | `0` |
| `STRESS_NOISE` | Baseline 2 (Stateless 3-Way Rule Engine) | 0.000 / 0.000 / **0.000** | `0.0%` | `0` |
| `STRESS_NOISE` | Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup) | 0.574 / 1.000 / **0.729** | `0.0%` | `0` |
| `STRESS_NOISE` | Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup) | 1.000 / 1.000 / **1.000** | `0.0%` | `0` |
| `STRESS_NOISE` | Baseline 3 (ML Isolation Forest Per-Invoice Anomaly) | 0.174 / 0.156 / **0.164** | `0.0%` | `0` |
| `STRESS_NOISE` | Proposed SUT (EBFA + Dual-Plane FCDG) | 1.000 / 1.000 / **1.000** | `100.0%` | `0` |
| `STRESS_NOISE` | Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH) | 1.000 / 1.000 / **1.000** | `100.0%` | `0` |
| `STRESS_SUBTLE_DRIFT` | Baseline 1 (2-Way AP + 20% Sampling) | 0.000 / 0.000 / **0.000** | `0.0%` | `0` |
| `STRESS_SUBTLE_DRIFT` | Baseline 2 (Stateless 3-Way Rule Engine) | 0.000 / 0.000 / **0.000** | `0.0%` | `0` |
| `STRESS_SUBTLE_DRIFT` | Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup) | 1.000 / 1.000 / **1.000** | `0.0%` | `0` |
| `STRESS_SUBTLE_DRIFT` | Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup) | 1.000 / 1.000 / **1.000** | `0.0%` | `0` |
| `STRESS_SUBTLE_DRIFT` | Baseline 3 (ML Isolation Forest Per-Invoice Anomaly) | 1.000 / 0.352 / **0.521** | `0.0%` | `0` |
| `STRESS_SUBTLE_DRIFT` | Proposed SUT (EBFA + Dual-Plane FCDG) | 1.000 / 1.000 / **1.000** | `100.0%` | `0` |
| `STRESS_SUBTLE_DRIFT` | Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH) | 1.000 / 1.000 / **1.000** | `100.0%` | `0` |
| `STRESS_HETEROGENEOUS` | Baseline 1 (2-Way AP + 20% Sampling) | 0.000 / 0.000 / **0.000** | `0.0%` | `0` |
| `STRESS_HETEROGENEOUS` | Baseline 2 (Stateless 3-Way Rule Engine) | 0.000 / 0.000 / **0.000** | `0.0%` | `0` |
| `STRESS_HETEROGENEOUS` | Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup) | 1.000 / 1.000 / **1.000** | `0.0%` | `0` |
| `STRESS_HETEROGENEOUS` | Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup) | 1.000 / 1.000 / **1.000** | `0.0%` | `0` |
| `STRESS_HETEROGENEOUS` | Baseline 3 (ML Isolation Forest Per-Invoice Anomaly) | 1.000 / 0.421 / **0.593** | `0.0%` | `0` |
| `STRESS_HETEROGENEOUS` | Proposed SUT (EBFA + Dual-Plane FCDG) | 1.000 / 1.000 / **1.000** | `100.0%` | `0` |
| `STRESS_HETEROGENEOUS` | Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH) | 1.000 / 1.000 / **1.000** | `100.0%` | `0` |
| `STRESS_BOUNDARY_CONTINUOUS` | Baseline 1 (2-Way AP + 20% Sampling) | 0.000 / 0.000 / **0.000** | `0.0%` | `0` |
| `STRESS_BOUNDARY_CONTINUOUS` | Baseline 2 (Stateless 3-Way Rule Engine) | 0.000 / 0.000 / **0.000** | `0.0%` | `0` |
| `STRESS_BOUNDARY_CONTINUOUS` | Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup) | 0.518 / 1.000 / **0.682** | `0.0%` | `0` |
| `STRESS_BOUNDARY_CONTINUOUS` | Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup) | 1.000 / 0.540 / **0.702** | `0.0%` | `0` |
| `STRESS_BOUNDARY_CONTINUOUS` | Baseline 3 (ML Isolation Forest Per-Invoice Anomaly) | 0.055 / 0.052 / **0.054** | `0.0%` | `0` |
| `STRESS_BOUNDARY_CONTINUOUS` | Proposed SUT (EBFA + Dual-Plane FCDG) | 1.000 / 1.000 / **1.000** | `100.0%` | `0` |
| `STRESS_BOUNDARY_CONTINUOUS` | Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH) | 1.000 / 1.000 / **1.000** | `100.0%` | `0` |

---

## 3. Plane 2 Cohort Drift Detector Ablation & Average Detection Delay (ADD)

Below are Plane 2 cohort detector ablations comparing legacy Normal `z`, fixed-horizon **Exact-Binomial Dynamic Bonferroni** (`global` vs. ATRI-2024 `facility_stratified` Empirical-Bayes warmup baseline), **Horizon/Multiplicity-Calibrated `CUSUM` & `EWMA`**, and **Anytime-Valid Mixture Binomial e-Process** with `e-Bonferroni` and `e-BH` (Dandapanthula & Ramdas, `arXiv:2501.04130v5`), reporting **Average Detection Delay (`Mean ADD (d)`, post-onset days elapsed from `drift_onset_utc` to `first_triggered_utc`)** across true positives:

### `LOW` — Low (~3% Clean Error Regime)

| Detector Rule | TP | FP | FN | Precision | Recall | **F1** | Mean ADD (d) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Legacy Normal z >= 2.5 (Global p0, Bonf OFF)` | `3` | `8` | `0` | `0.273` | `1.000` | **`0.429`** | `83.9d` |
| `Legacy Normal z >= 2.8 (Global p0, Bonf OFF)` | `3` | `3` | `0` | `0.500` | `1.000` | **`0.667`** | `84.1d` |
| `Exact Binomial + Dynamic Bonferroni (FWER=0.05, Default)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `96.3d` |
| `Exact Binomial + Dynamic Bonferroni (MoM Facility-EB p0, FWER=0.05)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `106.1d` |
| `Anytime-Valid SR e-Detector + e-Bonferroni (MoM Facility-EB, FWER=0.05)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `129.9d` |
| `Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.05)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `129.6d` |
| `Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.10)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `123.5d` |
| `Page Binomial CUSUM (MoM Facility-EB, h=ln(M/0.05))` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `98.7d` |
| `Page Binomial CUSUM (Horizon-Calibrated Siegmund, FWER=0.05)` | `2` | `0` | `1` | `1.000` | `0.667` | **`0.800`** | `129.7d` |
| `Roberts Bernoulli EWMA (MoM Facility-EB, lambda=0.08, L=3.0)` | `3` | `13` | `0` | `0.188` | `1.000` | **`0.316`** | `83.3d` |
| `Roberts Bernoulli EWMA (Cornish-Fisher Multiplicity-Calibrated, FWER=0.05)` | `1` | `0` | `2` | `1.000` | `0.333` | **`0.500`** | `125.0d` |

**SUT v2 Fired Cohort Alerts (`LOW`):**

| Verdict | Cohort (`SCAC:Facility`) | Attribution | N | Baseline p0 | Observed p_hat | e-Value | Normal z | ADD (d) | Est. Exposure ($) |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **TP** | `ALSM:FAC-489-02` | `carrier_moral_hazard` | `88` | `0.0527` | `0.1818` | `4063.3634` | `5.4230` | `129.2d` | `$1512.00` |
| **TP** | `CREN:FAC-061-05` | `carrier_moral_hazard` | `75` | `0.0527` | `0.2400` | `19498177.5990` | `7.2621` | `124.6d` | `$1587.36` |
| **TP** | `HOHH:FAC-380-12` | `carrier_moral_hazard` | `97` | `0.0527` | `0.1856` | `292570.7244` | `5.8589` | `116.6d` | `$1975.62` |

### `MEDIUM` — Medium (~8% Clean Error Regime)

| Detector Rule | TP | FP | FN | Precision | Recall | **F1** | Mean ADD (d) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Legacy Normal z >= 2.5 (Global p0, Bonf OFF)` | `3` | `3` | `0` | `0.500` | `1.000` | **`0.667`** | `58.1d` |
| `Legacy Normal z >= 2.8 (Global p0, Bonf OFF)` | `3` | `1` | `0` | `0.750` | `1.000` | **`0.857`** | `61.7d` |
| `Exact Binomial + Dynamic Bonferroni (FWER=0.05, Default)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `89.6d` |
| `Exact Binomial + Dynamic Bonferroni (MoM Facility-EB p0, FWER=0.05)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `91.2d` |
| `Anytime-Valid SR e-Detector + e-Bonferroni (MoM Facility-EB, FWER=0.05)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `100.9d` |
| `Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.05)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `100.8d` |
| `Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.10)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `94.6d` |
| `Page Binomial CUSUM (MoM Facility-EB, h=ln(M/0.05))` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `89.3d` |
| `Page Binomial CUSUM (Horizon-Calibrated Siegmund, FWER=0.05)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `107.2d` |
| `Roberts Bernoulli EWMA (MoM Facility-EB, lambda=0.08, L=3.0)` | `3` | `11` | `0` | `0.214` | `1.000` | **`0.353`** | `59.5d` |
| `Roberts Bernoulli EWMA (Cornish-Fisher Multiplicity-Calibrated, FWER=0.05)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `104.4d` |

**SUT v2 Fired Cohort Alerts (`MEDIUM`):**

| Verdict | Cohort (`SCAC:Facility`) | Attribution | N | Baseline p0 | Observed p_hat | e-Value | Normal z | ADD (d) | Est. Exposure ($) |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **TP** | `ALSM:FAC-489-02` | `carrier_moral_hazard` | `96` | `0.0596` | `0.2604` | `153769615.3721` | `8.3113` | `89.3d` | `$2619.00` |
| **TP** | `CREN:FAC-061-05` | `carrier_moral_hazard` | `84` | `0.0596` | `0.2500` | `22467279.4205` | `7.3712` | `94.1d` | `$2005.89` |
| **TP** | `HOHH:FAC-380-12` | `carrier_moral_hazard` | `91` | `0.0596` | `0.2418` | `16927995.6916` | `7.3401` | `100.3d` | `$2453.53` |

### `HIGH` — High (~15% Clean Error Regime)

| Detector Rule | TP | FP | FN | Precision | Recall | **F1** | Mean ADD (d) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Legacy Normal z >= 2.5 (Global p0, Bonf OFF)` | `5` | `8` | `0` | `0.385` | `1.000` | **`0.556`** | `57.1d` |
| `Legacy Normal z >= 2.8 (Global p0, Bonf OFF)` | `5` | `7` | `0` | `0.417` | `1.000` | **`0.588`** | `69.4d` |
| `Exact Binomial + Dynamic Bonferroni (FWER=0.05, Default)` | `5` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `85.5d` |
| `Exact Binomial + Dynamic Bonferroni (MoM Facility-EB p0, FWER=0.05)` | `5` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `87.7d` |
| `Anytime-Valid SR e-Detector + e-Bonferroni (MoM Facility-EB, FWER=0.05)` | `5` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `101.4d` |
| `Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.05)` | `5` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `96.5d` |
| `Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.10)` | `5` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `92.7d` |
| `Page Binomial CUSUM (MoM Facility-EB, h=ln(M/0.05))` | `5` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `87.6d` |
| `Page Binomial CUSUM (Horizon-Calibrated Siegmund, FWER=0.05)` | `5` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `111.7d` |
| `Roberts Bernoulli EWMA (MoM Facility-EB, lambda=0.08, L=3.0)` | `5` | `8` | `0` | `0.385` | `1.000` | **`0.556`** | `48.2d` |
| `Roberts Bernoulli EWMA (Cornish-Fisher Multiplicity-Calibrated, FWER=0.05)` | `5` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `105.7d` |

**SUT v2 Fired Cohort Alerts (`HIGH`):**

| Verdict | Cohort (`SCAC:Facility`) | Attribution | N | Baseline p0 | Observed p_hat | e-Value | Normal z | ADD (d) | Est. Exposure ($) |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **TP** | `ALSM:FAC-489-02` | `carrier_moral_hazard` | `102` | `0.0660` | `0.2451` | `28267515.4040` | `7.2870` | `84.1d` | `$2226.19` |
| **TP** | `CREN:FAC-061-05` | `carrier_moral_hazard` | `71` | `0.0660` | `0.2958` | `22330588.5730` | `7.7997` | `94.1d` | `$2078.26` |
| **TP** | `HALB:FAC-363-10` | `carrier_moral_hazard` | `91` | `0.0660` | `0.3407` | `999999999.9999` | `10.5550` | `68.7d` | `$3592.12` |
| **TP** | `HEAR:FAC-229-11` | `carrier_moral_hazard` | `67` | `0.0660` | `0.2388` | `10472.7992` | `5.6984` | `116.1d` | `$1531.54` |
| **TP** | `HOHH:FAC-380-12` | `carrier_moral_hazard` | `86` | `0.0660` | `0.2326` | `118062.6447` | `6.2227` | `100.3d` | `$1965.29` |

### `STRESS_NOISE` — Stress A: Cyber-Physical Telemetry Noise, Paper Lumpers & Supplemental Invoices

| Detector Rule | TP | FP | FN | Precision | Recall | **F1** | Mean ADD (d) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Legacy Normal z >= 2.5 (Global p0, Bonf OFF)` | `3` | `26` | `0` | `0.103` | `1.000` | **`0.188`** | `54.6d` |
| `Legacy Normal z >= 2.8 (Global p0, Bonf OFF)` | `3` | `19` | `0` | `0.136` | `1.000` | **`0.240`** | `57.9d` |
| `Exact Binomial + Dynamic Bonferroni (FWER=0.05, Default)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `77.5d` |
| `Exact Binomial + Dynamic Bonferroni (MoM Facility-EB p0, FWER=0.05)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `82.5d` |
| `Anytime-Valid SR e-Detector + e-Bonferroni (MoM Facility-EB, FWER=0.05)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `103.3d` |
| `Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.05)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `99.1d` |
| `Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.10)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `89.6d` |
| `Page Binomial CUSUM (MoM Facility-EB, h=ln(M/0.05))` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `86.9d` |
| `Page Binomial CUSUM (Horizon-Calibrated Siegmund, FWER=0.05)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `113.1d` |
| `Roberts Bernoulli EWMA (MoM Facility-EB, lambda=0.08, L=3.0)` | `3` | `27` | `0` | `0.100` | `1.000` | **`0.182`** | `48.2d` |
| `Roberts Bernoulli EWMA (Cornish-Fisher Multiplicity-Calibrated, FWER=0.05)` | `3` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `120.8d` |

*(Plane-1-to-Plane-2 Detention Starvation Coupling: ablation above runs on `Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH)`'s `AUTO_APPROVED` stream (`521` approved `DET` claims -> `3` TP / `0` FP / `0` FN); under `Proposed SUT (EBFA + Dual-Plane FCDG)`, noisy `DOCK_OUT` dropouts/skew shrink `AUTO_APPROVED` `DET` claims to `18` -> `0` TP / `0` FP / `3` FN.)*

**SUT v2 Fired Cohort Alerts (`STRESS_NOISE`):**

| Verdict | Cohort (`SCAC:Facility`) | Attribution | N | Baseline p0 | Observed p_hat | e-Value | Normal z | ADD (d) | Est. Exposure ($) |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **TP** | `ALSM:FAC-489-02` | `carrier_moral_hazard` | `76` | `0.0433` | `0.2895` | `999999999.9999` | `10.5462` | `81.3d` | `$2881.99` |
| **TP** | `CREN:FAC-061-05` | `carrier_moral_hazard` | `94` | `0.0433` | `0.2340` | `999999999.9999` | `9.0879` | `100.8d` | `$2286.19` |
| **TP** | `HOHH:FAC-380-12` | `carrier_moral_hazard` | `102` | `0.0433` | `0.3137` | `999999999.9999` | `13.4212` | `86.7d` | `$3852.15` |

### `STRESS_SUBTLE_DRIFT` — Stress B: True Subtle Class C Creep (4% -> 16% Cap, 5 Drifting Cohorts)

| Detector Rule | TP | FP | FN | Precision | Recall | **F1** | Mean ADD (d) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Legacy Normal z >= 2.5 (Global p0, Bonf OFF)` | `5` | `2` | `0` | `0.714` | `1.000` | **`0.833`** | `66.4d` |
| `Legacy Normal z >= 2.8 (Global p0, Bonf OFF)` | `5` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `73.1d` |
| `Exact Binomial + Dynamic Bonferroni (FWER=0.05, Default)` | `4` | `0` | `1` | `1.000` | `0.800` | **`0.889`** | `109.0d` |
| `Exact Binomial + Dynamic Bonferroni (MoM Facility-EB p0, FWER=0.05)` | `4` | `0` | `1` | `1.000` | `0.800` | **`0.889`** | `116.2d` |
| `Anytime-Valid SR e-Detector + e-Bonferroni (MoM Facility-EB, FWER=0.05)` | `1` | `0` | `4` | `1.000` | `0.200` | **`0.333`** | `125.9d` |
| `Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.05)` | `1` | `0` | `4` | `1.000` | `0.200` | **`0.333`** | `125.9d` |
| `Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.10)` | `2` | `0` | `3` | `1.000` | `0.400` | **`0.571`** | `126.9d` |
| `Page Binomial CUSUM (MoM Facility-EB, h=ln(M/0.05))` | `4` | `0` | `1` | `1.000` | `0.800` | **`0.889`** | `116.0d` |
| `Page Binomial CUSUM (Horizon-Calibrated Siegmund, FWER=0.05)` | `1` | `0` | `4` | `1.000` | `0.200` | **`0.333`** | `142.0d` |
| `Roberts Bernoulli EWMA (MoM Facility-EB, lambda=0.08, L=3.0)` | `5` | `11` | `0` | `0.312` | `1.000` | **`0.476`** | `60.0d` |
| `Roberts Bernoulli EWMA (Cornish-Fisher Multiplicity-Calibrated, FWER=0.05)` | `1` | `0` | `4` | `1.000` | `0.200` | **`0.333`** | `125.9d` |

**SUT v2 Fired Cohort Alerts (`STRESS_SUBTLE_DRIFT`):**

| Verdict | Cohort (`SCAC:Facility`) | Attribution | N | Baseline p0 | Observed p_hat | e-Value | Normal z | ADD (d) | Est. Exposure ($) |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **TP** | `CREN:FAC-061-05` | `carrier_moral_hazard` | `88` | `0.0604` | `0.1477` | `547.6911` | `3.4366` | `127.9d` | `$818.42` |
| **TP** | `HALB:FAC-363-10` | `carrier_moral_hazard` | `103` | `0.0604` | `0.1845` | `49734.7179` | `5.2827` | `125.9d` | `$1738.97` |

### `STRESS_HETEROGENEOUS` — Stress C: ATRI-2024 Heterogeneous Facilities (Dry Van 4% / Cross-Dock 10% / Reefer 22%)

| Detector Rule | TP | FP | FN | Precision | Recall | **F1** | Mean ADD (d) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Legacy Normal z >= 2.5 (Global p0, Bonf OFF)` | `3` | `16` | `1` | `0.158` | `0.750` | **`0.261`** | `105.5d` |
| `Legacy Normal z >= 2.8 (Global p0, Bonf OFF)` | `3` | `14` | `1` | `0.176` | `0.750` | **`0.286`** | `105.5d` |
| `Exact Binomial + Dynamic Bonferroni (FWER=0.05, Default)` | `2` | `9` | `2` | `0.182` | `0.500` | **`0.267`** | `121.6d` |
| `Exact Binomial + Dynamic Bonferroni (MoM Facility-EB p0, FWER=0.05)` | `1` | `0` | `3` | `1.000` | `0.250` | **`0.400`** | `85.8d` |
| `Anytime-Valid SR e-Detector + e-Bonferroni (MoM Facility-EB, FWER=0.05)` | `1` | `0` | `3` | `1.000` | `0.250` | **`0.400`** | `124.6d` |
| `Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.05)` | `1` | `0` | `3` | `1.000` | `0.250` | **`0.400`** | `124.6d` |
| `Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.10)` | `1` | `0` | `3` | `1.000` | `0.250` | **`0.400`** | `105.3d` |
| `Page Binomial CUSUM (MoM Facility-EB, h=ln(M/0.05))` | `1` | `0` | `3` | `1.000` | `0.250` | **`0.400`** | `85.8d` |
| `Page Binomial CUSUM (Horizon-Calibrated Siegmund, FWER=0.05)` | `1` | `0` | `3` | `1.000` | `0.250` | **`0.400`** | `127.9d` |
| `Roberts Bernoulli EWMA (MoM Facility-EB, lambda=0.08, L=3.0)` | `3` | `11` | `1` | `0.214` | `0.750` | **`0.333`** | `98.0d` |
| `Roberts Bernoulli EWMA (Cornish-Fisher Multiplicity-Calibrated, FWER=0.05)` | `1` | `0` | `3` | `1.000` | `0.250` | **`0.400`** | `129.7d` |

**SUT v2 Fired Cohort Alerts (`STRESS_HETEROGENEOUS`):**

| Verdict | Cohort (`SCAC:Facility`) | Attribution | N | Baseline p0 | Observed p_hat | e-Value | Normal z | ADD (d) | Est. Exposure ($) |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **TP** | `CREN:FAC-061-05` | `carrier_moral_hazard` | `87` | `0.0330` | `0.1724` | `1569903.5481` | `7.2739` | `105.3d` | `$1517.77` |

### `STRESS_BOUNDARY_CONTINUOUS` — Stress D: De-Mirrored Continuous Boundary Dwell (120m Cliff), Gaussian Skew & Split/Subset Rebills

| Detector Rule | TP | FP | FN | Precision | Recall | **F1** | Mean ADD (d) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `Legacy Normal z >= 2.5 (Global p0, Bonf OFF)` | `3` | `15` | `1` | `0.167` | `0.750` | **`0.273`** | `109.3d` |
| `Legacy Normal z >= 2.8 (Global p0, Bonf OFF)` | `3` | `13` | `1` | `0.188` | `0.750` | **`0.300`** | `116.3d` |
| `Exact Binomial + Dynamic Bonferroni (FWER=0.05, Default)` | `0` | `7` | `4` | `0.000` | `0.000` | **`0.000`** | `N/A` |
| `Exact Binomial + Dynamic Bonferroni (MoM Facility-EB p0, FWER=0.05)` | `0` | `2` | `4` | `0.000` | `0.000` | **`0.000`** | `N/A` |
| `Anytime-Valid SR e-Detector + e-Bonferroni (MoM Facility-EB, FWER=0.05)` | `0` | `2` | `4` | `0.000` | `0.000` | **`0.000`** | `N/A` |
| `Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.05)` | `0` | `2` | `4` | `0.000` | `0.000` | **`0.000`** | `N/A` |
| `Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.10)` | `0` | `2` | `4` | `0.000` | `0.000` | **`0.000`** | `N/A` |
| `Page Binomial CUSUM (MoM Facility-EB, h=ln(M/0.05))` | `0` | `2` | `4` | `0.000` | `0.000` | **`0.000`** | `N/A` |
| `Page Binomial CUSUM (Horizon-Calibrated Siegmund, FWER=0.05)` | `0` | `1` | `4` | `0.000` | `0.000` | **`0.000`** | `N/A` |
| `Roberts Bernoulli EWMA (MoM Facility-EB, lambda=0.08, L=3.0)` | `0` | `6` | `4` | `0.000` | `0.000` | **`0.000`** | `N/A` |
| `Roberts Bernoulli EWMA (Cornish-Fisher Multiplicity-Calibrated, FWER=0.05)` | `0` | `1` | `4` | `0.000` | `0.000` | **`0.000`** | `N/A` |

*(Plane-1-to-Plane-2 Detention Starvation Coupling: ablation above runs on `Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH)`'s `AUTO_APPROVED` stream (`724` approved `DET` claims -> `0` TP / `2` FP / `4` FN); under `Proposed SUT (EBFA + Dual-Plane FCDG)`, noisy `DOCK_OUT` dropouts/skew shrink `AUTO_APPROVED` `DET` claims to `33` -> `0` TP / `0` FP / `4` FN.)*

**SUT v2 Fired Cohort Alerts (`STRESS_BOUNDARY_CONTINUOUS`):**

| Verdict | Cohort (`SCAC:Facility`) | Attribution | N | Baseline p0 | Observed p_hat | e-Value | Normal z | ADD (d) | Est. Exposure ($) |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **FP** | `SIWE:FAC-472-20` | `facility_congestion` | `96` | `0.0987` | `0.2604` | `4115.7989` | `5.3136` | `125.9d` | `$812.82` |
| **FP** | `STAA:FAC-472-20` | `mixed` | `76` | `0.0987` | `0.3553` | `2701822.9100` | `7.5003` | `84.0d` | `$1401.13` |

### 3B. Shipment-Density Phase-Transition & Wald/KL Operational Sizing Law

Sweeping network shipment volume (`5,000` -> `40,000` loads per 180d across `75` primary `Carrier x Facility` cohorts) establishes the empirical **Minimum Shipment-Density Sizing Law** for anytime-valid `SR e-Detector + e-BH` (`FDR=0.10`):

| Stress Regime | Total Loads (180d) | ~Post-Warmup Loads / Cohort | Wald/KL Min Loads | TP | FP | FN | Precision | Recall | **F1** | Mean ADD (d) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `STRESS_SUBTLE_DRIFT` | `5,000` | `44.4` | `53` | `1` | `0` | `4` | `1.000` | `0.200` | **`0.333`** | `144.8d` |
| `STRESS_SUBTLE_DRIFT` | `10,000` | `88.9` | `53` | `2` | `0` | `3` | `1.000` | `0.400` | **`0.571`** | `126.9d` |
| `STRESS_SUBTLE_DRIFT` | `20,000` | `177.8` | `53` | `5` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `121.9d` |
| `STRESS_SUBTLE_DRIFT` | `40,000` | `355.6` | `53` | `5` | `0` | `0` | `1.000` | `1.000` | **`1.000`** | `79.9d` |
| `STRESS_HETEROGENEOUS` | `5,000` | `44.4` | `81` | `0` | `0` | `4` | `0.000` | `0.000` | **`0.000`** | `N/A` |
| `STRESS_HETEROGENEOUS` | `10,000` | `88.9` | `81` | `1` | `0` | `3` | `1.000` | `0.250` | **`0.400`** | `105.3d` |
| `STRESS_HETEROGENEOUS` | `20,000` | `177.8` | `81` | `2` | `1` | `2` | `0.667` | `0.500` | **`0.571`** | `103.5d` |
| `STRESS_HETEROGENEOUS` | `40,000` | `355.6` | `81` | `4` | `2` | `0` | `0.667` | `1.000` | **`0.800`** | `81.0d` |

*(Empirical Phase-Transition Multiplier: full `1.000` recall requires `3.3x-4.4x` the instantaneous step-change Wald/KL lower bound $N_{\min}^{\text{KL}}$ [`stress_subtle_drift`: `177.8 / 53 = 3.35x`; `stress_heterogeneous`: `355.6 / 81 = 4.39x`], reflecting gradual post-onset ramp, causal polynomial restart prior, and finite-warmup EB uncertainty.)*

### 3C. Hierarchical Vendor-Level `SR e-BH` Rollup on Sparse Lanes (`N < N_min^KL`)

Evaluates KL-routed two-tier `SR e-BH` pooling sparse `Carrier x Facility` lanes below $N_{\min}^{\text{KL}}$ into facility-normalized `Vendor` streams across (a) fragmented `75`-lane heterogeneous vendor-wide creep and (b) single-lane localized creep (quantifying the dilution boundary):

| Scenario | Lanes | Total Loads | ~Post/Lane | ~Post/Vendor | Detector | TP | FP | FN | Precision | Recall | **F1** | Mean ADD (d) |
| :--- | :---: | :---: | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `sparse_vendor_creep_75lanes` | `75` | `5,000` | `14.8` | `83.3` | `Flat Fine-Grain SR e-BH (MoM-EB, Carrier x Facility)` | `0` | `0` | `5` | `0.000` | `0.000` | **`0.000`** | `N/A` |
| `sparse_vendor_creep_75lanes` | `75` | `5,000` | `14.8` | `83.3` | `Naive Global-p0 Vendor Rollup SR e-BH` | `2` | `0` | `3` | `1.000` | `0.400` | **`0.571`** | `130.0d` |
| `sparse_vendor_creep_75lanes` | `75` | `5,000` | `14.8` | `83.3` | `Hierarchical Vendor Rollup SR e-BH (MoM-EB + KL Routing)` | `3` | `0` | `2` | `1.000` | `0.600` | **`0.750`** | `110.1d` |
| `sparse_vendor_creep_75lanes` | `75` | `10,000` | `29.6` | `166.7` | `Flat Fine-Grain SR e-BH (MoM-EB, Carrier x Facility)` | `0` | `0` | `5` | `0.000` | `0.000` | **`0.000`** | `N/A` |
| `sparse_vendor_creep_75lanes` | `75` | `10,000` | `29.6` | `166.7` | `Naive Global-p0 Vendor Rollup SR e-BH` | `3` | `2` | `2` | `0.600` | `0.600` | **`0.600`** | `113.9d` |
| `sparse_vendor_creep_75lanes` | `75` | `10,000` | `29.6` | `166.7` | `Hierarchical Vendor Rollup SR e-BH (MoM-EB + KL Routing)` | `5` | `1` | `0` | `0.833` | `1.000` | **`0.909`** | `97.6d` |
| `single_lane_localized_25lanes` | `25` | `5,000` | `44.4` | `83.3` | `Flat Fine-Grain SR e-BH (MoM-EB, Carrier x Facility)` | `1` | `0` | `4` | `1.000` | `0.200` | **`0.333`** | `144.8d` |
| `single_lane_localized_25lanes` | `25` | `5,000` | `44.4` | `83.3` | `Naive Global-p0 Vendor Rollup SR e-BH` | `1` | `0` | `4` | `1.000` | `0.200` | **`0.333`** | `144.1d` |
| `single_lane_localized_25lanes` | `25` | `5,000` | `44.4` | `83.3` | `Hierarchical Vendor Rollup SR e-BH (MoM-EB + KL Routing)` | `1` | `0` | `4` | `1.000` | `0.200` | **`0.333`** | `144.8d` |
| `single_lane_localized_25lanes` | `25` | `10,000` | `88.9` | `166.7` | `Flat Fine-Grain SR e-BH (MoM-EB, Carrier x Facility)` | `2` | `0` | `3` | `1.000` | `0.400` | **`0.571`** | `126.9d` |
| `single_lane_localized_25lanes` | `25` | `10,000` | `88.9` | `166.7` | `Naive Global-p0 Vendor Rollup SR e-BH` | `3` | `0` | `2` | `1.000` | `0.600` | **`0.750`** | `116.0d` |
| `single_lane_localized_25lanes` | `25` | `10,000` | `88.9` | `166.7` | `Hierarchical Vendor Rollup SR e-BH (MoM-EB + KL Routing)` | `2` | `0` | `3` | `1.000` | `0.400` | **`0.571`** | `126.9d` |

*(Single-Lane Localization Boundary at `25` lanes / `5,000` loads: pooling a single drifting lane across clean sibling vendor lanes yields zero recall gain (`1/5 -> 1/5` detections vs. `0/5 -> 3/5` at `5k` and `0/5 -> 5/5` at `10k` on `75`-lane vendor-wide creep), bounding rollup benefit strictly to multi-lane vendor-wide regimes.)*

### 3D. Class A Overbill Recall (vs. Micro-Underbill Policy) & Pre-Detection Class C Exposure ($)

`Class A Overbill Recall (> $0)` scores strictly Class A overbills (`delta > $0.00`), separating intentional `<= $1.00` favorable micro-underbill auto-approval (`Plane 1` underbill tolerance policy) from true overbill protection (`100.0%` for `SUT v1` and `SUT v2`). `Pre-Detection Class C Exposure ($)` sums cumulative Class C `delta_usd` accrued on undetected cohorts or prior to `first_triggered_utc`.

| Regime | Settlement System | Class A All-Dev. Recall | Class A Overbill Recall (> $0) | Class C Cohort F1 | Pre-Detection Class C Exposure ($) |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `LOW` | Baseline 1 (2-Way AP + 20% Sampling) | `0.8%` | `1.1%` | `0.000` | `$4923.75` |
| `LOW` | Baseline 2 (Stateless 3-Way Rule Engine) | `49.2%` | `45.7%` | `0.000` | `$4923.75` |
| `LOW` | Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup) | `89.5%` | `89.4%` | `0.000` | `$4923.75` |
| `LOW` | Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup) | `89.5%` | `89.4%` | `0.000` | `$4923.75` |
| `LOW` | Baseline 3 (ML Isolation Forest Per-Invoice Anomaly) | `27.4%` | `24.5%` | `0.000` | `$4923.75` |
| `LOW` | Proposed SUT (EBFA + Dual-Plane FCDG) | `100.0%` | `100.0%` | `1.000` | `$1727.50` |
| `LOW` | Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH) | `100.0%` | `100.0%` | `1.000` | `$2735.00` |
| `MEDIUM` | Baseline 1 (2-Way AP + 20% Sampling) | `2.4%` | `2.9%` | `0.000` | `$7466.25` |
| `MEDIUM` | Baseline 2 (Stateless 3-Way Rule Engine) | `45.5%` | `41.0%` | `0.000` | `$7466.25` |
| `MEDIUM` | Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup) | `90.3%` | `90.2%` | `0.000` | `$7466.25` |
| `MEDIUM` | Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup) | `90.3%` | `90.2%` | `0.000` | `$7466.25` |
| `MEDIUM` | Baseline 3 (ML Isolation Forest Per-Invoice Anomaly) | `16.8%` | `14.1%` | `0.000` | `$7466.25` |
| `MEDIUM` | Proposed SUT (EBFA + Dual-Plane FCDG) | `100.0%` | `100.0%` | `1.000` | `$2462.50` |
| `MEDIUM` | Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH) | `100.0%` | `100.0%` | `1.000` | `$2890.00` |
| `HIGH` | Baseline 1 (2-Way AP + 20% Sampling) | `2.6%` | `3.4%` | `0.000` | `$12228.75` |
| `HIGH` | Baseline 2 (Stateless 3-Way Rule Engine) | `46.6%` | `41.6%` | `0.000` | `$12228.75` |
| `HIGH` | Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup) | `92.5%` | `91.6%` | `0.000` | `$12228.75` |
| `HIGH` | Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup) | `92.5%` | `91.6%` | `0.000` | `$12228.75` |
| `HIGH` | Baseline 3 (ML Isolation Forest Per-Invoice Anomaly) | `8.3%` | `5.9%` | `0.000` | `$12228.75` |
| `HIGH` | Proposed SUT (EBFA + Dual-Plane FCDG) | `99.8%` | `100.0%` | `1.000` | `$4398.75` |
| `HIGH` | Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH) | `99.8%` | `100.0%` | `1.000` | `$4943.75` |
| `STRESS_NOISE` | Baseline 1 (2-Way AP + 20% Sampling) | `1.5%` | `2.6%` | `0.000` | `$10627.50` |
| `STRESS_NOISE` | Baseline 2 (Stateless 3-Way Rule Engine) | `35.2%` | `34.4%` | `0.000` | `$10627.50` |
| `STRESS_NOISE` | Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup) | `79.8%` | `83.3%` | `0.000` | `$10627.50` |
| `STRESS_NOISE` | Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup) | `79.8%` | `83.3%` | `0.000` | `$10627.50` |
| `STRESS_NOISE` | Baseline 3 (ML Isolation Forest Per-Invoice Anomaly) | `12.3%` | `7.8%` | `0.000` | `$10627.50` |
| `STRESS_NOISE` | Proposed SUT (EBFA + Dual-Plane FCDG) | `95.0%` | `100.0%` | `0.000` | `$10627.50` |
| `STRESS_NOISE` | Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH) | `95.0%` | `100.0%` | `1.000` | `$3280.00` |
| `STRESS_SUBTLE_DRIFT` | Baseline 1 (2-Way AP + 20% Sampling) | `1.3%` | `2.6%` | `0.000` | `$5737.50` |
| `STRESS_SUBTLE_DRIFT` | Baseline 2 (Stateless 3-Way Rule Engine) | `33.7%` | `31.4%` | `0.000` | `$5737.50` |
| `STRESS_SUBTLE_DRIFT` | Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup) | `76.4%` | `77.8%` | `0.000` | `$5737.50` |
| `STRESS_SUBTLE_DRIFT` | Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup) | `76.4%` | `77.8%` | `0.000` | `$5737.50` |
| `STRESS_SUBTLE_DRIFT` | Baseline 3 (ML Isolation Forest Per-Invoice Anomaly) | `13.8%` | `9.3%` | `0.000` | `$5737.50` |
| `STRESS_SUBTLE_DRIFT` | Proposed SUT (EBFA + Dual-Plane FCDG) | `94.7%` | `100.0%` | `0.889` | `$3737.50` |
| `STRESS_SUBTLE_DRIFT` | Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH) | `94.7%` | `100.0%` | `0.571` | `$5331.25` |
| `STRESS_HETEROGENEOUS` | Baseline 1 (2-Way AP + 20% Sampling) | `1.1%` | `2.1%` | `0.000` | `$4822.50` |
| `STRESS_HETEROGENEOUS` | Baseline 2 (Stateless 3-Way Rule Engine) | `34.6%` | `32.3%` | `0.000` | `$4822.50` |
| `STRESS_HETEROGENEOUS` | Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup) | `77.4%` | `79.0%` | `0.000` | `$4822.50` |
| `STRESS_HETEROGENEOUS` | Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup) | `77.4%` | `79.0%` | `0.000` | `$4822.50` |
| `STRESS_HETEROGENEOUS` | Baseline 3 (ML Isolation Forest Per-Invoice Anomaly) | `16.0%` | `12.8%` | `0.000` | `$4822.50` |
| `STRESS_HETEROGENEOUS` | Proposed SUT (EBFA + Dual-Plane FCDG) | `95.0%` | `100.0%` | `0.267` | `$4137.50` |
| `STRESS_HETEROGENEOUS` | Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH) | `95.0%` | `100.0%` | `0.400` | `$4048.75` |
| `STRESS_BOUNDARY_CONTINUOUS` | Baseline 1 (2-Way AP + 20% Sampling) | `2.5%` | `4.7%` | `0.000` | `$2558.75` |
| `STRESS_BOUNDARY_CONTINUOUS` | Baseline 2 (Stateless 3-Way Rule Engine) | `38.2%` | `39.8%` | `0.000` | `$2558.75` |
| `STRESS_BOUNDARY_CONTINUOUS` | Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup) | `75.3%` | `74.9%` | `0.000` | `$2558.75` |
| `STRESS_BOUNDARY_CONTINUOUS` | Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup) | `75.3%` | `74.9%` | `0.000` | `$2558.75` |
| `STRESS_BOUNDARY_CONTINUOUS` | Baseline 3 (ML Isolation Forest Per-Invoice Anomaly) | `7.4%` | `6.8%` | `0.000` | `$2558.75` |
| `STRESS_BOUNDARY_CONTINUOUS` | Proposed SUT (EBFA + Dual-Plane FCDG) | `94.0%` | `100.0%` | `0.000` | `$2558.75` |
| `STRESS_BOUNDARY_CONTINUOUS` | Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH) | `94.0%` | `100.0%` | `0.000` | `$2558.75` |

---

## 4. v2 Adversarial Findings & Problem-Statement Locking Insights

1. **Cyber-Physical Noise Pareto Frontier (`STRESS_NOISE`):** Under realistic 8% WMS `DOCK_OUT` scan dropouts, +/-12m WMS/ELD clock skew, 1.5% legitimate paper-receipt lumpers, and 30% supplemental `DET` invoices, v1 `Proposed SUT (Strict WMS)` exhibits a genuine non-zero False-Positive Exception Rate while preserving `$0.00` leakage. `Proposed SUT v2 (Geofence Fallback + 12m Skew Tol)` recovers dropped-WMS and clock-skewed legitimate detention loads (lifting STP and cutting FPR near the irreducible 1.5% un-digitized paper-lumper floor, leaving an irreducible `$24,622.50` FTL pre-OCR un-digitized paper-lumper net accrual variance floor (`$487.50` post-OCR vs. `$786.25` paperless FinOps heartbeat-jitter net variance at `0.00%` FPR)) while exposing a small, explicit yard-linger Class B leakage trade-off. Critically, Plane-1-to-Plane-2 detention starvation couples both planes: `Strict WMS` (`18` approved `DET` claims) starves Plane 2 (`0/3` Class C), whereas `Noise-Resilient` (`521` approved `DET` claims) restores full `3/3` cohort detection.
2. **Header ERP (`Baseline 2b`) vs. Line-Level TMS (`Baseline 2c`) vs. Cumulative Subledger (`Proposed SUT`):** `Baseline 2b` (`(SCAC, BOL)` dedup) false-rejects lawful supplemental `DET` invoices (`Class D1` Precision `0.574` on `STRESS_NOISE`). Upgrading to `Baseline 2c` (`(SCAC, BOL, ChargeCodes)` line-level TMS dedup) fixes supplemental `DET` bills on `STRESS_NOISE` (`D1 F1 = 1.000`), yet still fails on adversarial split/subset post-short-pay rebills (`STRESS_BOUNDARY_CONTINUOUS`), lacks post-close `D2` compensation (`0.0%`), and has `0%` Class C drift recall—whereas EBFA's cumulative dollar-conserving subledger achieves `Class D F1 = 1.000` across all 7 regimes (`Baseline 2c` leaks `$256,439.24` on `-SUBDUP` split/subset rebills with `D1` Recall `0.540`, whereas `SUT v2` holds `Class D` `F1 = 1.000`, `FPR = 3.16%`, and `$383.75` total leakage).
3. **Black-Box ML Isolation Forest (`Baseline 3`) vs. Deterministic Control:** Giving unsupervised Isolation Forest engineered financial + dwell features still yields elevated FPR, full-invoice manual holds (`>$775k` AP voucher cash starvation) instead of surgical `SHORT_PAY_PENDING`, missed exact-cent Class A EIA drift, and zero Class C/D2 coverage.
4. **Subtle Creep (`STRESS_SUBTLE_DRIFT`) & Anytime-Valid Conservative Bound:** Under true `4% -> 16%` creep across `M = 75` cohorts, the Wald/KL information floor bounds how quickly any FWER/FDR-valid detector can fire (`~80-127d` post-onset `ADD`). Comparing fixed-horizon `Exact-Binomial Bonferroni` (which peeks across rolling windows) against strictly anytime-valid `Shiryaev-Roberts e-Detector + e-BH` (Dandapanthula & Ramdas 2026) and horizon-calibrated `CUSUM`/`EWMA` directly quantifies the **price of anytime-valid FWER/FDR safety**.
5. **ATRI-2024 Facility Heterogeneity Collapse & Method-of-Moments EB Cure (`STRESS_HETEROGENEOUS`):** Under mixed Dry-Van (`4%`), Cross-Dock (`10%`), and Cold-Storage/Reefer (`22%`) facilities, a global pooled `p_0` triggers a false-positive storm on stable reefer facilities. Method-of-Moments Beta-Binomial Empirical Bayes (`baseline_mode='facility_stratified'`) automatically estimates between-facility variance `tau^2` (collapsing to `global_p0` with `z_scale=1.0` on homogeneous networks while adapting per facility on heterogeneous networks).
6. **ELD Geofence Fallback Also Compresses Month-End Accrual Variance on Late WMS `DOCK_OUT`:** Across clean regimes (`LOW`/`MEDIUM`/`HIGH`), using on-time ELD geofence timestamps to proactively estimate delayed post-close WMS detention cuts Gross Month-End Accrual Variance by `>96%` relative to Strict WMS while reconciling Net Variance to exact `$0.00` once WMS `DOCK_OUT` arrives.
7. **Favorable Micro-Underbill Policy vs. Class A Overbill Protection (`100.0%`):** Under `Plane 1`'s asymmetric `$1.00` underbill / `$0.00` overbill tolerance, favorable carrier micro-underbills (`<= $1.00`) intentionally auto-approve into `5190_PURCHASE_PRICE_VARIANCE`, whereas `Class A Overbill Recall` remains `100.0%` across all regimes alongside explicit `Pre-Detection Class C Exposure ($)` and bilateral dispute labor (`$35/exception`) accounting.
8. **Operational Phase-Transition Multiplier & Sparse Rollup Boundary:** Reaching `100.0%` multi-cohort recall under linear ramp creep requires exceeding the step-change Wald/KL lower bound $N_{\min}^{\text{KL}}$ (`~3.3x-4.4x` on full network sweeps (`stress_subtle_drift`: `177.8 / 53 = 3.35x`; `stress_heterogeneous`: `355.6 / 81 = 4.39x`)); below $N_{\min}^{\text{KL}}$, hierarchical vendor rollup rescues fragmented multi-lane creep (`75` lanes: `0/5 -> 3/5` at `5k`, `0/5 -> 5/5` at `10k`) while showing zero pooling gain when creep is localized to one lane at `25`-lane `5k` (`1/5 -> 1/5`).

### 4B. Formal Unilateral vs. Consortium Threat-Model Sufficiency Matrix

| Fault / Adversarial Class | Example Failure Mode | Unilateral Bi-Temporal Control Plane | Multi-Party Registry / DLT Required? |
| :--- | :--- | :--- | :---: |
| **Formulaic Rate / Index Drift (`Class A`)** | Stale weekly EIA diesel table overbill | **Sufficient** (`100%` overbill recall via immutable `RateContractSnapshot`) | **No** |
| **Unverified Accessorials (`Class B`)** | Unbacked `DET`/`LMP` or yard-linger | **Sufficient up to sensor-noise Pareto bound** (`~1.5%` paper-receipt FPR floor; cleared via secondary OCR `DISPUTE_CLEARANCE`) | **No** *(needs e-receipt webhook)* |
| **Compliant Accessorial Creep (`Class C`)** | Individually valid `DET` creeping `4%->16%+` | **Sufficient when `N >= N_min^KL`** (`0` FPs via MoM-EB + `SR e-BH` + shipper/carrier attribution; pool sparse lanes) | **No** |
| **Cross-Channel & Supplemental Billing (`Class D1`)** | Duplicate PDF after EDI 210; `49 CFR 377.205` supplemental `DET`; split/subset rebills | **Sufficient within single payer** (`100%` F1 via cumulative dollar-conserving subledger) | **No** |
| **Post-Close Out-of-Order Telemetry (`Class D2`)** | Late WMS `DOCK_OUT` arriving after month-end close | **Sufficient** (`0` closed-period mutations, `$0.00` net variance via open-period compensation) | **No** |
| **Cross-Lender Invoice Double-Factoring** | Carrier pledges identical valid invoice to Factor A & Factor B | **Insufficient** (unilateral payer DB cannot see external lender pledges) | **Yes** *(UCC-1 / shared registry / DLT, cf. Narayanam 2022, Cai 2026)* |
| **Collusive Multi-Sensor Spoofing** | Carrier + corrupt dock operator co-forge ELD & WMS clocks | **Insufficient** (both inputs corrupted identically) | **Yes** *(cryptographic hardware location attestation)* |
| **Multi-Tier Broker Sub-Contracting Opacity** | Double-brokering / hidden sub-carrier fuel pass-through fraud | **Insufficient beyond direct tier-1 `RateContractSnapshot`** | **Yes** *(multi-party chain-of-custody registry)* |
| **Bilateral Contract Renegotiation / Spot Market Disputes** | Verbal spot rate addenda never committed to TMS | **Insufficient until committed as new versioned `RateContractSnapshot`** | **Signed bilateral digital tender protocol** |

---

## 5. Provenance & Reproducibility Manifest

### Pinned Federal Open-Data SHA-256 Digests

| File | SHA-256 |
| :--- | :--- |
| `FAF5_metadata.xlsx` | `f48e2cc5be9e305a5c4dabe1de6f15632d85744e1c318e172c8989bfd601c119` |
| `bts_faf5_domestic_truck_od.csv` | `e704bbc32af43ea345fa56d9a017621944a72ec470803d17491e8464a40b7241` |
| `eia_psw18vwall.xls` | `ff2fd9a59e0e2f6d983f858c7591a2bff28bfc299d9fce02f000b44901cf9e2a` |
| `empirical_detention_and_regulatory_benchmarks.json` | `b5ca0259fd81ee166803430ddd33e62e8176d0e1b52a5e1fc146072c1abfb8a5` |
| `fmcsa_census_active_truckload.csv` | `62a59ade1b5d8ab1393c04a059392a6f72bcc3af47cc8086122f3bcb43636794` |

### Sweep Output Stream SHA-256 Digests (`seed=42`)

| Regime | `contracts.jsonl` | `evidence_events.jsonl` | `carrier_claims.jsonl` | `ground_truth_labels.jsonl` |
| :--- | :--- | :--- | :--- | :--- |
| `LOW` | `f708da060d4a20a3...` | `61b35845b0affa52...` | `978c391e31f5ab6a...` | `09c47e6c65664a49...` |
| `MEDIUM` | `ad839e64744561fb...` | `23713adeace36121...` | `82cee0d080056d7f...` | `2fe79880eaca5929...` |
| `HIGH` | `68b9f9abff07ce2a...` | `d4d0cc8dc9eff8f2...` | `4b9d74a3b1536805...` | `193baa3376ed754b...` |
| `STRESS_NOISE` | `7011258c428f5289...` | `3613e9f5d2331993...` | `e36b3778f6c060c4...` | `56dd7d4d22c3514c...` |
| `STRESS_SUBTLE_DRIFT` | `7cdd684e48fae968...` | `69837c7fb7846df7...` | `b79d84a6513e5f6c...` | `4b063e2a063c182d...` |
| `STRESS_HETEROGENEOUS` | `2495aba27624c09a...` | `42810492b42ccda3...` | `6a825ef364cf5daf...` | `ee191f23d7f8f649...` |
| `STRESS_BOUNDARY_CONTINUOUS` | `3015acfeb65c6995...` | `a0af98fabe536a11...` | `c042929808a4ba6f...` | `de22a4637ca8a237...` |

---

## 6. Appendix Interface Check (`Domain Pack B: Cloud / AI GPU Cluster FinOps`)

Executes the **unmodified core engine** (`ShadowInvoiceBuilder`, `Plane1Matcher`, `AccrualLedger`, `Plane2DriftEngine`, and all 5 baselines) over `10,000` GPU reservations per regime (`40` providers x `25` clusters anchored in authentic 2025 U.S. EIA wholesale electricity hubs including negative CAISO SP15 renewable curtailment LMPs + FinOps FOCUS 1.0 + LBNL 2024, with `2m` VPC heartbeat jitter and `0` paper-lumper artifacts):

### FinOps `STRESS_NOISE`

| System | Class A (P/R/F1) | Class B (P/R/F1) | Class C Cohort (P/R/F1) | Class D (P/R/F1) | STP % | FP Exc. Rate | Gross Month-End Accrual Var ($) | Net Reconciled Var ($) | AP Voucher Var ($) | Dispute Admin ($) | Unrecovered Leakage ($) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline 1 (2-Way AP + 20% Sampling)** | 1.000 / 0.015 / **0.030** | 0.909 / 0.204 / **0.333** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `98.10%` | `1.42%` | `$625338.45` (`1.96%`) | `$625338.45` | `$625338.45` | `$6860.00` | `$628037.61` |
| **Baseline 2 (Stateless 3-Way Rule Engine)** | 1.000 / 0.494 / **0.661** | 0.733 / 0.771 / **0.751** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `96.26%` | `0.66%` | `$587589.97` (`1.84%`) | `$587589.97` | `$587589.97` | `$13510.00` | `$603676.63` |
| **Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup)** | 1.000 / 0.904 / **0.950** | 0.534 / 1.000 / **0.696** | 0.000 / 0.000 / **0.000** | 0.553 / 0.271 / **0.364** | `90.13%` | `3.69%` | `$34506.34` (`0.11%`) | `$25414.40` | `$25414.40` | `$29295.00` | `$18.51` |
| **Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup)** | 1.000 / 0.904 / **0.950** | 0.466 / 1.000 / **0.635** | 0.000 / 0.000 / **0.000** | 1.000 / 0.271 / **0.426** | `90.91%` | `2.86%` | `$22096.34` (`0.07%`) | `$8149.40` | `$8149.40` | `$26495.00` | `$18.51` |
| **Baseline 3 (ML Isolation Forest Per-Invoice Anomaly)** | 0.971 / 0.126 / **0.224** | 0.518 / 0.592 / **0.552** | 0.000 / 0.000 / **0.000** | 0.109 / 0.027 / **0.043** | `95.68%` | `2.59%` | `$504495.35` (`1.58%`) | `$504495.35` | `$422319.82` | `$14980.00` | `$544059.56` |
| **Proposed SUT (EBFA + Dual-Plane FCDG)** | 1.000 / 0.981 / **0.990** | 0.466 / 1.000 / **0.635** | 0.000 / 0.000 / **0.000** | 1.000 / 1.000 / **1.000** | `88.21%` | `5.55%` | `$8163.75` (`0.03%`) | `$3878.75` | `$8167.91` | `$36260.00` | `$0.00` |
| **Proposed SUT v2 (Noise-Resilient + Cluster-EB e-BH)** | 1.000 / 0.981 / **0.990** | 1.000 / 0.992 / **0.996** | 1.000 / 1.000 / **1.000** | 1.000 / 1.000 / **1.000** | `93.41%` | `0.00%` | `$973.75` (`0.00%`) | `$786.25` | `$1456.66` | `$17465.00` | `$727.50` |

### FinOps `STRESS_HETEROGENEOUS`

| System | Class A (P/R/F1) | Class B (P/R/F1) | Class C Cohort (P/R/F1) | Class D (P/R/F1) | STP % | FP Exc. Rate | Gross Month-End Accrual Var ($) | Net Reconciled Var ($) | AP Voucher Var ($) | Dispute Admin ($) | Unrecovered Leakage ($) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline 1 (2-Way AP + 20% Sampling)** | 0.875 / 0.028 / **0.053** | 1.000 / 0.169 / **0.289** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `97.94%` | `1.61%` | `$587981.16` (`1.84%`) | `$587981.16` | `$587981.16` | `$7350.00` | `$590520.23` |
| **Baseline 2 (Stateless 3-Way Rule Engine)** | 0.964 / 0.522 / **0.677** | 0.615 / 0.786 / **0.690** | 0.000 / 0.000 / **0.000** | 0.000 / 0.000 / **0.000** | `95.31%` | `1.32%` | `$530740.33` (`1.67%`) | `$530740.33` | `$530740.33` | `$16730.00` | `$559935.65` |
| **Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup)** | 1.000 / 0.922 / **0.959** | 1.000 / 1.000 / **1.000** | 0.000 / 0.000 / **0.000** | 1.000 / 0.271 / **0.427** | `93.28%` | `0.00%` | `$25434.14` (`0.08%`) | `$2525.04` | `$2525.04` | `$17535.00` | `$14.03` |
| **Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup)** | 1.000 / 0.922 / **0.959** | 1.000 / 1.000 / **1.000** | 0.000 / 0.000 / **0.000** | 1.000 / 0.271 / **0.427** | `93.28%` | `0.00%` | `$25434.14` (`0.08%`) | `$2525.04` | `$2525.04` | `$17535.00` | `$14.03` |
| **Baseline 3 (ML Isolation Forest Per-Invoice Anomaly)** | 0.894 / 0.165 / **0.278** | 0.977 / 0.628 / **0.764** | 0.000 / 0.000 / **0.000** | 1.000 / 0.064 / **0.120** | `96.53%` | `1.07%` | `$386343.34` (`1.21%`) | `$386343.34` | `$750548.43` | `$10850.00` | `$406405.32` |
| **Proposed SUT (EBFA + Dual-Plane FCDG)** | 1.000 / 0.984 / **0.992** | 1.000 / 1.000 / **1.000** | 0.200 / 0.500 / **0.286** | 1.000 / 1.000 / **1.000** | `93.13%` | `0.00%` | `$8285.00` (`0.03%`) | `$0.00` | `$2539.07` | `$18095.00` | `$0.00` |
| **Proposed SUT v2 (Noise-Resilient + Cluster-EB e-BH)** | 1.000 / 0.984 / **0.992** | 1.000 / 1.000 / **1.000** | 0.000 / 0.000 / **0.000** | 1.000 / 1.000 / **1.000** | `93.13%` | `0.00%` | `$62.50` (`0.00%`) | `$0.00` | `$2539.07` | `$18095.00` | `$0.00` |

### Pinned FinOps Anchor SHA-256 Digests (`data/finops/`)

| File | SHA-256 |
| :--- | :--- |
| `cluster_workload_queues.csv` | `869dee79e049d95ea2cc36a06f1673a265116d8aa1759634aaafea90a034d7de` |
| `eia_ice_electric_2025final.xlsx` | `5890d90e227ddff14e2beadf231a7a5792c6328f697466f4e2383982a600780b` |
| `finops_focus_and_lbnl_benchmarks.json` | `ba956fb5046c46690410748508db59d511ed46fc51317671c733326e4a3d9f89` |
| `gpu_providers.csv` | `9a74da071b66532480aa2a3c2b330d799542acbdd07f3a156cb7d395793d76c9` |
