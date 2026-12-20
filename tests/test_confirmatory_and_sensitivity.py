"""Tests for Class A overbill recall, pre-detection Class C exposure,
STRESS_NOISE ablation alignment, misspecification sensitivity, and multi-seed confirmatory suite.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from fcdg.baselines import SystemEvaluationOutput
from fcdg.cli import main as cli_main
from fcdg.cli import parse_seeds_spec
from fcdg.evaluator import (
    _score_system,
    _student_t_crit_975,
    _summarize_numeric_series,
    run_multiseed_confirmatory,
    run_sensitivity_sweep,
)
from fcdg.schemas import (
    CarrierInvoiceClaim,
    ChargeCode,
    DriftAlert,
    EvidenceEventType,
    FaultClass,
    GroundTruthLabel,
    LineItem,
    MatchDecision,
    MatchStatus,
    PhysicalEvidenceEvent,
    RateContractSnapshot,
)
from fcdg.shadow_builder import ShadowInvoiceBuilder

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DATA_DIR = REPO_ROOT / "data" / "raw"
INTEGRITY_SCRIPT = REPO_ROOT / "scripts" / "verify_empirical_integrity.py"


def _reject_nonfinite(token: str) -> object:
    raise ValueError(f"Non-finite JSON constant forbidden: {token}")


def _assert_strict_integrity_gate(
    root_dir: Path,
    results_dir: Path,
    report_path: Path,
) -> None:
    protocol_path = REPO_ROOT / "planning" / "study_protocol.md"
    if not protocol_path.is_file():
        protocol_path = REPO_ROOT / "replication" / "study_protocol.md"
    proc = subprocess.run(
        [
            sys.executable,
            str(INTEGRITY_SCRIPT),
            "--root",
            str(root_dir),
            "--mode",
            "simulation",
            "--strict",
            "--scripts-dir",
            str(REPO_ROOT / "src" / "fcdg"),
            "--results-dir",
            str(results_dir),
            "--manuscript",
            str(report_path),
            "--protocol",
            str(protocol_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Integrity gate failed:\n{proc.stdout}\n{proc.stderr}"


def test_score_system_class_a_overbill_recall_and_pre_detection_exposure() -> None:
    """Verify Class A overbill recall vs micro-underbill policy and Class C pre-detection USD."""
    t0 = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
    contracts: list[RateContractSnapshot] = []
    gt_shadows = {}
    claims: list[CarrierInvoiceClaim] = []
    decisions: list[MatchDecision] = []
    labels: list[GroundTruthLabel] = []
    builder = ShadowInvoiceBuilder()

    # 3 Class A claims: (1) $25 overbill caught, (2) $25 overbill missed, (3) -$0.50 micro-underbill
    a_specs = [
        ("A1", Decimal("265.00"), Decimal("25.00"), True),
        ("A2", Decimal("265.00"), Decimal("25.00"), False),
        ("A3", Decimal("239.50"), Decimal("-0.50"), False),
    ]
    for tag, fsc_claimed, delta_a, caught in a_specs:
        shp = f"SHP-{tag}"
        inv = f"INV-{tag}"
        ctr = RateContractSnapshot(
            contract_id=f"CTR-{tag}",
            carrier_scac="TST1",
            carrier_dot="198",
            origin_zone="484:Dallas",
            dest_zone="373:Raleigh",
            contracted_miles=600,
            base_rate_per_mile=Decimal("2.50"),
            eia_padd_region="PADD_3",
            eia_index_week=date(2025, 1, 6),
            eia_diesel_price=Decimal("3.650"),  # expected FSC = $240.00
        )
        ev = PhysicalEvidenceEvent(
            event_id=f"EV-{tag}",
            shipment_id=shp,
            facility_id="FAC-A",
            carrier_scac="TST1",
            event_type=EvidenceEventType.POD_SIGNED,
            event_timestamp_utc=t0,
            ingested_timestamp_utc=t0,
            source_system="EDI_214",
            payload_hash="a" * 64,
        )
        contracts.append(ctr)
        gt_shadows[shp] = builder.build(ctr, [ev], fiscal_period="2025-01")
        claim = CarrierInvoiceClaim(
            invoice_number=inv,
            shipment_id=shp,
            carrier_scac="TST1",
            bol_number=f"BOL-{tag}",
            submitted_at_utc=t0 + timedelta(days=2),
            line_items=[
                LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=Decimal("1500.00")),
                LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=fsc_claimed),
            ],
        )
        claims.append(claim)
        labels.append(
            GroundTruthLabel(
                shipment_id=shp,
                invoice_number=inv,
                fault_class=FaultClass.CLASS_A_STALE_FSC,
                delta_usd=delta_a,
                cohort_key="TST1:FAC-A",
            )
        )
        decisions.append(
            MatchDecision(
                invoice_number=inv,
                shipment_id=shp,
                idempotency_key=claim.idempotency_key,
                status=MatchStatus.SHORT_PAY_PENDING if caught else MatchStatus.AUTO_APPROVED,
                approved_amount_usd=Decimal("1740.00") if caught else claim.total_claimed_usd(),
                disputed_amount_usd=delta_a if caught else Decimal("0.00"),
                expected_amount_usd=Decimal("1740.00"),
                claimed_amount_usd=claim.total_claimed_usd(),
                detected_fault_classes=[FaultClass.CLASS_A_STALE_FSC] if caught else [],
                reason_codes=["FSC_STALE"] if caught else [],
                decided_at_utc=t0 + timedelta(days=2),
            )
        )

    # 4 Class C labels: 3 on detected cohort DRFT:FAC-1 (10d, 25d, 40d) + 1 on missed MISS:FAC-2
    c_specs = [
        ("C1", "DRFT", "FAC-1", 10, Decimal("75.00")),
        ("C2", "DRFT", "FAC-1", 25, Decimal("112.50")),
        ("C3", "DRFT", "FAC-1", 40, Decimal("150.00")),
        ("C4", "MISS", "FAC-2", 20, Decimal("90.00")),
    ]
    for tag, scac, fac, day_off, det_usd in c_specs:
        shp = f"SHP-{tag}"
        inv = f"INV-{tag}"
        ctr = RateContractSnapshot(
            contract_id=f"CTR-{tag}",
            carrier_scac=scac,
            carrier_dot="198",
            origin_zone="484:Dallas",
            dest_zone="373:Raleigh",
            contracted_miles=600,
            base_rate_per_mile=Decimal("2.50"),
            eia_padd_region="PADD_3",
            eia_index_week=date(2025, 1, 6),
            eia_diesel_price=Decimal("3.650"),
        )
        ev = PhysicalEvidenceEvent(
            event_id=f"EV-{tag}",
            shipment_id=shp,
            facility_id=fac,
            carrier_scac=scac,
            event_type=EvidenceEventType.POD_SIGNED,
            event_timestamp_utc=t0 + timedelta(days=day_off - 2),
            ingested_timestamp_utc=t0 + timedelta(days=day_off - 2),
            source_system="EDI_214",
            payload_hash="b" * 64,
        )
        gt_shadows[shp] = builder.build(ctr, [ev], fiscal_period="2025-01")
        claim = CarrierInvoiceClaim(
            invoice_number=inv,
            shipment_id=shp,
            carrier_scac=scac,
            bol_number=f"BOL-{tag}",
            submitted_at_utc=t0 + timedelta(days=day_off),
            line_items=[
                LineItem(charge_code=ChargeCode.LINEHAUL, amount_usd=Decimal("1500.00")),
                LineItem(charge_code=ChargeCode.FUEL_SURCHARGE, amount_usd=Decimal("240.00")),
                LineItem(
                    charge_code=ChargeCode.DETENTION,
                    amount_usd=det_usd,
                    evidence_event_ids=[ev.event_id],
                ),
            ],
        )
        claims.append(claim)
        labels.append(
            GroundTruthLabel(
                shipment_id=shp,
                invoice_number=inv,
                fault_class=FaultClass.CLASS_C_COHORT_DRIFT,
                delta_usd=det_usd,
                cohort_key=f"{scac}:{fac}",
            )
        )
        decisions.append(
            MatchDecision(
                invoice_number=inv,
                shipment_id=shp,
                idempotency_key=claim.idempotency_key,
                status=MatchStatus.AUTO_APPROVED,
                approved_amount_usd=claim.total_claimed_usd(),
                disputed_amount_usd=Decimal("0.00"),
                expected_amount_usd=claim.total_claimed_usd(),
                claimed_amount_usd=claim.total_claimed_usd(),
                detected_fault_classes=[],
                reason_codes=[],
                decided_at_utc=t0 + timedelta(days=day_off),
            )
        )

    alert = DriftAlert(
        alert_id="DRIFT-0001",
        carrier_scac="DRFT",
        facility_id="FAC-1",
        charge_code=ChargeCode.DETENTION,
        window_days=60,
        window_start_utc=t0,
        window_end_utc=t0 + timedelta(days=45),
        first_triggered_utc=t0 + timedelta(days=25),
        n_shipments=25,
        baseline_rate=Decimal("0.0400"),
        observed_rate=Decimal("0.2400"),
        ewma_value=Decimal("0.2000"),
        z_score=Decimal("4.5000"),
        detector_mode="e_bh",
        estimated_exposure_usd=Decimal("337.50"),
        explanation="Detected DRFT:FAC-1 at day 25.",
    )
    sys_out = SystemEvaluationOutput(
        system_name="Test System",
        decisions=decisions,
        drift_alerts=[alert],
        period_accrual_estimates={"2025-01": Decimal("12000.00")},
        late_compensation_handled_shipments=set(),
        closed_period_mutations=0,
    )
    summary = _score_system(
        regime_key="stress_noise",
        sys_out=sys_out,
        gt_shadows_by_shipment=gt_shadows,
        claims=claims,
        labels=labels,
        drift_onset_utc=t0,
    )
    # 1 of 3 all-deviation Class A caught (0.3333), 1 of 2 Class A overbills caught (0.5)
    assert summary.class_a.recall == 0.3333
    assert summary.class_a_overbill_recall == 0.5
    # Pre-detection Class C: C1 ($75 <= 25d) + C2 ($112.50 <= 25d) + missed C4 ($90) = $277.50
    assert summary.class_c_pre_detection_exposure_usd == "277.50"

    # Without any drift alerts, full cumulative Class C exposure is reported ($427.50)
    no_alert_out = SystemEvaluationOutput(
        system_name="No Drift System",
        decisions=decisions,
        drift_alerts=[],
        period_accrual_estimates={"2025-01": Decimal("12000.00")},
        late_compensation_handled_shipments=set(),
        closed_period_mutations=0,
    )
    no_alert_summary = _score_system(
        regime_key="stress_noise",
        sys_out=no_alert_out,
        gt_shadows_by_shipment=gt_shadows,
        claims=claims,
        labels=labels,
        drift_onset_utc=t0,
    )
    assert no_alert_summary.class_c_pre_detection_exposure_usd == "427.50"


def test_stress_noise_ablation_uses_sut_v2_and_logs_starvation_diagnostic(
    tmp_path: Path,
) -> None:
    """Verify STRESS_NOISE records plane1_starvation_diagnostic and fixes Section 3 ablation."""
    artifacts_dir = tmp_path / "artifacts"
    report_path = run_sensitivity_sweep(
        raw_data_dir=RAW_DATA_DIR,
        artifacts_dir=artifacts_dir,
        regimes=["stress_noise"],
        seed=42,
        num_shipments=350,
        duration_days=90,
    )
    assert report_path.exists()
    sweep_json_path = artifacts_dir / "sweeps" / "sweep_summary.json"
    sweep_obj = json.loads(
        sweep_json_path.read_text(encoding="utf-8"),
        parse_constant=_reject_nonfinite,
    )

    noise_block = sweep_obj["regimes"]["stress_noise"]
    diag = noise_block["diagnostics"]
    starv = diag["plane1_starvation_diagnostic"]
    assert starv["ablation_input_stream"] == "Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH)"
    assert (
        starv["noise_resilient"]["auto_approved_det_claims"]
        >= starv["strict_wms"]["auto_approved_det_claims"]
    )

    # Confirm the e_bh (FDR=0.10) ablation row aligns with SUT v2's Class C TP/FP/FN
    sut_v2_row = noise_block["systems"][-1]
    assert sut_v2_row["system_name"] == "Proposed SUT v2 (Noise-Resilient + Facility-EB e-BH)"
    assert "class_a_overbill_recall" in sut_v2_row
    assert "class_c_pre_detection_exposure_usd" in sut_v2_row
    ebh_ablation = next(
        row
        for row in diag["plane2_z_sensitivity"]
        if row["detector"] == "Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.10)"
    )
    assert ebh_ablation["tp"] == sut_v2_row["class_c_cohort"]["tp"]
    assert ebh_ablation["fp"] == sut_v2_row["class_c_cohort"]["fp"]
    assert ebh_ablation["fn"] == sut_v2_row["class_c_cohort"]["fn"]

    report_text = report_path.read_text(encoding="utf-8")
    assert "3D. Class A Overbill Recall" in report_text
    assert "Pre-Detection Class C Exposure ($)" in report_text
    assert "Plane-1-to-Plane-2 Detention Starvation Coupling" in report_text

    # Confirm updated validation_report.md + sweep_summary.json pass strict Integrity Gate
    _assert_strict_integrity_gate(tmp_path, artifacts_dir / "sweeps", report_path)


def test_run_multiseed_confirmatory_and_misspecification_smoke(tmp_path: Path) -> None:
    """Verify run_multiseed_confirmatory produces finite JSON, Rule 0 report, and passes gate."""
    artifacts_dir = tmp_path / "artifacts"
    report_path = run_multiseed_confirmatory(
        raw_data_dir=RAW_DATA_DIR,
        artifacts_dir=artifacts_dir,
        seeds=[101, 102],
        num_shipments=350,
        duration_days=90,
    )
    assert report_path == artifacts_dir / "confirmatory_report.md"
    assert report_path.exists()

    report_text = report_path.read_text(encoding="utf-8")
    assert report_text.startswith("---\n")
    for req_key in (
        'title: "',
        'intent: "',
        'type: "reference"',
        'status: "active"',
        "skills_applied:",
        'last_updated: "',
    ):
        assert req_key in report_text
    assert "\\begin{table" not in report_text
    assert "~/" not in report_text

    conf_json_path = artifacts_dir / "sweeps" / "multiseed_confirmatory.json"
    assert conf_json_path.exists()
    conf_data = json.loads(
        conf_json_path.read_text(encoding="utf-8"),
        parse_constant=_reject_nonfinite,
    )
    assert conf_data["seeds"] == [101, 102]
    scenarios = conf_data["scenarios"]
    assert set(scenarios.keys()) == {
        "pure_null_homogeneous",
        "pure_null_heterogeneous",
        "stress_noise",
        "stress_subtle_drift",
        "stress_heterogeneous",
        "stress_boundary_continuous",
    }

    for null_key in ("pure_null_homogeneous", "pure_null_heterogeneous"):
        null_sut = scenarios[null_key]["sut_v2"]
        fwer = null_sut["empirical_fwer"]
        assert fwer["n_seeds"] == 2
        assert 0.0 <= fwer["ci95_low"] <= fwer["rate"] <= fwer["ci95_high"] <= 1.0
        assert null_sut["empirical_fdr"] == 0.0
        # Zero drifting cohorts (K=0) -> recall, F1, & ADD must be None (undefined, never 1.0/NaN)
        assert null_sut["recall"]["mean"] is None
        assert null_sut["f1"]["mean"] is None
        assert null_sut["lead_time_days"]["mean"] is None
        assert null_sut["censored_add_days"]["mean"] is None
        assert null_sut["pre_detection_exposure_usd"]["mean"] == 0.0
        assert set(scenarios[null_key]["plane2_ablations"].keys()) == {
            "exact_binomial_bonferroni",
            "e_bonferroni",
            "e_bh",
            "cusum",
            "cusum_calibrated",
            "ewma_chart",
            "ewma_calibrated",
        }

    misspec = conf_data["misspecification_sensitivity"]
    assert [r["telemetry_clock_skew_max_min"] for r in misspec["clock_skew_misspecification"]] == [
        6,
        12,
        20,
        30,
    ]
    assert [r["geofence_yard_buffer_min"] for r in misspec["yard_buffer_pareto"]] == [
        15,
        24,
        32,
        45,
    ]
    assert len(misspec["baseline3_comparators"]) == 4
    assert {r["comparator"] for r in misspec["baseline3_comparators"]} == {
        "b3_threshold_0.60",
        "b3_target_fpr_0.015",
    }
    for row in misspec["clock_skew_misspecification"]:
        summary = row["summary"]
        assert set(summary.keys()) == {
            "stp_pct",
            "fpr_pct",
            "class_b_f1",
            "class_c_f1",
            "unrecovered_leakage_usd",
        }
        assert summary["stp_pct"]["n"] == 2

    # Verify strict Empirical Integrity Gate against the generated confirmatory outputs
    _assert_strict_integrity_gate(tmp_path, artifacts_dir / "sweeps", report_path)


def test_cli_run_confirmatory_parses_seeds_and_executes(tmp_path: Path) -> None:
    """Verify parse_seeds_spec and `run-confirmatory` CLI subcommand end-to-end."""
    assert parse_seeds_spec("101-102") == [101, 102]
    assert parse_seeds_spec("101, 103-104, 101") == [101, 103, 104]
    with pytest.raises(ValueError, match="exceeds"):
        parse_seeds_spec("105-101")
    with pytest.raises(ValueError, match="Empty seed"):
        parse_seeds_spec("   ")

    artifacts_dir = tmp_path / "cli_artifacts"
    log_dir = tmp_path / "cli_logs"
    rc = cli_main(
        [
            "run-confirmatory",
            "--seeds",
            "101-102",
            "--num-shipments",
            "350",
            "--duration-days",
            "90",
            "--raw-dir",
            str(RAW_DATA_DIR),
            "--artifacts-dir",
            str(artifacts_dir),
            "--log-dir",
            str(log_dir),
        ]
    )
    assert rc == 0
    assert (artifacts_dir / "confirmatory_report.md").exists()
    assert (artifacts_dir / "sweeps" / "multiseed_confirmatory.json").exists()
    assert any(log_dir.glob("verbose_execution_*.log"))


def test_student_t_domain_clipping_and_censored_add() -> None:
    """Verify O-4 Student-t critical values (t_4=2.7764) and [0, 1] CI domain clipping."""
    assert abs(_student_t_crit_975(4) - 2.776445) < 1e-5
    assert abs(_student_t_crit_975(19) - 2.093024) < 1e-5

    # Small sample near upper boundary (4x 1.0, 1x 0.5) would exceed 1.0 without domain clipping!
    clipped = _summarize_numeric_series([1.0, 1.0, 1.0, 1.0, 0.5], decimals=4, bounds=(0.0, 1.0))
    assert clipped["mean"] == 0.9
    assert clipped["ci95_high"] == 1.0
    assert clipped["ci95_low"] is not None and 0.0 <= float(clipped["ci95_low"]) < 0.9

    # Receipt-lag delays can exceed the nominal 135d execution window; CI must always bracket mean.
    delayed = _summarize_numeric_series(
        [115.0, 143.7, 148.1, 153.0, 127.3, 148.6], decimals=2, bounds=(0.0, None)
    )
    assert delayed["mean"] == 139.28
    assert delayed["ci95_low"] is not None and delayed["ci95_high"] is not None
    assert float(delayed["ci95_low"]) <= float(delayed["mean"]) <= float(delayed["ci95_high"])

    # If the canonical confirmatory ledger exists on disk, verify every CI brackets its mean.
    conf_path = Path("artifacts/sweeps/multiseed_confirmatory.json")
    if conf_path.exists():
        data: object = json.loads(conf_path.read_text(encoding="utf-8"))

        def _check_ci(obj: object) -> None:
            if isinstance(obj, dict):
                if {"mean", "ci95_low", "ci95_high"}.issubset(obj.keys()):
                    m, lo, hi = obj["mean"], obj["ci95_low"], obj["ci95_high"]
                    if m is not None and lo is not None and hi is not None:
                        assert float(str(lo)) <= float(str(m)) <= float(str(hi)), (
                            f"CI mismatch: {obj}"
                        )
                for v in obj.values():
                    _check_ci(v)
            elif isinstance(obj, list):
                for item in obj:
                    _check_ci(item)

        _check_ci(data)
