"""Gate 2 Invariant Test Suite (TDD Red -> Green) for EBFA & Dual-Plane FCDG.

Protects all six Non-Functional Requirement (NFR) invariants:
1. Reproducibility (`test_generator_seed_determinism`)
2. Accuracy / Determinism (`test_eia_fsc_formula_exactness`)
3. Auditability & Non-Repudiation (`test_zero_tolerance_unverified_accessorial`)
4. Idempotency (`test_composite_idempotency_dedup`)
5. Temporal Consistency (`test_out_of_order_telematics_compensation`)
6. Explainability & Drift Resilience (`test_plane2_rolling_drift_recall`)
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal

import pytest

from fcdg.anchors import PinnedOpenDataAnchorLoader
from fcdg.generator import SeededFreightStreamGenerator
from fcdg.ledger import AccrualLedger
from fcdg.plane1_matcher import Plane1Matcher
from fcdg.plane2_drift import Plane2DriftEngine
from fcdg.ports import FaultRegimeConfig, SynthesisConfig
from fcdg.schemas import (
    AccountCode,
    CarrierInvoiceClaim,
    ChargeCode,
    EvidenceEventType,
    FaultClass,
    JournalLeg,
    LedgerEntry,
    LedgerEntryType,
    LineItem,
    MatchStatus,
    PhysicalEvidenceEvent,
    RateContractSnapshot,
    ShadowInvoice,
)
from fcdg.shadow_builder import (
    ShadowInvoiceBuilder,
    compute_verified_detention,
    compute_verified_detention_by_facility,
)

RAW_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"

EXPECTED_STREAM_FILES: tuple[str, ...] = (
    "contracts.jsonl",
    "evidence_events.jsonl",
    "shadow_invoices.jsonl",
    "carrier_claims.jsonl",
    "ground_truth_labels.jsonl",
)


def _sha256_bytes(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_payload_hash(tag: str) -> str:
    return hashlib.sha256(tag.encode("utf-8")).hexdigest()


def _sample_contract(
    eia_diesel_price: Decimal = Decimal("3.750"),
    contracted_miles: int = 743,
) -> RateContractSnapshot:
    return RateContractSnapshot(
        contract_id="CTR-2025-0001",
        carrier_scac="TRNS",
        carrier_dot="198",
        origin_zone="484",
        dest_zone="373",
        contracted_miles=contracted_miles,
        base_rate_per_mile=Decimal("2.45"),
        eia_padd_region="PADD_3",
        eia_index_week=date(2025, 1, 20),
        eia_diesel_price=eia_diesel_price,
        fsc_peg_price=Decimal("1.25"),
        fsc_mpg_divisor=Decimal("6.0"),
        free_detention_minutes=120,
        detention_rate_per_hour=Decimal("75.00"),
    )


def _clean_shipment_events(
    shipment_id: str,
    facility_id: str,
    carrier_scac: str,
    dock_in: datetime,
    dwell_minutes: int,
    ingested_lag_minutes: int = 2,
) -> list[PhysicalEvidenceEvent]:
    dock_out = dock_in + timedelta(minutes=dwell_minutes)
    specs: list[
        tuple[EvidenceEventType, datetime, datetime, Literal["TMS", "WMS", "ELD", "EDI_214"]]
    ] = [
        (
            EvidenceEventType.TENDER_ACCEPTED,
            dock_in - timedelta(hours=24),
            dock_in - timedelta(hours=24),
            "TMS",
        ),
        (
            EvidenceEventType.GEOFENCE_IN,
            dock_in - timedelta(minutes=15),
            dock_in - timedelta(minutes=14),
            "ELD",
        ),
        (
            EvidenceEventType.DOCK_IN,
            dock_in,
            dock_in + timedelta(minutes=1),
            "WMS",
        ),
        (
            EvidenceEventType.DOCK_OUT,
            dock_out,
            dock_out + timedelta(minutes=ingested_lag_minutes),
            "WMS",
        ),
        (
            EvidenceEventType.GEOFENCE_OUT,
            dock_out + timedelta(minutes=10),
            dock_out + timedelta(minutes=11),
            "ELD",
        ),
        (
            EvidenceEventType.POD_SIGNED,
            dock_out + timedelta(minutes=15),
            dock_out + timedelta(minutes=16),
            "EDI_214",
        ),
    ]
    events: list[PhysicalEvidenceEvent] = []
    for idx, (ev_type, ev_ts, ing_ts, src) in enumerate(specs, start=1):
        ev_id = f"EV-{shipment_id}-{idx:02d}"
        events.append(
            PhysicalEvidenceEvent(
                event_id=ev_id,
                shipment_id=shipment_id,
                facility_id=facility_id,
                carrier_scac=carrier_scac,
                event_type=ev_type,
                event_timestamp_utc=ev_ts,
                ingested_timestamp_utc=ing_ts,
                source_system=src,
                payload_hash=_make_payload_hash(f"{ev_id}:{ev_ts.isoformat()}"),
            )
        )
    return events


def test_generator_seed_determinism(tmp_path: Path) -> None:
    """NFR 1 (Reproducibility): Two runs with seed=42 emit byte-identical SHA-256 outputs."""
    run1_dir = tmp_path / "run_1"
    run2_dir = tmp_path / "run_2"

    loader = PinnedOpenDataAnchorLoader(RAW_DATA_DIR)
    generator = SeededFreightStreamGenerator(loader)

    cfg1 = SynthesisConfig(
        seed=42,
        num_carriers=20,
        num_lanes=15,
        num_shipments=500,
        start_date="2025-01-01",
        duration_days=90,
        fault_regime=FaultRegimeConfig(),
        output_dir=run1_dir,
    )
    cfg2 = cfg1.model_copy(update={"output_dir": run2_dir})

    out1 = generator.generate(cfg1)
    out2 = generator.generate(cfg2)

    assert (out1 / "manifest.json").exists()
    assert (out2 / "manifest.json").exists()

    m1 = json.loads((out1 / "manifest.json").read_text(encoding="utf-8"))
    m2 = json.loads((out2 / "manifest.json").read_text(encoding="utf-8"))
    assert m1["seed"] == 42
    assert m1["open_data_hashes"] == m2["open_data_hashes"]
    assert m1["output_file_hashes"] == m2["output_file_hashes"]

    for fname in EXPECTED_STREAM_FILES:
        p1 = out1 / fname
        p2 = out2 / fname
        assert p1.exists() and p2.exists(), f"Missing output stream {fname}"
        h1 = _sha256_bytes(p1)
        h2 = _sha256_bytes(p2)
        assert h1 == h2, f"Non-deterministic output detected in {fname}"
        assert m1["output_file_hashes"][fname] == h1


def test_eia_fsc_formula_exactness() -> None:
    """NFR 2 (Accuracy/Determinism): Exact Decimal cent FSC match; catches Class A stale EIA."""
    contract = _sample_contract(eia_diesel_price=Decimal("3.750"), contracted_miles=743)
    # Exact formula: (3.750 - 1.25) / 6.0 * 743 = 2.50 / 6 * 743 = 309.583333... -> $309.58
    expected_fsc = Decimal("309.58")
    expected_lnh = Decimal("1820.35")  # 2.45 * 743 = 1820.35
    assert contract.expected_fsc_usd() == expected_fsc
    assert contract.expected_linehaul_usd() == expected_lnh

    events = _clean_shipment_events(
        shipment_id="SHP-FSC-01",
        facility_id="FAC-373-01",
        carrier_scac="TRNS",
        dock_in=datetime(2025, 1, 22, 14, 0, tzinfo=UTC),
        dwell_minutes=60,
    )
    builder = ShadowInvoiceBuilder()
    shadow = builder.build(contract=contract, events=events, fiscal_period="2025-01")

    fsc_items = [li for li in shadow.line_items if li.charge_code == ChargeCode.FUEL_SURCHARGE]
    assert len(fsc_items) == 1
    assert fsc_items[0].amount_usd == expected_fsc
    assert shadow.total_expected_usd == expected_lnh + expected_fsc

    matcher = Plane1Matcher()
    # 1. Fresh exact-cent EIA claim MUST auto-approve with zero dispute
    exact_claim = CarrierInvoiceClaim(
        invoice_number="INV-EXACT-01",
        shipment_id="SHP-FSC-01",
        carrier_scac="TRNS",
        bol_number="BOL-FSC-EXACT",
        submitted_at_utc=datetime(2025, 1, 25, 9, 0, tzinfo=UTC),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=expected_lnh),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=expected_fsc),
        ],
    )
    ok_decision = matcher.match(claim=exact_claim, shadow=shadow, contract=contract, events=events)
    assert ok_decision.status == MatchStatus.AUTO_APPROVED
    assert ok_decision.disputed_amount_usd == Decimal("0.00")
    assert ok_decision.detected_fault_classes == []

    # 2. Stale EIA week diesel ($3.950 -> $334.35, +$24.77 drift) MUST be caught as Class A
    stale_fsc = Decimal("334.35")
    stale_claim = CarrierInvoiceClaim(
        invoice_number="INV-STALE-01",
        shipment_id="SHP-FSC-01",
        carrier_scac="TRNS",
        bol_number="BOL-FSC-STALE",
        submitted_at_utc=datetime(2025, 1, 25, 10, 0, tzinfo=UTC),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=expected_lnh),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=stale_fsc),
        ],
    )
    decision = matcher.match(claim=stale_claim, shadow=shadow, contract=contract, events=events)
    assert decision.status in {MatchStatus.SHORT_PAY_PENDING, MatchStatus.DISPUTE_HOLD}
    assert FaultClass.CLASS_A_STALE_FSC in decision.detected_fault_classes
    assert decision.disputed_amount_usd == stale_fsc - expected_fsc
    assert decision.approved_amount_usd == expected_lnh + expected_fsc


def test_zero_tolerance_unverified_accessorial() -> None:
    """NFR 3 (Auditability): Unverified DET/LMP routes deterministically to SHORT_PAY_PENDING."""
    contract = _sample_contract()
    # Physical dock dwell is only 75 minutes (< 120 free_detention_minutes -> $0 detention owed)
    events = _clean_shipment_events(
        shipment_id="SHP-ACC-01",
        facility_id="FAC-373-01",
        carrier_scac="TRNS",
        dock_in=datetime(2025, 1, 22, 10, 0, tzinfo=UTC),
        dwell_minutes=75,
    )
    builder = ShadowInvoiceBuilder()
    shadow = builder.build(contract=contract, events=events, fiscal_period="2025-01")
    assert all(li.charge_code != ChargeCode.DETENTION for li in shadow.line_items)

    matcher = Plane1Matcher()
    # Class B claim: unverified DET ($150.00) + unverified LMP ($125.00) with no evidence IDs
    claim = CarrierInvoiceClaim(
        invoice_number="INV-UNVER-01",
        shipment_id="SHP-ACC-01",
        carrier_scac="TRNS",
        bol_number="BOL-ACC-01",
        submitted_at_utc=datetime(2025, 1, 24, 9, 0, tzinfo=UTC),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=contract.expected_linehaul_usd()),
            LineItem(
                charge_code=ChargeCode.FUEL_SURCHARGE,
                amount_usd=contract.expected_fsc_usd(),
            ),
            LineItem(charge_code=ChargeCode.DETENTION, amount_usd=Decimal("150.00")),
            LineItem(charge_code=ChargeCode.LUMPER, amount_usd=Decimal("125.00")),
        ],
    )
    decision = matcher.match(claim=claim, shadow=shadow, contract=contract, events=events)
    assert decision.status == MatchStatus.SHORT_PAY_PENDING
    assert FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL in decision.detected_fault_classes
    assert decision.disputed_amount_usd == Decimal("275.00")
    assert decision.approved_amount_usd == shadow.total_expected_usd

    # Even if carrier attaches real DOCK_IN/DOCK_OUT event IDs where dwell (75m) <= free (120m),
    # zero-tolerance physical verification MUST still route DET to SHORT_PAY_PENDING!
    dock_ids = [
        e.event_id
        for e in events
        if e.event_type in {EvidenceEventType.DOCK_IN, EvidenceEventType.DOCK_OUT}
    ]
    spoofed_claim = CarrierInvoiceClaim(
        invoice_number="INV-UNVER-02",
        shipment_id="SHP-ACC-01",
        carrier_scac="TRNS",
        bol_number="BOL-ACC-02",
        submitted_at_utc=datetime(2025, 1, 24, 10, 0, tzinfo=UTC),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=contract.expected_linehaul_usd()),
            LineItem(
                charge_code=ChargeCode.FUEL_SURCHARGE,
                amount_usd=contract.expected_fsc_usd(),
            ),
            LineItem(
                charge_code=ChargeCode.DETENTION,
                amount_usd=Decimal("150.00"),
                evidence_event_ids=dock_ids,
            ),
        ],
    )
    spoof_dec = matcher.match(claim=spoofed_claim, shadow=shadow, contract=contract, events=events)
    assert spoof_dec.status == MatchStatus.SHORT_PAY_PENDING
    assert FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL in spoof_dec.detected_fault_classes
    assert spoof_dec.disputed_amount_usd == Decimal("150.00")


def test_composite_idempotency_dedup() -> None:
    """NFR 4 (Idempotency): Duplicate claim with different invoice_number yields zero double-pay."""
    contract = _sample_contract()
    events = _clean_shipment_events(
        shipment_id="SHP-DUP-01",
        facility_id="FAC-373-01",
        carrier_scac="TRNS",
        dock_in=datetime(2025, 1, 23, 8, 0, tzinfo=UTC),
        dwell_minutes=50,
    )
    shadow = ShadowInvoiceBuilder().build(contract=contract, events=events, fiscal_period="2025-01")
    base_items = [
        LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=contract.expected_linehaul_usd()),
        LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=contract.expected_fsc_usd()),
    ]
    claim_edi = CarrierInvoiceClaim(
        invoice_number="INV-EDI-1001",
        shipment_id="SHP-DUP-01",
        carrier_scac="TRNS",
        bol_number="BOL-DUP-01",
        submitted_at_utc=datetime(2025, 1, 25, 12, 0, tzinfo=UTC),
        line_items=base_items,
    )
    claim_pdf_dup = CarrierInvoiceClaim(
        invoice_number="INV-PDF-1001-RESEND",
        shipment_id="SHP-DUP-01",
        carrier_scac="TRNS",
        bol_number="BOL-DUP-01",
        submitted_at_utc=datetime(2025, 1, 27, 15, 0, tzinfo=UTC),
        line_items=list(reversed(base_items)),
    )
    assert claim_edi.invoice_number != claim_pdf_dup.invoice_number
    assert claim_edi.idempotency_key == claim_pdf_dup.idempotency_key

    matcher = Plane1Matcher()
    d1 = matcher.match(claim=claim_edi, shadow=shadow, contract=contract, events=events)
    d2 = matcher.match(claim=claim_pdf_dup, shadow=shadow, contract=contract, events=events)

    assert d1.status == MatchStatus.AUTO_APPROVED
    assert d1.approved_amount_usd == shadow.total_expected_usd
    assert d2.status == MatchStatus.DUPLICATE_REJECTED
    assert FaultClass.CLASS_D_DUPLICATE_CLAIM in d2.detected_fault_classes
    assert d2.approved_amount_usd == Decimal("0.00")
    assert d2.disputed_amount_usd == claim_pdf_dup.total_claimed_usd()


def test_out_of_order_telematics_compensation() -> None:
    """NFR 5 (Temporal Consistency): Late DOCK_OUT posts open-period adjustment; closed intact."""
    contract = _sample_contract()
    dock_in_ts = datetime(2025, 1, 31, 18, 0, tzinfo=UTC)
    # Before month-end close, DOCK_OUT has not arrived yet -> shadow has only LNH + FSC
    initial_events = [
        ev
        for ev in _clean_shipment_events(
            shipment_id="SHP-OOO-01",
            facility_id="FAC-373-01",
            carrier_scac="TRNS",
            dock_in=dock_in_ts,
            dwell_minutes=240,  # 240 min dwell -> 120 billable min -> 2.0h * $75 = $150.00
        )
        if ev.event_type != EvidenceEventType.DOCK_OUT
    ]
    builder = ShadowInvoiceBuilder()
    closed_shadow: ShadowInvoice = builder.build(
        contract=contract,
        events=initial_events,
        fiscal_period="2025-01",
    )
    closed_snapshot_hash = hashlib.sha256(
        closed_shadow.model_dump_json().encode("utf-8")
    ).hexdigest()

    ledger = AccrualLedger()
    ledger.register_shadow_invoice(closed_shadow)
    ledger.close_period("2025-01")

    # Late DOCK_OUT physically occurred in 2025-01 (4 hours after DOCK_IN) but arrived in 2025-02
    late_dock_out = PhysicalEvidenceEvent(
        event_id="EV-SHP-OOO-01-LATE-DOCK-OUT",
        shipment_id="SHP-OOO-01",
        facility_id="FAC-373-01",
        carrier_scac="TRNS",
        event_type=EvidenceEventType.DOCK_OUT,
        event_timestamp_utc=dock_in_ts + timedelta(minutes=240),
        ingested_timestamp_utc=datetime(2025, 2, 3, 9, 15, tzinfo=UTC),
        source_system="WMS",
        payload_hash=_make_payload_hash("late-dock-out-SHP-OOO-01"),
    )

    comp_entry = ledger.record_late_evidence(
        event=late_dock_out,
        closed_shadow=closed_shadow,
        contract=contract,
        open_fiscal_period="2025-02",
        prior_events=initial_events,
    )

    # Closed ShadowInvoice MUST remain byte-identical (never mutated!)
    post_hash = hashlib.sha256(closed_shadow.model_dump_json().encode("utf-8")).hexdigest()
    assert post_hash == closed_snapshot_hash

    assert comp_entry is not None
    assert comp_entry.entry_type == LedgerEntryType.OPEN_PERIOD_COMPENSATION
    assert comp_entry.fiscal_period == "2025-02"
    assert comp_entry.reference_id == late_dock_out.event_id
    assert comp_entry.amount_delta_usd == Decimal("150.00")

    # Verify ledger preserves original closed-period accrual + open-period compensation cleanly
    all_entries = ledger.entries()
    jan_entries = [e for e in all_entries if e.fiscal_period == "2025-01"]
    feb_entries = [e for e in all_entries if e.fiscal_period == "2025-02"]
    assert len(jan_entries) == 1
    assert jan_entries[0].amount_delta_usd == closed_shadow.total_expected_usd
    assert len(feb_entries) == 1
    assert feb_entries[0].amount_delta_usd == Decimal("150.00")
    assert sum((e.amount_delta_usd for e in all_entries), Decimal("0.00")) == (
        closed_shadow.total_expected_usd + Decimal("150.00")
    )


def test_plane2_rolling_drift_recall() -> None:
    """NFR 6 (Explainability & Drift Resilience): Detects Class C 4%->16% creep over 60 days."""
    base_time = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
    claims: list[CarrierInvoiceClaim] = []
    events_by_shipment: dict[str, list[PhysicalEvidenceEvent]] = {}

    # 3 cohorts: 1 drifting cohort (DRFT x FAC-ATL-01: 4% -> 16%+) and 2 stable controls (~4%)
    cohorts = [
        ("DRFT", "FAC-ATL-01", True),
        ("CTRL", "FAC-CHI-02", False),
        ("STBL", "FAC-DAL-03", False),
    ]

    shipment_counter = 0
    for scac, facility, is_drifting in cohorts:
        # 180 shipments per cohort across 60 days (3/day):
        # Days 0..19 (60 shipments): baseline ~4% detention (every 25th shipment -> 2/60 = 3.3%)
        # Days 20..59 (120 shipments): drifting cohort ramps to 18% (22/120), controls stay ~4%
        for day in range(60):
            for slot in range(3):
                shipment_counter += 1
                idx_in_cohort = day * 3 + slot
                shp_id = f"SHP-P2-{shipment_counter:04d}"
                dock_in = base_time + timedelta(days=day, hours=slot * 4)

                if is_drifting and day >= 20:
                    # 18.3% detention frequency during days 20..59 (clearly 4% -> 16%+ creep)
                    has_det = (idx_in_cohort % 5 == 0) or (day >= 45 and slot == 1)
                else:
                    # Stable ~4% baseline (1 in 25 shipments)
                    has_det = (idx_in_cohort % 25) == 12

                dwell = 210 if has_det else 65
                evs = _clean_shipment_events(
                    shipment_id=shp_id,
                    facility_id=facility,
                    carrier_scac=scac,
                    dock_in=dock_in,
                    dwell_minutes=dwell,
                )
                events_by_shipment[shp_id] = evs

                items = [
                    LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=Decimal("1500.00")),
                    LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=Decimal("220.00")),
                ]
                if has_det:
                    det_ev_ids = [
                        e.event_id
                        for e in evs
                        if e.event_type in {EvidenceEventType.DOCK_IN, EvidenceEventType.DOCK_OUT}
                    ]
                    items.append(
                        LineItem(
                            charge_code=ChargeCode.DETENTION,
                            amount_usd=Decimal("112.50"),
                            evidence_event_ids=det_ev_ids,
                        )
                    )

                claims.append(
                    CarrierInvoiceClaim(
                        invoice_number=f"INV-P2-{shipment_counter:04d}",
                        shipment_id=shp_id,
                        carrier_scac=scac,
                        bol_number=f"BOL-P2-{shipment_counter:04d}",
                        submitted_at_utc=dock_in + timedelta(days=1),
                        line_items=items,
                    )
                )

    engine = Plane2DriftEngine(
        window_days=60,
        min_cohort_shipments=20,
        ewma_alpha=0.25,
        z_threshold=2.5,
    )
    alerts = engine.evaluate_stream(
        approved_claims=claims,
        events_by_shipment=events_by_shipment,
    )

    drifting_alerts = [
        a for a in alerts if a.carrier_scac == "DRFT" and a.facility_id == "FAC-ATL-01"
    ]
    false_pos_alerts = [
        a for a in alerts if not (a.carrier_scac == "DRFT" and a.facility_id == "FAC-ATL-01")
    ]

    assert len(drifting_alerts) >= 1, "Plane 2 failed to detect Class C Carrier x Facility drift"
    assert len(false_pos_alerts) == 0, f"Unexpected false-positive drift alerts: {false_pos_alerts}"

    alert = drifting_alerts[0]
    assert alert.charge_code == ChargeCode.DETENTION
    assert alert.n_shipments >= 20
    assert alert.observed_rate > alert.baseline_rate
    assert alert.z_score >= Decimal("2.5")
    assert alert.bonferroni_alpha is not None
    assert alert.exact_binomial_p <= alert.bonferroni_alpha
    assert alert.ewma_value > alert.baseline_rate
    assert alert.estimated_exposure_usd > Decimal("0.00")
    assert "DRFT" in alert.explanation and "FAC-ATL-01" in alert.explanation


def test_json_float_rejection_and_decimal_preservation() -> None:
    """Reject IEEE-754 floats in both Python and JSON deserialization while allowing str/int."""
    with pytest.raises(TypeError, match="forbids float inputs"):
        LineItem.model_validate_json('{"charge_code": "LNH", "amount_usd": 12.5}')

    with pytest.raises(TypeError, match="forbids float inputs"):
        LineItem.model_validate_json('{"charge_code": "LNH", "amount_usd": 12.0}')

    with pytest.raises(TypeError, match="forbids float inputs"):
        LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=12.5)  # type: ignore[arg-type]

    str_item = LineItem.model_validate_json('{"charge_code": "LNH", "amount_usd": "12.50"}')
    int_item = LineItem.model_validate_json('{"charge_code": "LNH", "amount_usd": 12}')
    assert str_item.amount_usd == Decimal("12.50")
    assert int_item.amount_usd == Decimal("12")


def test_shadow_detention_sorting_clamping_and_wiring_guards() -> None:
    """Verify deterministic detention sort/clamp and ShadowInvoiceBuilder wiring guards."""
    contract = _sample_contract()
    t0 = datetime(2025, 1, 22, 10, 0, tzinfo=UTC)
    events = _clean_shipment_events("SHP-DET-SORT", "FAC-373-01", "TRNS", t0, dwell_minutes=240)
    # Add an earlier DOCK_OUT and a later DOCK_IN out of order; earliest DOCK_IN & latest DOCK_OUT
    # should still span 240 min -> $150.00 regardless of input list permutation.
    reversed_events = list(reversed(events))
    amount, ev_ids = compute_verified_detention(contract, reversed_events)
    assert amount == Decimal("150.00")
    assert len(ev_ids) == 2

    # Inverted dock timestamps clamp dwell_minutes to 0 -> $0.00 detention
    inverted = [
        PhysicalEvidenceEvent(
            event_id="EV-INV-1",
            shipment_id="SHP-INV",
            facility_id="FAC-1",
            carrier_scac="TRNS",
            event_type=EvidenceEventType.DOCK_IN,
            event_timestamp_utc=t0 + timedelta(hours=2),
            ingested_timestamp_utc=t0 + timedelta(hours=2),
            source_system="WMS",
            payload_hash=_make_payload_hash("inv-1"),
        ),
        PhysicalEvidenceEvent(
            event_id="EV-INV-2",
            shipment_id="SHP-INV",
            facility_id="FAC-1",
            carrier_scac="TRNS",
            event_type=EvidenceEventType.DOCK_OUT,
            event_timestamp_utc=t0,
            ingested_timestamp_utc=t0 + timedelta(hours=2),
            source_system="WMS",
            payload_hash=_make_payload_hash("inv-2"),
        ),
    ]
    inv_amt, inv_ids = compute_verified_detention(contract, inverted)
    assert inv_amt == Decimal("0.00")
    assert inv_ids == []

    # Mixed shipment_ids and mismatched carrier_scac fail cleanly
    other_ship = events[0].model_copy(update={"shipment_id": "SHP-OTHER"})
    with pytest.raises(ValueError, match="multiple shipment_ids"):
        ShadowInvoiceBuilder().build(contract, [*events, other_ship], fiscal_period="2025-01")

    wrong_scac = events[0].model_copy(update={"carrier_scac": "OTHR"})
    with pytest.raises(ValueError, match="carrier_scac"):
        ShadowInvoiceBuilder().build(contract, [wrong_scac, *events[1:]], fiscal_period="2025-01")


def test_ledger_multi_late_events_and_guards() -> None:
    """Verify multi-late-event accumulation without double-counting and strict period guards."""
    contract = _sample_contract()
    dock_in_ts = datetime(2025, 1, 31, 18, 0, tzinfo=UTC)
    full_events = _clean_shipment_events(
        shipment_id="SHP-LATE-MULTI",
        facility_id="FAC-373-01",
        carrier_scac="TRNS",
        dock_in=dock_in_ts,
        dwell_minutes=240,
    )
    prior_events = [
        ev
        for ev in full_events
        if ev.event_type
        not in {
            EvidenceEventType.DOCK_IN,
            EvidenceEventType.DOCK_OUT,
            EvidenceEventType.GEOFENCE_OUT,
        }
    ]
    late_dock_in = next(
        ev for ev in full_events if ev.event_type == EvidenceEventType.DOCK_IN
    ).model_copy(update={"ingested_timestamp_utc": datetime(2025, 2, 2, 9, 0, tzinfo=UTC)})
    late_dock_out = next(
        ev for ev in full_events if ev.event_type == EvidenceEventType.DOCK_OUT
    ).model_copy(update={"ingested_timestamp_utc": datetime(2025, 2, 2, 10, 0, tzinfo=UTC)})
    late_geo_out = next(
        ev for ev in full_events if ev.event_type == EvidenceEventType.GEOFENCE_OUT
    ).model_copy(update={"ingested_timestamp_utc": datetime(2025, 2, 3, 10, 0, tzinfo=UTC)})

    builder = ShadowInvoiceBuilder()
    closed_shadow = builder.build(contract=contract, events=prior_events, fiscal_period="2025-01")
    ledger = AccrualLedger()
    ledger.register_shadow_invoice(closed_shadow)

    # Duplicate register_shadow_invoice in open period is rejected
    with pytest.raises(ValueError, match="already registered"):
        ledger.register_shadow_invoice(closed_shadow)

    ledger.close_period("2025-01")
    assert ledger.closed_period_mutations == 0

    # Backwards or equal open_fiscal_period is rejected
    with pytest.raises(ValueError, match="strictly after closed period"):
        ledger.record_late_evidence(
            event=late_dock_in,
            closed_shadow=closed_shadow,
            contract=contract,
            open_fiscal_period="2024-12",
            prior_events=prior_events,
        )
    with pytest.raises(ValueError, match="already closed"):
        ledger.record_late_evidence(
            event=late_dock_in,
            closed_shadow=closed_shadow,
            contract=contract,
            open_fiscal_period="2025-01",
            prior_events=prior_events,
        )

    # 1. Late DOCK_IN arrives first -> $0 delta yet, but MUST be retained in ledger state
    e1 = ledger.record_late_evidence(
        event=late_dock_in,
        closed_shadow=closed_shadow,
        contract=contract,
        open_fiscal_period="2025-02",
        prior_events=prior_events,
    )
    assert e1 is None

    # 2. Late DOCK_OUT arrives second -> accumulates with retained DOCK_IN for $150.00
    e2 = ledger.record_late_evidence(
        event=late_dock_out,
        closed_shadow=closed_shadow,
        contract=contract,
        open_fiscal_period="2025-02",
        prior_events=prior_events,
    )
    assert e2 is not None
    assert e2.amount_delta_usd == Decimal("150.00")

    # 3. Late GEOFENCE_OUT arrives third (or duplicate DOCK_OUT) -> ZERO double-counting
    e3 = ledger.record_late_evidence(
        event=late_geo_out,
        closed_shadow=closed_shadow,
        contract=contract,
        open_fiscal_period="2025-02",
        prior_events=prior_events,
    )
    e4 = ledger.record_late_evidence(
        event=late_dock_out,
        closed_shadow=closed_shadow,
        contract=contract,
        open_fiscal_period="2025-02",
        prior_events=prior_events,
    )
    assert e3 is None
    assert e4 is None
    assert ledger.period_total("2025-01") == closed_shadow.total_expected_usd
    assert ledger.period_total("2025-02") == Decimal("150.00")

    # Tampering a closed ShadowInvoice list in-place is caught by closed_period_mutations
    closed_shadow.line_items.append(
        LineItem(charge_code=ChargeCode.LUMPER, amount_usd=Decimal("50.00"))
    )
    assert ledger.closed_period_mutations == 1


def test_plane1_missing_pod_hold_and_wiring_checks() -> None:
    """Missing POD_SIGNED holds LINEHAUL; mismatched wiring raises ValueError."""
    contract = _sample_contract()
    t0 = datetime(2025, 1, 22, 10, 0, tzinfo=UTC)
    events = _clean_shipment_events("SHP-NOPOD-01", "FAC-373-01", "TRNS", t0, dwell_minutes=60)
    events_no_pod = [ev for ev in events if ev.event_type != EvidenceEventType.POD_SIGNED]
    shadow = ShadowInvoiceBuilder().build(contract, events_no_pod, fiscal_period="2025-01")
    matcher = Plane1Matcher()

    claim = CarrierInvoiceClaim(
        invoice_number="INV-NOPOD-01",
        shipment_id="SHP-NOPOD-01",
        carrier_scac="TRNS",
        bol_number="BOL-NOPOD-01",
        submitted_at_utc=t0 + timedelta(days=2),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=contract.expected_linehaul_usd()),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=contract.expected_fsc_usd()),
        ],
    )
    dec = matcher.match(claim=claim, shadow=shadow, contract=contract, events=events_no_pod)
    assert dec.status == MatchStatus.DISPUTE_HOLD
    assert "LNH_MISSING_POD_EVIDENCE" in dec.reason_codes
    assert dec.approved_amount_usd == contract.expected_fsc_usd()
    assert dec.disputed_amount_usd == contract.expected_linehaul_usd()

    # Mismatched wiring guards
    with pytest.raises(ValueError, match="shadow shipment_id"):
        matcher.match(
            claim=claim.model_copy(update={"shipment_id": "SHP-WRONG"}),
            shadow=shadow,
            contract=contract,
            events=events_no_pod,
        )
    with pytest.raises(ValueError, match="contract carrier_scac"):
        matcher.match(
            claim=claim.model_copy(update={"carrier_scac": "OTHR"}),
            shadow=shadow,
            contract=contract,
            events=events_no_pod,
        )
    with pytest.raises(ValueError, match="do not match claim shipment_id"):
        matcher.match(
            claim=claim,
            shadow=shadow,
            contract=contract,
            events=[events_no_pod[0].model_copy(update={"shipment_id": "SHP-WRONG"})],
        )


def test_plane1_split_claim_intra_duplicate_corrected_rebill_and_distinct_det() -> None:
    """Protect split-claim double-pay, intra-claim dup, corrected rebill & multi-DET."""
    contract = _sample_contract()
    t0 = datetime(2025, 1, 22, 10, 0, tzinfo=UTC)
    events = _clean_shipment_events("SHP-GUARD-01", "FAC-373-01", "TRNS", t0, dwell_minutes=240)
    dock_ids = [
        ev.event_id
        for ev in events
        if ev.event_type in {EvidenceEventType.DOCK_IN, EvidenceEventType.DOCK_OUT}
    ]
    shadow = ShadowInvoiceBuilder().build(contract, events, fiscal_period="2025-01")
    matcher = Plane1Matcher()

    # 1. Split-claim protection: [LNH, FSC] settled, then [LNH, FSC, DET] blocks LNH+FSC double-pay
    c_base = CarrierInvoiceClaim(
        invoice_number="INV-SPLIT-1",
        shipment_id="SHP-GUARD-01",
        carrier_scac="TRNS",
        bol_number="BOL-SPLIT-1",
        submitted_at_utc=t0 + timedelta(days=2),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=contract.expected_linehaul_usd()),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=contract.expected_fsc_usd()),
        ],
    )
    d_base = matcher.match(c_base, shadow, contract, events)
    assert d_base.status == MatchStatus.AUTO_APPROVED

    c_superset = CarrierInvoiceClaim(
        invoice_number="INV-SPLIT-2",
        shipment_id="SHP-GUARD-01",
        carrier_scac="TRNS",
        bol_number="BOL-SPLIT-1",
        submitted_at_utc=t0 + timedelta(days=3),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=contract.expected_linehaul_usd()),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=contract.expected_fsc_usd()),
            LineItem(
                charge_code=ChargeCode.DETENTION,
                amount_usd=Decimal("150.00"),
                evidence_event_ids=dock_ids,
            ),
        ],
    )
    d_superset = matcher.match(c_superset, shadow, contract, events)
    assert d_superset.status == MatchStatus.SHORT_PAY_PENDING
    assert FaultClass.CLASS_D_DUPLICATE_CLAIM in d_superset.detected_fault_classes
    assert d_superset.approved_amount_usd == Decimal("150.00")
    assert d_superset.disputed_amount_usd == (
        contract.expected_linehaul_usd() + contract.expected_fsc_usd()
    )

    # Subset or already-settled DET re-submission is fully rejected
    c_subset = CarrierInvoiceClaim(
        invoice_number="INV-SPLIT-3",
        shipment_id="SHP-GUARD-01",
        carrier_scac="TRNS",
        bol_number="BOL-SPLIT-1",
        submitted_at_utc=t0 + timedelta(days=4),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=contract.expected_linehaul_usd())
        ],
    )
    d_subset = matcher.match(c_subset, shadow, contract, events)
    assert d_subset.status == MatchStatus.DUPLICATE_REJECTED
    assert d_subset.approved_amount_usd == Decimal("0.00")

    # 2. Intra-claim duplicate LINEHAUL is blocked as CLASS_D_DUPLICATE_CLAIM
    c_intra = CarrierInvoiceClaim(
        invoice_number="INV-INTRA-1",
        shipment_id="SHP-GUARD-01",
        carrier_scac="TRNS",
        bol_number="BOL-INTRA-1",
        submitted_at_utc=t0 + timedelta(days=2),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=contract.expected_linehaul_usd()),
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=contract.expected_linehaul_usd()),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=contract.expected_fsc_usd()),
        ],
    )
    d_intra = matcher.match(c_intra, shadow, contract, events)
    assert d_intra.status == MatchStatus.SHORT_PAY_PENDING
    assert FaultClass.CLASS_D_DUPLICATE_CLAIM in d_intra.detected_fault_classes
    assert d_intra.approved_amount_usd == (
        contract.expected_linehaul_usd() + contract.expected_fsc_usd()
    )
    assert d_intra.disputed_amount_usd == contract.expected_linehaul_usd()

    # 3. Corrected rebill after hold succeeds while identical resend is DUPLICATE_REJECTED
    c_held = CarrierInvoiceClaim(
        invoice_number="INV-REBILL-1",
        shipment_id="SHP-GUARD-01",
        carrier_scac="TRNS",
        bol_number="BOL-REBILL-1",
        submitted_at_utc=t0 + timedelta(days=2),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=contract.expected_linehaul_usd()),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=contract.expected_fsc_usd()),
            LineItem(charge_code=ChargeCode.DETENTION, amount_usd=Decimal("150.00")),
        ],
    )
    d_held = matcher.match(c_held, shadow, contract, events)
    assert d_held.status == MatchStatus.SHORT_PAY_PENDING

    c_identical_resend = c_held.model_copy(update={"invoice_number": "INV-REBILL-1-RESEND"})
    d_resend = matcher.match(c_identical_resend, shadow, contract, events)
    assert d_resend.status == MatchStatus.DUPLICATE_REJECTED

    c_corrected = CarrierInvoiceClaim(
        invoice_number="INV-REBILL-1-CORR",
        shipment_id="SHP-GUARD-01",
        carrier_scac="TRNS",
        bol_number="BOL-REBILL-1",
        submitted_at_utc=t0 + timedelta(days=3),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=contract.expected_linehaul_usd()),
            LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=contract.expected_fsc_usd()),
            LineItem(
                charge_code=ChargeCode.DETENTION,
                amount_usd=Decimal("150.00"),
                evidence_event_ids=dock_ids,
            ),
        ],
    )
    assert c_corrected.idempotency_key == c_held.idempotency_key
    d_corrected = matcher.match(c_corrected, shadow, contract, events)
    assert d_corrected.status == MatchStatus.AUTO_APPROVED
    assert d_corrected.disputed_amount_usd == Decimal("0.00")
    # M-2 cumulative voucher conservation: short-pay + corrected rebill NEVER double-pays LNH+FSC!
    assert d_corrected.prior_vouchered_credit_usd == d_held.approved_amount_usd
    assert d_corrected.approved_amount_usd == Decimal("150.00")
    assert d_held.approved_amount_usd + d_corrected.approved_amount_usd == (
        contract.expected_linehaul_usd() + contract.expected_fsc_usd() + Decimal("150.00")
    )

    # Modified rebill AFTER settlement on the same key must now be rejected as duplicate
    c_post_settle_mod = CarrierInvoiceClaim(
        invoice_number="INV-REBILL-1-MOD",
        shipment_id="SHP-GUARD-01",
        carrier_scac="TRNS",
        bol_number="BOL-REBILL-1",
        submitted_at_utc=t0 + timedelta(days=4),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=contract.expected_linehaul_usd()),
            LineItem(
                charge_code=ChargeCode.FUEL_SURCHARGE,
                amount_usd=contract.expected_fsc_usd() + Decimal("10.00"),
            ),
            LineItem(
                charge_code=ChargeCode.DETENTION,
                amount_usd=Decimal("150.00"),
                evidence_event_ids=dock_ids,
            ),
        ],
    )
    d_post_mod = matcher.match(c_post_settle_mod, shadow, contract, events)
    assert d_post_mod.status == MatchStatus.DUPLICATE_REJECTED

    # 4. Two distinct lawful DET supplementals sharing SCAC/BOL/SHP/DET do NOT collide
    events_stop2 = _clean_shipment_events(
        "SHP-GUARD-01", "FAC-373-02", "TRNS", t0 + timedelta(days=2), dwell_minutes=180
    )
    stop2_dock_ids = [
        ev.event_id.replace("SHP-GUARD-01", "SHP-GUARD-01-S2")
        for ev in events_stop2
        if ev.event_type in {EvidenceEventType.DOCK_IN, EvidenceEventType.DOCK_OUT}
    ]
    events_stop2_unique = [
        ev.model_copy(
            update={
                "event_id": ev.event_id.replace("SHP-GUARD-01", "SHP-GUARD-01-S2"),
            }
        )
        for ev in events_stop2
    ]
    supp_1 = CarrierInvoiceClaim(
        invoice_number="INV-SUPP-DET-A",
        shipment_id="SHP-GUARD-01",
        carrier_scac="TRNS",
        bol_number="BOL-MULTI-DET",
        submitted_at_utc=t0 + timedelta(days=3),
        line_items=[
            LineItem(
                charge_code=ChargeCode.DETENTION,
                amount_usd=Decimal("150.00"),
                evidence_event_ids=dock_ids,
            )
        ],
    )
    supp_2 = CarrierInvoiceClaim(
        invoice_number="INV-SUPP-DET-B",
        shipment_id="SHP-GUARD-01",
        carrier_scac="TRNS",
        bol_number="BOL-MULTI-DET",
        submitted_at_utc=t0 + timedelta(days=5),
        line_items=[
            LineItem(
                charge_code=ChargeCode.DETENTION,
                amount_usd=Decimal("75.00"),
                evidence_event_ids=stop2_dock_ids,
            )
        ],
    )
    assert supp_1.idempotency_key == supp_2.idempotency_key
    d_supp1 = matcher.match(supp_1, shadow, contract, events)
    d_supp2 = matcher.match(supp_2, shadow, contract, events_stop2_unique)
    assert d_supp1.status == MatchStatus.AUTO_APPROVED
    assert d_supp2.status == MatchStatus.AUTO_APPROVED

    # 5. Out-of-band underbills on LNH/FSC/DET approve claimed amount with zero disputed inflation
    c_under = CarrierInvoiceClaim(
        invoice_number="INV-UNDER-1",
        shipment_id="SHP-GUARD-01",
        carrier_scac="TRNS",
        bol_number="BOL-UNDER-1",
        submitted_at_utc=t0 + timedelta(days=3),
        line_items=[
            LineItem(
                charge_code=ChargeCode.LINEHAUL,
                amount_usd=contract.expected_linehaul_usd() - Decimal("20.00"),
            ),
            LineItem(
                charge_code=ChargeCode.FUEL_SURCHARGE,
                amount_usd=contract.expected_fsc_usd() - Decimal("15.00"),
            ),
            LineItem(
                charge_code=ChargeCode.DETENTION,
                amount_usd=Decimal("100.00"),
                evidence_event_ids=dock_ids,
            ),
        ],
    )
    d_under = matcher.match(c_under, shadow, contract, events)
    assert d_under.status == MatchStatus.DISPUTE_HOLD
    assert d_under.approved_amount_usd == c_under.total_claimed_usd()
    assert d_under.disputed_amount_usd == Decimal("0.00")
    assert FaultClass.CLASS_A_STALE_FSC in d_under.detected_fault_classes
    assert any(r.startswith("LNH_UNDERBILL_OUT_OF_BAND:") for r in d_under.reason_codes)
    assert any(r.startswith("FSC_STALE_EIA_UNDERBILL:") for r in d_under.reason_codes)
    assert any(r.startswith("DET_UNDERBILL_OUT_OF_BAND:") for r in d_under.reason_codes)


def test_double_entry_voucher_subledger_hash_chain_and_multistop_dwell() -> None:
    """Verify M-1 double-entry voucher subledger + hash chain, M-2 subset rebill, & M-3 stops."""
    contract = _sample_contract()
    t0 = datetime(2025, 1, 20, 8, 0, tzinfo=UTC)

    # 1. Unbalanced JournalLeg injection on LedgerEntry is rejected by Pydantic validator
    with pytest.raises(ValueError, match="Unbalanced double-entry LedgerEntry"):
        LedgerEntry(
            entry_id="LED-BAD",
            shipment_id="SHP-1",
            fiscal_period="2025-01",
            entry_type=LedgerEntryType.INITIAL_ACCRUAL,
            amount_delta_usd=Decimal("100.00"),
            reference_id="SHP-1",
            posted_at_utc=t0,
            notes="Unbalanced legs",
            journal_legs=(
                JournalLeg(
                    account=AccountCode.FREIGHT_EXPENSE,
                    side="DEBIT",
                    amount_usd=Decimal("100.00"),
                ),
                JournalLeg(
                    account=AccountCode.ACCRUED_FREIGHT_LIABILITY,
                    side="CREDIT",
                    amount_usd=Decimal("99.99"),
                ),
            ),
        )

    # 2. Negative CAISO wholesale electricity LMP clamps expected FSC cleanly to $0.00
    neg_lmp_ctr = contract.model_copy(
        update={
            "eia_diesel_price": Decimal("-5.23"),
            "fsc_peg_price": Decimal("30.00"),
            "fsc_mpg_divisor": Decimal("750.00"),
        }
    )
    assert neg_lmp_ctr.expected_fsc_usd() == Decimal("0.00")

    # 3. M-3 Multi-stop combined stream: Stop 1 (FAC-ORIGIN, 60m <= 120m free -> $0 DET) then
    #    14h highway transit, then Stop 2 (FAC-DEST, 180m -> 60m billable = $75.00 DET).
    #    Passing combined events MUST group by facility_id (never creating 18h phantom detention!).
    stop1_evs = _clean_shipment_events("SHP-MSTOP", "FAC-ORIGIN", "TRNS", t0, dwell_minutes=60)
    stop2_raw = _clean_shipment_events(
        "SHP-MSTOP", "FAC-DEST", "TRNS", t0 + timedelta(hours=15), dwell_minutes=180
    )
    stop2_evs = [
        ev.model_copy(update={"event_id": ev.event_id.replace("SHP-MSTOP", "SHP-MSTOP-S2")})
        for ev in stop2_raw
        if ev.event_type != EvidenceEventType.TENDER_ACCEPTED
    ]
    combined_evs = [*stop1_evs, *stop2_evs]
    by_fac = compute_verified_detention_by_facility(contract, combined_evs)
    assert "FAC-ORIGIN" not in by_fac
    assert by_fac["FAC-DEST"][0] == Decimal("75.00")
    total_det, _ids = compute_verified_detention(contract, combined_evs)
    assert total_det == Decimal("75.00")

    shadow = ShadowInvoiceBuilder().build(contract, combined_evs, fiscal_period="2025-01")
    det_lines = [li for li in shadow.line_items if li.charge_code == ChargeCode.DETENTION]
    assert len(det_lines) == 1
    assert det_lines[0].amount_usd == Decimal("75.00")
    assert det_lines[0].facility_id == "FAC-DEST"

    # 4. M-1 + M-2 end-to-end subledger conservation:
    #    Initial accrual -> Short-Pay (unlinked DET + paper LMP) -> Subset rebill [LNH, FSC]
    #    blocked -> Corrected DET rebill clears reserve -> Secondary OCR clears paper LMP!
    ledger = AccrualLedger()
    ledger.register_shadow_invoice(shadow, initial_events=combined_evs)
    assert ledger.account_balance(AccountCode.FREIGHT_EXPENSE) == shadow.total_expected_usd
    assert (
        ledger.account_balance(AccountCode.ACCRUED_FREIGHT_LIABILITY)
        == shadow.total_expected_usd
    )

    matcher = Plane1Matcher()
    c_initial = CarrierInvoiceClaim(
        invoice_number="INV-MS-1",
        shipment_id="SHP-MSTOP",
        carrier_scac="TRNS",
        bol_number="BOL-MS-1",
        submitted_at_utc=t0 + timedelta(days=2),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=contract.expected_linehaul_usd()),
            LineItem(
                charge_code=ChargeCode.FUEL_SURCHARGE,
                amount_usd=contract.expected_fsc_usd(),
            ),
            LineItem(charge_code=ChargeCode.DETENTION, amount_usd=Decimal("150.00")),
            LineItem(charge_code=ChargeCode.LUMPER, amount_usd=Decimal("110.00")),
        ],
    )
    d_init = matcher.match(c_initial, shadow, contract, combined_evs)
    assert d_init.status == MatchStatus.SHORT_PAY_PENDING
    base_lnh_fsc = contract.expected_linehaul_usd() + contract.expected_fsc_usd()
    # Unlinked DET (no evidence_event_ids) + unlinked paper LMP are both held in Dispute Reserve:
    assert d_init.approved_amount_usd == base_lnh_fsc
    assert d_init.disputed_amount_usd == Decimal("260.00")
    ledger.record_settlement_decision(d_init, fiscal_period="2025-01")
    assert ledger.account_balance(AccountCode.DISPUTE_HOLD_RESERVE) == Decimal("75.00")

    # Subset rebill [LNH, FSC] after SHORT_PAY_PENDING MUST be rejected as DUPLICATE_REJECTED!
    c_subset_rebill = CarrierInvoiceClaim(
        invoice_number="INV-MS-1-SUBDUP",
        shipment_id="SHP-MSTOP",
        carrier_scac="TRNS",
        bol_number="BOL-MS-1",
        submitted_at_utc=t0 + timedelta(days=3),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=contract.expected_linehaul_usd()),
            LineItem(
                charge_code=ChargeCode.FUEL_SURCHARGE,
                amount_usd=contract.expected_fsc_usd(),
            ),
        ],
    )
    d_sub = matcher.match(c_subset_rebill, shadow, contract, combined_evs)
    assert d_sub.status == MatchStatus.DUPLICATE_REJECTED
    assert d_sub.approved_amount_usd == Decimal("0.00")
    assert FaultClass.CLASS_D_DUPLICATE_CLAIM in d_sub.detected_fault_classes
    assert ledger.record_settlement_decision(d_sub, fiscal_period="2025-01") is None

    # Corrected rebill attaching Stop-2 dock evidence clears ONLY the $75.00 reserve into AP!
    stop2_dock_ids = [
        ev.event_id
        for ev in stop2_evs
        if ev.event_type in {EvidenceEventType.DOCK_IN, EvidenceEventType.DOCK_OUT}
    ]
    c_corr = CarrierInvoiceClaim(
        invoice_number="INV-MS-1-CORR",
        shipment_id="SHP-MSTOP",
        carrier_scac="TRNS",
        bol_number="BOL-MS-1",
        submitted_at_utc=t0 + timedelta(days=3, hours=6),
        line_items=[
            LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=contract.expected_linehaul_usd()),
            LineItem(
                charge_code=ChargeCode.FUEL_SURCHARGE,
                amount_usd=contract.expected_fsc_usd(),
            ),
            LineItem(
                charge_code=ChargeCode.DETENTION,
                amount_usd=Decimal("75.00"),
                evidence_event_ids=stop2_dock_ids,
                facility_id="FAC-DEST",
            ),
        ],
    )
    d_corr = matcher.match(c_corr, shadow, contract, combined_evs)
    assert d_corr.status == MatchStatus.AUTO_APPROVED
    assert d_corr.prior_vouchered_credit_usd == base_lnh_fsc
    assert d_corr.approved_amount_usd == Decimal("75.00")
    ledger.record_settlement_decision(d_corr, fiscal_period="2025-01")
    assert ledger.account_balance(AccountCode.DISPUTE_HOLD_RESERVE) == Decimal("0.00")

    # Secondary OCR clearance of the $110.00 paper Comchek lumper receipt
    clr_entry = ledger.record_secondary_dispute_clearance(
        shipment_id="SHP-MSTOP",
        invoice_number="INV-MS-1",
        cleared_amount_usd=Decimal("110.00"),
        fiscal_period="2025-01",
        posted_at_utc=t0 + timedelta(days=4),
    )
    assert clr_entry is not None
    assert clr_entry.entry_type == LedgerEntryType.DISPUTE_CLEARANCE
    assert ledger.trial_balance_is_zero() is True
    assert ledger.verify_hash_chain() is True
    assert ledger.account_balance(AccountCode.ACCOUNTS_PAYABLE) == (
        base_lnh_fsc + Decimal("75.00") + Decimal("110.00")
    )
    assert ledger.account_balance(AccountCode.FREIGHT_EXPENSE) == (
        base_lnh_fsc + Decimal("75.00") + Decimal("110.00")
    )
    assert ledger.account_balance(AccountCode.ACCRUED_FREIGHT_LIABILITY) == Decimal("0.00")

    #Intra-period open accrual update before closing period 2025-02
    s_open = ShadowInvoiceBuilder().build(
        contract,
        [ev for ev in stop1_evs if ev.event_type != EvidenceEventType.DOCK_OUT],
        fiscal_period="2025-02",
    )
    s_open_shp = s_open.model_copy(update={"shipment_id": "SHP-OPEN-UPD"})
    open_prior = [
        ev.model_copy(update={"shipment_id": "SHP-OPEN-UPD"})
        for ev in stop1_evs
        if ev.event_type != EvidenceEventType.DOCK_OUT
    ]
    ledger.register_shadow_invoice(s_open_shp, initial_events=open_prior)
    late_same_period_out = next(
        ev for ev in stop1_evs if ev.event_type == EvidenceEventType.DOCK_OUT
    ).model_copy(
        update={
            "shipment_id": "SHP-OPEN-UPD",
            "event_timestamp_utc": t0 + timedelta(minutes=240),
            "ingested_timestamp_utc": datetime(2025, 2, 15, 12, 0, tzinfo=UTC),
        }
    )
    upd_entry = ledger.record_late_evidence(
        event=late_same_period_out,
        closed_shadow=s_open_shp,
        contract=contract,
        open_fiscal_period="2025-02",
    )
    assert upd_entry is not None
    assert upd_entry.entry_type == LedgerEntryType.OPEN_PERIOD_ACCRUAL_UPDATE
    assert upd_entry.amount_delta_usd == Decimal("150.00")
    assert ledger.trial_balance_is_zero() is True
    assert ledger.verify_hash_chain() is True
