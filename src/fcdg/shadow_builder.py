"""EBFA Deterministic Shadow Invoice Builder (Gate 4 — Plane 1 Accrual Foundation).

Computes expected freight settlement strictly from an immutable
`RateContractSnapshot` and append-only `PhysicalEvidenceEvent` records using
exact `Decimal` cent arithmetic before any EDI 210 carrier invoice arrives.
Groups dock and geofence telemetry strictly by `(shipment_id, facility_id)` so
multi-stop shipments never conflate highway transit time with dock dwell.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, timedelta
from decimal import Decimal

from fcdg.schemas import (
    ChargeCode,
    EvidenceEventType,
    LineItem,
    PhysicalEvidenceEvent,
    RateContractSnapshot,
    ShadowInvoice,
    quantize_cents,
)


def sort_evidence_events(
    events: Sequence[PhysicalEvidenceEvent],
) -> list[PhysicalEvidenceEvent]:
    """Order physical evidence deterministically by event time, ingestion time, and event ID."""
    return sorted(
        events,
        key=lambda ev: (ev.event_timestamp_utc, ev.ingested_timestamp_utc, ev.event_id),
    )


def compute_verified_detention_by_facility(
    contract: RateContractSnapshot,
    events: Sequence[PhysicalEvidenceEvent],
    allow_geofence_fallback: bool = False,
    geofence_yard_buffer_min: int = 32,
) -> dict[str, tuple[Decimal, list[str]]]:
    """Compute verified detention USD and qualifying event IDs independently per `facility_id`."""
    sorted_events = sort_evidence_events(events)
    events_by_fac: dict[str, list[PhysicalEvidenceEvent]] = {}
    for ev in sorted_events:
        events_by_fac.setdefault(ev.facility_id, []).append(ev)

    result: dict[str, tuple[Decimal, list[str]]] = {}
    for fac_id, fac_events in events_by_fac.items():
        dock_in: PhysicalEvidenceEvent | None = None
        dock_out: PhysicalEvidenceEvent | None = None
        geo_in: PhysicalEvidenceEvent | None = None
        geo_out: PhysicalEvidenceEvent | None = None
        for ev in fac_events:
            if ev.event_type == EvidenceEventType.DOCK_IN:
                if dock_in is None:
                    dock_in = ev
            elif ev.event_type == EvidenceEventType.DOCK_OUT:
                dock_out = ev
            elif ev.event_type == EvidenceEventType.GEOFENCE_IN:
                if geo_in is None:
                    geo_in = ev
            elif ev.event_type == EvidenceEventType.GEOFENCE_OUT:
                geo_out = ev

        if dock_in is not None and dock_out is not None:
            dwell_seconds = (
                dock_out.event_timestamp_utc - dock_in.event_timestamp_utc
            ).total_seconds()
            dwell_minutes = max(0, int(dwell_seconds // 60))
            ev_ids = [dock_in.event_id, dock_out.event_id]
        elif allow_geofence_fallback and geo_in is not None and geo_out is not None:
            raw_geo_seconds = (
                geo_out.event_timestamp_utc - geo_in.event_timestamp_utc
            ).total_seconds()
            dwell_minutes = max(0, int(raw_geo_seconds // 60) - geofence_yard_buffer_min)
            ev_ids = [geo_in.event_id, geo_out.event_id]
        else:
            continue

        billable_minutes = max(0, dwell_minutes - contract.free_detention_minutes)
        if billable_minutes <= 0:
            continue

        amount = quantize_cents(
            (Decimal(billable_minutes) / Decimal("60")) * contract.detention_rate_per_hour
        )
        if amount > Decimal("0.00"):
            result[fac_id] = (amount, ev_ids)

    return result


def compute_verified_detention(
    contract: RateContractSnapshot,
    events: Sequence[PhysicalEvidenceEvent],
    allow_geofence_fallback: bool = False,
    geofence_yard_buffer_min: int = 32,
) -> tuple[Decimal, list[str]]:
    """Compute total verified detention USD and linked event IDs summed across facilities."""
    by_fac = compute_verified_detention_by_facility(
        contract=contract,
        events=events,
        allow_geofence_fallback=allow_geofence_fallback,
        geofence_yard_buffer_min=geofence_yard_buffer_min,
    )
    if not by_fac:
        return Decimal("0.00"), []
    total_usd = quantize_cents(
        sum((amt for amt, _ids in by_fac.values()), Decimal("0.00"))
    )
    all_ids: list[str] = []
    for _amt, ids in by_fac.values():
        all_ids.extend(ids)
    return total_usd, all_ids


class ShadowInvoiceBuilder:
    """Deterministically builds ShadowInvoice accruals from contracts & physical evidence."""

    def __init__(
        self,
        allow_geofence_fallback: bool = False,
        geofence_yard_buffer_min: int = 32,
    ) -> None:
        self.allow_geofence_fallback = allow_geofence_fallback
        self.geofence_yard_buffer_min = geofence_yard_buffer_min

    def build(
        self,
        contract: RateContractSnapshot,
        events: Sequence[PhysicalEvidenceEvent],
        fiscal_period: str,
    ) -> ShadowInvoice:
        """Compute deterministic expected settlement before EDI 210 arrives."""
        if not events:
            raise ValueError("Cannot build ShadowInvoice without PhysicalEvidenceEvent records.")

        shipment_ids = sorted({ev.shipment_id for ev in events})
        if len(shipment_ids) != 1:
            raise ValueError(
                f"Cannot build ShadowInvoice across multiple shipment_ids: {shipment_ids}."
            )
        shipment_id = shipment_ids[0]
        mismatched_scacs = sorted(
            {ev.carrier_scac for ev in events if ev.carrier_scac != contract.carrier_scac}
        )
        if mismatched_scacs:
            raise ValueError(
                f"Evidence carrier_scac {mismatched_scacs} does not match contract "
                f"carrier_scac {contract.carrier_scac}."
            )

        ordered_events = sort_evidence_events(events)
        distinct_facilities = {ev.facility_id for ev in ordered_events}
        is_multistop = len(distinct_facilities) > 1
        tender_ids = [
            ev.event_id
            for ev in ordered_events
            if ev.event_type == EvidenceEventType.TENDER_ACCEPTED
        ]
        pod_ids = [
            ev.event_id for ev in ordered_events if ev.event_type == EvidenceEventType.POD_SIGNED
        ]

        lnh_usd = contract.expected_linehaul_usd()
        fsc_usd = contract.expected_fsc_usd()
        det_by_fac = compute_verified_detention_by_facility(
            contract,
            ordered_events,
            allow_geofence_fallback=self.allow_geofence_fallback,
            geofence_yard_buffer_min=self.geofence_yard_buffer_min,
        )

        line_items: list[LineItem] = [
            LineItem(
                charge_code=ChargeCode.LINEHAUL,
                amount_usd=lnh_usd,
                evidence_event_ids=tender_ids + pod_ids,
            ),
            LineItem(
                charge_code=ChargeCode.FUEL_SURCHARGE,
                amount_usd=fsc_usd,
                evidence_event_ids=tender_ids,
            ),
        ]
        for fac_id, (det_usd, det_ev_ids) in det_by_fac.items():
            line_items.append(
                LineItem(
                    charge_code=ChargeCode.DETENTION,
                    amount_usd=det_usd,
                    evidence_event_ids=det_ev_ids,
                    facility_id=fac_id if is_multistop else "",
                )
            )

        max_ingested = max(ev.ingested_timestamp_utc for ev in events)
        computed_at = (max_ingested + timedelta(minutes=10)).astimezone(UTC)

        return ShadowInvoice(
            shipment_id=shipment_id,
            contract_id=contract.contract_id,
            fiscal_period=fiscal_period,
            computed_at_utc=computed_at,
            line_items=line_items,
        )
