"""Isolated AP/TMS Baselines (`B1`, `B2`, `B2b`, `B2c`, `B3`) & Proposed SUT Runner (Gate 4).

All systems consume the EXACT same immutable JSONL event streams without inspecting
`ground_truth_labels.jsonl`. `ProposedEbfaFcdgSystem` executes a causal chronological
bi-temporal timeline wiring `Plane1Matcher` decisions directly into the double-entry,
hash-chained `AccrualLedger`.
"""

from __future__ import annotations

import hashlib
import math
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from fcdg.isolation_forest import DeterministicIsolationForest
from fcdg.ledger import AccrualLedger
from fcdg.plane1_matcher import Plane1Matcher
from fcdg.plane2_drift import BaselineMode, DetectorMode, Plane2DriftEngine
from fcdg.schemas import (
    AccountCode,
    CarrierInvoiceClaim,
    ChargeCode,
    DriftAlert,
    EvidenceEventType,
    FaultClass,
    MatchDecision,
    MatchStatus,
    PhysicalEvidenceEvent,
    RateContractSnapshot,
    ShadowInvoice,
    quantize_cents,
)
from fcdg.shadow_builder import ShadowInvoiceBuilder, compute_verified_detention

LEGACY_FLAT_FSC_PER_MILE = Decimal("0.40")
FINOPS_LEGACY_FLAT_SURCHARGE_PER_GPU_HR = Decimal("0.02")


@dataclass(frozen=True)
class SystemEvaluationOutput:
    """Standardized output bundle emitted by baselines and Proposed SUT."""

    system_name: str
    decisions: list[MatchDecision]
    drift_alerts: list[DriftAlert]
    period_accrual_estimates: dict[str, Decimal]
    late_compensation_handled_shipments: set[str]
    closed_period_mutations: int
    ledger_trial_balance_zero: bool = True
    ledger_hash_chain_valid: bool = True
    vouchered_ap_total_usd: Decimal = Decimal("0.00")
    dispute_reserve_total_usd: Decimal = Decimal("0.00")
    open_accrual_total_usd: Decimal = Decimal("0.00")
    purchase_price_variance_total_usd: Decimal = Decimal("0.00")


def _fiscal_period_from_events(events: Sequence[PhysicalEvidenceEvent]) -> str:
    if not events:
        return "2025-01"
    pod_ts = max(
        (
            ev.event_timestamp_utc
            for ev in events
            if ev.event_type == EvidenceEventType.POD_SIGNED
        ),
        default=events[-1].event_timestamp_utc,
    )
    return f"{pod_ts.year:04d}-{pod_ts.month:02d}"


def _next_fiscal_period(period: str) -> str:
    yr, mo = (int(part) for part in period.split("-"))
    if mo == 12:
        return f"{yr + 1:04d}-01"
    return f"{yr:04d}-{mo + 1:02d}"


def _orphan_claim_decision(claim: CarrierInvoiceClaim) -> MatchDecision:
    """Gracefully hold orphan claims whose shipment_id is absent from tendered contracts."""
    claimed = claim.total_claimed_usd()
    return MatchDecision(
        invoice_number=claim.invoice_number,
        shipment_id=claim.shipment_id,
        idempotency_key=claim.idempotency_key,
        status=MatchStatus.DISPUTE_HOLD,
        approved_amount_usd=Decimal("0.00"),
        disputed_amount_usd=claimed,
        expected_amount_usd=Decimal("0.00"),
        claimed_amount_usd=claimed,
        detected_fault_classes=[],
        reason_codes=["UNKNOWN_SHIPMENT_ID"],
        decided_at_utc=claim.submitted_at_utc,
    )


def _init_reactive_period_accruals(
    contracts_by_shipment: Mapping[str, RateContractSnapshot],
    events_by_shipment: Mapping[str, Sequence[PhysicalEvidenceEvent]],
    claims: Sequence[CarrierInvoiceClaim],
    uninvoiced_est_fn: Callable[[RateContractSnapshot], Decimal],
) -> tuple[dict[str, Decimal], dict[str, Decimal]]:
    """Seed month-end accruals for shipments lacking an invoice in their execution period."""
    period_accruals: dict[str, Decimal] = {}
    uninvoiced_accrual_by_shipment: dict[str, Decimal] = {}
    invoiced_in_period: set[str] = set()

    for claim in claims:
        evs = events_by_shipment.get(claim.shipment_id)
        if not evs:
            continue
        ship_period = _fiscal_period_from_events(evs)
        inv_period = f"{claim.submitted_at_utc.year:04d}-{claim.submitted_at_utc.month:02d}"
        if inv_period == ship_period:
            invoiced_in_period.add(claim.shipment_id)

    for shp_id, contract in contracts_by_shipment.items():
        evs = events_by_shipment.get(shp_id, ())
        period = _fiscal_period_from_events(evs)
        if shp_id not in invoiced_in_period:
            est = quantize_cents(uninvoiced_est_fn(contract))
            period_accruals[period] = period_accruals.get(period, Decimal("0.00")) + est
            uninvoiced_accrual_by_shipment[shp_id] = est

    return period_accruals, uninvoiced_accrual_by_shipment


def _book_reactive_claim_accrual(
    period_accruals: dict[str, Decimal],
    uninvoiced_accrual_by_shipment: dict[str, Decimal],
    shipment_id: str,
    ship_period: str,
    inv_period: str,
    status: MatchStatus,
    book_amount: Decimal,
) -> None:
    """Book claim accrual in `inv_period`, reversing any prior uninvoiced month-end accrual."""
    if status == MatchStatus.DUPLICATE_REJECTED:
        return
    if inv_period == ship_period:
        period_accruals[ship_period] = (
            period_accruals.get(ship_period, Decimal("0.00")) + book_amount
        )
        return
    prior_est = uninvoiced_accrual_by_shipment.pop(shipment_id, Decimal("0.00"))
    period_accruals[inv_period] = (
        period_accruals.get(inv_period, Decimal("0.00")) + (book_amount - prior_est)
    )


def _validate_rate_line_item(
    amount: Decimal,
    expected: Decimal,
    tol: Decimal,
    fault_class: FaultClass | None,
    overbill_reason: str,
    underbill_reason: str,
    faults: list[FaultClass],
    reasons: list[str],
) -> tuple[Decimal, Decimal, bool, bool]:
    """Validate LINEHAUL or FUEL_SURCHARGE cleanly without corrupting underbill totals."""
    delta = amount - expected
    if delta > tol:
        if fault_class is not None and fault_class not in faults:
            faults.append(fault_class)
        reasons.append(f"{overbill_reason}:{delta}")
        return expected, delta, True, False
    if delta < -tol:
        if fault_class is not None and fault_class not in faults:
            faults.append(fault_class)
        reasons.append(f"{underbill_reason}:{delta}")
        return amount, Decimal("0.00"), False, True
    return amount, Decimal("0.00"), False, False


class Baseline1Traditional2WayAP:
    """Baseline 1: Reactive 2-way AP header match + deterministic 20% threshold sampling."""

    def __init__(
        self,
        header_tolerance_pct: Decimal = Decimal("0.03"),
        header_tolerance_abs_usd: Decimal = Decimal("50.00"),
        sample_audit_rate: float = 0.20,
        seed: int = 42,
        flat_fsc_per_unit: Decimal = LEGACY_FLAT_FSC_PER_MILE,
    ) -> None:
        self.header_tolerance_pct = header_tolerance_pct
        self.header_tolerance_abs_usd = header_tolerance_abs_usd
        self.sample_audit_rate = sample_audit_rate
        self.seed = seed
        self.flat_fsc_per_unit = flat_fsc_per_unit

    def _legacy_header_estimate(self, contract: RateContractSnapshot) -> Decimal:
        """Compute coarse 2-way tender expectation (base linehaul + injected flat surcharge)."""
        return quantize_cents(
            contract.expected_linehaul_usd()
            + self.flat_fsc_per_unit * Decimal(contract.contracted_miles)
        )

    def evaluate(
        self,
        contracts_by_shipment: Mapping[str, RateContractSnapshot],
        events_by_shipment: Mapping[str, Sequence[PhysicalEvidenceEvent]],
        claims: Sequence[CarrierInvoiceClaim],
    ) -> SystemEvaluationOutput:
        """Evaluate claims using reactive 2-way tender header matching + 20% manual sampling."""
        rng = random.Random(self.seed + 999)
        seen_invoice_numbers: set[str] = set()
        decisions: list[MatchDecision] = []
        vouchered_total = Decimal("0.00")

        period_accruals, uninvoiced_accruals = _init_reactive_period_accruals(
            contracts_by_shipment=contracts_by_shipment,
            events_by_shipment=events_by_shipment,
            claims=claims,
            uninvoiced_est_fn=self._legacy_header_estimate,
        )

        for claim in claims:
            contract = contracts_by_shipment.get(claim.shipment_id)
            evs = events_by_shipment.get(claim.shipment_id)
            if contract is None or evs is None:
                decisions.append(_orphan_claim_decision(claim))
                continue
            ship_period = _fiscal_period_from_events(evs)
            inv_period = f"{claim.submitted_at_utc.year:04d}-{claim.submitted_at_utc.month:02d}"
            claimed_total = claim.total_claimed_usd()

            if claim.invoice_number in seen_invoice_numbers:
                decisions.append(
                    MatchDecision(
                        invoice_number=claim.invoice_number,
                        shipment_id=claim.shipment_id,
                        idempotency_key=claim.idempotency_key,
                        status=MatchStatus.DUPLICATE_REJECTED,
                        approved_amount_usd=Decimal("0.00"),
                        disputed_amount_usd=claimed_total,
                        expected_amount_usd=contract.expected_linehaul_usd(),
                        claimed_amount_usd=claimed_total,
                        detected_fault_classes=[FaultClass.CLASS_D_DUPLICATE_CLAIM],
                        reason_codes=["DUPLICATE_INVOICE_NUMBER"],
                        decided_at_utc=claim.submitted_at_utc,
                    )
                )
                continue
            seen_invoice_numbers.add(claim.invoice_number)

            header_est = self._legacy_header_estimate(contract)
            tol_band = max(
                self.header_tolerance_abs_usd,
                quantize_cents(header_est * self.header_tolerance_pct),
            )
            variance = claimed_total - header_est
            has_acc = any(
                li.charge_code in {ChargeCode.DETENTION, ChargeCode.LUMPER, ChargeCode.LIFTGATE}
                for li in claim.line_items
            )

            faults: list[FaultClass] = []
            reasons: list[str] = []
            approved = claimed_total
            disputed = Decimal("0.00")
            status = MatchStatus.AUTO_APPROVED

            if (abs(variance) > tol_band or has_acc) and rng.random() < self.sample_audit_rate:
                expected_fsc = contract.expected_fsc_usd()
                claimed_fsc = sum(
                    (
                        li.amount_usd
                        for li in claim.line_items
                        if li.charge_code == ChargeCode.FUEL_SURCHARGE
                    ),
                    Decimal("0.00"),
                )
                if claimed_fsc - expected_fsc > Decimal("0.00"):
                    faults.append(FaultClass.CLASS_A_STALE_FSC)
                    disputed += claimed_fsc - expected_fsc
                    approved -= claimed_fsc - expected_fsc
                    reasons.append("SAMPLED_FSC_AUDIT")

                avail_evs = [
                    e for e in evs if e.ingested_timestamp_utc <= claim.submitted_at_utc
                ]
                verified_det_usd, _ = compute_verified_detention(contract, avail_evs)
                for li in claim.line_items:
                    if li.charge_code == ChargeCode.DETENTION and (
                        verified_det_usd <= Decimal("0.00")
                    ):
                        if FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL not in faults:
                            faults.append(FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL)
                        disputed += li.amount_usd
                        approved -= li.amount_usd
                        reasons.append("SAMPLED_DET_AUDIT")
                    elif li.charge_code in {ChargeCode.LUMPER, ChargeCode.LIFTGATE}:
                        if FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL not in faults:
                            faults.append(FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL)
                        disputed += li.amount_usd
                        approved -= li.amount_usd
                        reasons.append("SAMPLED_ACC_AUDIT")

                if faults:
                    status = MatchStatus.SHORT_PAY_PENDING
                elif abs(variance) > tol_band:
                    status = MatchStatus.DISPUTE_HOLD
                    reasons.append("SAMPLED_HEADER_VARIANCE_HOLD")

            approved_final = quantize_cents(max(Decimal("0.00"), approved))
            vouchered_total += approved_final
            _book_reactive_claim_accrual(
                period_accruals=period_accruals,
                uninvoiced_accrual_by_shipment=uninvoiced_accruals,
                shipment_id=claim.shipment_id,
                ship_period=ship_period,
                inv_period=inv_period,
                status=status,
                book_amount=approved_final,
            )

            decisions.append(
                MatchDecision(
                    invoice_number=claim.invoice_number,
                    shipment_id=claim.shipment_id,
                    idempotency_key=claim.idempotency_key,
                    status=status,
                    approved_amount_usd=approved_final,
                    disputed_amount_usd=quantize_cents(disputed),
                    expected_amount_usd=header_est,
                    claimed_amount_usd=claimed_total,
                    detected_fault_classes=faults,
                    reason_codes=reasons,
                    decided_at_utc=claim.submitted_at_utc,
                )
            )

        return SystemEvaluationOutput(
            system_name="Baseline 1 (2-Way AP + 20% Sampling)",
            decisions=decisions,
            drift_alerts=[],
            period_accrual_estimates={k: quantize_cents(v) for k, v in period_accruals.items()},
            late_compensation_handled_shipments=set(),
            closed_period_mutations=0,
            vouchered_ap_total_usd=quantize_cents(vouchered_total),
        )


class Baseline2Stateless3WayEngine:
    """Baseline 2: Stateless per-invoice 3-way rule engine (contract + POD + static caps)."""

    def __init__(
        self,
        fsc_tolerance_usd: Decimal = Decimal("10.00"),
        accessorial_auto_cap_usd: Decimal = Decimal("200.00"),
        linehaul_tolerance_usd: Decimal | None = None,
    ) -> None:
        self.fsc_tolerance_usd = fsc_tolerance_usd
        self.accessorial_auto_cap_usd = accessorial_auto_cap_usd
        self.linehaul_tolerance_usd = (
            linehaul_tolerance_usd
            if linehaul_tolerance_usd is not None
            else fsc_tolerance_usd
        )

    def evaluate(
        self,
        contracts_by_shipment: Mapping[str, RateContractSnapshot],
        events_by_shipment: Mapping[str, Sequence[PhysicalEvidenceEvent]],
        claims: Sequence[CarrierInvoiceClaim],
    ) -> SystemEvaluationOutput:
        """Evaluate claims statelessly per invoice (no cohort memory, no composite dedup)."""
        seen_invoice_numbers: set[str] = set()
        decisions: list[MatchDecision] = []
        vouchered_total = Decimal("0.00")
        period_accruals, uninvoiced_accruals = _init_reactive_period_accruals(
            contracts_by_shipment=contracts_by_shipment,
            events_by_shipment=events_by_shipment,
            claims=claims,
            uninvoiced_est_fn=lambda c: c.expected_linehaul_usd() + c.expected_fsc_usd(),
        )

        for claim in claims:
            contract = contracts_by_shipment.get(claim.shipment_id)
            evs = events_by_shipment.get(claim.shipment_id)
            if contract is None or evs is None:
                decisions.append(_orphan_claim_decision(claim))
                continue
            ship_period = _fiscal_period_from_events(evs)
            inv_period = f"{claim.submitted_at_utc.year:04d}-{claim.submitted_at_utc.month:02d}"
            claimed_total = claim.total_claimed_usd()

            if claim.invoice_number in seen_invoice_numbers:
                decisions.append(
                    MatchDecision(
                        invoice_number=claim.invoice_number,
                        shipment_id=claim.shipment_id,
                        idempotency_key=claim.idempotency_key,
                        status=MatchStatus.DUPLICATE_REJECTED,
                        approved_amount_usd=Decimal("0.00"),
                        disputed_amount_usd=claimed_total,
                        expected_amount_usd=contract.expected_linehaul_usd(),
                        claimed_amount_usd=claimed_total,
                        detected_fault_classes=[FaultClass.CLASS_D_DUPLICATE_CLAIM],
                        reason_codes=["DUPLICATE_INVOICE_NUMBER"],
                        decided_at_utc=claim.submitted_at_utc,
                    )
                )
                continue
            seen_invoice_numbers.add(claim.invoice_number)

            expected_lnh = contract.expected_linehaul_usd()
            expected_fsc = contract.expected_fsc_usd()
            approved = Decimal("0.00")
            disputed = Decimal("0.00")
            faults: list[FaultClass] = []
            reasons: list[str] = []
            has_short_pay = False
            has_dispute_hold = False

            for item in claim.line_items:
                if item.charge_code == ChargeCode.LINEHAUL:
                    app_add, disp_add, sp, hold = _validate_rate_line_item(
                        amount=item.amount_usd,
                        expected=expected_lnh,
                        tol=self.linehaul_tolerance_usd,
                        fault_class=None,
                        overbill_reason="STATELESS_LNH_OVERBILL",
                        underbill_reason="STATELESS_LNH_UNDERBILL",
                        faults=faults,
                        reasons=reasons,
                    )
                    approved += app_add
                    disputed += disp_add
                    has_short_pay = has_short_pay or sp
                    has_dispute_hold = has_dispute_hold or hold
                elif item.charge_code == ChargeCode.FUEL_SURCHARGE:
                    app_add, disp_add, sp, hold = _validate_rate_line_item(
                        amount=item.amount_usd,
                        expected=expected_fsc,
                        tol=self.fsc_tolerance_usd,
                        fault_class=FaultClass.CLASS_A_STALE_FSC,
                        overbill_reason="STATELESS_FSC_BAND_BREACH",
                        underbill_reason="STATELESS_FSC_UNDERBILL_HOLD",
                        faults=faults,
                        reasons=reasons,
                    )
                    approved += app_add
                    disputed += disp_add
                    has_short_pay = has_short_pay or sp
                    has_dispute_hold = has_dispute_hold or hold
                else:
                    if not item.evidence_event_ids:
                        if FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL not in faults:
                            faults.append(FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL)
                        disputed += item.amount_usd
                        has_short_pay = True
                        reasons.append("STATELESS_MISSING_EVIDENCE_ID")
                    elif item.amount_usd > self.accessorial_auto_cap_usd:
                        if FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL not in faults:
                            faults.append(FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL)
                        disputed += item.amount_usd
                        has_short_pay = True
                        reasons.append("STATELESS_CAP_EXCEEDED")
                    else:
                        approved += item.amount_usd

            if has_short_pay:
                status = MatchStatus.SHORT_PAY_PENDING
            elif has_dispute_hold:
                status = MatchStatus.DISPUTE_HOLD
            else:
                status = MatchStatus.AUTO_APPROVED

            approved_final = quantize_cents(approved)
            vouchered_total += approved_final
            _book_reactive_claim_accrual(
                period_accruals=period_accruals,
                uninvoiced_accrual_by_shipment=uninvoiced_accruals,
                shipment_id=claim.shipment_id,
                ship_period=ship_period,
                inv_period=inv_period,
                status=status,
                book_amount=approved_final,
            )

            decisions.append(
                MatchDecision(
                    invoice_number=claim.invoice_number,
                    shipment_id=claim.shipment_id,
                    idempotency_key=claim.idempotency_key,
                    status=status,
                    approved_amount_usd=approved_final,
                    disputed_amount_usd=quantize_cents(disputed),
                    expected_amount_usd=quantize_cents(expected_lnh + expected_fsc),
                    claimed_amount_usd=claimed_total,
                    detected_fault_classes=faults,
                    reason_codes=reasons,
                    decided_at_utc=claim.submitted_at_utc,
                )
            )

        return SystemEvaluationOutput(
            system_name="Baseline 2 (Stateless 3-Way Rule Engine)",
            decisions=decisions,
            drift_alerts=[],
            period_accrual_estimates={k: quantize_cents(v) for k, v in period_accruals.items()},
            late_compensation_handled_shipments=set(),
            closed_period_mutations=0,
            vouchered_ap_total_usd=quantize_cents(vouchered_total),
        )


class Baseline2bHardenedErpEngine:
    """Baseline 2b: Generic ERP AP Header 3-Way Engine (`(SCAC, BOL)` header dedup).

    Models generic ERP Accounts Payable header duplicate checks (`(carrier_scac, bol_number)`)
    plus WMS dwell verification and `$2.00` rate tolerances. Catches exact cross-channel
    duplicates but false-rejects supplemental `DET` invoices sharing `(SCAC, BOL)`.
    """

    def __init__(
        self,
        fsc_tolerance_usd: Decimal = Decimal("2.00"),
        linehaul_tolerance_usd: Decimal | None = None,
        include_charge_codes_in_dedup: bool = False,
        system_name: str | None = None,
    ) -> None:
        self.fsc_tolerance_usd = fsc_tolerance_usd
        self.linehaul_tolerance_usd = (
            linehaul_tolerance_usd
            if linehaul_tolerance_usd is not None
            else fsc_tolerance_usd
        )
        self.include_charge_codes_in_dedup = include_charge_codes_in_dedup
        self.system_name = (
            system_name
            if system_name is not None
            else (
                "Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup)"
                if include_charge_codes_in_dedup
                else "Baseline 2b (Generic ERP AP 3-Way + SCAC/BOL Header Dedup)"
            )
        )

    def evaluate(
        self,
        contracts_by_shipment: Mapping[str, RateContractSnapshot],
        events_by_shipment: Mapping[str, Sequence[PhysicalEvidenceEvent]],
        claims: Sequence[CarrierInvoiceClaim],
    ) -> SystemEvaluationOutput:
        """Evaluate claims with stateless 3-way rules & header or charge-tuple dedup."""
        seen_keys: set[tuple[str, ...]] = set()
        decisions: list[MatchDecision] = []
        vouchered_total = Decimal("0.00")
        period_accruals, uninvoiced_accruals = _init_reactive_period_accruals(
            contracts_by_shipment=contracts_by_shipment,
            events_by_shipment=events_by_shipment,
            claims=claims,
            uninvoiced_est_fn=lambda c: c.expected_linehaul_usd() + c.expected_fsc_usd(),
        )

        for claim in claims:
            contract = contracts_by_shipment.get(claim.shipment_id)
            evs = events_by_shipment.get(claim.shipment_id)
            if contract is None or evs is None:
                decisions.append(_orphan_claim_decision(claim))
                continue
            ship_period = _fiscal_period_from_events(evs)
            inv_period = f"{claim.submitted_at_utc.year:04d}-{claim.submitted_at_utc.month:02d}"
            claimed_total = claim.total_claimed_usd()

            if self.include_charge_codes_in_dedup:
                codes_sig = ",".join(sorted(li.charge_code.value for li in claim.line_items))
                dedup_key: tuple[str, ...] = (
                    claim.carrier_scac,
                    claim.bol_number,
                    codes_sig,
                )
            else:
                dedup_key = (claim.carrier_scac, claim.bol_number)

            if dedup_key in seen_keys:
                decisions.append(
                    MatchDecision(
                        invoice_number=claim.invoice_number,
                        shipment_id=claim.shipment_id,
                        idempotency_key=claim.idempotency_key,
                        status=MatchStatus.DUPLICATE_REJECTED,
                        approved_amount_usd=Decimal("0.00"),
                        disputed_amount_usd=claimed_total,
                        expected_amount_usd=contract.expected_linehaul_usd(),
                        claimed_amount_usd=claimed_total,
                        detected_fault_classes=[FaultClass.CLASS_D_DUPLICATE_CLAIM],
                        reason_codes=["ERP_DUPLICATE_KEY"],
                        decided_at_utc=claim.submitted_at_utc,
                    )
                )
                continue
            seen_keys.add(dedup_key)

            available_evs = [
                e for e in evs if e.ingested_timestamp_utc <= claim.submitted_at_utc
            ]
            expected_lnh = contract.expected_linehaul_usd()
            expected_fsc = contract.expected_fsc_usd()
            verified_det_usd, _det_ids = compute_verified_detention(contract, available_evs)

            approved = Decimal("0.00")
            disputed = Decimal("0.00")
            faults: list[FaultClass] = []
            reasons: list[str] = []
            has_short_pay = False
            has_dispute_hold = False

            for item in claim.line_items:
                if item.charge_code == ChargeCode.LINEHAUL:
                    app_add, disp_add, sp, hold = _validate_rate_line_item(
                        amount=item.amount_usd,
                        expected=expected_lnh,
                        tol=self.linehaul_tolerance_usd,
                        fault_class=None,
                        overbill_reason="ERP_LNH_OVERBILL",
                        underbill_reason="ERP_LNH_UNDERBILL",
                        faults=faults,
                        reasons=reasons,
                    )
                    approved += app_add
                    disputed += disp_add
                    has_short_pay = has_short_pay or sp
                    has_dispute_hold = has_dispute_hold or hold
                elif item.charge_code == ChargeCode.FUEL_SURCHARGE:
                    app_add, disp_add, sp, hold = _validate_rate_line_item(
                        amount=item.amount_usd,
                        expected=expected_fsc,
                        tol=self.fsc_tolerance_usd,
                        fault_class=FaultClass.CLASS_A_STALE_FSC,
                        overbill_reason="ERP_FSC_BAND_BREACH",
                        underbill_reason="ERP_FSC_UNDERBILL_HOLD",
                        faults=faults,
                        reasons=reasons,
                    )
                    approved += app_add
                    disputed += disp_add
                    has_short_pay = has_short_pay or sp
                    has_dispute_hold = has_dispute_hold or hold
                elif item.charge_code == ChargeCode.DETENTION:
                    if verified_det_usd <= Decimal("0.00"):
                        if FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL not in faults:
                            faults.append(FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL)
                        disputed += item.amount_usd
                        has_short_pay = True
                        reasons.append("ERP_DET_NO_WMS_DWELL")
                    elif item.amount_usd > verified_det_usd:
                        if FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL not in faults:
                            faults.append(FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL)
                        approved += verified_det_usd
                        disputed += item.amount_usd - verified_det_usd
                        has_short_pay = True
                        reasons.append("ERP_DET_OVERBILL")
                    else:
                        approved += item.amount_usd
                else:
                    if not item.evidence_event_ids:
                        if FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL not in faults:
                            faults.append(FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL)
                        disputed += item.amount_usd
                        has_short_pay = True
                        reasons.append("ERP_UNLINKED_ACCESSORIAL")
                    else:
                        approved += item.amount_usd

            if has_short_pay:
                status = MatchStatus.SHORT_PAY_PENDING
            elif has_dispute_hold:
                status = MatchStatus.DISPUTE_HOLD
            else:
                status = MatchStatus.AUTO_APPROVED

            approved_final = quantize_cents(approved)
            vouchered_total += approved_final
            _book_reactive_claim_accrual(
                period_accruals=period_accruals,
                uninvoiced_accrual_by_shipment=uninvoiced_accruals,
                shipment_id=claim.shipment_id,
                ship_period=ship_period,
                inv_period=inv_period,
                status=status,
                book_amount=approved_final,
            )

            decisions.append(
                MatchDecision(
                    invoice_number=claim.invoice_number,
                    shipment_id=claim.shipment_id,
                    idempotency_key=claim.idempotency_key,
                    status=status,
                    approved_amount_usd=approved_final,
                    disputed_amount_usd=quantize_cents(disputed),
                    expected_amount_usd=quantize_cents(expected_lnh + expected_fsc),
                    claimed_amount_usd=claimed_total,
                    detected_fault_classes=faults,
                    reason_codes=reasons,
                    decided_at_utc=claim.submitted_at_utc,
                )
            )

        return SystemEvaluationOutput(
            system_name=self.system_name,
            decisions=decisions,
            drift_alerts=[],
            period_accrual_estimates={k: quantize_cents(v) for k, v in period_accruals.items()},
            late_compensation_handled_shipments=set(),
            closed_period_mutations=0,
            vouchered_ap_total_usd=quantize_cents(vouchered_total),
        )


class Baseline2cLineLevelTmsEngine(Baseline2bHardenedErpEngine):
    """Baseline 2c: Line-Level TMS Match & Pay (`(SCAC, BOL, ChargeCodes)` dedup, OTM/SAP TM).

    Credits commercial TMS line-level matching accurately: allows lawful supplemental `DET`
    invoices sharing `(SCAC, BOL)` while exposing where stateless TMS matching still fails
    (split/subset duplicate rebills, WMS scan dropouts without calibrated ELD fallback,
    reactive post-close accrual timing variance, and 0% Plane 2 Class C cohort drift recall).
    """

    def __init__(
        self,
        fsc_tolerance_usd: Decimal = Decimal("2.00"),
        linehaul_tolerance_usd: Decimal | None = None,
        system_name: str = "Baseline 2c (Line-Level TMS 3-Way + ChargeCode Dedup)",
    ) -> None:
        super().__init__(
            fsc_tolerance_usd=fsc_tolerance_usd,
            linehaul_tolerance_usd=linehaul_tolerance_usd,
            include_charge_codes_in_dedup=True,
            system_name=system_name,
        )


class Baseline3IsolationForestAP:
    """Baseline 3: Causal rolling unsupervised ML Isolation Forest per-invoice anomaly baseline."""

    def __init__(
        self,
        anomaly_score_threshold: float = 0.60,
        n_trees: int = 80,
        subsample_size: int = 256,
        seed: int = 42,
        causal_rolling: bool = True,
        target_fpr: float | None = None,
        system_name: str = "Baseline 3 (ML Isolation Forest Per-Invoice Anomaly)",
    ) -> None:
        if target_fpr is not None and not (0.0 < target_fpr < 0.5):
            raise ValueError("target_fpr must be strictly between 0.0 and 0.5.")
        self.anomaly_score_threshold = anomaly_score_threshold
        self.n_trees = n_trees
        self.subsample_size = subsample_size
        self.seed = seed
        self.causal_rolling = causal_rolling
        self.target_fpr = target_fpr
        self.system_name = system_name

    def _quantile_threshold(self, sorted_scores: Sequence[float]) -> float:
        if self.target_fpr is None or not sorted_scores:
            return self.anomaly_score_threshold
        idx = min(
            len(sorted_scores) - 1,
            max(0, math.ceil((1.0 - self.target_fpr) * len(sorted_scores)) - 1),
        )
        return sorted_scores[idx]

    def _score_and_thresholds(
        self, features: Sequence[Sequence[float]]
    ) -> tuple[list[float], list[float]]:
        n_claims = len(features)
        if n_claims == 0:
            return [], []
        if not self.causal_rolling:
            forest = DeterministicIsolationForest(
                n_trees=self.n_trees,
                subsample_size=self.subsample_size,
                seed=self.seed,
            ).fit(features)
            scores = forest.score_samples(features)
            thr = (
                self._quantile_threshold(sorted(scores))
                if self.target_fpr is not None
                else self.anomaly_score_threshold
            )
            return scores, [thr for _ in range(n_claims)]

        scores = [0.0 for _ in range(n_claims)]
        thresholds = [self.anomaly_score_threshold for _ in range(n_claims)]
        base_warmup = max(48, self.subsample_size // 2)
        if n_claims > base_warmup:
            warmup = base_warmup
            step = max(64, self.subsample_size // 2)
        else:
            warmup = min(max(4, n_claims // 2), max(1, n_claims - 1))
            step = max(4, n_claims // 6)

        # Score warmup batch via initial fit so early claims are not blindly given score=0.0
        init_slice = features[:warmup]
        if len(init_slice) >= 4:
            init_forest = DeterministicIsolationForest(
                n_trees=self.n_trees,
                subsample_size=min(self.subsample_size, len(init_slice)),
                seed=self.seed,
            ).fit(init_slice)
            init_scores = init_forest.score_samples(init_slice)
            scores[:warmup] = init_scores
            if self.target_fpr is not None:
                init_thr = self._quantile_threshold(sorted(init_scores))
                thresholds[:warmup] = [init_thr] * warmup

        max_history = max(2048, self.subsample_size * 8)
        for start in range(warmup, n_claims, step):
            end = min(n_claims, start + step)
            hist_start = max(0, start - max_history)
            hist_features = features[hist_start:start]
            forest = DeterministicIsolationForest(
                n_trees=self.n_trees,
                subsample_size=self.subsample_size,
                seed=self.seed + start,
            ).fit(hist_features)
            batch_scores = forest.score_samples(features[start:end])
            scores[start:end] = batch_scores
            if self.target_fpr is not None:
                hist_scores = sorted(forest.score_samples(hist_features))
                batch_thr = self._quantile_threshold(hist_scores)
                thresholds[start:end] = [batch_thr] * (end - start)
        return scores, thresholds

    def _score_features_causally(self, features: Sequence[Sequence[float]]) -> list[float]:
        scores, _thresholds = self._score_and_thresholds(features)
        return scores

    def evaluate(
        self,
        contracts_by_shipment: Mapping[str, RateContractSnapshot],
        events_by_shipment: Mapping[str, Sequence[PhysicalEvidenceEvent]],
        claims: Sequence[CarrierInvoiceClaim],
    ) -> SystemEvaluationOutput:
        """Fit unsupervised Isolation Forest causally on prior claims & classify exceptions."""
        valid_pairs: list[tuple[int, CarrierInvoiceClaim]] = []
        decisions_by_orig_idx: dict[int, MatchDecision] = {}
        for idx, claim in enumerate(claims):
            if (
                claim.shipment_id not in contracts_by_shipment
                or claim.shipment_id not in events_by_shipment
            ):
                decisions_by_orig_idx[idx] = _orphan_claim_decision(claim)
            else:
                valid_pairs.append((idx, claim))

        if self.causal_rolling:
            valid_pairs.sort(key=lambda pair: (pair[1].submitted_at_utc, pair[0]))

        bol_counts: dict[tuple[str, str], int] = {}
        features: list[list[float]] = []
        meta: list[tuple[Decimal, Decimal, Decimal, Decimal, int]] = []

        for _orig_idx, claim in valid_pairs:
            contract = contracts_by_shipment[claim.shipment_id]
            evs = events_by_shipment[claim.shipment_id]
            bol_key = (claim.carrier_scac, claim.bol_number)
            seen_prior = bol_counts.get(bol_key, 0)
            bol_counts[bol_key] = seen_prior + 1

            expected_lnh = contract.expected_linehaul_usd()
            expected_fsc = contract.expected_fsc_usd()
            claimed_lnh = sum(
                (li.amount_usd for li in claim.line_items if li.charge_code == ChargeCode.LINEHAUL),
                Decimal("0.00"),
            )
            lnh_ratio = (
                float(claimed_lnh / expected_lnh) if expected_lnh > Decimal("0.00") else 1.0
            )
            claimed_fsc = sum(
                (
                    li.amount_usd
                    for li in claim.line_items
                    if li.charge_code == ChargeCode.FUEL_SURCHARGE
                ),
                Decimal("0.00"),
            )
            claimed_det = sum(
                (
                    li.amount_usd
                    for li in claim.line_items
                    if li.charge_code == ChargeCode.DETENTION
                ),
                Decimal("0.00"),
            )
            claimed_lmp = sum(
                (li.amount_usd for li in claim.line_items if li.charge_code == ChargeCode.LUMPER),
                Decimal("0.00"),
            )
            fsc_abs_delta = (
                abs(claimed_fsc - expected_fsc)
                if claimed_fsc > Decimal("0.00")
                else Decimal("0.00")
            )

            avail_evs = [e for e in evs if e.ingested_timestamp_utc <= claim.submitted_at_utc]
            dock_in = next(
                (e for e in avail_evs if e.event_type == EvidenceEventType.DOCK_IN), None
            )
            dock_out = next(
                (e for e in avail_evs if e.event_type == EvidenceEventType.DOCK_OUT), None
            )
            dwell_min = (
                int(
                    (dock_out.event_timestamp_utc - dock_in.event_timestamp_utc).total_seconds()
                    // 60
                )
                if dock_in is not None and dock_out is not None
                else 0
            )
            verified_det_usd, _ = compute_verified_detention(contract, avail_evs)
            unbacked_acc = max(Decimal("0.00"), claimed_det - verified_det_usd) + claimed_lmp

            # Strict causal ingestion filter on POD_SIGNED (eliminates future timestamp lookahead)
            pod_ts = max(
                (
                    e.event_timestamp_utc
                    for e in avail_evs
                    if e.event_type == EvidenceEventType.POD_SIGNED
                ),
                default=(
                    avail_evs[-1].event_timestamp_utc if avail_evs else claim.submitted_at_utc
                ),
            )
            days_to_inv = max(0.0, (claim.submitted_at_utc - pod_ts).total_seconds() / 86_400.0)

            features.append(
                [
                    lnh_ratio,
                    float(claimed_fsc),
                    float(fsc_abs_delta),
                    float(claimed_det),
                    float(claimed_lmp),
                    float(dwell_min),
                    float(unbacked_acc),
                    days_to_inv,
                    float(seen_prior),
                ]
            )
            meta.append((fsc_abs_delta, unbacked_acc, claimed_det, claimed_lmp, seen_prior))

        scores, thresholds = self._score_and_thresholds(features)

        period_accruals, uninvoiced_accruals = _init_reactive_period_accruals(
            contracts_by_shipment=contracts_by_shipment,
            events_by_shipment=events_by_shipment,
            claims=claims,
            uninvoiced_est_fn=lambda c: c.expected_linehaul_usd() + c.expected_fsc_usd(),
        )

        vouchered_total = Decimal("0.00")
        for (
            (orig_idx, claim),
            score,
            thr_i,
            (fsc_delta, unbacked_acc, _det, _lmp, seen_prior),
        ) in zip(valid_pairs, scores, thresholds, meta, strict=True):
            contract = contracts_by_shipment[claim.shipment_id]
            evs = events_by_shipment[claim.shipment_id]
            ship_period = _fiscal_period_from_events(evs)
            inv_period = f"{claim.submitted_at_utc.year:04d}-{claim.submitted_at_utc.month:02d}"
            claimed_total = claim.total_claimed_usd()
            contractual_base = quantize_cents(
                contract.expected_linehaul_usd() + contract.expected_fsc_usd()
            )

            faults: list[FaultClass] = []
            reasons: list[str] = []
            if score >= thr_i:
                status = MatchStatus.DISPUTE_HOLD
                approved = Decimal("0.00")
                disputed = claimed_total
                reasons.append(
                    f"ISOFOREST_SCORE:{score:.3f}|THR:{thr_i:.3f}"
                    if self.target_fpr is not None
                    else f"ISOFOREST_SCORE:{score:.3f}"
                )
                reasons.append("HEURISTIC_TRIAGE_TAGS")
                if seen_prior > 0:
                    faults.append(FaultClass.CLASS_D_DUPLICATE_CLAIM)
                    status = MatchStatus.DUPLICATE_REJECTED
                if fsc_delta > Decimal("0.00"):
                    faults.append(FaultClass.CLASS_A_STALE_FSC)
                if unbacked_acc > Decimal("0.00"):
                    faults.append(FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL)
                accrual_amt = (
                    Decimal("0.00")
                    if status == MatchStatus.DUPLICATE_REJECTED
                    else contractual_base
                )
            else:
                status = MatchStatus.AUTO_APPROVED
                approved = claimed_total
                disputed = Decimal("0.00")
                accrual_amt = approved

            vouchered_total += approved
            _book_reactive_claim_accrual(
                period_accruals=period_accruals,
                uninvoiced_accrual_by_shipment=uninvoiced_accruals,
                shipment_id=claim.shipment_id,
                ship_period=ship_period,
                inv_period=inv_period,
                status=status,
                book_amount=accrual_amt,
            )

            decisions_by_orig_idx[orig_idx] = MatchDecision(
                invoice_number=claim.invoice_number,
                shipment_id=claim.shipment_id,
                idempotency_key=claim.idempotency_key,
                status=status,
                approved_amount_usd=quantize_cents(approved),
                disputed_amount_usd=quantize_cents(disputed),
                expected_amount_usd=contractual_base,
                claimed_amount_usd=claimed_total,
                detected_fault_classes=faults,
                reason_codes=reasons,
                decided_at_utc=claim.submitted_at_utc,
            )

        decisions = [decisions_by_orig_idx[idx] for idx in range(len(claims))]
        return SystemEvaluationOutput(
            system_name=self.system_name,
            decisions=decisions,
            drift_alerts=[],
            period_accrual_estimates={k: quantize_cents(v) for k, v in period_accruals.items()},
            late_compensation_handled_shipments=set(),
            closed_period_mutations=0,
            vouchered_ap_total_usd=quantize_cents(vouchered_total),
        )


class ProposedEbfaFcdgSystem:
    """Proposed SUT: Bi-Temporal Shadow Accrual + Plane 1 Voucher Subledger + Plane 2 Drift."""

    def __init__(
        self,
        underbill_tolerance_usd: Decimal = Decimal("1.00"),
        overbill_tolerance_usd: Decimal = Decimal("0.00"),
        allow_geofence_fallback: bool = False,
        geofence_yard_buffer_min: int = 32,
        dwell_clock_tolerance_min: int = 0,
        drift_window_days: int = 60,
        drift_min_cohort_shipments: int = 20,
        drift_z_threshold: float = 2.8,
        use_exact_binomial_bonferroni: bool = True,
        family_wise_alpha: float = 0.05,
        exact_p_threshold: float | None = None,
        detector_mode: DetectorMode = "auto",
        baseline_mode: BaselineMode = "global",
        hierarchical_vendor_rollup: bool = False,
        rollup_kl_multiplier: float = 1.0,
        system_name: str = "Proposed SUT (EBFA + Dual-Plane FCDG)",
    ) -> None:
        self.system_name = system_name
        self.allow_geofence_fallback = allow_geofence_fallback
        self.geofence_yard_buffer_min = geofence_yard_buffer_min
        self.builder = ShadowInvoiceBuilder(
            allow_geofence_fallback=allow_geofence_fallback,
            geofence_yard_buffer_min=geofence_yard_buffer_min,
        )
        self.matcher = Plane1Matcher(
            underbill_tolerance_usd=underbill_tolerance_usd,
            overbill_tolerance_usd=overbill_tolerance_usd,
            allow_geofence_fallback=allow_geofence_fallback,
            geofence_yard_buffer_min=geofence_yard_buffer_min,
            dwell_clock_tolerance_min=dwell_clock_tolerance_min,
        )
        self.drift_engine = Plane2DriftEngine(
            window_days=drift_window_days,
            min_cohort_shipments=drift_min_cohort_shipments,
            z_threshold=drift_z_threshold,
            use_exact_binomial_bonferroni=use_exact_binomial_bonferroni,
            family_wise_alpha=family_wise_alpha,
            exact_p_threshold=exact_p_threshold,
            detector_mode=detector_mode,
            baseline_mode=baseline_mode,
            hierarchical_vendor_rollup=hierarchical_vendor_rollup,
            rollup_kl_multiplier=rollup_kl_multiplier,
        )

    def evaluate(
        self,
        contracts_by_shipment: Mapping[str, RateContractSnapshot],
        events_by_shipment: Mapping[str, Sequence[PhysicalEvidenceEvent]],
        claims: Sequence[CarrierInvoiceClaim],
    ) -> SystemEvaluationOutput:
        """Execute chronological bi-temporal accrual, voucher clearing, & drift monitoring."""
        self.matcher.reset()
        ledger = AccrualLedger(
            allow_geofence_fallback=self.allow_geofence_fallback,
            geofence_yard_buffer_min=self.geofence_yard_buffer_min,
        )
        shadows_by_shipment: dict[str, ShadowInvoice] = {}
        late_events_by_period: dict[str, list[tuple[str, PhysicalEvidenceEvent]]] = {}
        shipments_by_exec_period: dict[
            str, list[tuple[str, ShadowInvoice, list[PhysicalEvidenceEvent]]]
        ] = {}
        initial_shadow_hashes: dict[str, str] = {}
        all_timeline_periods: set[str] = set()

        for shp_id, contract in contracts_by_shipment.items():
            evs = events_by_shipment.get(shp_id, ())
            if not evs:
                continue
            on_time_cand = [
                ev
                for ev in evs
                if f"{ev.ingested_timestamp_utc.year:04d}-{ev.ingested_timestamp_utc.month:02d}"
                <= _fiscal_period_from_events(evs)
            ]
            ship_period = _fiscal_period_from_events(on_time_cand if on_time_cand else evs)
            all_timeline_periods.add(ship_period)

            on_time: list[PhysicalEvidenceEvent] = []
            for ev in evs:
                ing_p = (
                    f"{ev.ingested_timestamp_utc.year:04d}-"
                    f"{ev.ingested_timestamp_utc.month:02d}"
                )
                if ing_p > ship_period:
                    late_events_by_period.setdefault(ing_p, []).append((shp_id, ev))
                    all_timeline_periods.add(ing_p)
                else:
                    on_time.append(ev)

            if not on_time:
                # If every event for a month-end load ingested post-close, shift initial
                # recognition to earliest ingestion period so no future events leak pre-close.
                first_ing = min(ev.ingested_timestamp_utc for ev in evs)
                ship_period = f"{first_ing.year:04d}-{first_ing.month:02d}"
                all_timeline_periods.add(ship_period)
                late_events_by_period = {
                    kp: [(sid, e) for sid, e in v if sid != shp_id]
                    for kp, v in late_events_by_period.items()
                }
                for ev in evs:
                    ing_p = (
                        f"{ev.ingested_timestamp_utc.year:04d}-"
                        f"{ev.ingested_timestamp_utc.month:02d}"
                    )
                    if ing_p > ship_period:
                        late_events_by_period.setdefault(ing_p, []).append((shp_id, ev))
                        all_timeline_periods.add(ing_p)
                    else:
                        on_time.append(ev)

            shadow = self.builder.build(
                contract=contract,
                events=on_time,
                fiscal_period=ship_period,
            )
            shadows_by_shipment[shp_id] = shadow
            initial_shadow_hashes[shp_id] = hashlib.sha256(
                shadow.model_dump_json().encode("utf-8")
            ).hexdigest()
            shipments_by_exec_period.setdefault(ship_period, []).append((shp_id, shadow, on_time))

        claims_by_period: dict[str, list[tuple[int, CarrierInvoiceClaim]]] = {}
        decisions_by_orig_idx: dict[int, MatchDecision] = {}
        for orig_idx, claim in enumerate(claims):
            if (
                claim.shipment_id not in contracts_by_shipment
                or claim.shipment_id not in shadows_by_shipment
            ):
                decisions_by_orig_idx[orig_idx] = _orphan_claim_decision(claim)
                continue
            inv_p = f"{claim.submitted_at_utc.year:04d}-{claim.submitted_at_utc.month:02d}"
            claims_by_period.setdefault(inv_p, []).append((orig_idx, claim))
            all_timeline_periods.add(inv_p)

        # Interleaved chronological fiscal-period execution:
        # Within open period `p`: (1) register period-`p` shadow accruals, (2) post compensating
        # adjustments for late telemetry ingested in `p`, (3) match & clear EDI 210 claims
        # submitted in `p` into double-entry AP/Dispute Reserve/Variance, then (4) close `p`!
        late_handled: set[str] = set()
        for period in sorted(all_timeline_periods):
            for _shp_id, shadow, on_time in shipments_by_exec_period.get(period, ()):
                ledger.register_shadow_invoice(shadow, initial_events=on_time)

            period_late = sorted(
                late_events_by_period.get(period, ()),
                key=lambda item: (item[1].ingested_timestamp_utc, item[1].event_id),
            )
            for shp_id, late_ev in period_late:
                closed_shadow = shadows_by_shipment[shp_id]
                contract = contracts_by_shipment[shp_id]
                target_open = (
                    period
                    if not ledger.is_period_closed(period)
                    else _next_fiscal_period(period)
                )
                ledger.record_late_evidence(
                    event=late_ev,
                    closed_shadow=closed_shadow,
                    contract=contract,
                    open_fiscal_period=target_open,
                )
                if late_ev.event_type == EvidenceEventType.DOCK_OUT:
                    late_handled.add(shp_id)

            period_claims = sorted(
                claims_by_period.get(period, ()),
                key=lambda pair: (pair[1].submitted_at_utc, pair[0]),
            )
            for orig_idx, claim in period_claims:
                contract = contracts_by_shipment[claim.shipment_id]
                shadow = shadows_by_shipment[claim.shipment_id]
                evs = events_by_shipment[claim.shipment_id]
                decision = self.matcher.match(
                    claim=claim,
                    shadow=shadow,
                    contract=contract,
                    events=evs,
                )
                decisions_by_orig_idx[orig_idx] = decision
                post_p = (
                    period
                    if not ledger.is_period_closed(period)
                    else _next_fiscal_period(period)
                )
                ledger.record_settlement_decision(decision, fiscal_period=post_p)

            ledger.close_period(period)

        decisions = [decisions_by_orig_idx[idx] for idx in range(len(claims))]
        approved_claims = [
            c
            for c, d in zip(claims, decisions, strict=True)
            if d.status == MatchStatus.AUTO_APPROVED
        ]

        drift_alerts = self.drift_engine.evaluate_stream(
            approved_claims=approved_claims,
            events_by_shipment=events_by_shipment,
        )

        all_periods = sorted({e.fiscal_period for e in ledger.entries()})
        period_accruals = {
            p: ledger.account_balance(AccountCode.FREIGHT_EXPENSE, fiscal_period=p)
            for p in all_periods
        }

        closed_mutations = ledger.closed_period_mutations
        ledger_hashes: Mapping[str, str] = getattr(ledger, "_shadow_hashes", {})
        for shp_id, closed_shadow in shadows_by_shipment.items():
            if ledger.is_period_closed(closed_shadow.fiscal_period):
                cur_hash = hashlib.sha256(
                    closed_shadow.model_dump_json().encode("utf-8")
                ).hexdigest()
                registered_hash = ledger_hashes.get(shp_id, initial_shadow_hashes[shp_id])
                if cur_hash != initial_shadow_hashes[shp_id] or cur_hash != registered_hash:
                    closed_mutations += 1

        return SystemEvaluationOutput(
            system_name=self.system_name,
            decisions=decisions,
            drift_alerts=drift_alerts,
            period_accrual_estimates=period_accruals,
            late_compensation_handled_shipments=late_handled,
            closed_period_mutations=closed_mutations,
            ledger_trial_balance_zero=ledger.trial_balance_is_zero(),
            ledger_hash_chain_valid=ledger.verify_hash_chain(),
            vouchered_ap_total_usd=ledger.account_balance(AccountCode.ACCOUNTS_PAYABLE),
            dispute_reserve_total_usd=ledger.account_balance(AccountCode.DISPUTE_HOLD_RESERVE),
            open_accrual_total_usd=ledger.account_balance(AccountCode.ACCRUED_FREIGHT_LIABILITY),
            purchase_price_variance_total_usd=ledger.account_balance(
                AccountCode.PURCHASE_PRICE_VARIANCE
            ),
        )
