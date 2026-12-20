---
title: "Bi-Temporal Shadow Settlement and Compliant Accessorial Creep: A Design-Science Architecture for Noisy Freight Accounts Payable"
intent: "Canonical SSRN working paper paired 1:1 with paper/references.bib, unifying transportation financial outcomes and Hexagonal software architecture across 270,000 calibration transactions and 1,200,000 held-out confirmatory US FTL shipments."
type: "manuscript-draft"
status: "draft"
bibliography: "references.bib"
doi: "10.5281/zenodo.25465496"
zenodo_doi: "10.5281/zenodo.25465496"
ssrn_id: ""
skills_applied:
  - "manuscript-drafter"
  - "empirical-methodologist"
  - "peer-review-simulator"
  - "plagiarism-auditor"
last_updated: "2026-12-20"
---

# Bi-Temporal Shadow Settlement and Compliant Accessorial Creep: A Design-Science Architecture for Noisy Freight Accounts Payable

**Author:** Shashi Nath Kumar, Independent Researcher ([ORCID: `0009-0001-2864-4241`](https://orcid.org/0009-0001-2864-4241))  
**Date:** December 20, 2026  
**Working Paper & Replication Archive:** Zenodo DOI [`10.5281/zenodo.25465496`](https://doi.org/10.5281/zenodo.25465496) · Separate Replication Bundle (`freight-settlement-replication`, `paper/` + `replication/verify.py`)  
**Keywords:** transportation finance, freight accounts payable, bi-temporal accounting, double-entry subledger, accessorial creep, anytime-valid e-detectors, empirical Bayes, hexagonal architecture, design science research, cyber-physical telemetry  
**JEL / Computing Classifications:** `C14`, `C88`, `L91`, `M41` · ACM CCS: *Software and its engineering → Software architectures; Information systems → Enterprise information systems; Mathematics of computing → Sequential analysis*  
**Generative AI Disclosure:** During the preparation of this manuscript, AI engineering and research-assistant tooling was used under direct human supervision for simulation-harness refactoring, statistical verification scripting, figure formatting, and structural copy-editing. Every quantitative table, ledger invariant, SHA-256 provenance digest, and citation key was independently verified against pinned public open-data anchors and deterministic script outputs; I reviewed, verified, and take full responsibility for all content.

---

## Abstract

Commercial transportation management systems resolve clean, synchronous freight pre-rating, yet routine accounts payable (AP) operations still fracture at two boundaries: noisy, delayed cyber-physical execution records colliding with immutable monthly closes, and compliant accessorial creep where every individual invoice passes rule checks while vendor-facility detention incidence climbs quietly across a billing quarter. Following a Design Science Research approach, I build and evaluate `fcdg-harness` (v0.2.0), a pure-Python Hexagonal reference engine pairing a balanced five-account, SHA-256 hash-chained bi-temporal subledger with causal online Empirical Bayes Shiryaev-Roberts `e-BH` cohort monitoring and peer-rate attribution. Evaluated deterministically across `270,000` seeded calibration transactions anchored in five SHA-256-pinned U.S. federal and regulatory sources (`FMCSA`, `BTS FAF5.7.1`, `U.S. EIA`, `ATRI 2024`, and `49 CFR Parts 377–378`)—including seven U.S. truckload regimes, `5k → 40k` density scaling, and sparse-lane rollups—plus `1,200,000` held-out confirmatory shipments (`20` seeds, `101..120`), the architecture closes two blind spots missed by commercial baselines. First, whereas modern line-level TMS deduplication (`Baseline 2c`) handles lawful supplemental bills on `STRESS_NOISE` (`Class D1 F1 = 1.000`), it still misses `46%` of adversarial split/subset post-short-pay rebills on de-mirrored `STRESS_BOUNDARY_CONTINUOUS` (`D1 Recall = 0.540`, `$256,439.24` leakage). Cumulative vouchered-dollar clearing holds `Class D F1 = 1.000` across all seven regimes with zero closed-period mutations, cutting `STRESS_BOUNDARY_CONTINUOUS` leakage `99.85%` to `$383.75`, compressing `STRESS_NOISE` net variance from `$24,622.50` pre-OCR to `$487.50` post-OCR (`1.48%` FPR, `$25,025.00` dispute admin), and avoiding the `$775,849.89–$1,134,441.18` AP voucher cash-freeze distortion incurred by full-hold Isolation Forest scoring. Second, causal online `SR e-BH` (`FDR = 0.10`) tracks nominal false-discovery control (`0.050 / 0.150` pure-null FWER; `0.000 / 0.050` under `e-Bonferroni`, matching horizon-calibrated `CUSUM` and `EWMA`), separates shipper dock congestion from carrier moral hazard, achieves `100.0%` recall at `3.35x–4.39x` the step-change Wald/KL floor, and lifts fragmented `75`-lane vendor creep recall from `0/5` to `5/5` (`F1 = 0.909`) while honestly documenting zero pooling gain on localized `25`-lane drift. An appendix interface check across `20,000` Cloud GPU FinOps reservations (`2m` heartbeat jitter, zero paper receipts, negative CAISO SP15 electricity prices) verifies zero-core-change port reuse.

---

## 1. Introduction

Freight accounts payable sits directly on an unforgiving fault line between physical logistics and corporate financial control. A truckload shipment generates messy, asynchronous machine traces—electronic tenders (`EDI 204`), satellite geofence pings (`ELD`), warehouse dock scans (`WMS`), and signed delivery receipts (`EDI 214`). Financial reporting, however, demands discrete, immutable `YYYY-MM` accounting closes, exact-cent double-entry postings, and strict federal billing-window compliance (`49 CFR Parts 377–378` and `49 U.S.C. §§ 13710(a)(3), 14101(b)`) [@ecfr49cfr377_378; @usc49_13710_14101]. When a warehouse clerk drops a `DOCK_OUT` scan, a satellite clock drifts twelve minutes behind the dock clock, a lumper receipt arrives only on paper, or a late scan lands three weeks after period close, deterministic billing assumptions break down immediately.

Industry prescriptions frequently leap straight toward multi-party consortium blockchains to reconcile shipper-carrier disputes [@lacity2021walmart; @treiblmaier2021barriers; @treiblmaier2026barriers; @hemambika2026freight]. Yet many costly failure modes occur *inside* a single payer's own boundary, long before cross-lender collateral or consortium trust even enters the picture. Conversely, enterprise resource planning (ERP) and transportation management system (TMS) suites already automate clean happy-path pre-rating—and modern line-level TMS matchers already inspect `(SCAC, BOL, ChargeCode)` tuples so lawful supplemental detention invoices are not dropped as duplicate headers [@samudrala2026erp; @pradeepkumar2026beyond]. Giving commercial systems fair credit makes the real residual problem much sharper. Three structural gaps persist even in hardened enterprise stacks:

1. **Adversarial Partial Rebilling and Cash-Flow Destruction at Month-End:** Stateless line-level deduplication clears clean supplemental bills, but fails when a short-paid invoice returns split or repackaged across subset charge lines (`-SUBDUP`), or when late dock telemetry arrives after a fiscal period locks. Full-invoice exception holds driven by anomaly scores [@liu2008isolation; @bakumenko2025advancing] freeze legitimate linehaul payables alongside a small disputed surcharge, inflating AP voucher variance and straining carrier working capital [@wuttke2013managing; @kouvelis2021supply].
2. **Longitudinal Blindness to Compliant Accessorial Creep:** Per-invoice rules and point-in-time outlier models keep no cohort memory. If detention frequency at a single carrier-facility lane climbs steadily from `4%` to `16%` while *every individual claim* attaches valid timestamps exceeding two hours of dwell, invoice-by-invoice gates approve `100%` of bills silently.
3. **Attribution Ambiguity Between Dock Congestion and Carrier Behavior:** Even after flagging an elevated detention cohort, penalizing a carrier blindly risks punishing a vendor for delays caused by the shipper's own receiving dock [@cheng2025detention; @atri2024detention]. Governance requires comparing each cohort against peer carriers operating at the same facility.

This study adopts an intentionally open-ended **Design Science Research** posture [@hevner2004design]. Rather than forcing an artificial single-hypothesis test stripped of engineering context, its core contribution lies precisely at the intersection of **transportation financial economics** and **durable Hexagonal software architecture** [@parnas1972criteria; @cockburn2005hexagonal]. Economic and regulatory realities specify *what* financial conservation, voucher-clearing, dispute-cost, and statistical control invariants matter; pure-Python Ports & Adapters, frozen exact-`Decimal` contracts, balanced double-entry hash-chained ledgers, and causal sequential `e-detectors` supply the architectural mechanism enforcing them without distributed infrastructure bloat.

```mermaid
flowchart LR
    subgraph Anchors["SHA-256 Pinned Public Anchors"]
        FTL["US FTL Pack (data/raw/)<br/>FMCSA · FAF5.7.1 · EIA Diesel · ATRI · 49 CFR"]
    end
    subgraph Streams["Seeded Deterministic Streams"]
        C["RateContractSnapshot<br/>(Immutable, Frozen Decimal)"]
        E["Bi-Temporal Telemetry<br/>(Dropouts, Skew, Late Events)"]
        I["Multi-Stage Claims<br/>(A-D, Supplementals, -SUBDUP)"]
    end
    subgraph Engine["fcdg-harness Core (Hexagonal Ports)"]
        SB["ShadowInvoiceBuilder<br/>(Facility Dwell / ELD Fallback)"]
        P1["Plane 1: 4-Way Matcher<br/>(Dollar-Conserving SHORT_PAY)"]
        GL["Double-Entry AccrualLedger<br/>(5 Accounts · SHA-256 Chain)"]
        P2["Plane 2: MoM-EB + SR e-BH<br/>(Peer Attribution · KL Rollup)"]
    end
    subgraph Output["Audit & Financial Evaluation"]
        EV["B1 · B2 · B2b · B2c · B3 · SUT v1/v2<br/>(AP Voucher Var · Dispute Admin · ADD)"]
    end
    FTL --> C
    C --> E & SB
    E --> SB & GL
    C --> I
    I --> P1
    SB --> P1
    P1 --> GL & P2
    GL & P2 --> EV
```

Three guiding research inquiries organize the artifact design and stress evaluation:

- **`RQ1` (Cyber-Physical Friction, Subledger Economics, and Rebill Defense):** Under calibrated warehouse scan dropouts, bounded and unbounded clock skew, continuous two-hour dwell cliffs, paper receipts, compound faults, split/subset rebills, and post-close telemetry lag, how do strict versus geofence-fallback bi-temporal settlement policies paired with balanced double-entry clearing trade off straight-through processing (STP), false-positive exceptions, month-end accrual variance, symmetric AP voucher variance, post-OCR variance, bilateral dispute admin cost, and unrecovered leakage against hardened ERP (`Baseline 2b`), line-level TMS (`Baseline 2c`), and Isolation Forest (`Baseline 3`) comparators?
- **`RQ2` (Anytime-Valid Cohort Monitoring, Attribution, and Cohort-Density Sizing):** Across heterogeneous `Carrier × Facility` streams (`4%` dry-van through `22%` refrigerated baselines), how do unsupervised Method-of-Moments Beta-Binomial Empirical Bayes priors paired with causal online Shiryaev-Roberts Binomial `e-detectors` (`e-BH` and `e-Bonferroni`) and peer-rate attribution compare with normal approximations, fixed-horizon Bonferroni, and horizon/multiplicity-calibrated `CUSUM` and `EWMA` charts—and how closely does the closed-form Wald/KL lower bound ($N_{\min}^{\text{KL}}$) predict operational recall scaling, Average Detection Delay (`ADD`), and sparse-lane rollup boundaries?
- **`RQ3` (Unilateral Accounting Sufficiency, DLT Boundary Conditions, and Port Reuse):** Which double-entry conservation, non-repudiation, and deduplication invariants are strictly enforceable unilaterally inside one payer's ledger, where do external multi-party registries or hardware attestations remain indispensable, and does a domain-agnostic port layer execute cleanly against a structurally unrelated billing domain in an appendix interface check?

The remainder of this working paper develops theoretical foundations (Section 2), formalizes both control planes and the threat-model boundary matrix (Section 3), documents the open-data protocol and de-mirrored benchmark regimes (Section 4), presents `seed=42` and `20`-seed confirmatory results (Section 5), distills practitioner guidance and threats to validity (Section 6), concludes with replication availability (Section 7), and isolates a compact Cloud GPU FinOps interface-portability check in Appendix A.

---

## 2. Theoretical Foundations and Related Work

### 2.1 Distributed Accounting, Bi-Temporal Data, and Modular Systems

Four foundational pillars underpin the settlement plane. First, transactional systems enforce conservation and auditability by recording immutable journals paired with offsetting compensating entries rather than destructively overwriting historical balances [@gray1992transaction]. Second, distributed event ordering requires separating logical occurrence time from observation arrival time alongside strict idempotency keys [@lamport1978time]. Bi-temporal database theory formalizes this split explicitly into valid time (when a truck actually left a dock) and transaction time (when the warehouse record reached AP) [@snodgrass1985taxonomy; @snodgrass2000developing]. Third, information hiding [@parnas1972criteria] and Hexagonal Ports & Adapters [@cockburn2005hexagonal] isolate pure exact-arithmetic state machines from external data feeds and file formats, ensuring that accounting invariants do not depend on a specific transport protocol or message broker. Fourth, statutory freight frameworks—U.S. credit and supplemental-billing regulations (`49 CFR Parts 377–378`) [@ecfr49cfr377_378] and federal billing-dispute statutes (`49 U.S.C. §§ 13710(a)(3), 14101(b)`) [@usc49_13710_14101]—specify lawful post-delivery billing paths that naive duplicate blockers inadvertently break.

### 2.2 Principal-Agent Economics, Working Capital, and Contemporary Freight Systems

Accessorial billing exhibits classic asymmetric information and moral hazard [@akerlof1970market; @holmstrom1979moral]. Carriers possess private knowledge of dock wait times, helper costs, and invoice resubmission timing, while shippers absorb fragmented audit overhead and delayed visibility. Industry evidence confirms how consequential detention economics are: `ATRI` documented substantial dwell heterogeneity across trailer types, with raw physical detention affecting `39.3%` of trips overall and `56.2%` in refrigerated freight alongside under-`50%` invoice collection [@atri2024detention], echoing earlier federal oversight warnings [@dotoig2018detention]. Recent empirical operations work highlights why shipper-versus-carrier attribution matters: detention stems jointly from facility scheduling congestion and carrier operational practices [@cheng2025detention]. Meanwhile, supply-chain finance scholarship shows that heavy-handed invoice freezes create measurable liquidity distortion and bilateral friction between buyers and smaller suppliers [@wuttke2013managing; @kouvelis2021supply].

Contemporary logistics research splits largely into three tracks. Enterprise blockchain deployments such as Walmart Canada's DL Freight [@lacity2021walmart] and follow-on adoption studies [@treiblmaier2021barriers; @treiblmaier2026barriers; @hemambika2026freight] tackle multi-party reconciliation friction, while patent and duplicate-invoice studies emphasize cross-channel and cross-lender double-factoring hazards [@narayanam2021blockchain; @narayanam2022accelerated; @cai2026duplicate]. A second stream applies anomaly detection and machine learning to financial journals and root-cause explanation [@liu2008isolation; @bakumenko2025advancing; @park2023monitoring; @ghawate2026finrca], and a third examines ERP/AP automation [@samudrala2026erp; @pradeepkumar2026beyond; @acocella2020elephants]. None of these threads jointly models noisy cyber-physical dwell boundaries, balanced double-entry voucher clearing against adversarial `-SUBDUP` split rebills, and anytime-valid multi-cohort drift detection with peer attribution.

### 2.3 Empirical Bayes, Classical SPC, and Anytime-Valid Sequential Inference

Monitoring dozens of sparse vendor-facility cohorts simultaneously triggers two statistical traps: small-sample binomial skew (`np_0 < 5`) and sequential peeking across continuous arrivals. Classical statistical process control supplies cumulative-sum (`CUSUM`) likelihood-ratio charts [@page1954continuous] and exponentially weighted moving averages (`EWMA`) [@roberts1959control], both widely used in industrial monitoring—yet unadjusted per-cohort charts inflate family-wise false alarms severely across `M = 75` streams unless properly calibrated for horizon and multiplicity. Foundational sequential decision theory [@wald1945sequential] and martingale concentration [@ville1939etude] supply exact information-theoretic lower bounds and anytime-valid stopping guarantees. Pairing Empirical Bayes shrinkage [@robbins1956empirical; @morris1983parametric] and heterogeneity guards [@cochran1954combination] with Wilson binomial confidence bounds [@wilson1927probable] prevents low-volume facilities from dominating alert queues. Modern `e-detector` supermartingales [@shin2023edetectors] and the `e-BH` false-discovery-rate procedure [@wang2022false; @dandapanthula2026multiple] extend these ideas to multi-stream online monitoring under arbitrary cross-cohort dependence, offering a principled comparison point against calibrated `CUSUM` and `EWMA`.

---

## 3. Dual-Plane Architecture and Formal Model

### 3.1 Plane 1: Bi-Temporal Shadow Accrual and Balanced Double-Entry Subledger

Every domain entity in `src/fcdg/schemas.py` is modeled as an immutable Pydantic v2 value object (`frozen=True`). Monetary amounts and contract rates enforce exact `Decimal` representation quantized via `ROUND_HALF_UP` to `$0.01`, explicitly rejecting binary Python `float` inputs via validators. Given a tender-locked `RateContractSnapshot`, expected fuel surcharge liability uses the weekly PADD diesel benchmark published by the U.S. Energy Information Administration [@eia2025diesel]:

$$\text{FSC}_{\text{expected}} = \text{round}_{0.01}\!\left(\frac{\max(0,\, P_{\text{EIA}}(r, w) - P_{\text{peg}})}{\text{MPG}_{\text{div}}} \times \text{Miles}\right).$$

Plane 1 enforces `$0.00` tolerance on upward overbills while routing favorable micro-underbills (`<= $1.00`) straight to `5190_PURCHASE_PRICE_VARIANCE` to avoid spending `$35` of bilateral dispute labor recovering pocket change. Three architectural mechanisms separate `fcdg-harness` from stateless matchers:

1. **Facility-Scoped Multi-Stop Dwell and Non-Oracle Fallback:** `ShadowInvoiceBuilder` partitions dock and geofence telemetry strictly by stop facility (`compute_verified_detention_by_facility`), eliminating phantom detention caused by highway transit time between stops on multi-stop loads. When a WMS `DOCK_OUT` event is missing under `SUT v2`, the builder computes a conservative fallback estimate from `ELD` geofence exit timestamps adjusted by a `32`-minute yard buffer and `±12`-minute clock tolerance, referencing only carrier-visible dock-in evidence (`[dock_in_id]`) rather than peeking at missing event identifiers. Paper-receipt lumpers enter `2120_DISPUTE_HOLD_RESERVE` until secondary OCR confirmation triggers a compensating `DISPUTE_CLEARANCE` posting into `2010_ACCOUNTS_PAYABLE`.
2. **Cumulative Vouchered-Dollar Conservation Against Split/Subset Rebills:** Each claim line carries both a composite charge-set signature and a per-charge evidence key:

$$K_{\text{idem}} = \text{sort}\!\Big(\big(\text{code}_j,\, \text{amount}_j,\, \text{sort}(\text{ev}_j)\big)\Big),\qquad K_{\text{charge}} = (\text{SCAC},\, \text{BOL},\, \text{ShipmentID},\, \text{code}_j,\, \text{sort}(\text{ev}_j)).$$

   Crucially, `Plane1Matcher` tracks cumulative approved dollars per `(ShipmentID, code_j)`. When a `SHORT_PAY_PENDING` decision pays verified linehaul and fuel while holding disputed detention, subsequent `-SUBDUP` resubmissions carrying a subset of already-vouchered charges are rejected immediately, whereas lawful `49 CFR § 377.205` supplemental `DET` invoices tied to distinct evidence events clear normally.
3. **Balanced Five-Account, SHA-256 Hash-Chained `AccrualLedger`:** Every posting creates balanced `JournalLeg` entries summing to zero across five canonical general-ledger accounts: `5100_FREIGHT_EXPENSE`, `2110_ACCRUED_FREIGHT_LIABILITY`, `2010_ACCOUNTS_PAYABLE`, `2120_DISPUTE_HOLD_RESERVE`, and `5190_PURCHASE_PRICE_VARIANCE`. Each `LedgerEntry` links cryptographically to its predecessor via linear SHA-256 hash chaining (`ledger_hash_chain_valid = True`, `ledger_trial_balance_zero = True`). Once a fiscal month `p` locks, late telemetry arriving in open period `p' > p` emits an incremental adjustment rather than rewriting `p`:

$$\Delta_i^{(p')} = \text{Recompute}(C_i, E_i^{\text{prior}} \cup \{e_{\text{late}}\}) - R_i^{\text{prior}},$$

   yielding zero closed-period mutations and exact cumulative balance conservation. Beyond accrual variance, the evaluator measures symmetric `AP Voucher Variance ($)` (capturing cash frozen by full-invoice holds), `Post-OCR Reconciled Variance ($)`, and `Bilateral Dispute Admin Cost ($)` at `$35` per manual exception (with `$25` and `$50` sensitivity bounds recorded in canonical JSON).

### 3.2 Plane 2: Empirical Bayes, Causal Online `SR e-BH`, Prior Tax, and Peer Attribution

To monitor `M` concurrent `Carrier × Facility` cohorts without lookahead or fixed shrinkage magic constants, Plane 2 executes four sequential stages:

1. **Matured Causal Warmup and Cochran-Guarded Method-of-Moments EB:** Warmup baselines aggregate strictly from matured execution cohorts (`t_exec <= T_mat`, `t_receipt <= T_mat + L_0.90`) before monitoring post-warmup arrivals in receipt order. Across facilities `f = 1..F` with smoothed binomial variance $\tilde{v}_f = \tilde{p}_f(1-\tilde{p}_f)/n_f$ and mean noise variance $\bar{v}_{\text{bin}}$, the engine estimates between-facility variance $\hat{\tau}^2 = \max(0, s^2 - \bar{v}_{\text{bin}})$ gated by a Cochran-style threshold $2\sqrt{2/(F-1)}\,\bar{v}_{\text{bin}}$ [@cochran1954combination]. When $\hat{\tau}^2 = 0$, the estimator collapses to the pooled global rate with Herfindahl uncertainty multiplier `z_scale = 1.0`, eliminating spurious variance inflation on homogeneous networks. When heterogeneous, Morris effective sample size $n_{\text{eff}, f} = n_f / \max(0.25, w_f)$ feeds a clipped Wilson upper bound ($z_u = 1.25$) [@morris1983parametric; @wilson1927probable].
2. **Causal Polynomial-Restarting Mixture Shiryaev-Roberts `e-Detector`:** For an upward-drift alternative grid $G(p_0)$ and step likelihood ratio $\Lambda_t(p_1; p_0)$, the detector maintains $R_0^{(w)}(p_1) = 0$ and $R_t^{(w)}(p_1) = \Lambda_t(p_1; p_0)\,(w_t + R_{t-1}^{(w)}(p_1))$ using the causal polynomial restart prior $w_t = \epsilon b^\epsilon / (t + b)^{1+\epsilon}$ (`b = 5.0`, `eps = 0.90`, infinite-horizon mass $\sum_{t=1}^\infty w_t \approx 0.916 < 1$) [@shin2023edetectors; @dandapanthula2026multiple]. **Explicit Late-Changepoint Prior Tax:** Because `w_t` decays monotonically without resetting, late onsets incur a quantifiable penalty—`w_1 = 0.1273` versus `w_5000 = 3.585e-07`, adding **`+14.84` nats** relative to unit restart weight `1` (**`+12.78` nats** relative to `w_1`) for a cohort entering drift at arrival `5,000`.
3. **Causal Online `e-BH` Stopping and Peer Attribution:** Alarms trigger causally at the earliest arrival timestamp `first_triggered_utc` meeting `e_(k) >= M / (k * alpha)` [@wang2022false; @dandapanthula2026multiple], with strict supermartingale guarantees holding *conditionally* on $p_{0,f}^{\text{null}} \ge p_{0,f}^{\text{true}}$ and conditionally independent arrivals. Each fired `DriftAlert` compares the cohort's detention rate against peer carriers at the identical facility (`facility_peer_rate`), assigning `carrier_moral_hazard`, `facility_congestion`, or `mixed` rather than defaulting to vendor blame [@cheng2025detention].
4. **Wald/KL Step-Change Floor, `ADD`, and Sparse-Lane Rollup:** The closed-form instantaneous step-change bound establishes minimum cohort sample density:

$$N_{\min}^{\text{KL}}(p_0, p_1, M, \alpha, k) = \left\lceil \frac{\ln(M / (k \cdot \alpha))}{p_1 \ln(p_1/p_0) + (1-p_1)\ln((1-p_1)/(1-p_0))} \right\rceil.$$

   Detection latency is reported as **Average Detection Delay (`ADD`)** from `drift_onset_utc` to `first_triggered_utc` alongside `135d` right-censored `ADD` (undetected false negatives censored at `135.0d`, while late-arriving true positives retain their true receipt-lag delay). When a lane sits below $N_{\min}^{\text{KL}}$, KL-routed hierarchical pooling aggregates sparse lanes under a facility-normalized `VENDOR_ROLLUP` stream.

### 3.3 Unilateral Control Sufficiency vs. Multi-Party Registry Matrix

Table 1 demarcates explicitly which operational and adversarial failures one payer can neutralize unilaterally versus those requiring external registries, hardware attestation, or bilateral signing.

*Table 1. Unilateral Bi-Temporal Control Sufficiency Versus Multi-Party Registry / DLT Requirements.*

| Failure / Adversarial Class | Unilateral Control Sufficiency | External Registry / DLT? |
| :--- | :--- | :---: |
| **Class A: Stale Fuel / Index Overbill** | **Sufficient** (`100.0%` overbill recall; `<= $1.00` underbills booked to `5190_PURCHASE_PRICE_VARIANCE`) | No |
| **Class B: Unbacked Accessorials & Yard-Linger** | **Sufficient up to sensor-noise Pareto frontier** (`$24,622.50` pre-OCR / `$487.50` post-OCR on `STRESS_NOISE`; `3.16%` FPR on `STRESS_BOUNDARY_CONTINUOUS`) | No *(OCR webhook)* |
| **Class C: Compliant Accessorial Creep** | **Sufficient above `~3.35x–4.39x` $N_{\min}^{\text{KL}}$** (tracks nominal `0.10` FDR; peer attribution; `75`-lane rollup rescues fragmented vendor creep) | No |
| **Class D1: Cross-Channel Dup, Supplementals, & `-SUBDUP`** | **Sufficient within single payer** (`Class D1 F1 = 1.000` across all `7` FTL regimes via cumulative dollar conservation) | No |
| **Class D2: Post-Close Late Telemetry** | **Sufficient** (`0` closed-period mutations; balanced trial balance; valid SHA-256 chain) | No |
| **Warmup-Period Poisoning** | **Insufficient from internal warmup alone** (chronic pre-existing inflation absorbed into $p_{0,f}^{\text{null}}$) | No *(external benchmark)* |
| **Adaptive / Pulsing Sub-$N_{\min}^{\text{KL}}$ Adversary** | **Bounded by KL floor** (oscillating creep below horizon evades fine-grain sequential alarms) | No *(rollup / meta-audit)* |
| **Cross-Lender Invoice Double-Factoring** | **Insufficient** (payer ledger cannot observe pledges to external factors) | **Yes** *(UCC-1 / DLT)* |
| **Collusive Dual-Sensor Spoofing** | **Insufficient** (corrupt dock clerk and carrier co-forge both ELD and WMS timestamps) | **Yes** *(hardware attestation)* |
| **Multi-Tier Broker Sub-Contracting Opacity** | **Insufficient beyond tier-1 contract** (double-brokering and hidden fuel markups evade direct audit) | **Yes** *(custody registry)* |
| **Uncommitted Verbal Spot Addenda** | **Insufficient until committed** (off-system verbal agreements generate valid disputes) | **Signed digital tender** |

---

## 4. Empirical Study Design and Open-Data Provenance

### 4.1 Pinned Federal Anchors and Explicit Simulation Framing

All experiments run deterministically in pure Python 3.12 (`random.Random(seed)`) with **zero label peeking**: `ground_truth_labels.jsonl` is read strictly by `src/fcdg/evaluator.py`. Every run verifies SHA-256 digests on five pinned U.S. federal and regulatory anchors in `data/raw/`: active interstate carriers (`2,500` records drawn from `FMCSA`'s `787,189` universe) [@fmcsa2024pocket], stratified domestic corridors (`2,500` lanes from `BTS FAF5.7.1`, `500` per mileage band across `7` PADDs) [@bts2024faf5], weekly diesel prices (`1,705` rows across `26` Mondays of `2025-H1`) [@eia2025diesel], and regulatory/detention benchmarks (`ATRI 2024`, `DOT OIG CR-2018-019`, `49 CFR Parts 377–378`) [@atri2024detention; @dotoig2018detention; @ecfr49cfr377_378].

**Scientific Honesty Disclosure:** These streams are *seeded cyber-physical simulations anchored to public federal reference tables*, not proprietary corporate `EDI 210` production logs. Parameters governing WMS scan dropouts (`8%`), clock skew (`±12m` bounded and unbounded Gaussian), continuous `[40, 120]m / [121, 320]m` dwell cliffs, un-digitized paper-lumper incidence (`1.5%`), and `{4%, 10%, 22%}` contracted detention baselines are explicit calibrated stress assumptions rather than raw empirical fault frequencies extracted from federal files.

### 4.2 Benchmark Suites, De-Mirrored Regime, and Fair Baselines

Table 2 summarizes the evaluation matrix totaling **`270,000` Gate 5A calibration transactions (`seed=42`)** plus **`1,200,000` held-out Gate 5B confirmatory shipments (`seeds 101..120`)** and **`5`-seed misspecification sensitivity (`seeds 101..105`)** under the frozen protocol (`replication/study_protocol.md`, `status: "frozen"`). Seven systems run against identical immutable JSONL streams: `Baseline 1` (2-Way AP + 20% sampling), `Baseline 2` (stateless 3-way rules), `Baseline 2b` (hardened ERP header `(SCAC, BOL)` dedup), **`Baseline 2c` (fair line-level TMS `(SCAC, BOL, ChargeCodes)` dedup)**, `Baseline 3` (seeded Isolation Forest [@liu2008isolation] plus causal `target_fpr=0.015` variant), `Proposed SUT v1` (strict WMS), and `Proposed SUT v2` (ELD fallback + `±12m` tolerance + MoM-EB causal online `SR e-BH`).

Plane 2 ablations compare `7` confirmatory monitors on identical `SUT v2` `AUTO_APPROVED` streams (plus legacy Normal `z` on `seed=42`): `Exact-Binomial Dynamic Bonferroni`, `SR e-Bonferroni (alpha=0.05)`, `SR e-BH (alpha=0.10)`, uncalibrated `Page CUSUM (h=ln(M/0.05))`, **horizon-calibrated `Page CUSUM (Siegmund, FWER=0.05)`**, unadjusted `Roberts EWMA (lambda=0.08, L=3.0)`, and **multiplicity-calibrated `Roberts EWMA (Cornish-Fisher, FWER=0.05)`** (`e_value=None` on non-`e`-process SPC charts).

*Table 2. Evaluation Suites, Volume Conservation, and Provenance Structure.*

| Evaluation Suite | Seeds | Scope & Regimes | Total Transactions | Primary Question |
| :--- | :---: | :--- | :---: | :---: |
| **Gate 5A Main FTL Matrix** | `42` | `7` regimes × `10k` (`low`, `medium`, `high`, `stress_noise`, `stress_subtle_drift`, `stress_heterogeneous`, de-mirrored `stress_boundary_continuous`) | `70,000` | `RQ1`, `RQ2`, `RQ3` |
| **Gate 5A Density Scaling** | `42` | `5k, 10k, 20k, 40k` on `stress_subtle_drift` & `stress_heterogeneous` | `150,000` | `RQ2` ($N_{\min}^{\text{KL}}$) |
| **Gate 5A Sparse Rollup** | `42` | `75`-lane vendor-wide vs. `25`-lane localized (`5k, 10k`) | `30,000` | `RQ2` (dilution) |
| **Appendix A: GPU FinOps** | `42` | `stress_noise` & `stress_heterogeneous` (`2m` jitter, `0` paper lumpers) | `20,000` | `RQ3` (port reuse) |
| **Gate 5B Confirmatory** | `101..120` | `6` scenarios × `20` seeds × `10k` (`2` pure-null + `4` stress) | `1,200,000` | `RQ1`, `RQ2` (CIs/FWER) |
| **Gate 5B Misspecification** | `101..105` | Clock skew `±6..±30m`, yard buffer `15..45m`, FPR-matched `B3` | *(sensitivity)* | `RQ1`, `RQ2` (Pareto) |

---

## 5. Results and Quantitative Analysis

### 5.1 Plane 1 Settlement Frontier: `Baseline 2b` vs. `Baseline 2c` vs. `SUT v2`

Table 3 compares the core commercial and proposed architectures on `seed=42` across representative clean and adversarial regimes (full seven-regime tables reside in `replication/results/validation_report.md`). Three structural findings emerge. First, crediting line-level TMS deduplication (`Baseline 2c`) genuinely fixes `STRESS_NOISE` supplemental `49 CFR § 377.205` bills: `Class D1` precision jumps from `0.574` (`Baseline 2b`, `FPR = 4.95%`, `Net Var = $51,660.21`) to `1.000` (`FPR = 4.25%`, `Net Var = $34,386.46`, `Dispute Admin = $32,655.00`). Second, once confronted with de-mirrored **`STRESS_BOUNDARY_CONTINUOUS`** (continuous `120m` dwell cliff, unbounded Gaussian skew, non-oracle `[dock_in_id]` claims, compound faults, and `-SUBDUP` split/subset rebills), stateless `Baseline 2c` misses `46%` of subset duplicates (`D1 Recall = 0.540`), leaking **`$256,439.24`** (`AP Voucher Var = $219,934.53`, `Dispute Admin = $40,985.00`, `Total Friction = $297,424.24`). By contrast, **`SUT v2`** preserves **`Class D F1 = 1.000`** (`D1 = 1.000`, `D2 = 100.0%`, `0` closed-period mutations, balanced trial balance, valid SHA-256 chain) across every regime, slashing `STRESS_BOUNDARY_CONTINUOUS` leakage **`99.85%`** to **`$383.75`** (`FPR = 3.16%`, `Class B F1 = 0.686`, `AP Voucher Var = $29,588.46`, `Dispute Admin = $31,710.00`, `Total Friction = $32,093.75`).

Third, accounting depth exposes two hidden economic costs omitted by simple accuracy tables. On `STRESS_NOISE`, `SUT v2` holds `STP = 91.27%`, `FPR = 1.48%`, and `Gross/Net Var = $24,622.50` pre-OCR—yet secondary OCR `DISPUTE_CLEARANCE` collapses residual variance to **`$487.50` post-OCR** (`$377.50` yard-linger leakage plus `$110.00` rounding/pending), proving that un-digitized paper receipts, not software logic, form the irreducible `1.5%` floor (`49.30%–99.98%` gross month-end variance compression across all reactive baselines). Meanwhile, `Baseline 3` (`Isolation Forest`) severely starves carrier cash through full-invoice manual holds, exhibiting **`$775,849.89–$1,134,441.18`** symmetric `AP Voucher Variance` across clean, noise, subtle, and heterogeneous regimes (`$233,369.71` on `STRESS_BOUNDARY_CONTINUOUS`) and leaking `$411,736.29` on `STRESS_NOISE`.

*Table 3. Plane 1 Settlement, Subledger, and Dispute-Economics Comparison (`seed=42`, `10,000` Shipments/Regime).*

| Regime | System | A Overb. Rec. | B F1 | D1 P/R/F1 | D2 % | STP % | FPR % | Gross / Net Var ($) | Post-OCR ($) | AP Voucher Var ($) | Dispute Admin ($) | Leakage ($) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `LOW` | `Baseline 2c` | `89.4%` | `1.000` | `1.000/1.000/1.000` | `0.0%` | `97.08%` | `0.00%` | `$15,956.19` / `$630.83` | `$630.83` | `$630.83` | `$7,840.00` | `$14.29` |
| `LOW` | `Baseline 3` | `24.5%` | `0.787` | `1.000/0.343/0.511` | `0.0%` | `96.01%` | `2.77%` | `$61,860.79` / `$48,917.41` | `$48,917.41` | `$1,134,441.18` | `$13,230.00` | `$94,084.90` |
| `LOW` | **`SUT v2`** | **`100.0%`** | **`1.000`** | **`1.000/1.000/1.000`** | **`100.0%`** | `96.95%` | `0.00%` | **`$125.00` / `$0.00`** | **`$0.00`** | `$645.12` | `$8,295.00` | **`$0.00`** |
| `STRESS_NOISE` | `Baseline 2b` | `83.3%` | `0.587` | `0.574/1.000/0.729` | `0.0%` | `88.51%` | `4.95%` | `$59,227.37` / `$51,660.21` | `$26,550.21` | `$51,660.21` | `$35,000.00` | `$33.38` |
| `STRESS_NOISE` | `Baseline 2c` | `83.3%` | `0.541` | `1.000/1.000/1.000` | `0.0%` | `89.16%` | `4.25%` | `$48,566.12` / `$34,386.46` | `$9,276.46` | `$34,386.46` | `$32,655.00` | `$33.38` |
| `STRESS_NOISE` | `Baseline 3` | `7.8%` | `0.440` | `0.174/0.156/0.164` | `0.0%` | `94.85%` | `3.39%` | `$353,714.85` / `$353,714.85` | `$371,494.85` | `$775,849.89` | `$17,605.00` | `$411,736.29` |
| `STRESS_NOISE` | `SUT v1` *(Strict)* | `100.0%` | `0.541` | `1.000/1.000/1.000` | `100.0%` | `86.40%` | `6.74%` | `$33,992.50` / `$29,677.50` | `$4,567.50` | `$34,419.84` | `$42,630.00` | `$0.00` |
| `STRESS_NOISE` | **`SUT v2`** | **`100.0%`** | **`0.769`** | **`1.000/1.000/1.000`** | **`100.0%`** | **`91.27%`** | **`1.48%`** | **`$24,622.50` / `$24,622.50`** | **`$487.50`** | **`$27,421.09`** | **`$25,025.00`** | `$377.50` |
| `STRESS_BOUND.` | `Baseline 2b` | `74.9%` | `0.525` | `0.518/1.000/0.682` | `0.0%` | `85.49%` | `7.56%` | `$52,945.63` / `$48,067.89` | `$21,547.89` | `$48,067.89` | `$44,520.00` | `$124.32` |
| `STRESS_BOUND.` | `Baseline 2c` | `74.9%` | `0.468` | `1.000/0.540/0.702` | `0.0%` | `87.55%` | `6.50%` | `$219,934.53` / `$219,934.53` | `$246,454.53` | `$219,934.53` | `$40,985.00` | **`$256,439.24`** |
| `STRESS_BOUND.` | `Baseline 3` | `6.8%` | `0.316` | `0.055/0.052/0.054` | `0.0%` | `95.07%` | `3.95%` | `$555,050.46` / `$555,050.46` | `$573,080.46` | `$233,369.71` | `$17,640.00` | `$601,125.20` |
| `STRESS_BOUND.` | **`SUT v2`** | **`100.0%`** | **`0.686`** | **`1.000/1.000/1.000`** | **`100.0%`** | **`88.99%`** | **`3.16%`** | **`$20,741.25` / `$20,646.25`** | **`$5,873.75`** | **`$29,588.46`** | **`$31,710.00`** | **`$383.75`** |

![Plane 1 Settlement Leakage, AP Voucher Variance, and Sensor-Noise Pareto Frontier](figures/fig1_plane1_settlement_and_subledger.png)

### 5.2 Plane 2 Held-Out Confirmatory Calibration (`20` Seeds, `101..120`) and Attribution

Freezing all Plane 2 hyperparameters before running `1,200,000` held-out US FTL shipments exposes an honest, quantitative power-versus-safety picture across both pure-null and stress regimes (Table 4). Switching from retrospective stopping to strictly causal online `e-BH` (`FDR = 0.10`) tracks nominal FDR closely: `pure_null_homogeneous` yields `0.050` FWER (`1/20`, 95% Wilson CI `[0.009, 0.236]`) and `pure_null_heterogeneous` yields `0.150` (`3/20`, `[0.052, 0.360]`), while stricter `SR e-Bonferroni (alpha = 0.05)` holds **`0.000` (`[0.000, 0.161]`)** and **`0.050` (`[0.009, 0.236]`)**—matching horizon-calibrated `Page CUSUM (Siegmund, FWER = 0.05)` (`0.000 / 0.050`) and multiplicity-calibrated `Roberts EWMA (Cornish-Fisher, FWER = 0.05)` (`0.000 / 0.050`). By contrast, unadjusted `Exact-Binomial Dynamic Bonferroni` suffers `0.300 / 0.350` null FWER from repeated peeking, uncalibrated `Page CUSUM` hits `0.050 / 0.300`, and unadjusted `Roberts EWMA` collapses to `1.000 / 1.000`. Note also that on pure-null runs, `Recall`, `F1`, and `ADD` are undefined (`N/A`) rather than artificially scored as `0.0`.

On `seed=42`, `SUT v2` detects `40.0%` (`2/5`, `0` FPs, `126.9d` ADD) of subtle `4% → 16%` drift at `10,000` loads (`80.0%` for rolling Bonferroni; `20.0%` for both calibrated `CUSUM` and `EWMA`). It also demonstrates **Plane-1-to-Plane-2 starvation coupling**: on `STRESS_NOISE`, strict `SUT v1` holds so many skewed `DET` claims (`18` approved) that Plane 2 detects `0/3` cohorts, whereas `SUT v2` retains `521` approved `DET` claims and recovers `3/3` (`0` FPs, `89.6d` ADD). On de-mirrored `STRESS_BOUNDARY_CONTINUOUS` (`seed=42`, `10k` loads), `SUT v2` openly records a tough boundary result (`0 TP / 2 FP / 4 FN`), yet peer-rate attribution tags both `FAC-472-20` alerts as `facility_congestion` (`SIWE:FAC-472-20`) and `mixed` (`STAA:FAC-472-20`) rather than misblaming carriers.

*Table 4. Held-Out Multi-Seed Confirmatory Summary for `SUT v2` (`20` Seeds `101..120`, `10,000` Loads/Run; Exact Student-$t$ 95% CIs).*

| Scenario | Emp. FWER (95% Wilson CI) | Emp. FDR | Recall (95% CI) | F1 (95% CI) | ADD d (95% CI) | Censored ADD d | Pre-Det. Exp. ($) | STP % / FPR % | AP Voucher Var ($) | Leakage ($) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `pure_null_homogeneous` | `0.050` (`[0.009, 0.236]`) | `0.050` | `N/A` | `N/A` | `N/A` | `N/A` | `$0.00` | `92.64%` / `0.00%` | `$2,652.70` | `$0.00` |
| `pure_null_heterogeneous` | `0.150` (`[0.052, 0.360]`) | `0.150` | `N/A` | `N/A` | `N/A` | `N/A` | `$0.00` | `92.74%` / `0.00%` | `$2,675.01` | `$0.00` |
| `stress_noise` | `0.100` (`[0.028, 0.301]`) | `0.025` | `0.933` (`[0.869, 0.997]`) | `0.946` (`[0.905, 0.986]`) | `99.090` (`[90.940, 107.230]`) | `100.740` | `$4,197.06` | `91.64%` / `1.38%` | `$25,496.28` | `$265.75` |
| `stress_subtle_drift` | `0.050` (`[0.009, 0.236]`) | `0.013` | `0.300` (`[0.206, 0.394]`) | `0.422` (`[0.310, 0.534]`) | `129.190` (`[120.690, 137.700]`) | `132.220` | `$4,444.31` | `92.66%` / `0.00%` | `$2,648.98` | `$0.00` |
| `stress_heterogeneous` | `0.200` (`[0.081, 0.416]`) | `0.117` | `0.300` (`[0.210, 0.390]`) | `0.415` (`[0.299, 0.531]`) | `98.430` (`[80.290, 116.570]`) | `124.910` | `$5,681.25` | `92.76%` / `0.00%` | `$2,669.27` | `$0.00` |
| `stress_boundary_continuous` | `0.050` (`[0.009, 0.236]`) | `0.017` | `0.263` (`[0.128, 0.397]`) | `0.341` (`[0.189, 0.494]`) | `110.520` (`[99.660, 121.370]`) | `128.860` | `$3,483.38` | `89.14%` / `3.04%` | `$29,469.04` | `$307.34` |

*(Across the held-out `AUTO_APPROVED` streams, `stress_subtle_drift` horizon-calibrated `Page CUSUM` records `ADD = 139.280` `[123.680, 154.890]` and `censored ADD = 135.060` `[134.000, 136.110]`, reflecting settlement-lag receipt arrivals past day `180` while preserving exact `ci95_low <= mean <= ci95_high` bracketing.)*

![Held-Out Pure-Null FWER and Stress-Regime F1 / ADD Comparison](figures/fig2_plane2_fwer_and_spc_comparison.png)

### 5.3 Shipment-Density Phase Transition ($N_{\min}^{\text{KL}}$) and Sparse-Lane Rollup

Sweeping network volume from `5,000` to `40,000` shipments (`seed=42`, Table 5) demonstrates why step-change $N_{\min}^{\text{KL}}$ (`53` for subtle drift; `81` for heterogeneous baselines) acts strictly as a *lower bound* under linear creep ramps, Wilson warmup buffers, and polynomial restart weights. Full `100.0%` recall materializes at **`3.35x`** $N_{\min}^{\text{KL}}$ on `STRESS_SUBTLE_DRIFT` (`177.8` post-warmup loads/cohort at `20k`, `ADD = 121.9d`, compressing to `79.9d` at `40k`) and **`4.39x`** $N_{\min}^{\text{KL}}$ on `STRESS_HETEROGENEOUS` (`355.6` loads at `40k`, `4/4` TP, `2` FP, `F1 = 0.800`, `ADD = 81.0d`).

When fine-grain lanes starve below $N_{\min}^{\text{KL}}$, KL-routed hierarchical `VENDOR_ROLLUP` cleanly differentiates network-wide creep from single-lane anomalies. Across a fragmented `75`-lane heterogeneous network (`14.8` and `29.6` post-warmup loads/lane), flat fine-grain monitoring detects `0/5` at both volumes, whereas hierarchical MoM-EB rollup rescues **`3/5` (`60.0%`, `0` FP, `F1 = 0.750`, `110.1d` ADD)** at `5k` and **`5/5` (`100.0%`, `1` FP, `F1 = 0.909`, `97.6d` ADD)** at `10k`—beating naive global-$p_0$ rollup (`3/5` TP, `2` FP, `F1 = 0.600`). By contrast, on `25`-lane localized single-lane creep, pooling clean sibling lanes yields **zero recall gain** (`1/5 → 1/5`, `F1 = 0.333` at `5k`; `2/5 → 2/5`, `F1 = 0.571` at `10k`), establishing a clean operational routing rule.

*Table 5. Cohort-Density Phase Transition (`5k → 40k`) and Sparse-Lane Hierarchical Rollup (`seed=42`, `SR e-BH FDR=0.10`).*

| Sweep / Scenario | Lanes / Loads | Post-Warmup / Cohort | $N_{\min}^{\text{KL}}$ | Detector | TP / FP / FN | Recall | F1 | Mean ADD (d) |
| :--- | :---: | :---: | :---: | :--- | :---: | :---: | :---: | :---: |
| `STRESS_SUBTLE_DRIFT` | `25` / `5,000` | `44.4` | `53` | `SR e-BH` | `1 / 0 / 4` | `0.200` | `0.333` | `144.8d` |
| `STRESS_SUBTLE_DRIFT` | `25` / `10,000` | `88.9` | `53` | `SR e-BH` | `2 / 0 / 3` | `0.400` | `0.571` | `126.9d` |
| `STRESS_SUBTLE_DRIFT` | `25` / `20,000` | `177.8` | `53` | `SR e-BH` | **`5 / 0 / 0`** | **`1.000`** | **`1.000`** | `121.9d` |
| `STRESS_SUBTLE_DRIFT` | `25` / `40,000` | `355.6` | `53` | `SR e-BH` | **`5 / 0 / 0`** | **`1.000`** | **`1.000`** | **`79.9d`** |
| `STRESS_HETEROGENEOUS` | `25` / `5,000` | `44.4` | `81` | `SR e-BH` | `0 / 0 / 4` | `0.000` | `0.000` | `N/A` |
| `STRESS_HETEROGENEOUS` | `25` / `10,000` | `88.9` | `81` | `SR e-BH` | `1 / 0 / 3` | `0.250` | `0.400` | `105.3d` |
| `STRESS_HETEROGENEOUS` | `25` / `20,000` | `177.8` | `81` | `SR e-BH` | `2 / 1 / 2` | `0.500` | `0.571` | `103.5d` |
| `STRESS_HETEROGENEOUS` | `25` / `40,000` | `355.6` | `81` | `SR e-BH` | **`4 / 2 / 0`** | **`1.000`** | **`0.800`** | **`81.0d`** |
| `sparse_vendor_creep` | `75` / `5,000` | `14.8` *(83.3/v)* | — | Flat / Naive / **Hier.** | `0/0/5` · `2/0/3` · **`3/0/2`** | `0.0` · `0.4` · **`0.6`** | `0.000` · `0.571` · **`0.750`** | `N/A` · `130.0d` · **`110.1d`** |
| `sparse_vendor_creep` | `75` / `10,000` | `29.6` *(166.7/v)* | — | Flat / Naive / **Hier.** | `0/0/5` · `3/2/2` · **`5/1/0`** | `0.0` · `0.6` · **`1.0`** | `0.000` · `0.600` · **`0.909`** | `N/A` · `113.9d` · **`97.6d`** |
| `single_lane_localized` | `25` / `5,000` | `44.4` *(83.3/v)* | — | Flat / Naive / Hier. | `1/0/4` · `1/0/4` · `1/0/4` | `0.2` · `0.2` · `0.2` | `0.333` · `0.333` · `0.333` | `144.8d` · `144.1d` · `144.8d` |
| `single_lane_localized` | `25` / `10,000` | `88.9` *(166.7/v)* | — | Flat / Naive / Hier. | `2/0/3` · `3/0/2` · `2/0/3` | `0.4` · `0.6` · `0.4` | `0.571` · `0.750` · `0.571` | `126.9d` · `116.0d` · `126.9d` |

![Cohort-Density Phase Transition and Sparse-Lane Hierarchical Rollup](figures/fig3_kl_phase_transition_and_sparse_rollup.png)

### 5.4 Misspecification Sensitivity and Causal FPR-Matched ML Comparison (`seeds 101..105`)

Across five held-out seeds (`101..105`), fixing `SUT v2` at `±12m` tolerance and `32m` yard buffer while perturbing true clock skew from `±6m` to `±30m` produces smooth degradation rather than cliff failure: FPR moves `1.47% → 1.47% → 3.37% → 4.34%`, Class B F1 declines `0.775 → 0.635`, and Class C F1 stays at `>= 0.840` (`0.960 → 0.840`). Sweeping yard buffer `{15, 24, 32, 45}m` identifies `32m` as the Pareto knee (`STP = 91.51%`, `FPR = 1.47%`, `B F1 = 0.771`, `C F1 = 0.960`, leakage `$247.25`). Meanwhile, calibrating `Baseline 3 (Isolation Forest)` causally to match `SUT v2`'s `~1.4%` FPR (`target_fpr=0.015`) collapses ML Class B F1 from `0.440 → 0.145` on `STRESS_NOISE` (raising leakage `$398,463.09 → $489,883.58`) and `0.775 → 0.518` on `LOW` (raising leakage `$126,890.17 → $199,157.39`)—with `0.000` Class C cohort recall at every threshold.

![Misspecification Pareto Curves and Baseline 3 Isolation Forest FPR Calibration](figures/fig4_misspecification_pareto_and_if_calibration.png)

---

## 6. Practitioner Playbook and Threats to Validity

### 6.1 Concrete Engineering Management Takeaways

1. **Upgrade Deduplication From Line Tuples to Dollar-Conserving Subledgers:** If your TMS already keys `(SCAC, BOL, ChargeCode)`, lawful supplemental detention bills no longer jam AP queues—yet split/subset resubmissions after short-pay remain exposed. Tracking cumulative vouchered dollars per `(ShipmentID, charge_code)` closes `-SUBDUP` leakage without risking double-pay.
2. **Replace Full-Invoice Holds With Surgical `SHORT_PAY_PENDING`:** Freezing a `$2,500` freight bill over a `$75` unverified detention line inflates AP voucher variance by hundreds of thousands of dollars per `10,000` loads. Paying verified linehaul immediately while reserving only the disputed line inside `2120_DISPUTE_HOLD_RESERVE` protects carrier liquidity and concentrates analyst labor where expected recovery exceeds `$35`.
3. **Digitize Paper Receipts Before Tuning Tolerance Rules:** On `STRESS_NOISE`, settlement logic drives post-OCR variance down to `$487.50`; the remaining `$24,622.50` pre-OCR gap is purely a missing e-receipt webhook problem.
4. **Size Monitoring Cohorts Against `3.3x–4.4x` $N_{\min}^{\text{KL}}$ and Always Attribute Peers:** Expect low-base-rate drift monitoring to miss gradual creep inside sparse lanes carrying `< 50` post-warmup loads. Route fragmented vendor networks through facility-normalized rollups, leave dense single lanes unpooled, and check same-facility peer carriers before penalizing vendors.

### 6.2 Four-Pillar Threats to Validity

- **Internal Validity:** Unsupervised MoM-EB cannot catch chronic inflation already embedded throughout the `30`-day warmup (`test_plane2_warmup_poisoning_boundary_s2`); periodic contract or external benchmark audits remain required. In addition, the causal polynomial prior pays a `+14.84`-nat restart tax at arrival `5,000`, slowing detection of very late changepoints.
- **Construct Validity:** Supermartingale bounds assume conditional arrival independence. Real weather events, port strikes, and holiday backlogs induce positive temporal autocorrelation across adjacent shipments; clustered bursts can elevate likelihood ratios and must be paired with exogenous congestion controls or peer-rate attribution.
- **Conclusion Validity:** Confirmatory intervals use `20` held-out seeds (`101..120`, exact Student-$t$ CIs) and `5` sensitivity seeds (`101..105`). While `0.050 / 0.150` pure-null `e-BH` FWER tracks nominal `0.10` FDR, `n = 20` yields wide Wilson bounds (`[0.052, 0.360]` on `pure_null_heterogeneous`), and `stress_boundary_continuous` at `10k` loads (`0 TP / 2 FP / 4 FN` on `seed=42`) confirms finite-warmup variance on compound-fault reefer facilities.
- **External Validity:** `fcdg-harness` v0.2.0 models live-load/live-unload FTL shipments with multi-stop facility-grouped dwell under tender-locked contracts. Real-world freight verticals outside v0.2.0—drop-and-hook trailer pools, consolidated milk-run/LTL cost proration, factoring/QuickPay working-capital float subledgers, and routing-guide waterfall compliance—represent modular follow-on extensions, not validated claims in this paper.

---

## 7. Conclusion and Replication Availability

Transportation AP breakdown is not merely an index-matching glitch or a missing blockchain network; it is a coupled financial-architecture problem spanning noisy cyber-physical execution, immutable accounting closes, working-capital voucher conservation, and multi-cohort statistical monitoring. By uniting exact-`Decimal`, hash-chained five-account double-entry clearing with cumulative `-SUBDUP` protection, secondary OCR `DISPUTE_CLEARANCE`, and causal online `MoM-EB` + `SR e-BH` attribution, `fcdg-harness` eliminates `99.85%` of split/subset rebill leakage relative to line-level TMS matching, avoids full-hold cash-flow distortion, tracks nominal false-discovery bounds across `1,200,000` held-out shipments, and states its negative boundaries openly.

All code, SHA-256-pinned open-data anchors (`data/raw/`, `data/finops/`), deterministic sweep ledgers (`sweep_summary.json`, `multiseed_confirmatory.json`), publication figure/PDF generators, and the one-command verifier (`python3 replication/verify.py`) ship inside the standalone replication bundle (`freight-settlement-replication`). Executing `python3 replication/verify.py --write-report` verifies all nine anchor digests, runs the `38`-test suite, enforces empirical integrity checks, and refreshes `replication/VERIFICATION_REPORT.md` with exact SHA-256 certificates.

---

## Appendix A. Cross-Domain Interface-Portability Check (`Cloud / AI GPU FinOps`)

To verify that `src/fcdg/` isolates transportation logic behind domain-agnostic `Protocol` interfaces (`DomainPackAnchorPort` and `SyntheticEventStreamPort`) without leaking freight assumptions into the core engine, **Appendix A** runs the unmodified settlement, subledger, and drift planes against `20,000` synthetic Cloud / AI GPU cluster reservations (`40` providers × `25` clusters) anchored in `2025` U.S. EIA wholesale electricity hub-day prices (preserving authentic negative CAISO SP15 renewable curtailment LMPs down to `-$5.23/MWh`) [@eia2025wholesale], FinOps Foundation `FOCUS 1.0` [@finops2024focus], and `LBNL` data-center PUE benchmarks [@shehabi2024lbnl]. This appendix evaluates **architectural and interface portability only**—it does *not* claim to measure real-world cloud vendor billing fault distributions. Removing truck-specific artifacts (`supports_paper_lumper_receipts = False`, `2m` VPC heartbeat jitter, zero domain-sniffing hacks in `Baseline 1`) yields clean separation (Table A1).

*Table A1. Unmodified Core Engine Execution on Appendix Cloud / AI GPU FinOps Pack (`seed=42`, `10,000` Reservations/Regime).*

| FinOps Regime | System | A Overb. Rec. | B F1 | C Cohort F1 | D F1 | STP % | FPR % | Gross / Net Var ($) | AP Voucher Var ($) | Dispute Admin ($) | Leakage ($) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `STRESS_NOISE` | `Baseline 2c` | `89.5%` | `0.635` | `0.000` | `0.426` | `90.91%` | `2.86%` | `$22,096.34` / `$8,149.40` | `$8,149.40` | `$26,495.00` | `$18.51` |
| `STRESS_NOISE` | **`SUT v2`** | **`100.0%`** | **`0.996`** | **`1.000`** | **`1.000`** | **`93.41%`** | **`0.00%`** | **`$973.75` / `$786.25`** | **`$1,456.66`** | **`$17,465.00`** | `$727.50` |
| `STRESS_HETEROG.` | `Baseline 2c` | `92.0%` | `1.000` | `0.000` | `0.427` | `93.28%` | `0.00%` | `$25,434.14` / `$2,525.04` | `$2,525.04` | `$17,535.00` | `$14.03` |
| `STRESS_HETEROG.` | **`SUT v2`** | **`100.0%`** | **`1.000`** | `0.000` | **`1.000`** | `93.13%` | **`0.00%`** | **`$62.50` / `$0.00`** | `$2,539.07` | `$18,095.00` | **`$0.00`** |

Because GPU billing contains no paper-receipt lumpers, `SUT v2` reaches **`0.00%` FPR** in both regimes, confirming that the `1.48%` FTL `STRESS_NOISE` floor stems from un-digitized paper receipts rather than core matching errors. On sparse `40 × 25` `STRESS_HETEROGENEOUS` (`10k` reservations), Class C cohort recall is `0.000` (`0/4` TP, `0` FP)—reinforcing the $N_{\min}^{\text{KL}}$ density boundary documented in Section 5.3.

---

## References
