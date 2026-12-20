"""Plane 1 Synchronous 4-Way Settlement Matcher (Gate 4 — Cumulative Voucher State Machine).

Enforces:
1. Cumulative vouchered-dollar deduplication & composite idempotency across EDI 210 / PDF
   channels: blocks unedited resends, split/superset double-billing, subset post-short-pay
   double-pay exploits, and intra-claim duplicate codes while disbursing strictly incremental
   newly verified dollars on corrected rebills (`approved + prior_credit + disputed == claimed`).
2. Exact Decimal EIA fuel-surcharge formula verification with asymmetric tolerances (Class A).
3. Facility-scoped physical evidence verification for LNH (`POD_SIGNED`) and `DET`/`LMP`/`LFG`
   accessorials (blocks Class B and supports multi-stop detention + non-oracle ELD fallback).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from fcdg.schemas import (
    CarrierInvoiceClaim,
    ChargeCode,
    EvidenceEventType,
    FaultClass,
    LineItem,
    MatchDecision,
    MatchStatus,
    PhysicalEvidenceEvent,
    RateContractSnapshot,
    ShadowInvoice,
    quantize_cents,
)
from fcdg.shadow_builder import compute_verified_detention_by_facility

ClaimSignature = tuple[tuple[str, str, str, tuple[str, ...]], ...]
SettledChargeKey = tuple[str, str, str, str, tuple[str, ...]]

_SHIPMENT_SINGLETON_CHARGES: frozenset[ChargeCode] = frozenset(
    {ChargeCode.LINEHAUL, ChargeCode.FUEL_SURCHARGE}
)


def _claim_signature(claim: CarrierInvoiceClaim) -> ClaimSignature:
    """Build order-independent, cent-normalized canonical signature of a claim's line items."""
    return tuple(
        sorted(
            (
                li.charge_code.value,
                str(quantize_cents(li.amount_usd)),
                li.facility_id.strip().upper(),
                tuple(sorted(li.evidence_event_ids)),
            )
            for li in claim.line_items
        )
    )


def _validate_match_inputs(
    claim: CarrierInvoiceClaim,
    shadow: ShadowInvoice,
    contract: RateContractSnapshot,
    events: Sequence[PhysicalEvidenceEvent],
) -> None:
    """Enforce consistent shipment and carrier wiring across all 4-way match inputs."""
    if claim.shipment_id != shadow.shipment_id:
        raise ValueError(
            f"Claim shipment_id {claim.shipment_id} does not match shadow shipment_id "
            f"{shadow.shipment_id}."
        )
    if claim.carrier_scac != contract.carrier_scac:
        raise ValueError(
            f"Claim carrier_scac {claim.carrier_scac} does not match contract carrier_scac "
            f"{contract.carrier_scac}."
        )
    mismatched = sorted(
        {ev.shipment_id for ev in events if ev.shipment_id != claim.shipment_id}
    )
    if mismatched:
        raise ValueError(
            f"Events shipment_ids {mismatched} do not match claim shipment_id "
            f"{claim.shipment_id}."
        )


@dataclass
class _EvaluationState:
    approved_total: Decimal = Decimal("0.00")
    prior_credit_total: Decimal = Decimal("0.00")
    disputed_total: Decimal = Decimal("0.00")
    faults: list[FaultClass] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    has_short_pay: bool = False
    has_dispute_hold: bool = False
    has_open_dispute: bool = False
    duplicate_item_count: int = 0
    intra_duplicate_count: int = 0
    newly_vouchered: list[tuple[Sequence[SettledChargeKey], Decimal]] = field(
        default_factory=list
    )

    def add_fault(self, fault: FaultClass | None) -> None:
        if fault is not None and fault not in self.faults:
            self.faults.append(fault)


class Plane1Matcher:
    """Synchronous 4-way matcher enforcing exact EIA FSC, zero-tolerance accessorials & dedup."""

    def __init__(
        self,
        underbill_tolerance_usd: Decimal = Decimal("1.00"),
        overbill_tolerance_usd: Decimal = Decimal("0.00"),
        allow_geofence_fallback: bool = False,
        geofence_yard_buffer_min: int = 32,
        dwell_clock_tolerance_min: int = 0,
    ) -> None:
        self.underbill_tolerance_usd = underbill_tolerance_usd
        self.overbill_tolerance_usd = overbill_tolerance_usd
        self.allow_geofence_fallback = allow_geofence_fallback
        self.geofence_yard_buffer_min = geofence_yard_buffer_min
        self.dwell_clock_tolerance_min = dwell_clock_tolerance_min
        self._seen_claim_signatures: set[tuple[str, ClaimSignature]] = set()
        self._vouchered_by_key: dict[SettledChargeKey, Decimal] = {}
        self._open_dispute_shipments: set[tuple[str, str, str]] = set()

    def reset(self) -> None:
        """Reset processed idempotency and vouchered-charge registries for isolated runs."""
        self._seen_claim_signatures.clear()
        self._vouchered_by_key.clear()
        self._open_dispute_shipments.clear()

    def _norm_header(self, claim: CarrierInvoiceClaim) -> tuple[str, str, str]:
        return (
            claim.carrier_scac.strip().upper(),
            claim.bol_number.strip().upper(),
            claim.shipment_id.strip().upper(),
        )

    def _resolve_detention_stop(
        self,
        item: LineItem,
        event_by_id: Mapping[str, PhysicalEvidenceEvent],
        det_by_fac: Mapping[str, tuple[Decimal, list[str]]],
    ) -> tuple[str | None, Decimal, list[str], bool]:
        """Resolve a claimed DET line item to a single facility stop and verify evidence."""
        if not item.evidence_event_ids or not all(
            eid in event_by_id for eid in item.evidence_event_ids
        ):
            return None, Decimal("0.00"), [], False

        cited_events = [event_by_id[eid] for eid in item.evidence_event_ids]
        cited_facs = {ev.facility_id for ev in cited_events}
        if len(cited_facs) != 1:
            return None, Decimal("0.00"), [], False
        target_fac = next(iter(cited_facs))
        if item.facility_id and item.facility_id != target_fac:
            return target_fac, Decimal("0.00"), [], False

        fac_entry = det_by_fac.get(target_fac)
        if fac_entry is None:
            return target_fac, Decimal("0.00"), [], False
        fac_det_usd, fac_verified_ids = fac_entry
        if fac_det_usd <= Decimal("0.00"):
            return target_fac, Decimal("0.00"), fac_verified_ids, False

        cited_id_set = set(item.evidence_event_ids)
        if set(fac_verified_ids).issubset(cited_id_set):
            return target_fac, fac_det_usd, fac_verified_ids, True

        # Non-oracle ELD fallback: when internal WMS dropped DOCK_OUT, carrier legitimately
        # cites its dock check-in (DOCK_IN) or geofence arrival (GEOFENCE_IN) at target_fac.
        if self.allow_geofence_fallback:
            verified_types = {event_by_id[eid].event_type for eid in fac_verified_ids}
            cited_types = {ev.event_type for ev in cited_events}
            used_geofence_fallback = EvidenceEventType.GEOFENCE_IN in verified_types
            has_arrival_anchor = bool(
                cited_types & {EvidenceEventType.DOCK_IN, EvidenceEventType.GEOFENCE_IN}
            )
            if used_geofence_fallback and has_arrival_anchor:
                return target_fac, fac_det_usd, fac_verified_ids, True

        return target_fac, fac_det_usd, fac_verified_ids, False

    def _settled_keys_for_item(
        self,
        claim: CarrierInvoiceClaim,
        item: LineItem,
        resolved_fac: str | None = None,
        verified_det_ids: Sequence[str] = (),
    ) -> list[SettledChargeKey]:
        scac, bol, shp = self._norm_header(claim)
        if item.charge_code in _SHIPMENT_SINGLETON_CHARGES:
            return [(scac, bol, shp, item.charge_code.value, ())]

        ev_sig = tuple(sorted(item.evidence_event_ids))
        keys: list[SettledChargeKey] = [(scac, bol, shp, item.charge_code.value, ev_sig)]
        if item.charge_code == ChargeCode.DETENTION:
            if resolved_fac:
                fac_key: SettledChargeKey = (
                    scac,
                    bol,
                    shp,
                    item.charge_code.value,
                    (f"FAC:{resolved_fac}",),
                )
                if fac_key not in keys:
                    keys.append(fac_key)
            if verified_det_ids:
                verified_sig = tuple(sorted(verified_det_ids))
                ver_key: SettledChargeKey = (
                    scac,
                    bol,
                    shp,
                    item.charge_code.value,
                    verified_sig,
                )
                if ver_key not in keys:
                    keys.append(ver_key)
        return keys

    def _prior_vouchered_for_keys(self, keys: Sequence[SettledChargeKey]) -> Decimal:
        if not keys:
            return Decimal("0.00")
        return max(
            (self._vouchered_by_key.get(k, Decimal("0.00")) for k in keys),
            default=Decimal("0.00"),
        )

    def _apply_tolerance_band(
        self,
        state: _EvaluationState,
        item: LineItem,
        expected_usd: Decimal,
        *,
        overbill_tol: Decimal,
        underbill_tol: Decimal,
        overbill_reason_prefix: str,
        underbill_reason_prefix: str,
        overbill_fault: FaultClass | None,
        underbill_fault: FaultClass | None,
        item_keys: Sequence[SettledChargeKey],
        prior_vouchered: Decimal = Decimal("0.00"),
    ) -> None:
        delta = item.amount_usd - expected_usd
        if delta > overbill_tol:
            payable_target = expected_usd
            inc_approve = max(Decimal("0.00"), payable_target - prior_vouchered)
            prior_credit = min(payable_target, prior_vouchered)
            state.approved_total += inc_approve
            state.prior_credit_total += prior_credit
            state.disputed_total += delta
            state.add_fault(overbill_fault)
            state.has_short_pay = True
            state.has_open_dispute = True
            state.reasons.append(f"{overbill_reason_prefix}:{delta}")
            if inc_approve > Decimal("0.00"):
                state.newly_vouchered.append((item_keys, payable_target))
        elif delta < -underbill_tol:
            inc_approve = max(Decimal("0.00"), item.amount_usd - prior_vouchered)
            prior_credit = min(item.amount_usd, prior_vouchered)
            state.approved_total += inc_approve
            state.prior_credit_total += prior_credit
            state.add_fault(underbill_fault)
            state.has_dispute_hold = True
            state.has_open_dispute = True
            state.reasons.append(f"{underbill_reason_prefix}:{delta}")
            if inc_approve > Decimal("0.00"):
                state.newly_vouchered.append((item_keys, item.amount_usd))
        else:
            inc_approve = max(Decimal("0.00"), item.amount_usd - prior_vouchered)
            prior_credit = min(item.amount_usd, prior_vouchered)
            state.approved_total += inc_approve
            state.prior_credit_total += prior_credit
            if inc_approve > Decimal("0.00"):
                state.newly_vouchered.append((item_keys, item.amount_usd))

    def match(
        self,
        claim: CarrierInvoiceClaim,
        shadow: ShadowInvoice,
        contract: RateContractSnapshot,
        events: Sequence[PhysicalEvidenceEvent],
    ) -> MatchDecision:
        """Evaluate an incoming EDI 210 claim against shadow accrual, contract, and evidence."""
        _validate_match_inputs(claim, shadow, contract, events)
        claimed_total = claim.total_claimed_usd()

        if not claim.line_items:
            return MatchDecision(
                invoice_number=claim.invoice_number,
                shipment_id=claim.shipment_id,
                idempotency_key=claim.idempotency_key,
                status=MatchStatus.DISPUTE_HOLD,
                approved_amount_usd=Decimal("0.00"),
                disputed_amount_usd=Decimal("0.00"),
                expected_amount_usd=shadow.total_expected_usd,
                claimed_amount_usd=Decimal("0.00"),
                prior_vouchered_credit_usd=Decimal("0.00"),
                detected_fault_classes=[],
                reason_codes=["EMPTY_INVOICE_LINE_ITEMS"],
                decided_at_utc=claim.submitted_at_utc,
            )

        claim_sig = _claim_signature(claim)

        # 1. Exact unedited resubmission check (blocks Class D1 even after prior holds)
        if (claim.idempotency_key, claim_sig) in self._seen_claim_signatures:
            return MatchDecision(
                invoice_number=claim.invoice_number,
                shipment_id=claim.shipment_id,
                idempotency_key=claim.idempotency_key,
                status=MatchStatus.DUPLICATE_REJECTED,
                approved_amount_usd=Decimal("0.00"),
                disputed_amount_usd=claimed_total,
                expected_amount_usd=shadow.total_expected_usd,
                claimed_amount_usd=claimed_total,
                prior_vouchered_credit_usd=Decimal("0.00"),
                detected_fault_classes=[FaultClass.CLASS_D_DUPLICATE_CLAIM],
                reason_codes=["DUPLICATE_COMPOSITE_IDEMPOTENCY_KEY"],
                decided_at_utc=claim.submitted_at_utc,
            )

        # Restrict physical evidence visibility to events already ingested by claim receipt time
        available_events = [
            ev
            for ev in events
            if ev.shipment_id == claim.shipment_id
            and ev.ingested_timestamp_utc <= claim.submitted_at_utc
        ]
        event_by_id = {ev.event_id: ev for ev in available_events}
        has_pod_signed = any(
            ev.event_type == EvidenceEventType.POD_SIGNED for ev in available_events
        )

        expected_lnh = contract.expected_linehaul_usd()
        expected_fsc = contract.expected_fsc_usd()
        det_by_fac = compute_verified_detention_by_facility(
            contract,
            available_events,
            allow_geofence_fallback=self.allow_geofence_fallback,
            geofence_yard_buffer_min=self.geofence_yard_buffer_min,
        )
        verified_det_total = quantize_cents(
            sum((amt for amt, _ids in det_by_fac.values()), Decimal("0.00"))
        )
        shadow_other_total = quantize_cents(
            sum(
                (
                    li.amount_usd
                    for li in shadow.line_items
                    if li.charge_code
                    not in {
                        ChargeCode.LINEHAUL,
                        ChargeCode.FUEL_SURCHARGE,
                        ChargeCode.DETENTION,
                    }
                    and bool(li.evidence_event_ids)
                ),
                Decimal("0.00"),
            )
        )
        det_skew_tol_usd = (
            quantize_cents(
                (Decimal(self.dwell_clock_tolerance_min) / Decimal("60"))
                * contract.detention_rate_per_hour
            )
            if self.dwell_clock_tolerance_min > 0
            else Decimal("0.00")
        )
        expected_total = quantize_cents(
            expected_lnh + expected_fsc + verified_det_total + shadow_other_total
        )
        shadow_by_code = {item.charge_code: item for item in shadow.line_items}

        shp_header_key = self._norm_header(claim)
        is_rebill_for_open_dispute = shp_header_key in self._open_dispute_shipments

        state = _EvaluationState()
        seen_slots_in_claim: set[tuple[ChargeCode, str]] = set()

        for item in claim.line_items:
            resolved_fac: str | None = None
            fac_det_usd = Decimal("0.00")
            fac_det_ids: list[str] = []
            det_is_valid = False
            if item.charge_code == ChargeCode.DETENTION:
                resolved_fac, fac_det_usd, fac_det_ids, det_is_valid = (
                    self._resolve_detention_stop(item, event_by_id, det_by_fac)
                )

            if item.charge_code in _SHIPMENT_SINGLETON_CHARGES:
                slot = (item.charge_code, "")
                if slot in seen_slots_in_claim:
                    state.intra_duplicate_count += 1
                    state.disputed_total += item.amount_usd
                    state.add_fault(FaultClass.CLASS_D_DUPLICATE_CLAIM)
                    state.has_short_pay = True
                    state.has_open_dispute = True
                    state.reasons.append(f"INTRA_CLAIM_DUPLICATE_CODE:{item.charge_code.value}")
                    continue
                seen_slots_in_claim.add(slot)
            elif item.charge_code == ChargeCode.DETENTION:
                det_slot_tag = (
                    f"FAC:{resolved_fac}"
                    if resolved_fac is not None
                    else ",".join(sorted(item.evidence_event_ids))
                )
                slot = (ChargeCode.DETENTION, det_slot_tag)
                if slot in seen_slots_in_claim:
                    state.intra_duplicate_count += 1
                    state.disputed_total += item.amount_usd
                    state.add_fault(FaultClass.CLASS_D_DUPLICATE_CLAIM)
                    state.has_short_pay = True
                    state.has_open_dispute = True
                    state.reasons.append("INTRA_CLAIM_DUPLICATE_CODE:DET")
                    continue
                seen_slots_in_claim.add(slot)

            item_keys = self._settled_keys_for_item(
                claim,
                item,
                resolved_fac=resolved_fac if det_is_valid else None,
                verified_det_ids=fac_det_ids if det_is_valid else (),
            )
            prior_vouchered = self._prior_vouchered_for_keys(item_keys)
            if prior_vouchered > Decimal("0.00") and not is_rebill_for_open_dispute:
                state.duplicate_item_count += 1
                state.disputed_total += item.amount_usd
                state.add_fault(FaultClass.CLASS_D_DUPLICATE_CLAIM)
                state.has_short_pay = True
                state.reasons.append(f"DUPLICATE_SETTLED_CHARGE:{item.charge_code.value}")
                continue

            if item.charge_code == ChargeCode.LINEHAUL:
                if not has_pod_signed:
                    state.disputed_total += item.amount_usd
                    state.has_dispute_hold = True
                    state.has_open_dispute = True
                    state.reasons.append("LNH_MISSING_POD_EVIDENCE")
                else:
                    self._apply_tolerance_band(
                        state,
                        item,
                        expected_lnh,
                        overbill_tol=self.overbill_tolerance_usd,
                        underbill_tol=self.underbill_tolerance_usd,
                        overbill_reason_prefix="LNH_OVERBILL",
                        underbill_reason_prefix="LNH_UNDERBILL_OUT_OF_BAND",
                        overbill_fault=None,
                        underbill_fault=None,
                        item_keys=item_keys,
                        prior_vouchered=prior_vouchered,
                    )

            elif item.charge_code == ChargeCode.FUEL_SURCHARGE:
                self._apply_tolerance_band(
                    state,
                    item,
                    expected_fsc,
                    overbill_tol=self.overbill_tolerance_usd,
                    underbill_tol=self.underbill_tolerance_usd,
                    overbill_reason_prefix="FSC_STALE_EIA_OVERBILL",
                    underbill_reason_prefix="FSC_STALE_EIA_UNDERBILL",
                    overbill_fault=FaultClass.CLASS_A_STALE_FSC,
                    underbill_fault=FaultClass.CLASS_A_STALE_FSC,
                    item_keys=item_keys,
                    prior_vouchered=prior_vouchered,
                )

            elif item.charge_code == ChargeCode.DETENTION:
                if not det_is_valid or fac_det_usd <= Decimal("0.00"):
                    state.disputed_total += item.amount_usd
                    state.add_fault(FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL)
                    state.has_short_pay = True
                    state.has_open_dispute = True
                    state.reasons.append(f"DET_UNVERIFIED_DWELL:{item.amount_usd}")
                else:
                    self._apply_tolerance_band(
                        state,
                        item,
                        fac_det_usd,
                        overbill_tol=self.overbill_tolerance_usd + det_skew_tol_usd,
                        underbill_tol=self.underbill_tolerance_usd + det_skew_tol_usd,
                        overbill_reason_prefix="DET_RATE_OVERBILL",
                        underbill_reason_prefix="DET_UNDERBILL_OUT_OF_BAND",
                        overbill_fault=FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL,
                        underbill_fault=None,
                        item_keys=item_keys,
                        prior_vouchered=prior_vouchered,
                    )

            else:
                shadow_item = shadow_by_code.get(item.charge_code)
                cited_valid = bool(item.evidence_event_ids) and all(
                    eid in event_by_id for eid in item.evidence_event_ids
                )
                if shadow_item is None or not cited_valid:
                    state.disputed_total += item.amount_usd
                    state.add_fault(FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL)
                    state.has_short_pay = True
                    state.has_open_dispute = True
                    state.reasons.append(f"{item.charge_code.value}_UNVERIFIED:{item.amount_usd}")
                else:
                    self._apply_tolerance_band(
                        state,
                        item,
                        shadow_item.amount_usd,
                        overbill_tol=self.overbill_tolerance_usd,
                        underbill_tol=self.underbill_tolerance_usd,
                        overbill_reason_prefix=f"{item.charge_code.value}_OVERBILL",
                        underbill_reason_prefix=f"{item.charge_code.value}_UNDERBILL_OUT_OF_BAND",
                        overbill_fault=FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL,
                        underbill_fault=None,
                        item_keys=item_keys,
                        prior_vouchered=prior_vouchered,
                    )

        self._seen_claim_signatures.add((claim.idempotency_key, claim_sig))

        # Block subset post-short-pay double-pay exploit: if a rebill merely drops disputed lines
        # and restates already-vouchered charges with $0.00 new payable value, reject as duplicate.
        if (
            state.prior_credit_total > Decimal("0.00")
            and state.approved_total == Decimal("0.00")
            and state.disputed_total == Decimal("0.00")
        ):
            return MatchDecision(
                invoice_number=claim.invoice_number,
                shipment_id=claim.shipment_id,
                idempotency_key=claim.idempotency_key,
                status=MatchStatus.DUPLICATE_REJECTED,
                approved_amount_usd=Decimal("0.00"),
                disputed_amount_usd=claimed_total,
                expected_amount_usd=expected_total,
                claimed_amount_usd=claimed_total,
                prior_vouchered_credit_usd=Decimal("0.00"),
                detected_fault_classes=[FaultClass.CLASS_D_DUPLICATE_CLAIM],
                reason_codes=["DUPLICATE_ALREADY_VOUCHERED_SUBSET"],
                decided_at_utc=claim.submitted_at_utc,
            )

        all_items_duplicate = (
            state.duplicate_item_count + state.intra_duplicate_count == len(claim.line_items)
        )
        if all_items_duplicate:
            status = MatchStatus.DUPLICATE_REJECTED
        else:
            # Record cumulative vouchered dollars for all newly approved charges immediately
            for keys, target_vouchered in state.newly_vouchered:
                for k in keys:
                    prev_v = self._vouchered_by_key.get(k, Decimal("0.00"))
                    if target_vouchered > prev_v:
                        self._vouchered_by_key[k] = quantize_cents(target_vouchered)

            if state.has_open_dispute:
                self._open_dispute_shipments.add(shp_header_key)
            elif is_rebill_for_open_dispute and state.approved_total > Decimal("0.00"):
                self._open_dispute_shipments.discard(shp_header_key)

            if state.has_short_pay:
                status = MatchStatus.SHORT_PAY_PENDING
            elif state.has_dispute_hold:
                status = MatchStatus.DISPUTE_HOLD
            else:
                status = MatchStatus.AUTO_APPROVED

        return MatchDecision(
            invoice_number=claim.invoice_number,
            shipment_id=claim.shipment_id,
            idempotency_key=claim.idempotency_key,
            status=status,
            approved_amount_usd=quantize_cents(state.approved_total),
            disputed_amount_usd=quantize_cents(state.disputed_total),
            expected_amount_usd=expected_total,
            claimed_amount_usd=claimed_total,
            prior_vouchered_credit_usd=quantize_cents(state.prior_credit_total),
            detected_fault_classes=state.faults,
            reason_codes=state.reasons,
            decided_at_utc=claim.submitted_at_utc,
        )
