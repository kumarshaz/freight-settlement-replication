# Reusable Engineering & Simulation Framework Guide (`fcdg-harness`)

`fcdg-harness` is architected around a unified **Transportation Financial Outcomes × Hexagonal Software Architecture** core, exposing clean **Ports & Adapters** (`src/fcdg/ports.py`) so that deeper freight modalities (multi-stop milk-runs, drop-and-hook trailer pools, factoring subledgers) and secondary appendix domain adapters can reuse the unmodified financial and statistical core.

---

## 1. Core Architectural Separation

Every B2B usage-, milestone-, or tariff-based settlement pipeline shares four invariant mechanics regardless of industry:
1. **Immutable Commercial Snapshot (`RateContractSnapshot`):** Captures base rates, external index pegs (including signed wholesale energy LMPs), and SLA/free-time thresholds at commitment time using exact `Decimal` math.
2. **Bi-Temporal Execution Telemetry (`PhysicalEvidenceEvent`):** Formalizes Snodgrass bi-temporal valid time (`event_timestamp_utc`) vs. transaction time (`ingested_timestamp_utc`), anchored by a `SHA-256` payload digest and facility-scoped dwell boundaries.
3. **Balanced Double-Entry Shadow Settlement & Hash-Chained Subledger (`ShadowInvoiceBuilder` + `Plane1Matcher` + `AccrualLedger`):** Computes facility-grouped expected liability proactively (`Dr 5100_FREIGHT_EXPENSE / Cr 2110_ACCRUED_FREIGHT_LIABILITY`), clears Plane 1 decisions synchronously into `2010_ACCOUNTS_PAYABLE`, `2120_DISPUTE_HOLD_RESERVE`, and `5190_PURCHASE_PRICE_VARIANCE` (`Dr == Cr` trial-balance invariant + cryptographic SHA-256 hash chaining), enforces cumulative vouchered-dollar conservation against split/subset rebills, clears verified paper receipts via `DISPUTE_CLEARANCE`, and posts post-close open-period true-ups with zero closed-period mutations.
4. **Sequential Multi-Cohort Drift Governance & Attribution (`Plane2DriftEngine`):** Estimates unsupervised Method-of-Moments Beta-Binomial Empirical Bayes priors from matured warmup cohorts (`Cochran-Q` dispersion guard with `z_scale=1.0` when `tau_sq == 0` + Morris `n_eff` Wilson uncertainty), runs causal online `e-BH` over summable polynomial-restarting Shiryaev-Roberts Binomial `e-Processes`, attributes excess detention between **Shipper Facility Congestion** and **Carrier Moral Hazard**, and sizes cohorts via `compute_kl_min_cohort_loads`.

---

## 2. Pluggable Protocol Ports (`src/fcdg/ports.py`)

External engineering teams can reuse the entire core (`shadow_builder.py`, `plane1_matcher.py`, `ledger.py`, `plane2_drift.py`, `isolation_forest.py`, `evaluator.py`) by implementing only two outer adapter ports:

| Protocol Port | US FTL Reference Adapter | Cloud GPU FinOps Adapter (Domain Pack B) |
| :--- | :--- | :--- |
| `DomainPackAnchorPort` | [`PinnedOpenDataAnchorLoader`](../src/fcdg/anchors.py) | [`CloudFinOpsAnchorLoader`](../src/fcdg/finops_pack.py) (`data/finops/`) |
| `SyntheticEventStreamPort` | [`SeededFreightStreamGenerator`](../src/fcdg/generator.py) | [`CloudFinOpsStreamGenerator`](../src/fcdg/finops_pack.py) (`FINOPS_PROFILE`) |
| `ExpectedLiabilityBuilderPort` | [`ShadowInvoiceBuilder`](../src/fcdg/shadow_builder.py) | **Reused unmodified** |
| `SynchronousSettlementMatcherPort` | [`Plane1Matcher`](../src/fcdg/plane1_matcher.py) | **Reused unmodified** |
| `BiTemporalAccrualLedgerPort` | [`AccrualLedger`](../src/fcdg/ledger.py) | **Reused unmodified** |
| `SequentialCohortDriftPort` | [`Plane2DriftEngine`](../src/fcdg/plane2_drift.py) | **Reused unmodified** (`hierarchical_vendor_rollup` optional) |

---

## 3. Appendix Interface Portability Check & Adaptation Blueprints

### Domain Pack B: Cloud / AI GPU Cluster FinOps **(Appendix Interface Portability Check)**
Implemented in [`src/fcdg/finops_pack.py`](../src/fcdg/finops_pack.py) and grounded in [`data/finops/`](../data/finops/) (`U.S. EIA 2025 Wholesale Electricity`, `FinOps FOCUS 1.0`, `LBNL 2024`):
- **Strict Appendix Scope Framing:** While the flagship research thesis is 100% centered on **U.S. Transportation Financial Settlement**, Domain Pack B serves as a compact **appendix architectural-interface check** proving zero-core-change `DomainPackAnchorPort` decouplability—**not** a co-equal domain study or empirical survey of cloud vendor billing fault rates.
- **De-Conflated Digital Physics (`FINOPS_PROFILE`):** Removes physical truck artifacts from cloud reservations: sets `supports_paper_lumper_receipts=False` (`0` paper-lumper receipts), uses `2`-minute VPC/node heartbeat jitter (`yard_in_min_range=(1,2)`, `yard_out_min_range=(0,2)`, `default_yard_buffer_min=2`) rather than a `32`-minute truck yard-jockey buffer, passes an explicit `$0.02/GPU-hr` legacy flat surcharge parameter to `Baseline 1`, and preserves authentic **negative CAISO SP15 renewable curtailment wholesale electricity LMPs (`-$5.23/MWh`)** in `eia_ice_electric_2025final.xlsx` (clamping `expected_fsc_usd()` cleanly to `$0.00` below the `$30/MWh` peg).
- **Contract Snapshot & Telemetry:** Committed GPU hourly reservation rate (`LNH`) + regional wholesale power hub index pass-through above `$30/MWh` peg (`FSC`, scaled by `1000 / PUE` effective GPU-hrs per facility MWh) + `120m` SLA provisioning grace window; Kubernetes/Slurm pod start/end timestamps (`DOCK_IN/OUT`) vs. VPC heartbeat logs (`GEOFENCE_IN/OUT`) under `8%` exporter dropouts.
- **Bi-Temporal Close & Paperless Noise Resolution (`seed=42`):** Because digital GPU reservations have `0` paper Comchek lumper receipts and `2m` heartbeat jitter, `Proposed SUT v2` achieves **`0.00%` FPR** on both `FinOps STRESS_NOISE` (`93.41%` STP, `Class B F1 = 0.996`, `Class C F1 = 1.000`, `Class D F1 = 1.000`, `$973.75` gross variance, `$786.25` net variance, `$1,456.66` AP voucher variance, `$727.50` leakage) and `FinOps STRESS_HETEROGENEOUS` (`93.13%` STP, `$62.50` gross variance, **`$0.00` net variance**, `$0.00` leakage, `0` closed-period mutations, balanced trial balance, valid SHA-256 hash chain).

### Domain Pack C: Healthcare Third-Party Administrator (TPA) & Medical Claims
- **Contract Snapshot:** Payer-provider DRG/CPT fee schedule + time-based anesthesia/observation unit thresholds.
- **Primary vs. Fallback Telemetry:** ADT/EHR admission-discharge timestamps vs. pharmacy/lab timestamps.
- **Supplemental vs. Duplicate (`Class D1`):** Legitimate split professional/facility claims sharing an encounter ID vs. cross-clearinghouse duplicate EDI 837 submissions.
- **Compliant Creep (`Class C`):** `Provider × Facility` high-severity modifier (`-25` / `-59` / observation-hour) upcoding creeping gradually across heterogeneous specialty baselines (primary care `4%` vs. trauma/ED `22%`).

### Domain Pack D: Contract Manufacturing & Evaluated Receipt Settlement (ERS)
- **Contract Snapshot:** BOM unit price pegged to weekly LME metal / resin index (`Class A` stale index risk) + setup/expedite tariff.
- **Telemetry & Close:** MES/barcode Goods Receipt (`GRN`) vs. delayed QA inspection release arriving post-close (`Class D2`).

### Domain Pack E: Wholesale Telecom / Utility Interconnect & SLA Credits
- **Contract Snapshot:** Peering rate deck + packet-loss/outage SLA credit formula.
- **Sensor Imperfection (`STRESS_NOISE`):** SNMP/probe telemetry dropouts (`8%`) and NTP clock skew (`±12s`) vs. monthly wholesale carrier settlement invoices.

---

## 4. Operational Sizing Workflow Before Deploying Cohort Governance

Before enabling automated `Vendor × Facility` drift alerts in production, run `compute_kl_min_cohort_loads` to establish the **step-change information-theoretic lower bound** $N_{\min}^{\text{KL}}$ (assuming an instantaneous jump $p_0 \to p_1$ under known $p_0$), then budget for gradual-ramp, finite-warmup Wilson (`z_u = 1.25`), and anytime-valid polynomial mixture overheads (`~3.3x–4.4x` $N_{\min}^{\text{KL}}$ for `100%` recall). Note also that supermartingale/Ville/`e-BH` guarantees are strictly conditional on $p_{0,f}^{\text{null}} \ge p_{0,f}^{\text{true}}$ and conditional independence; seasonal surges, port congestion, or weather-driven temporal autocorrelation violate independence and require domain-aware guardrails:

```python
from fcdg.plane2_drift import compute_kl_min_cohort_loads

# Example: M = 75 cohorts, baseline p0 = 4.5%, target subtle creep p1 = 16%, FDR alpha = 0.10
n_min = compute_kl_min_cohort_loads(
    p0=0.045,
    p1=0.16,
    m_cohorts=75,
    alpha=0.10,
    expected_drifting_k=5,
)
# Step-change lower bound n_min = 53 (subtle) / 81 (heterogeneous):
#   - Post-warmup cohort loads >= ~3.3x–4.4x n_min (e.g., 177.8 loads at 20k subtle;
#     355.6 loads at 40k heterogeneous): monitor at fine `Vendor x Facility` grain
#     (reaches 100.0% recall on subtle & heterogeneous despite linear ramp + Wilson +
#     polynomial mixture overhead; 40.0% recall [2/5, 0 FPs] at 10k subtle)
#   - Post-warmup cohort loads < n_min with multi-lane vendor creep: enable
#     `Plane2DriftEngine(..., hierarchical_vendor_rollup=True)` to pool sparse lanes
#     against facility-normalized MoM-EB baselines (60.0% recall [3/5, 0 FPs] at 5k and
#     100.0% recall [5/5, 1 FP, F1=0.909] at 10k on 75-lane heterogeneous creep)
#   - Single-lane localization boundary: if creep is localized to one sparse lane < n_min
#     (e.g., 25-lane 5k at 44.4 loads/lane), vendor rollup yields zero pooling gain (1/5 -> 1/5)
```
