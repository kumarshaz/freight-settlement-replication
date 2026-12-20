"""Gate 3 Calibration & Grounding Verification Tests."""

from __future__ import annotations

import csv
import json
import math
import random
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from fcdg.anchors import PinnedOpenDataAnchorLoader
from fcdg.baselines import (
    Baseline1Traditional2WayAP,
    Baseline2Stateless3WayEngine,
    ProposedEbfaFcdgSystem,
)
from fcdg.evaluator import run_sensitivity_sweep
from fcdg.generator import SeededFreightStreamGenerator
from fcdg.ledger import AccrualLedger
from fcdg.plane1_matcher import Plane1Matcher
from fcdg.plane2_drift import Plane2DriftEngine
from fcdg.ports import FaultRegimeConfig, SynthesisConfig
from fcdg.schemas import (
    CarrierInvoiceClaim,
    ChargeCode,
    EvidenceEventType,
    FaultClass,
    LineItem,
    MatchStatus,
    PhysicalEvidenceEvent,
    RateContractSnapshot,
)
from fcdg.shadow_builder import ShadowInvoiceBuilder

RAW_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"


def test_generator_calibration_and_open_data_grounding(tmp_path: Path) -> None:
    """Verify 10,000-shipment run matches FaultRegimeConfig bounds and real federal anchors."""
    loader = PinnedOpenDataAnchorLoader(RAW_DATA_DIR)
    gen = SeededFreightStreamGenerator(loader)

    fr = FaultRegimeConfig(
        stale_fsc_prob=0.04,
        unverified_acc_prob=0.03,
        duplicate_claim_prob=0.02,
        out_of_order_ev_prob=0.05,
        drift_cohort_size=3,
        drift_slope_per_30d=0.12,
    )
    cfg = SynthesisConfig(
        seed=42,
        num_carriers=50,
        num_lanes=25,
        num_shipments=10_000,
        start_date="2025-01-01",
        duration_days=180,
        fault_regime=fr,
        output_dir=tmp_path / "calib_run",
    )
    out_dir = gen.generate(cfg)

    # 1. Confirm all 10,000 contracts reference authentic pinned FMCSA DOTs & FAF5 zones
    with (RAW_DATA_DIR / "fmcsa_census_active_truckload.csv").open(encoding="utf-8") as f:
        valid_dots = {row["dot_number"].strip() for row in csv.DictReader(f)}
    with (RAW_DATA_DIR / "bts_faf5_domestic_truck_od.csv").open(encoding="utf-8") as f:
        valid_origs = {f"{r['dms_orig']}:{r['origin_zone_name']}" for r in csv.DictReader(f)}

    contracts = [
        json.loads(line)
        for line in (out_dir / "contracts.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert len(contracts) == 10_000
    assert all(c["carrier_dot"] in valid_dots for c in contracts)
    assert all(c["origin_zone"] in valid_origs for c in contracts)

    # 2. Confirm statistical calibration of Classes A, B, C, D within 4-sigma binomial bounds
    labels = [
        json.loads(line)
        for line in (out_dir / "ground_truth_labels.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    counts = Counter(r["fault_class"] for r in labels)
    n = cfg.num_shipments

    expectations = [
        ("CLASS_A", fr.stale_fsc_prob * (1.0 - fr.out_of_order_ev_prob)),
        ("CLASS_B", fr.unverified_acc_prob * (1.0 - fr.out_of_order_ev_prob) * 0.95),
        ("CLASS_D_DUP", fr.duplicate_claim_prob),
        ("CLASS_D_OOO", fr.out_of_order_ev_prob),
    ]
    for cls_name, exp_p in expectations:
        obs_p = counts[cls_name] / n
        se = math.sqrt(exp_p * (1.0 - exp_p) / n)
        z = abs(obs_p - exp_p) / se
        assert z < 4.0, f"{cls_name} out of 4-sigma bounds: obs={obs_p:.4f}, exp={exp_p:.4f}"

    # 3. Confirm exactly drift_cohort_size cohorts exhibit Class C drift
    c_cohorts = {r["cohort_key"] for r in labels if r["fault_class"] == "CLASS_C"}
    assert len(c_cohorts) == fr.drift_cohort_size
    assert counts["CLASS_C"] >= 30

    # 4. Confirm Class D2 has both non-zero post-close comp deltas and zero-delta checks
    d2_deltas = [float(r["delta_usd"]) for r in labels if r["fault_class"] == "CLASS_D_OOO"]
    assert sum(1 for d in d2_deltas if d > 0.0) >= 40
    assert sum(1 for d in d2_deltas if d == 0.0) >= 200


def test_asymmetric_tolerance_and_ledger_guards() -> None:
    """Verify Plane 1 asymmetric tolerance boundaries and AccrualLedger closed-period guards."""
    contract = RateContractSnapshot(
        contract_id="CTR-EDGE-01",
        carrier_scac="EDGE",
        carrier_dot="198",
        origin_zone="484:Dallas",
        dest_zone="373:Raleigh",
        contracted_miles=600,
        base_rate_per_mile=Decimal("2.50"),
        eia_padd_region="PADD_3",
        eia_index_week=date(2025, 1, 6),
        eia_diesel_price=Decimal("3.650"),  # FSC = (3.65 - 1.25)/6 * 600 = $240.00
    )
    t0 = datetime(2025, 1, 10, 12, 0, tzinfo=UTC)
    events = [
        PhysicalEvidenceEvent(
            event_id="EV-E1",
            shipment_id="SHP-E1",
            facility_id="FAC-E1",
            carrier_scac="EDGE",
            event_type=EvidenceEventType.TENDER_ACCEPTED,
            event_timestamp_utc=t0,
            ingested_timestamp_utc=t0,
            source_system="TMS",
            payload_hash="a" * 64,
        ),
        PhysicalEvidenceEvent(
            event_id="EV-E2",
            shipment_id="SHP-E1",
            facility_id="FAC-E1",
            carrier_scac="EDGE",
            event_type=EvidenceEventType.POD_SIGNED,
            event_timestamp_utc=t0 + timedelta(hours=18),
            ingested_timestamp_utc=t0 + timedelta(hours=18),
            source_system="EDI_214",
            payload_hash="b" * 64,
        ),
    ]
    shadow = ShadowInvoiceBuilder().build(contract, events, fiscal_period="2025-01")

    # 1. Favorable $0.50 underbill within $1.00 tolerance -> AUTO_APPROVED
    matcher = Plane1Matcher(
        underbill_tolerance_usd=Decimal("1.00"),
        overbill_tolerance_usd=Decimal("0.00"),
    )
    under_ok = CarrierInvoiceClaim(
        invoice_number="INV-E1",
        shipment_id="SHP-E1",
        carrier_scac="EDGE",
        bol_number="BOL-E1",
        submitted_at_utc=t0 + timedelta(days=2),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=Decimal("1500.00")),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=Decimal("239.50")),
        ],
    )
    d_ok = matcher.match(under_ok, shadow, contract, events)
    assert d_ok.status == MatchStatus.AUTO_APPROVED
    assert d_ok.detected_fault_classes == []

    # 2. One-cent overbill ($240.01) -> SHORT_PAY_PENDING (strict $0.00 overbill tolerance)
    over_penny = CarrierInvoiceClaim(
        invoice_number="INV-E2",
        shipment_id="SHP-E1",
        carrier_scac="EDGE",
        bol_number="BOL-E2",
        submitted_at_utc=t0 + timedelta(days=2),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=Decimal("1500.00")),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=Decimal("240.01")),
        ],
    )
    d_over = matcher.match(over_penny, shadow, contract, events)
    assert d_over.status == MatchStatus.SHORT_PAY_PENDING
    assert FaultClass.CLASS_A_STALE_FSC in d_over.detected_fault_classes
    assert d_over.disputed_amount_usd == Decimal("0.01")

    # 3. AccrualLedger strictly blocks posting into a closed fiscal period
    ledger = AccrualLedger()
    ledger.register_shadow_invoice(shadow)
    ledger.close_period("2025-01")
    with pytest.raises(ValueError, match="closed fiscal period"):
        ledger.register_shadow_invoice(shadow)


def test_plane2_min_cohort_volume_guardrail_and_baseline_isolation() -> None:
    """Verify Plane 2 suppresses sparse-cohort noise and all 3 evaluators run cleanly."""
    t0 = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
    claims: list[CarrierInvoiceClaim] = []
    events_map: dict[str, list[PhysicalEvidenceEvent]] = {}
    contracts_map: dict[str, RateContractSnapshot] = {}

    # Sparse spot cohort with only 8 loads, 3 of which have detention (37.5% rate!) -> must NOT fire
    for i in range(1, 9):
        shp_id = f"SHP-SP-{i:02d}"
        ts = t0 + timedelta(days=i * 3)
        ctr = RateContractSnapshot(
            contract_id=f"CTR-SP-{i:02d}",
            carrier_scac="SPOT",
            carrier_dot="198",
            origin_zone="484:Dallas",
            dest_zone="373:Raleigh",
            contracted_miles=500,
            base_rate_per_mile=Decimal("2.50"),
            eia_padd_region="PADD_3",
            eia_index_week=date(2025, 1, 6),
            eia_diesel_price=Decimal("3.650"),
        )
        contracts_map[shp_id] = ctr
        has_det = i <= 3
        dwell = 210 if has_det else 60
        evs = [
            PhysicalEvidenceEvent(
                event_id=f"EV-{shp_id}-1",
                shipment_id=shp_id,
                facility_id="FAC-SPOT",
                carrier_scac="SPOT",
                event_type=EvidenceEventType.DOCK_IN,
                event_timestamp_utc=ts,
                ingested_timestamp_utc=ts,
                source_system="WMS",
                payload_hash="c" * 64,
            ),
            PhysicalEvidenceEvent(
                event_id=f"EV-{shp_id}-2",
                shipment_id=shp_id,
                facility_id="FAC-SPOT",
                carrier_scac="SPOT",
                event_type=EvidenceEventType.DOCK_OUT,
                event_timestamp_utc=ts + timedelta(minutes=dwell),
                ingested_timestamp_utc=ts + timedelta(minutes=dwell),
                source_system="WMS",
                payload_hash="d" * 64,
            ),
            PhysicalEvidenceEvent(
                event_id=f"EV-{shp_id}-3",
                shipment_id=shp_id,
                facility_id="FAC-SPOT",
                carrier_scac="SPOT",
                event_type=EvidenceEventType.POD_SIGNED,
                event_timestamp_utc=ts + timedelta(minutes=dwell + 15),
                ingested_timestamp_utc=ts + timedelta(minutes=dwell + 15),
                source_system="EDI_214",
                payload_hash="e" * 64,
            ),
        ]
        events_map[shp_id] = evs
        items = [
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=ctr.expected_linehaul_usd()),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=ctr.expected_fsc_usd()),
        ]
        if has_det:
            items.append(
                LineItem(
                    charge_code=ChargeCode.DETENTION,
                    amount_usd=Decimal("112.50"),
                    evidence_event_ids=[evs[0].event_id, evs[1].event_id],
                )
            )
        claims.append(
            CarrierInvoiceClaim(
                invoice_number=f"INV-SP-{i:02d}",
                shipment_id=shp_id,
                carrier_scac="SPOT",
                bol_number=f"BOL-SP-{i:02d}",
                submitted_at_utc=ts + timedelta(days=2),
                line_items=items,
            )
        )

    alerts = Plane2DriftEngine(min_cohort_shipments=20).evaluate_stream(claims, events_map)
    assert alerts == [], "Sparse spot cohort (< min_cohort_shipments) must not fire DriftAlert"

    # Confirm all 3 isolated systems evaluate identical stream without error
    b1 = Baseline1Traditional2WayAP().evaluate(contracts_map, events_map, claims)
    b2 = Baseline2Stateless3WayEngine().evaluate(contracts_map, events_map, claims)
    sut = ProposedEbfaFcdgSystem().evaluate(contracts_map, events_map, claims)
    assert len(b1.decisions) == len(b2.decisions) == len(sut.decisions) == 8
    assert all(d.status == MatchStatus.AUTO_APPROVED for d in sut.decisions)


def test_gate5_sensitivity_sweep_smoke(tmp_path: Path) -> None:
    """Verify Gate 5 sweep pipeline generates valid Markdown report & canonical JSON."""
    report_path = run_sensitivity_sweep(
        raw_data_dir=RAW_DATA_DIR,
        artifacts_dir=tmp_path / "artifacts",
        regimes=["low", "medium"],
        seed=42,
        num_shipments=400,
        duration_days=90,
    )
    assert report_path.exists()
    text = report_path.read_text(encoding="utf-8")
    assert text.startswith("---\n") and "\nintent:" in text
    assert "Proposed SUT (EBFA + Dual-Plane FCDG)" in text
    assert "Exact Binomial + Dynamic Bonferroni (FWER=0.05, Default)" in text
    assert (tmp_path / "artifacts" / "sweeps" / "sweep_summary.json").exists()
    summary_obj = json.loads(
        (tmp_path / "artifacts" / "sweeps" / "sweep_summary.json").read_text(encoding="utf-8")
    )
    assert isinstance(summary_obj["regimes"]["low"]["manifest"]["output_file_hashes"], dict)
    assert "closed_period_mutations" in summary_obj["regimes"]["low"]["systems"][0]


def test_score_system_does_not_mask_undetected_class_a_leakage() -> None:
    """Verify Class B/lumper disputes cannot mask undetected Class A FSC overbill leakage."""
    from fcdg.baselines import SystemEvaluationOutput
    from fcdg.evaluator import _score_system
    from fcdg.schemas import GroundTruthLabel, MatchDecision

    t0 = datetime(2025, 1, 10, 12, 0, tzinfo=UTC)
    ctr = RateContractSnapshot(
        contract_id="CTR-LK-1",
        carrier_scac="LEAK",
        carrier_dot="198",
        origin_zone="484:Dallas",
        dest_zone="373:Raleigh",
        contracted_miles=600,
        base_rate_per_mile=Decimal("2.50"),
        eia_padd_region="PADD_3",
        eia_index_week=date(2025, 1, 6),
        eia_diesel_price=Decimal("3.650"),
    )
    evs = [
        PhysicalEvidenceEvent(
            event_id="EV-LK-1",
            shipment_id="SHP-LK-1",
            facility_id="FAC-LK",
            carrier_scac="LEAK",
            event_type=EvidenceEventType.POD_SIGNED,
            event_timestamp_utc=t0,
            ingested_timestamp_utc=t0,
            source_system="EDI_214",
            payload_hash="a" * 64,
        )
    ]
    gt_shadow = ShadowInvoiceBuilder().build(ctr, evs, fiscal_period="2025-01")
    # Claim has $25 Class A FSC overbill + $150 paper lumper disputed falsely; Class A undetected!
    claim = CarrierInvoiceClaim(
        invoice_number="INV-LK-1",
        shipment_id="SHP-LK-1",
        carrier_scac="LEAK",
        bol_number="BOL-LK-1",
        submitted_at_utc=t0 + timedelta(days=2),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=Decimal("1500.00")),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=Decimal("265.00")),
            LineItem(charge_code=ChargeCode.LUMPER, amount_usd=Decimal("150.00")),
        ],
    )
    labels = [
        GroundTruthLabel(
            shipment_id="SHP-LK-1",
            invoice_number="INV-LK-1",
            fault_class=FaultClass.CLASS_A_STALE_FSC,
            delta_usd=Decimal("25.00"),
            cohort_key="LEAK:FAC-LK",
            notes="Stale FSC overbill",
        )
    ]
    dec = MatchDecision(
        invoice_number="INV-LK-1",
        shipment_id="SHP-LK-1",
        idempotency_key=claim.idempotency_key,
        status=MatchStatus.SHORT_PAY_PENDING,
        approved_amount_usd=Decimal("1765.00"),
        disputed_amount_usd=Decimal("150.00"),
        expected_amount_usd=Decimal("1740.00"),
        claimed_amount_usd=Decimal("1915.00"),
        detected_fault_classes=[FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL],
        reason_codes=["FALSE_LUMPER_DISPUTE"],
        decided_at_utc=t0 + timedelta(days=2),
    )
    sys_out = SystemEvaluationOutput(
        system_name="Mock System",
        decisions=[dec],
        drift_alerts=[],
        period_accrual_estimates={"2025-01": Decimal("1765.00")},
        late_compensation_handled_shipments=set(),
        closed_period_mutations=2,
    )
    summary = _score_system(
        regime_key="low",
        sys_out=sys_out,
        gt_shadows_by_shipment={"SHP-LK-1": gt_shadow},
        claims=[claim],
        labels=labels,
        drift_onset_utc=t0,
    )
    assert summary.unrecovered_billing_leakage_usd == "25.00"
    assert summary.closed_period_mutations == 2


def test_plane2_exact_binomial_bonferroni_vs_normal_z_configurability() -> None:
    """Verify exact-binomial Bonferroni default cures np_0<5 FP skew and stays configurable."""
    base_time = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
    claims: list[CarrierInvoiceClaim] = []
    events_map: dict[str, list[PhysicalEvidenceEvent]] = {}
    seq = 0

    def _add_cohort(scac: str, fac: str, det_indices: set[int], total: int = 30) -> None:
        nonlocal seq
        for i in range(total):
            seq += 1
            shp_id = f"SHP-BN-{seq:05d}"
            # Spread across 90 days so warmup (first 30d) + trailing 60d window both populate
            ts = base_time + timedelta(days=i * 3)
            has_det = i in det_indices
            dwell = 210 if has_det else 60
            evs = [
                PhysicalEvidenceEvent(
                    event_id=f"EV-{shp_id}-1",
                    shipment_id=shp_id,
                    facility_id=fac,
                    carrier_scac=scac,
                    event_type=EvidenceEventType.DOCK_IN,
                    event_timestamp_utc=ts,
                    ingested_timestamp_utc=ts,
                    source_system="WMS",
                    payload_hash="1" * 64,
                ),
                PhysicalEvidenceEvent(
                    event_id=f"EV-{shp_id}-2",
                    shipment_id=shp_id,
                    facility_id=fac,
                    carrier_scac=scac,
                    event_type=EvidenceEventType.DOCK_OUT,
                    event_timestamp_utc=ts + timedelta(minutes=dwell),
                    ingested_timestamp_utc=ts + timedelta(minutes=dwell),
                    source_system="WMS",
                    payload_hash="2" * 64,
                ),
                PhysicalEvidenceEvent(
                    event_id=f"EV-{shp_id}-3",
                    shipment_id=shp_id,
                    facility_id=fac,
                    carrier_scac=scac,
                    event_type=EvidenceEventType.POD_SIGNED,
                    event_timestamp_utc=ts + timedelta(minutes=dwell + 10),
                    ingested_timestamp_utc=ts + timedelta(minutes=dwell + 10),
                    source_system="EDI_214",
                    payload_hash="3" * 64,
                ),
            ]
            events_map[shp_id] = evs
            items = [
                LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=Decimal("1400.00")),
                LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=Decimal("210.00")),
            ]
            if has_det:
                items.append(
                    LineItem(
                        charge_code=ChargeCode.DETENTION,
                        amount_usd=Decimal("112.50"),
                        evidence_event_ids=[evs[0].event_id, evs[1].event_id],
                    )
                )
            claims.append(
                CarrierInvoiceClaim(
                    invoice_number=f"INV-BN-{seq:05d}",
                    shipment_id=shp_id,
                    carrier_scac=scac,
                    bol_number=f"BOL-BN-{seq:05d}",
                    submitted_at_utc=ts + timedelta(days=2),
                    line_items=items,
                )
            )

    # 48 clean baseline cohorts (~4-5% detention across 30 loads each -> 1 detention in warmup)
    for c_idx in range(48):
        det_idx = {5} if c_idx % 2 == 0 else {20}
        _add_cohort(f"C{c_idx:03d}", f"FAC-{c_idx:02d}", det_indices=det_idx)

    # 1 borderline small-sample noise cohort: 4 detentions in trailing 20 loads (20%, normal z~3.1,
    # exact binomial p ~ 0.015 > Bonferroni alpha 0.05/50 = 0.001) -> FP under normal z, clean under
    # exact-binomial Bonferroni!
    _add_cohort("FLUK", "FAC-NOISE", det_indices={15, 22, 26, 29})

    # 1 genuine Class C drifting cohort: 10 detentions in trailing 20 loads (50%, exact p < 1e-7)
    _add_cohort("REAL", "FAC-DRIFT", det_indices={11, 13, 15, 17, 19, 21, 23, 25, 27, 29})

    # Mode A: Legacy normal-approximation z >= 2.8 (use_exact_binomial_bonferroni=False)
    legacy_engine = Plane2DriftEngine(
        window_days=60,
        min_cohort_shipments=20,
        z_threshold=2.8,
        use_exact_binomial_bonferroni=False,
    )
    legacy_alerts = legacy_engine.evaluate_stream(claims, events_map)
    legacy_scacs = {a.carrier_scac for a in legacy_alerts}
    assert "REAL" in legacy_scacs
    assert "FLUK" in legacy_scacs  # Normal-approx skew fires false positive!
    assert all(a.bonferroni_alpha is None for a in legacy_alerts)

    # Mode B: Upgraded default Exact-Binomial Dynamic Bonferroni (FWER = 0.05 / 50 = 0.001)
    default_engine = Plane2DriftEngine(window_days=60, min_cohort_shipments=20)
    assert default_engine.use_exact_binomial_bonferroni is True
    default_alerts = default_engine.evaluate_stream(claims, events_map)
    default_scacs = {a.carrier_scac for a in default_alerts}
    assert default_scacs == {"REAL"}  # Zero false positives, 100% true drift recall!
    assert default_alerts[0].bonferroni_alpha == Decimal("0.001000")
    assert default_alerts[0].exact_binomial_p <= Decimal("0.001000")


def test_plane2_spc_parameter_resolution_and_sparse_guardrail() -> None:
    """Verify SPC ewma_alpha resolution, resolved_detector_mode, and sparse cohort gating."""
    assert Plane2DriftEngine().ewma_alpha == 0.25
    assert Plane2DriftEngine(detector_mode="cusum").ewma_alpha == 0.25
    assert Plane2DriftEngine(detector_mode="e_bh").ewma_alpha == 0.25
    assert Plane2DriftEngine(detector_mode="ewma_chart").ewma_alpha == 0.08
    assert Plane2DriftEngine(detector_mode="ewma_chart", ewma_alpha=0.15).ewma_alpha == 0.15
    assert Plane2DriftEngine(detector_mode="cusum").resolved_detector_mode() == "cusum"
    assert Plane2DriftEngine(detector_mode="ewma_chart").resolved_detector_mode() == "ewma_chart"

    with pytest.raises(ValueError, match="ewma_alpha"):
        Plane2DriftEngine(ewma_alpha=0.0)

    # Sparse 10-load cohort with 60% detention must stay suppressed under SPC modes
    t0 = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
    claims: list[CarrierInvoiceClaim] = []
    events_map: dict[str, list[PhysicalEvidenceEvent]] = {}
    for i in range(10):
        shp_id = f"SHP-SPC-SP-{i:02d}"
        ts = t0 + timedelta(days=i * 6)
        has_det = i >= 4
        dwell = 210 if has_det else 60
        evs = [
            PhysicalEvidenceEvent(
                event_id=f"EV-{shp_id}-1",
                shipment_id=shp_id,
                facility_id="FAC-SP",
                carrier_scac="SPCE",
                event_type=EvidenceEventType.DOCK_IN,
                event_timestamp_utc=ts,
                ingested_timestamp_utc=ts,
                source_system="WMS",
                payload_hash="a" * 64,
            ),
            PhysicalEvidenceEvent(
                event_id=f"EV-{shp_id}-2",
                shipment_id=shp_id,
                facility_id="FAC-SP",
                carrier_scac="SPCE",
                event_type=EvidenceEventType.DOCK_OUT,
                event_timestamp_utc=ts + timedelta(minutes=dwell),
                ingested_timestamp_utc=ts + timedelta(minutes=dwell),
                source_system="WMS",
                payload_hash="b" * 64,
            ),
            PhysicalEvidenceEvent(
                event_id=f"EV-{shp_id}-3",
                shipment_id=shp_id,
                facility_id="FAC-SP",
                carrier_scac="SPCE",
                event_type=EvidenceEventType.POD_SIGNED,
                event_timestamp_utc=ts + timedelta(minutes=dwell + 10),
                ingested_timestamp_utc=ts + timedelta(minutes=dwell + 10),
                source_system="EDI_214",
                payload_hash="c" * 64,
            ),
        ]
        events_map[shp_id] = evs
        items = [
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=Decimal("1500.00")),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=Decimal("240.00")),
        ]
        if has_det:
            items.append(
                LineItem(
                    charge_code=ChargeCode.DETENTION,
                    amount_usd=Decimal("112.50"),
                    evidence_event_ids=[evs[0].event_id, evs[1].event_id],
                )
            )
        claims.append(
            CarrierInvoiceClaim(
                invoice_number=f"INV-SPC-SP-{i:02d}",
                shipment_id=shp_id,
                carrier_scac="SPCE",
                bol_number=f"BOL-SPC-SP-{i:02d}",
                submitted_at_utc=ts + timedelta(days=1),
                line_items=items,
            )
        )

    for mode in ("cusum", "ewma_chart"):
        assert (
            Plane2DriftEngine(min_cohort_shipments=20, detector_mode=mode).evaluate_stream(
                claims, events_map
            )
            == []
        )

    # Also enforce post-warmup min_cohort_shipments guardrail when total >= 20 but post_obs < 20
    claims_split: list[CarrierInvoiceClaim] = []
    events_split: dict[str, list[PhysicalEvidenceEvent]] = {}
    for j in range(25):
        shp_id = f"SHP-SPC-SPLIT-{j:02d}"
        # First 15 loads in warmup (days 0..14), next 10 loads post-warmup (days 40..49)
        day_off = j if j < 15 else 40 + (j - 15)
        ts = t0 + timedelta(days=day_off)
        has_det = j >= 15  # 100% detention post-warmup, but only 10 post-warmup loads (< 20)
        dwell = 210 if has_det else 60
        evs_split = [
            PhysicalEvidenceEvent(
                event_id=f"EV-{shp_id}-1",
                shipment_id=shp_id,
                facility_id="FAC-SPLIT",
                carrier_scac="SPCS",
                event_type=EvidenceEventType.DOCK_IN,
                event_timestamp_utc=ts,
                ingested_timestamp_utc=ts,
                source_system="WMS",
                payload_hash="d" * 64,
            ),
            PhysicalEvidenceEvent(
                event_id=f"EV-{shp_id}-2",
                shipment_id=shp_id,
                facility_id="FAC-SPLIT",
                carrier_scac="SPCS",
                event_type=EvidenceEventType.DOCK_OUT,
                event_timestamp_utc=ts + timedelta(minutes=dwell),
                ingested_timestamp_utc=ts + timedelta(minutes=dwell),
                source_system="WMS",
                payload_hash="e" * 64,
            ),
            PhysicalEvidenceEvent(
                event_id=f"EV-{shp_id}-3",
                shipment_id=shp_id,
                facility_id="FAC-SPLIT",
                carrier_scac="SPCS",
                event_type=EvidenceEventType.POD_SIGNED,
                event_timestamp_utc=ts + timedelta(minutes=dwell + 10),
                ingested_timestamp_utc=ts + timedelta(minutes=dwell + 10),
                source_system="EDI_214",
                payload_hash="f" * 64,
            ),
        ]
        events_split[shp_id] = evs_split
        items_split = [
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=Decimal("1500.00")),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=Decimal("240.00")),
        ]
        if has_det:
            items_split.append(
                LineItem(
                    charge_code=ChargeCode.DETENTION,
                    amount_usd=Decimal("112.50"),
                    evidence_event_ids=[evs_split[0].event_id, evs_split[1].event_id],
                )
            )
        claims_split.append(
            CarrierInvoiceClaim(
                invoice_number=f"INV-SPC-SPLIT-{j:02d}",
                shipment_id=shp_id,
                carrier_scac="SPCS",
                bol_number=f"BOL-SPC-SPLIT-{j:02d}",
                submitted_at_utc=ts + timedelta(days=1),
                line_items=items_split,
            )
        )

    assert (
        Plane2DriftEngine(
            min_cohort_shipments=20, warmup_days=30, detector_mode="cusum"
        ).evaluate_stream(claims_split, events_split)
        == []
    )
    assert (
        Plane2DriftEngine(
            min_cohort_shipments=20, warmup_days=30, detector_mode="ewma_chart"
        ).evaluate_stream(claims_split, events_split)
        == []
    )


def test_plane2_warmup_poisoning_boundary_s2() -> None:
    """Threat-model boundary S2: unsupervised MoM-EB absorbs stationary 25% warmup inflation."""
    rng = random.Random(314)
    base_time = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
    claims: list[CarrierInvoiceClaim] = []
    events_map: dict[str, list[PhysicalEvidenceEvent]] = {}
    seq = 0

    def _emit_cohort(
        scac: str,
        fac: str,
        warm_p: float,
        post_p: float,
        n_loads: int = 120,
    ) -> None:
        nonlocal seq
        for i in range(n_loads):
            seq += 1
            shp_id = f"SHP-WP-{seq:05d}"
            day = i * 1.5
            ts = base_time + timedelta(days=day)
            p = warm_p if day < 45 else post_p
            has_det = rng.random() < p
            dwell = 210 if has_det else 60
            evs = [
                PhysicalEvidenceEvent(
                    event_id=f"EV-{shp_id}-1",
                    shipment_id=shp_id,
                    facility_id=fac,
                    carrier_scac=scac,
                    event_type=EvidenceEventType.DOCK_IN,
                    event_timestamp_utc=ts,
                    ingested_timestamp_utc=ts,
                    source_system="WMS",
                    payload_hash="1" * 64,
                ),
                PhysicalEvidenceEvent(
                    event_id=f"EV-{shp_id}-2",
                    shipment_id=shp_id,
                    facility_id=fac,
                    carrier_scac=scac,
                    event_type=EvidenceEventType.DOCK_OUT,
                    event_timestamp_utc=ts + timedelta(minutes=dwell),
                    ingested_timestamp_utc=ts + timedelta(minutes=dwell),
                    source_system="WMS",
                    payload_hash="2" * 64,
                ),
                PhysicalEvidenceEvent(
                    event_id=f"EV-{shp_id}-3",
                    shipment_id=shp_id,
                    facility_id=fac,
                    carrier_scac=scac,
                    event_type=EvidenceEventType.POD_SIGNED,
                    event_timestamp_utc=ts + timedelta(minutes=dwell + 10),
                    ingested_timestamp_utc=ts + timedelta(minutes=dwell + 10),
                    source_system="EDI_214",
                    payload_hash="3" * 64,
                ),
            ]
            events_map[shp_id] = evs
            items = [
                LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=Decimal("1500.00")),
                LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=Decimal("240.00")),
            ]
            if has_det:
                items.append(
                    LineItem(
                        charge_code=ChargeCode.DETENTION,
                        amount_usd=Decimal("112.50"),
                        evidence_event_ids=[evs[0].event_id, evs[1].event_id],
                    )
                )
            claims.append(
                CarrierInvoiceClaim(
                    invoice_number=f"INV-WP-{seq:05d}",
                    shipment_id=shp_id,
                    carrier_scac=scac,
                    bol_number=f"BOL-WP-{seq:05d}",
                    submitted_at_utc=ts + timedelta(days=2),
                    line_items=items,
                )
            )

    # 12 clean control cohorts across 4 dry-van facilities (4% warmup -> 4% post-warmup)
    for idx in range(12):
        _emit_cohort(f"CTRL{idx:02d}", f"FAC-CTRL-{idx // 3}", warm_p=0.04, post_p=0.04)

    # 4 chronically inflated cohorts at FAC-POISON (25% warmup -> 25% post-warmup)
    for idx in range(4):
        _emit_cohort(f"POIS{idx:02d}", "FAC-POISON", warm_p=0.25, post_p=0.25)

    # Unsupervised MoM-EB absorbs ~25% into p0_null for FAC-POISON and emits 0 alerts
    for mode in ("e_bh", "cusum", "exact_binomial_bonferroni"):
        eb_alerts = Plane2DriftEngine(
            detector_mode=mode,
            baseline_mode="facility_stratified",
            family_wise_alpha=0.05,
        ).evaluate_stream(claims, events_map)
        assert eb_alerts == [], (
            f"Expected 0 alerts under {mode} when chronic 25% inflation is absorbed into p0_null"
        )

    # Contrast: global pooled p0 flags stationary 25% cohorts relative to 4% peers
    global_alerts = Plane2DriftEngine(
        detector_mode="e_bh",
        baseline_mode="global",
        family_wise_alpha=0.05,
    ).evaluate_stream(claims, events_map)
    assert any(a.facility_id == "FAC-POISON" for a in global_alerts)

    # Verify explicitly that p0_null absorbed ~25% when a second poisoned facility jumps to 55%
    _emit_cohort("POISJMP", "FAC-POISON-2", warm_p=0.25, post_p=0.55)
    jump_alerts = Plane2DriftEngine(
        detector_mode="e_bh",
        baseline_mode="facility_stratified",
        family_wise_alpha=0.05,
    ).evaluate_stream(claims, events_map)
    assert {a.carrier_scac for a in jump_alerts} == {"POISJMP"}
    assert Decimal("0.2000") <= jump_alerts[0].baseline_rate <= Decimal("0.3500")

