"""Track 1 / Step A Tests: Hierarchical Vendor SR e-BH Rollup & Cloud GPU FinOps Pack."""

from __future__ import annotations

import json
import random
import shutil
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from fcdg.baselines import Baseline1Traditional2WayAP, ProposedEbfaFcdgSystem
from fcdg.finops_pack import FINOPS_PROFILE, CloudFinOpsAnchorLoader, CloudFinOpsStreamGenerator
from fcdg.plane2_drift import (
    Plane2DriftEngine,
    apply_e_bh,
    compute_heterogeneous_binomial_e_process_trace,
)
from fcdg.ports import (
    DomainPackAnchorPort,
    FaultRegimeConfig,
    SynthesisConfig,
    SyntheticEventStreamPort,
)
from fcdg.schemas import (
    CarrierInvoiceClaim,
    ChargeCode,
    EvidenceEventType,
    FaultClass,
    GroundTruthLabel,
    LineItem,
    MatchStatus,
    PhysicalEvidenceEvent,
    RateContractSnapshot,
    ShadowInvoice,
)

FINOPS_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "finops"


def _make_events(
    shp_id: str,
    fac_id: str,
    scac: str,
    ts: datetime,
    dwell_min: int,
) -> list[PhysicalEvidenceEvent]:
    dock_out = ts + timedelta(minutes=dwell_min)
    specs: list[tuple[EvidenceEventType, datetime, str]] = [
        (EvidenceEventType.TENDER_ACCEPTED, ts - timedelta(hours=8), "TMS"),
        (EvidenceEventType.GEOFENCE_IN, ts - timedelta(minutes=12), "ELD"),
        (EvidenceEventType.DOCK_IN, ts, "WMS"),
        (EvidenceEventType.DOCK_OUT, dock_out, "WMS"),
        (EvidenceEventType.GEOFENCE_OUT, dock_out + timedelta(minutes=10), "ELD"),
        (EvidenceEventType.POD_SIGNED, dock_out + timedelta(minutes=15), "EDI_214"),
    ]
    return [
        PhysicalEvidenceEvent(
            event_id=f"EV-{shp_id}-{idx}",
            shipment_id=shp_id,
            facility_id=fac_id,
            carrier_scac=scac,
            event_type=ev_t,
            event_timestamp_utc=ev_ts,
            ingested_timestamp_utc=ev_ts + timedelta(minutes=1),
            source_system=src,  # type: ignore[arg-type]
            payload_hash=f"{idx:064d}",
        )
        for idx, (ev_t, ev_ts, src) in enumerate(specs, start=1)
    ]


def test_heterogeneous_e_process_null_validity_and_power() -> None:
    """Facility-normalized SR e-process controls null FPs across mixed p0s & catches drift."""
    rng = random.Random(2026)
    p0_cycle = [0.04, 0.10, 0.22]
    null_scores: dict[tuple[str, str], float] = {}
    for idx in range(40):
        stream = [
            (rng.random() < p0_cycle[j % len(p0_cycle)], p0_cycle[j % len(p0_cycle)])
            for j in range(120)
        ]
        trace = compute_heterogeneous_binomial_e_process_trace(stream)
        null_scores[(f"V{idx:02d}", "VENDOR_ROLLUP")] = trace[-1]

    rej_null, _ = apply_e_bh(null_scores, alpha=0.05)
    assert len(rej_null) == 0

    mixed = dict(null_scores)
    for d_idx in range(3):
        drift_stream = [
            (
                rng.random() < min(0.85, p0_cycle[j % len(p0_cycle)] + 0.18),
                p0_cycle[j % len(p0_cycle)],
            )
            for j in range(120)
        ]
        mixed[(f"DRF{d_idx}", "VENDOR_ROLLUP")] = compute_heterogeneous_binomial_e_process_trace(
            drift_stream
        )[-1]
    rej_mixed, _ = apply_e_bh(mixed, alpha=0.05)
    assert rej_mixed == {(f"DRF{i}", "VENDOR_ROLLUP") for i in range(3)}


def test_hierarchical_vendor_rollup_recovers_sparse_lanes_and_preserves_dense() -> None:
    """Hierarchical KL-routed e-BH recovers sub-min sparse vendor creep while preserving dense."""
    rng = random.Random(99)
    t0 = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
    claims: list[CarrierInvoiceClaim] = []
    events_map: dict[str, list[PhysicalEvidenceEvent]] = {}
    seq = 0

    def _emit_lane(
        scac: str,
        fac: str,
        n_loads: int,
        base_p: float,
        post_p: float,
        span_days: int = 160,
    ) -> None:
        nonlocal seq
        for i in range(n_loads):
            seq += 1
            shp = f"SHP-HR-{seq:05d}"
            day = (i * span_days) / max(1, n_loads)
            ts = t0 + timedelta(days=day)
            p = base_p if day < 35 else post_p
            has_det = rng.random() < p
            evs = _make_events(shp, fac, scac, ts, dwell_min=210 if has_det else 60)
            events_map[shp] = evs
            items = [
                LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=Decimal("1200.00")),
                LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=Decimal("180.00")),
            ]
            if has_det:
                items.append(
                    LineItem(
                        charge_code=ChargeCode.DETENTION,
                        amount_usd=Decimal("112.50"),
                        evidence_event_ids=[evs[2].event_id, evs[3].event_id],
                    )
                )
            claims.append(
                CarrierInvoiceClaim(
                    invoice_number=f"INV-HR-{seq:05d}",
                    shipment_id=shp,
                    carrier_scac=scac,
                    bol_number=f"BOL-HR-{seq:05d}",
                    submitted_at_utc=ts + timedelta(days=2),
                    line_items=items,
                )
            )

    # 1. Sparse control vendors matching ATRI-2024 ~80% Dry-Van (4%) / 20% Reefer (24%) mix
    for v_idx in range(12):
        scac = f"CNTL{v_idx:02d}"
        for f_idx in range(6):
            _emit_lane(scac, f"FAC-DV-{f_idx}", n_loads=14, base_p=0.04, post_p=0.04)

    # 2. Sparse high-reefer clean control vendors sharing 4 reefer facilities (< 20 each!)
    for v_idx in range(3):
        for f_idx in range(4):
            _emit_lane(f"RFCLN{v_idx}", f"FAC-RF-{f_idx}", n_loads=16, base_p=0.24, post_p=0.24)

    # 3. Sparse drifting vendor across 8 sparse lanes (< min_cohort_shipments=20 each!)
    for f_idx in range(4):
        _emit_lane("DRFSP", f"FAC-DV-{f_idx}", n_loads=16, base_p=0.04, post_p=0.28)
    for f_idx in range(4):
        _emit_lane("DRFSP", f"FAC-RF-{f_idx}", n_loads=16, base_p=0.24, post_p=0.45)

    # 4. Dense single-lane drifting cohort (140 loads >= N_min^KL)
    _emit_lane("DRFDN", "FAC-DV-0", n_loads=140, base_p=0.04, post_p=0.26)

    # Flat fine-only engine misses DRFSP completely (0/8 lanes >= 20)!
    flat_alerts = Plane2DriftEngine(
        detector_mode="e_bh",
        baseline_mode="facility_stratified",
        family_wise_alpha=0.10,
        hierarchical_vendor_rollup=False,
    ).evaluate_stream(claims, events_map)
    assert {a.carrier_scac for a in flat_alerts} == {"DRFDN"}

    # Naive global-p0 rollup misflags clean reefer vendors (24% vs ~6.5% global p0)!
    naive_alerts = Plane2DriftEngine(
        detector_mode="e_bh",
        baseline_mode="global",
        family_wise_alpha=0.10,
        hierarchical_vendor_rollup=True,
    ).evaluate_stream(claims, events_map)
    assert any(a.carrier_scac.startswith("RFCLN") for a in naive_alerts)

    # Hierarchical Facility-Normalized MoM-EB e-BH catches both DRFDN & DRFSP, 0 FPs!
    hier_alerts = Plane2DriftEngine(
        detector_mode="e_bh",
        baseline_mode="facility_stratified",
        family_wise_alpha=0.10,
        hierarchical_vendor_rollup=True,
    ).evaluate_stream(claims, events_map)
    by_scac = {a.carrier_scac: a for a in hier_alerts}
    assert set(by_scac.keys()) == {"DRFDN", "DRFSP"}
    assert by_scac["DRFDN"].cohort_scope == "carrier_facility"
    assert by_scac["DRFDN"].facility_id == "FAC-DV-0"
    assert by_scac["DRFSP"].cohort_scope == "vendor_rollup"
    assert by_scac["DRFSP"].facility_id == "VENDOR_ROLLUP"


def test_finops_domain_pack_ports_determinism_and_core_reuse(tmp_path: Path) -> None:
    """Cloud GPU FinOps adapter conforms to generic Ports and runs unmodified core engine."""
    loader = CloudFinOpsAnchorLoader(FINOPS_DATA_DIR)
    gen = CloudFinOpsStreamGenerator(loader)

    assert isinstance(loader, DomainPackAnchorPort)
    assert isinstance(gen, SyntheticEventStreamPort)
    benchmarks = loader.load_empirical_benchmarks()
    assert benchmarks["benchmark_id"] == "cloud-gpu-finops-focus-lbnl-calibration-v1"

    # Verify EIA 2025 wholesale electricity hub prices preserve negative CAISO SP15 curtailment LMP
    rate_idx = loader.load_rate_index()
    assert len(rate_idx) > 500
    assert all(isinstance(v, Decimal) for v in rate_idx.values())
    assert min(rate_idx.values()) == Decimal("-5.23")
    assert max(rate_idx.values()) > Decimal("0")

    # Verify byte-identical seed determinism on FinOps streams
    r1 = tmp_path / "fin_run1"
    r2 = tmp_path / "fin_run2"
    fcfg = FaultRegimeConfig(
        stale_fsc_prob=0.035,
        unverified_acc_prob=0.028,
        duplicate_claim_prob=0.017,
        out_of_order_ev_prob=0.050,
        drift_cohort_size=3,
        drift_slope_per_30d=0.12,
        wms_dock_dropout_prob=0.08,
        telemetry_clock_skew_max_min=12,
        legit_unlinked_lumper_prob=0.015,
        supplemental_det_invoice_prob=0.30,
        heterogeneous_facility_baselines=True,
        balanced_fsc_drift=True,
    )
    gen.generate(
        SynthesisConfig(
            seed=42,
            num_carriers=20,
            num_lanes=10,
            num_shipments=600,
            fault_regime=fcfg,
            output_dir=r1,
        )
    )
    gen.generate(
        SynthesisConfig(
            seed=42,
            num_carriers=20,
            num_lanes=10,
            num_shipments=600,
            fault_regime=fcfg,
            output_dir=r2,
        )
    )
    for fname in (
        "contracts.jsonl",
        "evidence_events.jsonl",
        "shadow_invoices.jsonl",
        "carrier_claims.jsonl",
        "ground_truth_labels.jsonl",
    ):
        assert (r1 / fname).read_bytes() == (r2 / fname).read_bytes()

    # Run unmodified core settlement + drift system over generated FinOps streams
    contracts = {
        c.contract_id.replace("CTR-", "SHP-"): c
        for c in (
            RateContractSnapshot.model_validate_json(line)
            for line in (r1 / "contracts.jsonl").read_text(encoding="utf-8").splitlines()
        )
    }
    events_map: dict[str, list[PhysicalEvidenceEvent]] = {}
    for line in (r1 / "evidence_events.jsonl").read_text(encoding="utf-8").splitlines():
        ev = PhysicalEvidenceEvent.model_validate_json(line)
        events_map.setdefault(ev.shipment_id, []).append(ev)
    claims = [
        CarrierInvoiceClaim.model_validate_json(line)
        for line in (r1 / "carrier_claims.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    labels = [
        GroundTruthLabel.model_validate_json(line)
        for line in (r1 / "ground_truth_labels.jsonl").read_text(encoding="utf-8").splitlines()
    ]

    # Verify FinOps profile suppresses truck paper-lumper receipts (0 lumper items in gt shadows)
    fin_shadows = [
        ShadowInvoice.model_validate_json(line)
        for line in (r1 / "shadow_invoices.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert not any(
        li.charge_code == ChargeCode.LUMPER for sh in fin_shadows for li in sh.line_items
    )

    sut_v2 = ProposedEbfaFcdgSystem(
        allow_geofence_fallback=True,
        geofence_yard_buffer_min=FINOPS_PROFILE.default_yard_buffer_min,
        dwell_clock_tolerance_min=12,
        detector_mode="e_bh",
        baseline_mode="facility_stratified",
        family_wise_alpha=0.10,
    )
    out = sut_v2.evaluate(contracts, events_map, claims)
    assert out.closed_period_mutations == 0
    assert out.ledger_trial_balance_zero is True
    assert out.ledger_hash_chain_valid is True
    assert len(out.decisions) == len(claims)

    dup_gt = {
        lb.invoice_number
        for lb in labels
        if lb.fault_class == FaultClass.CLASS_D_DUPLICATE_CLAIM
    }
    dup_pred = {
        d.invoice_number for d in out.decisions if d.status == MatchStatus.DUPLICATE_REJECTED
    }
    assert dup_pred == dup_gt

    # Verify SHA-256 tamper detection on FinOps provenance manifest
    tampered_dir = tmp_path / "tampered_finops"
    shutil.copytree(FINOPS_DATA_DIR, tampered_dir)
    manifest_p = tampered_dir / "provenance_manifest.json"
    m_obj = json.loads(manifest_p.read_text(encoding="utf-8"))
    m_obj["file_sha256_map"]["gpu_providers.csv"] = "0" * 64
    manifest_p.write_text(json.dumps(m_obj), encoding="utf-8")
    with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
        CloudFinOpsAnchorLoader(tampered_dir)

    # Verify PUE-based fsc_mpg_divisor loading and domain-calibrated Baseline 1 surcharge
    lanes = loader.load_service_units(limit=10, seed=42)
    assert all(
        Decimal("600.00") <= Decimal(str(ln["fsc_mpg_divisor"])) <= Decimal("950.00")
        for ln in lanes
    )
    b1_fin = Baseline1Traditional2WayAP(
        seed=42,
        flat_fsc_per_unit=FINOPS_PROFILE.legacy_flat_surcharge_per_unit,
    )
    b1_out = b1_fin.evaluate(contracts, events_map, claims)
    assert len(b1_out.decisions) == len(claims)
    clean_b1 = [
        d
        for d in b1_out.decisions
        if d.status == MatchStatus.DISPUTE_HOLD
        and any("B1_2WAY_PRICE_VARIANCE" in r for r in d.reason_codes)
    ]
    assert len(clean_b1) < len(claims) * 0.10
