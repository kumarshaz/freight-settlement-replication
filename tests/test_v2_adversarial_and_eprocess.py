"""v2 Adversarial Hardening, Anytime-Valid e-Process, & Multi-Baseline Tests."""

from __future__ import annotations

import hashlib
import json
import random
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from fcdg.anchors import PinnedOpenDataAnchorLoader
from fcdg.baselines import (
    Baseline1Traditional2WayAP,
    Baseline2bHardenedErpEngine,
    Baseline2cLineLevelTmsEngine,
    Baseline3IsolationForestAP,
    ProposedEbfaFcdgSystem,
)
from fcdg.generator import SeededFreightStreamGenerator
from fcdg.isolation_forest import DeterministicIsolationForest
from fcdg.ledger import AccrualLedger
from fcdg.plane1_matcher import Plane1Matcher
from fcdg.plane2_drift import (
    Plane2DriftEngine,
    apply_e_bh,
    bernoulli_kl_divergence,
    compute_binomial_e_process_trace,
    compute_kl_min_cohort_loads,
    compute_rollup_herfindahl_z_scale,
)
from fcdg.ports import (
    BiTemporalAccrualLedgerPort,
    DomainPackAnchorPort,
    ExpectedLiabilityBuilderPort,
    FaultRegimeConfig,
    SequentialCohortDriftPort,
    SynchronousSettlementMatcherPort,
    SynthesisConfig,
)
from fcdg.schemas import (
    CarrierInvoiceClaim,
    ChargeCode,
    EvidenceEventType,
    FaultClass,
    LineItem,
    MatchStatus,
    PhysicalEvidenceEvent,
    RateContractSnapshot,
    ShadowInvoice,
)
from fcdg.shadow_builder import ShadowInvoiceBuilder


def _contract(shp_idx: int = 1, scac: str = "TRNS") -> RateContractSnapshot:
    return RateContractSnapshot(
        contract_id=f"CTR-V2-{shp_idx:04d}",
        carrier_scac=scac,
        carrier_dot="198",
        origin_zone="484:Dallas",
        dest_zone="373:Raleigh",
        contracted_miles=600,
        base_rate_per_mile=Decimal("2.50"),
        eia_padd_region="PADD_3",
        eia_index_week=date(2025, 1, 20),
        eia_diesel_price=Decimal("3.650"),
        free_detention_minutes=120,
        detention_rate_per_hour=Decimal("75.00"),
    )


def _events(
    shp_id: str,
    fac_id: str,
    scac: str,
    dock_in: datetime,
    dwell_min: int,
    drop_dock_out: bool = False,
    wms_skew_min: int = 0,
) -> list[PhysicalEvidenceEvent]:
    geo_in = dock_in - timedelta(minutes=17)
    dock_out = dock_in + timedelta(minutes=dwell_min)
    wms_dock_out = dock_out + timedelta(minutes=wms_skew_min)
    geo_out = dock_out + timedelta(minutes=15)
    pod = geo_out + timedelta(minutes=10)
    rows: list[tuple[EvidenceEventType, datetime, str]] = [
        (EvidenceEventType.TENDER_ACCEPTED, dock_in - timedelta(hours=18), "TMS"),
        (EvidenceEventType.GEOFENCE_IN, geo_in, "ELD"),
        (EvidenceEventType.DOCK_IN, dock_in, "WMS"),
    ]
    if not drop_dock_out:
        rows.append((EvidenceEventType.DOCK_OUT, wms_dock_out, "WMS"))
    rows.extend(
        [
            (EvidenceEventType.GEOFENCE_OUT, geo_out, "ELD"),
            (EvidenceEventType.POD_SIGNED, pod, "EDI_214"),
        ]
    )
    out: list[PhysicalEvidenceEvent] = []
    for idx, (ev_type, ts, src) in enumerate(rows, start=1):
        out.append(
            PhysicalEvidenceEvent(
                event_id=f"EV-{shp_id}-{idx:02d}",
                shipment_id=shp_id,
                facility_id=fac_id,
                carrier_scac=scac,
                event_type=ev_type,
                event_timestamp_utc=ts,
                ingested_timestamp_utc=ts + timedelta(minutes=1),
                source_system=src,  # type: ignore[arg-type]
                payload_hash=f"{idx:064d}",
            )
        )
    return out


def test_v2_geofence_fallback_and_clock_skew_pareto() -> None:
    """Strict WMS rejects dropped DOCK_OUT & clock skew; Noise-Resilient recovers legitimately."""
    ctr = _contract()
    t0 = datetime(2025, 1, 22, 10, 0, tzinfo=UTC)

    # Case 1: Legitimate 210m dwell (90m billable = $112.50), but WMS dropped DOCK_OUT!
    evs_drop = _events("SHP-DROP", "FAC-1", "TRNS", t0, dwell_min=210, drop_dock_out=True)
    geo_ids = [
        e.event_id
        for e in evs_drop
        if e.event_type in {EvidenceEventType.GEOFENCE_IN, EvidenceEventType.GEOFENCE_OUT}
    ]
    claim_drop = CarrierInvoiceClaim(
        invoice_number="INV-DROP-1",
        shipment_id="SHP-DROP",
        carrier_scac="TRNS",
        bol_number="BOL-DROP-1",
        submitted_at_utc=t0 + timedelta(days=3),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=ctr.expected_linehaul_usd()),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=ctr.expected_fsc_usd()),
            LineItem(
                charge_code=ChargeCode.DETENTION,
                amount_usd=Decimal("112.50"),
                evidence_event_ids=geo_ids,
            ),
        ],
    )
    strict_shadow = ShadowInvoiceBuilder(allow_geofence_fallback=False).build(
        ctr, evs_drop, "2025-01"
    )
    strict_dec = Plane1Matcher(allow_geofence_fallback=False).match(
        claim_drop, strict_shadow, ctr, evs_drop
    )
    assert strict_dec.status == MatchStatus.SHORT_PAY_PENDING

    resilient_shadow = ShadowInvoiceBuilder(
        allow_geofence_fallback=True, geofence_yard_buffer_min=32
    ).build(ctr, evs_drop, "2025-01")
    resilient_dec = Plane1Matcher(
        allow_geofence_fallback=True,
        geofence_yard_buffer_min=32,
        dwell_clock_tolerance_min=12,
    ).match(claim_drop, resilient_shadow, ctr, evs_drop)
    assert resilient_dec.status == MatchStatus.AUTO_APPROVED

    # Case 2: Legitimate 180m dwell ($75.00), WMS clock skewed -8m (shows 172m -> $65.00)
    evs_skew = _events("SHP-SKEW", "FAC-1", "TRNS", t0, dwell_min=180, wms_skew_min=-8)
    dock_ids = [
        e.event_id
        for e in evs_skew
        if e.event_type in {EvidenceEventType.DOCK_IN, EvidenceEventType.DOCK_OUT}
    ]
    claim_skew = CarrierInvoiceClaim(
        invoice_number="INV-SKEW-1",
        shipment_id="SHP-SKEW",
        carrier_scac="TRNS",
        bol_number="BOL-SKEW-1",
        submitted_at_utc=t0 + timedelta(days=3),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=ctr.expected_linehaul_usd()),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=ctr.expected_fsc_usd()),
            LineItem(
                charge_code=ChargeCode.DETENTION,
                amount_usd=Decimal("75.00"),
                evidence_event_ids=dock_ids,
            ),
        ],
    )
    skew_shadow = ShadowInvoiceBuilder().build(ctr, evs_skew, "2025-01")
    assert Plane1Matcher(dwell_clock_tolerance_min=0).match(
        claim_skew, skew_shadow, ctr, evs_skew
    ).status == MatchStatus.SHORT_PAY_PENDING
    assert Plane1Matcher(dwell_clock_tolerance_min=12).match(
        claim_skew, skew_shadow, ctr, evs_skew
    ).status == MatchStatus.AUTO_APPROVED


def test_v2_supplemental_det_vs_hardened_erp_dedup() -> None:
    """Hardened ERP (SCAC, BOL) dedup false-rejects legitimate supplemental DET; SUT passes it."""
    ctr = _contract()
    t0 = datetime(2025, 1, 22, 10, 0, tzinfo=UTC)
    evs = _events("SHP-SUPP", "FAC-1", "TRNS", t0, dwell_min=240)
    dock_ids = [
        e.event_id
        for e in evs
        if e.event_type in {EvidenceEventType.DOCK_IN, EvidenceEventType.DOCK_OUT}
    ]
    primary = CarrierInvoiceClaim(
        invoice_number="INV-SUPP-1",
        shipment_id="SHP-SUPP",
        carrier_scac="TRNS",
        bol_number="BOL-SUPP-1",
        submitted_at_utc=t0 + timedelta(days=4),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=ctr.expected_linehaul_usd()),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=ctr.expected_fsc_usd()),
        ],
    )
    supplemental = CarrierInvoiceClaim(
        invoice_number="INV-SUPP-1-DET",
        shipment_id="SHP-SUPP",
        carrier_scac="TRNS",
        bol_number="BOL-SUPP-1",
        submitted_at_utc=t0 + timedelta(days=10),
        line_items=[
            LineItem(
                charge_code=ChargeCode.DETENTION,
                amount_usd=Decimal("150.00"),
                evidence_event_ids=dock_ids,
            )
        ],
    )
    true_dup = CarrierInvoiceClaim(
        invoice_number="INV-SUPP-1-DUP",
        shipment_id="SHP-SUPP",
        carrier_scac="TRNS",
        bol_number="BOL-SUPP-1",
        submitted_at_utc=t0 + timedelta(days=12),
        line_items=list(primary.line_items),
    )
    contracts = {"SHP-SUPP": ctr}
    events_map = {"SHP-SUPP": evs}
    claims = [primary, supplemental, true_dup]

    erp_out = Baseline2bHardenedErpEngine().evaluate(contracts, events_map, claims)
    sut_out = ProposedEbfaFcdgSystem().evaluate(contracts, events_map, claims)

    # Hardened ERP (SCAC, BOL) false-rejects the legitimate supplemental DET invoice!
    assert erp_out.decisions[1].status == MatchStatus.DUPLICATE_REJECTED
    assert erp_out.decisions[2].status == MatchStatus.DUPLICATE_REJECTED

    # Proposed SUT composite key approves supplemental DET AND rejects true cross-channel dup!
    assert sut_out.decisions[0].status == MatchStatus.AUTO_APPROVED
    assert sut_out.decisions[1].status == MatchStatus.AUTO_APPROVED
    assert sut_out.decisions[2].status == MatchStatus.DUPLICATE_REJECTED
    assert FaultClass.CLASS_D_DUPLICATE_CLAIM in sut_out.decisions[2].detected_fault_classes


def test_v2_binomial_e_process_and_ebh_null_validity() -> None:
    """Verify exact anytime-valid e-process/e-BH controls null FPs & detects genuine drift."""
    rng = random.Random(123)
    p0 = 0.045
    # 40 pure-null cohorts x 80 post-warmup loads -> e-BH(0.05) should have 0 FPs
    null_e: dict[tuple[str, str], float] = {}
    for idx in range(40):
        xs = [rng.random() < p0 for _ in range(80)]
        tr = compute_binomial_e_process_trace(xs, p0)
        null_e[(f"C{idx:02d}", "FAC-01")] = tr[-1]
    rejected_null, _ = apply_e_bh(null_e, alpha=0.05)
    assert len(rejected_null) == 0

    # Inject 3 drifting cohorts (4.5% -> 20% over 80 loads) -> e-BH detects them with 0 FPs
    mixed_e = dict(null_e)
    for d_idx in range(3):
        xs_drift = [rng.random() < 0.22 for _ in range(80)]
        tr_drift = compute_binomial_e_process_trace(xs_drift, p0)
        mixed_e[(f"DRF{d_idx}", "FAC-DRF")] = tr_drift[-1]
    rejected_mixed, _ = apply_e_bh(mixed_e, alpha=0.05)
    assert all(scac.startswith("DRF") for scac, _fac in rejected_mixed)
    assert len(rejected_mixed) >= 2


def test_v2_facility_stratified_eb_cures_heterogeneous_fp_storm() -> None:
    """ATRI-2024 mixed Dry-Van (4%) + Cold-Storage (24%): Facility-EB cures global-p0 FP storm."""
    rng = random.Random(77)
    base_time = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
    claims: list[CarrierInvoiceClaim] = []
    events_map: dict[str, list[PhysicalEvidenceEvent]] = {}
    seq = 0

    def _emit_cohort(
        scac: str,
        fac: str,
        base_p: float,
        post_p: float,
        n_loads: int = 120,
    ) -> None:
        nonlocal seq
        for i in range(n_loads):
            seq += 1
            shp_id = f"SHP-HT-{seq:05d}"
            day = i * 1.5  # 180-day span clearing N_min^KL under finite-warmup EB uncertainty
            ts = base_time + timedelta(days=day)
            p = base_p if day < 45 else post_p
            has_det = rng.random() < p
            evs = _events(shp_id, fac, scac, ts, dwell_min=210 if has_det else 60)
            events_map[shp_id] = evs
            items = [
                LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=Decimal("1500.00")),
                LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=Decimal("240.00")),
            ]
            if has_det:
                dock_ids = [
                    e.event_id
                    for e in evs
                    if e.event_type in {EvidenceEventType.DOCK_IN, EvidenceEventType.DOCK_OUT}
                ]
                items.append(
                    LineItem(
                        charge_code=ChargeCode.DETENTION,
                        amount_usd=Decimal("112.50"),
                        evidence_event_ids=dock_ids,
                    )
                )
            claims.append(
                CarrierInvoiceClaim(
                    invoice_number=f"INV-HT-{seq:05d}",
                    shipment_id=shp_id,
                    carrier_scac=scac,
                    bol_number=f"BOL-HT-{seq:05d}",
                    submitted_at_utc=ts + timedelta(days=2),
                    line_items=items,
                )
            )

    # 12 stable dry-van cohorts (4%) + 4 stable reefer cohorts (24%) + 1 drifting dry-van (4%->30%)
    for idx in range(12):
        _emit_cohort(f"DV{idx:02d}", f"FAC-DV-{idx // 3}", base_p=0.04, post_p=0.04)
    for idx in range(4):
        _emit_cohort(f"RF{idx:02d}", "FAC-REEFER", base_p=0.24, post_p=0.24)
    _emit_cohort("DRFT", "FAC-DV-0", base_p=0.04, post_p=0.30)

    # Global pooled p0 (~8.5%) falsely flags stable 24% reefer cohorts!
    global_alerts = Plane2DriftEngine(
        detector_mode="e_bh",
        baseline_mode="global",
        family_wise_alpha=0.05,
    ).evaluate_stream(claims, events_map)
    global_reefer_fps = [a for a in global_alerts if a.facility_id == "FAC-REEFER"]
    assert len(global_reefer_fps) >= 1, (
        "Expected global pooled p0 to misflag stable reefer facility"
    )

    # Facility-stratified EB warmup learns FAC-REEFER ~24% -> zero reefer FPs, catches DRFT!
    strat_alerts = Plane2DriftEngine(
        detector_mode="e_bh",
        baseline_mode="facility_stratified",
        family_wise_alpha=0.05,
    ).evaluate_stream(claims, events_map)
    strat_scacs = {a.carrier_scac for a in strat_alerts}
    assert strat_scacs == {"DRFT"}
    assert strat_alerts[0].first_triggered_utc is not None
    assert strat_alerts[0].e_value is not None and strat_alerts[0].e_value > Decimal("1.0")


def test_v2_isolation_forest_determinism_and_baseline3() -> None:
    """Verify pure-Python Isolation Forest is seed-deterministic and Baseline 3 scores anomalies."""
    rng = random.Random(42)
    rows = [[rng.gauss(0.0, 1.0), rng.gauss(0.0, 1.0)] for _ in range(120)]
    rows.append([12.0, 12.0])  # clear outlier

    s1 = (
        DeterministicIsolationForest(n_trees=40, subsample_size=64, seed=42)
        .fit(rows)
        .score_samples(rows)
    )
    s2 = (
        DeterministicIsolationForest(n_trees=40, subsample_size=64, seed=42)
        .fit(rows)
        .score_samples(rows)
    )
    assert s1 == s2
    assert s1[-1] > 0.65 and s1[-1] > max(s1[:-1])

    # Smoke-check Baseline3IsolationForestAP end-to-end
    t0 = datetime(2025, 1, 10, 10, 0, tzinfo=UTC)
    contracts = {}
    events_map = {}
    claims = []
    for i in range(1, 31):
        shp = f"SHP-ML-{i:03d}"
        c = _contract(i)
        contracts[shp] = c
        evs = _events(shp, "FAC-ML", "TRNS", t0 + timedelta(days=i), dwell_min=60)
        events_map[shp] = evs
        items = [
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=c.expected_linehaul_usd()),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=c.expected_fsc_usd()),
        ]
        if i == 30:
            items.append(LineItem(charge_code=ChargeCode.LUMPER, amount_usd=Decimal("450.00")))
        claims.append(
            CarrierInvoiceClaim(
                invoice_number=f"INV-ML-{i:03d}",
                shipment_id=shp,
                carrier_scac="TRNS",
                bol_number=f"BOL-ML-{i:03d}",
                submitted_at_utc=t0 + timedelta(days=i + 3),
                line_items=items,
            )
        )
    out = Baseline3IsolationForestAP(seed=42).evaluate(contracts, events_map, claims)
    assert len(out.decisions) == 30


def test_v2_kl_sizing_law_and_reusable_framework_ports() -> None:
    """Verify Wald/KL cohort sizing formula and domain-agnostic reusable Protocol ports."""
    raw_dir = Path(__file__).resolve().parents[1] / "data" / "raw"
    loader = PinnedOpenDataAnchorLoader(raw_dir)
    benchmarks = loader.load_empirical_benchmarks()
    assert "sources" in benchmarks

    # Verify domain-agnostic Hexagonal Protocol conformance for framework reuse
    assert isinstance(loader, DomainPackAnchorPort)
    assert isinstance(ShadowInvoiceBuilder(), ExpectedLiabilityBuilderPort)
    assert isinstance(Plane1Matcher(), SynchronousSettlementMatcherPort)
    assert isinstance(AccrualLedger(), BiTemporalAccrualLedgerPort)
    assert isinstance(Plane2DriftEngine(), SequentialCohortDriftPort)

    # Verify Wald/KL minimum sample-size scaling properties
    kl_subtle = bernoulli_kl_divergence(0.16, 0.045)
    kl_large = bernoulli_kl_divergence(0.32, 0.045)
    assert 0.05 < kl_subtle < kl_large

    n_subtle = compute_kl_min_cohort_loads(
        0.045, 0.16, m_cohorts=75, alpha=0.10, expected_drifting_k=5
    )
    n_large = compute_kl_min_cohort_loads(
        0.045, 0.32, m_cohorts=75, alpha=0.10, expected_drifting_k=5
    )
    n_reefer = compute_kl_min_cohort_loads(
        0.22, 0.34, m_cohorts=75, alpha=0.10, expected_drifting_k=4
    )
    assert n_subtle > n_large
    assert n_reefer > n_subtle  # Higher baseline Bernoulli variance p0(1-p0) demands larger N!


def test_v2_causal_maturation_homogeneity_guard_and_order_preservation() -> None:
    """Verify causal warmup prefix invariance, homogeneous EB collapse, and Baseline order."""
    rng = random.Random(101)
    base_time = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
    claims: list[CarrierInvoiceClaim] = []
    events_map: dict[str, list[PhysicalEvidenceEvent]] = {}
    contracts: dict[str, RateContractSnapshot] = {}
    seq = 0

    for f_idx in range(6):
        fac = f"FAC-HOM-{f_idx}"
        for c_idx in range(3):
            scac = f"HM{f_idx}{c_idx}"
            is_drift = f_idx == 0 and c_idx == 0
            for i in range(100):
                seq += 1
                shp = f"SHP-CM-{seq:05d}"
                ts = base_time + timedelta(days=i * 1.8)
                p = 0.28 if (is_drift and i * 1.8 >= 50) else 0.045
                hd = rng.random() < p
                evs = _events(shp, fac, scac, ts, dwell_min=210 if hd else 60)
                events_map[shp] = evs
                c_obj = _contract(seq, scac=scac)
                contracts[shp] = c_obj
                items = [
                    LineItem(
                        charge_code=ChargeCode.LINEHAUL,
                        amount_usd=c_obj.expected_linehaul_usd(),
                    ),
                    LineItem(
                        charge_code=ChargeCode.FUEL_SURCHARGE,
                        amount_usd=c_obj.expected_fsc_usd(),
                    ),
                ]
                lag_days = 10 if (hd and i % 3 == 0) else 2
                if hd:
                    items.append(
                        LineItem(
                            charge_code=ChargeCode.DETENTION,
                            amount_usd=Decimal("112.50"),
                            evidence_event_ids=[evs[2].event_id, evs[3].event_id],
                        )
                    )
                claims.append(
                    CarrierInvoiceClaim(
                        invoice_number=f"INV-CM-{seq:05d}",
                        shipment_id=shp,
                        carrier_scac=scac,
                        bol_number=f"BOL-CM-{seq:05d}",
                        submitted_at_utc=ts + timedelta(days=lag_days),
                        line_items=items,
                    )
                )

    eng = Plane2DriftEngine(
        detector_mode="e_bh",
        baseline_mode="facility_stratified",
        family_wise_alpha=0.05,
    )
    full_alerts = eng.evaluate_stream(claims, events_map)
    assert {(a.carrier_scac, a.facility_id) for a in full_alerts} == {("HM00", "FAC-HOM-0")}
    assert full_alerts[0].first_triggered_utc is not None

    # Truncate claims arriving in the final 20 days -> trigger before cutoff stays invariant
    cutoff = base_time + timedelta(days=160)
    prefix_claims = [c for c in claims if c.submitted_at_utc <= cutoff]
    prefix_alerts = eng.evaluate_stream(prefix_claims, events_map)
    assert {(a.carrier_scac, a.facility_id) for a in prefix_alerts} == {("HM00", "FAC-HOM-0")}
    if full_alerts[0].first_triggered_utc <= cutoff:
        assert prefix_alerts[0].baseline_rate == full_alerts[0].baseline_rate

    # Out-of-order input claims preserve decision alignment 1:1 across causal baselines
    shuffled = list(reversed(claims[:40]))
    for sys_obj in (
        Baseline1Traditional2WayAP(seed=42),
        Baseline3IsolationForestAP(seed=42),
        ProposedEbfaFcdgSystem(detector_mode="e_bh", baseline_mode="facility_stratified"),
    ):
        out = sys_obj.evaluate(contracts, events_map, shuffled)
        assert [d.invoice_number for d in out.decisions] == [c.invoice_number for c in shuffled]


def test_v2_spc_cusum_and_ewma_chart_detection_and_null_stability() -> None:
    """Verify classical CUSUM and Bernoulli EWMA SPC comparators on drifting & null streams."""
    base_time = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)

    def _build_stream(
        seed: int, include_drift: bool
    ) -> tuple[
        dict[str, RateContractSnapshot],
        dict[str, list[PhysicalEvidenceEvent]],
        list[CarrierInvoiceClaim],
    ]:
        rng = random.Random(seed)
        contracts_map: dict[str, RateContractSnapshot] = {}
        events_map: dict[str, list[PhysicalEvidenceEvent]] = {}
        claims_list: list[CarrierInvoiceClaim] = []
        seq = 0

        def _emit(scac: str, fac: str, base_p: float, post_p: float, n_loads: int = 120) -> None:
            nonlocal seq
            for i in range(n_loads):
                seq += 1
                shp = f"SHP-SPC-{seq:05d}"
                day = i * 1.5
                ts = base_time + timedelta(days=day)
                p = base_p if day < 45 else post_p
                has_det = rng.random() < p
                evs = _events(shp, fac, scac, ts, dwell_min=210 if has_det else 60)
                events_map[shp] = evs
                ctr = _contract(seq, scac=scac)
                contracts_map[shp] = ctr
                items = [
                    LineItem(
                        charge_code=ChargeCode.LINEHAUL,
                        amount_usd=ctr.expected_linehaul_usd(),
                    ),
                    LineItem(
                        charge_code=ChargeCode.FUEL_SURCHARGE,
                        amount_usd=ctr.expected_fsc_usd(),
                    ),
                ]
                if has_det:
                    dock_ids = [
                        e.event_id
                        for e in evs
                        if e.event_type in {EvidenceEventType.DOCK_IN, EvidenceEventType.DOCK_OUT}
                    ]
                    items.append(
                        LineItem(
                            charge_code=ChargeCode.DETENTION,
                            amount_usd=Decimal("112.50"),
                            evidence_event_ids=dock_ids,
                        )
                    )
                claims_list.append(
                    CarrierInvoiceClaim(
                        invoice_number=f"INV-SPC-{seq:05d}",
                        shipment_id=shp,
                        carrier_scac=scac,
                        bol_number=f"BOL-SPC-{seq:05d}",
                        submitted_at_utc=ts + timedelta(days=2),
                        line_items=items,
                    )
                )

        for idx in range(6):
            _emit(f"CLN{idx:02d}", f"FAC-SPC-{idx // 2}", base_p=0.045, post_p=0.045)
        if include_drift:
            _emit("DRFT", "FAC-SPC-0", base_p=0.045, post_p=0.30)
        return contracts_map, events_map, claims_list

    # 1. Power on drifting cohort + valid trigger metadata
    d_contracts, d_events, d_claims = _build_stream(seed=77, include_drift=True)

    cusum_eng = Plane2DriftEngine(
        detector_mode="cusum",
        baseline_mode="facility_stratified",
        family_wise_alpha=0.05,
    )
    assert cusum_eng.ewma_alpha == 0.25
    assert cusum_eng.resolved_detector_mode() == "cusum"
    cusum_alerts = cusum_eng.evaluate_stream(d_claims, d_events)
    assert {a.carrier_scac for a in cusum_alerts} == {"DRFT"}
    cusum_alert = cusum_alerts[0]
    assert cusum_alert.detector_mode == "cusum"
    assert cusum_alert.first_triggered_utc is not None
    assert (
        cusum_alert.window_start_utc
        <= cusum_alert.first_triggered_utc
        <= cusum_alert.window_end_utc
    )
    assert cusum_alert.bonferroni_alpha is not None and cusum_alert.bonferroni_alpha > Decimal("0")
    # Non-e-process SPC detectors MUST set e_value=None (preserving E_H0[E_t] <= 1 semantics)
    assert cusum_alert.e_value is None
    assert cusum_alert.estimated_exposure_usd > Decimal("0.00")

    cusum_cal_alerts = Plane2DriftEngine(
        detector_mode="cusum_calibrated",
        baseline_mode="facility_stratified",
        family_wise_alpha=0.05,
    ).evaluate_stream(d_claims, d_events)
    assert {a.carrier_scac for a in cusum_cal_alerts} == {"DRFT"}
    assert cusum_cal_alerts[0].e_value is None

    ewma_cal_alerts = Plane2DriftEngine(
        detector_mode="ewma_calibrated",
        baseline_mode="facility_stratified",
        family_wise_alpha=0.05,
    ).evaluate_stream(d_claims, d_events)
    assert {a.carrier_scac for a in ewma_cal_alerts} == {"DRFT"}
    assert ewma_cal_alerts[0].e_value is None

    ewma_eng = Plane2DriftEngine(
        detector_mode="ewma_chart",
        baseline_mode="facility_stratified",
        z_threshold=3.0,
    )
    assert ewma_eng.ewma_alpha == 0.08
    assert ewma_eng.resolved_detector_mode() == "ewma_chart"
    ewma_alerts = ewma_eng.evaluate_stream(d_claims, d_events)
    ewma_by_scac = {a.carrier_scac: a for a in ewma_alerts}
    assert "DRFT" in ewma_by_scac
    ewma_alert = ewma_by_scac["DRFT"]
    assert ewma_alert.detector_mode == "ewma_chart"
    assert ewma_alert.first_triggered_utc is not None
    assert (
        ewma_alert.window_start_utc
        <= ewma_alert.first_triggered_utc
        <= ewma_alert.window_end_utc
    )
    assert ewma_alert.bonferroni_alpha is None
    assert ewma_alert.e_value is None
    assert ewma_alert.z_score >= Decimal("3.0000")
    assert ewma_alert.ewma_value > ewma_alert.baseline_rate
    assert ewma_alert.estimated_exposure_usd > Decimal("0.00")

    # End-to-end integration via ProposedEbfaFcdgSystem
    sut_cusum = ProposedEbfaFcdgSystem(
        detector_mode="cusum",
        baseline_mode="facility_stratified",
    ).evaluate(d_contracts, d_events, d_claims)
    assert {a.carrier_scac for a in sut_cusum.drift_alerts} == {"DRFT"}

    # 2. Null stability on clean stream (zero injected drift across 6 cohorts)
    _n_contracts, n_events, n_claims = _build_stream(seed=11, include_drift=False)
    assert (
        Plane2DriftEngine(
            detector_mode="cusum",
            baseline_mode="facility_stratified",
            family_wise_alpha=0.05,
        ).evaluate_stream(n_claims, n_events)
        == []
    )
    assert (
        Plane2DriftEngine(
            detector_mode="ewma_chart",
            baseline_mode="facility_stratified",
            z_threshold=3.0,
        ).evaluate_stream(n_claims, n_events)
        == []
    )


def test_v2_baseline3_target_fpr_calibration(tmp_path: Path) -> None:
    """Verify Baseline3IsolationForestAP(target_fpr=0.015) controls causal clean FPR."""
    with pytest.raises(ValueError, match="target_fpr"):
        Baseline3IsolationForestAP(target_fpr=0.0)
    with pytest.raises(ValueError, match="target_fpr"):
        Baseline3IsolationForestAP(target_fpr=0.5)

    raw_dir = Path(__file__).resolve().parents[1] / "data" / "raw"
    loader = PinnedOpenDataAnchorLoader(raw_dir)
    gen = SeededFreightStreamGenerator(loader)
    cfg_clean = SynthesisConfig(
        seed=77,
        num_carriers=20,
        num_lanes=15,
        num_shipments=800,
        start_date="2025-01-01",
        duration_days=120,
        fault_regime=FaultRegimeConfig(
            stale_fsc_prob=0.0,
            unverified_acc_prob=0.0,
            duplicate_claim_prob=0.0,
            out_of_order_ev_prob=0.0,
            drift_cohort_size=1,
            drift_slope_per_30d=0.0,
        ),
        output_dir=tmp_path / "b3_clean",
    )
    out_dir = gen.generate(cfg_clean)
    ctrs_by_id = {
        c.contract_id: c
        for c in (
            RateContractSnapshot.model_validate(json.loads(line))
            for line in (out_dir / "contracts.jsonl").read_text(encoding="utf-8").splitlines()
        )
    }
    contracts: dict[str, RateContractSnapshot] = {}
    for line in (out_dir / "shadow_invoices.jsonl").read_text(encoding="utf-8").splitlines():
        shadow = ShadowInvoice.model_validate(json.loads(line))
        contracts[shadow.shipment_id] = ctrs_by_id[shadow.contract_id]
    events_map: dict[str, list[PhysicalEvidenceEvent]] = {}
    for line in (out_dir / "evidence_events.jsonl").read_text(encoding="utf-8").splitlines():
        ev = PhysicalEvidenceEvent.model_validate(json.loads(line))
        events_map.setdefault(ev.shipment_id, []).append(ev)
    claims = [
        CarrierInvoiceClaim.model_validate(json.loads(line))
        for line in (out_dir / "carrier_claims.jsonl").read_text(encoding="utf-8").splitlines()
    ]

    cal_label = "Baseline 3 (IForest Calibrated 1.5%)"
    b3_cal = Baseline3IsolationForestAP(
        seed=42,
        target_fpr=0.015,
        system_name=cal_label,
    )
    out_cal = b3_cal.evaluate(contracts, events_map, claims)
    assert out_cal.system_name == cal_label
    assert out_cal.drift_alerts == []
    assert len(out_cal.decisions) == len(claims)

    flagged_cal = [d for d in out_cal.decisions if d.status != MatchStatus.AUTO_APPROVED]
    clean_fpr = len(flagged_cal) / len(claims)
    assert clean_fpr <= 0.035, f"Calibrated clean FPR too high: {clean_fpr:.4f}"
    assert len(flagged_cal) >= 1
    assert all(
        any(code.startswith("ISOFOREST_SCORE:") and "|THR:" in code for code in dec.reason_codes)
        for dec in flagged_cal
    )

    # Confirm default target_fpr=None preserves legacy behavior & reason-code format
    out_default = Baseline3IsolationForestAP(seed=42).evaluate(contracts, events_map, claims)
    assert out_default.system_name == "Baseline 3 (ML Isolation Forest Per-Invoice Anomaly)"
    flagged_default = [d for d in out_default.decisions if d.status != MatchStatus.AUTO_APPROVED]
    assert len(flagged_cal) < len(flagged_default)
    assert all(
        any(
            code.startswith("ISOFOREST_SCORE:") and "|THR:" not in code
            for code in dec.reason_codes
        )
        for dec in flagged_default
    )

    # Non-causal fallback still applies quantile calibration & records |THR:
    out_noncausal = Baseline3IsolationForestAP(
        seed=42, causal_rolling=False, target_fpr=0.015
    ).evaluate(contracts, events_map, claims)
    flagged_noncausal = [
        d for d in out_noncausal.decisions if d.status != MatchStatus.AUTO_APPROVED
    ]
    assert len(flagged_noncausal) / len(claims) <= 0.03
    assert all(
        any(
            code.startswith("ISOFOREST_SCORE:") and "|THR:" in code
            for code in dec.reason_codes
        )
        for dec in flagged_noncausal
    )


def test_herfindahl_z_scale_attribution_baseline2c_and_demirrored_regime(tmp_path: Path) -> None:
    """Verify M-7 Herfindahl z_scale, D-1 attribution, Baseline 2c, & M-5 continuous boundary."""
    # 1. M-7: Homogeneous facilities (tau_sq == 0) MUST keep z_scale == 1.0 despite multi-facility
    fac_counts_4 = {"FAC-1": 15, "FAC-2": 15, "FAC-3": 15, "FAC-4": 15}
    assert (
        compute_rollup_herfindahl_z_scale(fac_counts_4, is_homogeneous_collapse=True) == 1.0
    )
    assert (
        abs(
            compute_rollup_herfindahl_z_scale(fac_counts_4, is_homogeneous_collapse=False) - 0.5
        )
        < 1e-6
    )

    # 2. D-1: Shipper Facility Congestion vs. Carrier Moral Hazard attribution
    t0 = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
    claims_attr: list[CarrierInvoiceClaim] = []
    evs_attr: dict[str, list[PhysicalEvidenceEvent]] = {}
    seq = 0

    def _add_loads(scac: str, fac: str, pre_det: float, post_det: float, n: int = 90) -> None:
        nonlocal seq
        seed_val = int.from_bytes(
            hashlib.sha256(f"{scac}:{fac}".encode()).digest()[:4], "big"
        )
        rng_loc = random.Random(seed_val)
        for i in range(n):
            seq += 1
            shp = f"SHP-AT-{seq:05d}"
            day = i * 2.0
            ts = t0 + timedelta(days=day)
            has_det = rng_loc.random() < (pre_det if day < 40 else post_det)
            evs = _events(shp, fac, scac, ts, dwell_min=210 if has_det else 60)
            evs_attr[shp] = evs
            items = [
                LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=Decimal("1200.00")),
                LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=Decimal("180.00")),
            ]
            if has_det:
                dock_ids = [
                    e.event_id
                    for e in evs
                    if e.event_type in {EvidenceEventType.DOCK_IN, EvidenceEventType.DOCK_OUT}
                ]
                items.append(
                    LineItem(
                        charge_code=ChargeCode.DETENTION,
                        amount_usd=Decimal("112.50"),
                        evidence_event_ids=dock_ids,
                    )
                )
            claims_attr.append(
                CarrierInvoiceClaim(
                    invoice_number=f"INV-AT-{seq:05d}",
                    shipment_id=shp,
                    carrier_scac=scac,
                    bol_number=f"BOL-AT-{seq:05d}",
                    submitted_at_utc=ts + timedelta(days=2),
                    line_items=items,
                )
            )

    # FAC-CONG: ALL 3 carriers drift together (4% -> 35%) -> facility_congestion!
    for sc in ("CG01", "CG02", "CG03"):
        _add_loads(sc, "FAC-CONG", 0.04, 0.36)
    # FAC-CLEAN: 1 carrier drifts (4% -> 36%) while 3 peers stay at 4% -> carrier_moral_hazard!
    _add_loads("MH01", "FAC-CLEAN", 0.04, 0.38)
    for sc in ("CL01", "CL02", "CL03"):
        _add_loads(sc, "FAC-CLEAN", 0.04, 0.04)

    attr_alerts = Plane2DriftEngine(
        detector_mode="e_bh",
        baseline_mode="facility_stratified",
        family_wise_alpha=0.10,
    ).evaluate_stream(claims_attr, evs_attr)
    by_key = {(a.carrier_scac, a.facility_id): a for a in attr_alerts}
    assert ("MH01", "FAC-CLEAN") in by_key
    assert by_key[("MH01", "FAC-CLEAN")].attribution == "carrier_moral_hazard"
    cong_fired = [a for a in attr_alerts if a.facility_id == "FAC-CONG"]
    assert len(cong_fired) >= 1
    assert all(a.attribution == "facility_congestion" for a in cong_fired)

    # 3. Baseline 2c passes lawful supplemental DET while SUT also blocks split/subset -SUBDUP
    raw_dir = Path(__file__).resolve().parents[1] / "data" / "raw"
    loader = PinnedOpenDataAnchorLoader(raw_dir)
    gen = SeededFreightStreamGenerator(loader)
    out_dir = gen.generate(
        SynthesisConfig(
            seed=42,
            num_carriers=20,
            num_lanes=10,
            num_shipments=1200,
            start_date="2025-01-01",
            duration_days=120,
            fault_regime=FaultRegimeConfig(
                stale_fsc_prob=0.035,
                unverified_acc_prob=0.030,
                duplicate_claim_prob=0.015,
                adversarial_rebill_dup_prob=0.025,
                out_of_order_ev_prob=0.04,
                drift_cohort_size=2,
                drift_slope_per_30d=0.12,
                wms_dock_dropout_prob=0.10,
                telemetry_clock_skew_max_min=12,
                supplemental_det_invoice_prob=0.30,
                continuous_boundary_dwell=True,
                allow_compound_faults=True,
                balanced_fsc_drift=True,
            ),
            output_dir=tmp_path / "stress_boundary",
        )
    )

    evs_by_shp: dict[str, list[PhysicalEvidenceEvent]] = {}
    for line in (out_dir / "evidence_events.jsonl").read_text(encoding="utf-8").splitlines():
        ev = PhysicalEvidenceEvent.model_validate_json(line)
        evs_by_shp.setdefault(ev.shipment_id, []).append(ev)

    # M-5: Confirm former [111, 154]m dead-zone around 120m cliff is now genuinely populated!
    boundary_dwells = 0
    for shp_evs in evs_by_shp.values():
        d_ins = [
            e.event_timestamp_utc for e in shp_evs if e.event_type == EvidenceEventType.DOCK_IN
        ]
        d_outs = [
            e.event_timestamp_utc for e in shp_evs if e.event_type == EvidenceEventType.DOCK_OUT
        ]
        if d_ins and d_outs:
            dw = (max(d_outs) - min(d_ins)).total_seconds() / 60.0
            if 111.0 <= dw <= 154.0:
                boundary_dwells += 1
    assert boundary_dwells >= 25, (
        f"Expected populated [111, 154]m boundary zone, got {boundary_dwells}"
    )

    contracts = {
        c.contract_id.replace("CTR-", "SHP-"): c
        for c in (
            RateContractSnapshot.model_validate_json(line)
            for line in (out_dir / "contracts.jsonl").read_text(encoding="utf-8").splitlines()
        )
    }
    claims = [
        CarrierInvoiceClaim.model_validate_json(line)
        for line in (out_dir / "carrier_claims.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    subdups = [c for c in claims if c.invoice_number.endswith("-SUBDUP")]
    assert len(subdups) >= 10

    b2b_out = Baseline2bHardenedErpEngine().evaluate(contracts, evs_by_shp, claims)
    b2c_out = Baseline2cLineLevelTmsEngine().evaluate(contracts, evs_by_shp, claims)
    sut_v2_out = ProposedEbfaFcdgSystem(
        allow_geofence_fallback=True,
        geofence_yard_buffer_min=32,
        dwell_clock_tolerance_min=12,
        detector_mode="e_bh",
        baseline_mode="facility_stratified",
        family_wise_alpha=0.10,
    ).evaluate(contracts, evs_by_shp, claims)

    # Baseline 2c approves lawful -DET supplementals that Baseline 2b falsely rejects
    supp_invs = {c.invoice_number for c in claims if c.invoice_number.endswith("-DET")}
    b2b_supp_rej = sum(
        1
        for d in b2b_out.decisions
        if d.invoice_number in supp_invs and d.status == MatchStatus.DUPLICATE_REJECTED
    )
    b2c_supp_rej = sum(
        1
        for d in b2c_out.decisions
        if d.invoice_number in supp_invs and d.status == MatchStatus.DUPLICATE_REJECTED
    )
    assert b2b_supp_rej > 0 and b2c_supp_rej == 0

    # SUT v2 catches 100% of adversarial -SUBDUP split/subset rebills with balanced subledger!
    subdup_invs = {c.invoice_number for c in subdups}
    sut_subdup_caught = sum(
        1
        for d in sut_v2_out.decisions
        if d.invoice_number in subdup_invs
        and FaultClass.CLASS_D_DUPLICATE_CLAIM in d.detected_fault_classes
    )
    assert sut_subdup_caught == len(subdup_invs)
    assert sut_v2_out.ledger_trial_balance_zero is True
    assert sut_v2_out.ledger_hash_chain_valid is True
