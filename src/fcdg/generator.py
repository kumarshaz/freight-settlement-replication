"""Grounded, Seeded Freight Event & Fault Synthesis Generator (Gate 3).

Generates 100% deterministic, byte-identical append-only JSONL streams anchored
in pinned FMCSA carriers, BTS FAF5 corridors, and U.S. EIA weekly PADD diesel
indices with calibrated Class A, B, C, and D fault injection—including a
de-mirrored continuous boundary-dwell regime (`continuous_boundary_dwell=True`)
spanning the 120-minute contractual cliff with Gaussian clock jitter, non-oracle
carrier event citations, compound faults, and adversarial split/rebill duplicates.
"""

from __future__ import annotations

import hashlib
import json
import logging
import random
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from fcdg.ports import DomainPackAnchorPort, SynthesisConfig
from fcdg.schemas import (
    CarrierInvoiceClaim,
    ChargeCode,
    EvidenceEventType,
    FaultClass,
    GroundTruthLabel,
    LineItem,
    PhysicalEvidenceEvent,
    RateContractSnapshot,
    RunManifest,
    ShadowInvoice,
    quantize_cents,
)

LOGGER = logging.getLogger("fcdg.generator")

BASELINE_LEGIT_DETENTION_PROB = 0.04
UNVERIFIED_DET_AMOUNTS = ("75.00", "112.50", "150.00", "187.50", "225.00")
BOUNDARY_MICRO_DET_OVERBILLS = ("10.00", "12.50", "18.75", "25.00", "37.50")
UNVERIFIED_LMP_AMOUNTS = ("85.00", "125.00", "175.00", "240.00")
LEGIT_PAPER_LMP_AMOUNTS = ("125.00", "150.00", "185.00", "220.00")


@dataclass(frozen=True)
class DomainGenerationProfile:
    """Parameterizes domain-specific rate pegs, telemetry buffers, and audit descriptions."""

    domain_name: str = "us_ftl_freight"
    fsc_peg_price: Decimal = Decimal("1.25")
    fsc_mpg_divisor: Decimal = Decimal("6.0")
    fallback_rate_region: str = "US_AVG"
    stale_min_delta: Decimal = Decimal("0.015")
    stale_balanced_min_delta: Decimal = Decimal("0.004")
    stale_fallback_bump: Decimal = Decimal("0.040")
    stale_unbalanced_bump: Decimal = Decimal("0.080")
    free_detention_minutes: int = 120
    detention_rate_per_hour: Decimal = Decimal("75.00")
    uses_physical_transit_speed: bool = True
    provisioning_hours_range: tuple[int, int] = (1, 4)
    yard_in_min_range: tuple[int, int] = (10, 25)
    yard_out_min_range: tuple[int, int] = (8, 20)
    default_yard_buffer_min: int = 32
    legacy_flat_surcharge_per_unit: Decimal = Decimal("0.40")
    supports_paper_lumper_receipts: bool = True
    class_a_note: str = "Stale prior-week EIA diesel index applied to FSC."
    class_b_note: str = "Unverified DET/LMP billed without qualifying dwell evidence."
    class_c_note: str = "Incremental Class C Carrier x Facility accessorial creep."
    class_d1_note: str = "Duplicate EDI 210/PDF claim sharing composite idempotency_key."
    class_d2_note: str = "DOCK_OUT ingested after fiscal close; requires open-period comp."
    supplemental_note: str = "Legitimate supplemental DET invoice sharing (SCAC, BOL)."


FREIGHT_PROFILE = DomainGenerationProfile()


def _facility_baseline_prob(
    lane_idx: int,
    heterogeneous: bool,
    lane_override: object = None,
) -> float:
    """Return structural facility detention/overage baseline grounded in ATRI/LBNL."""
    if not heterogeneous:
        return BASELINE_LEGIT_DETENTION_PROB
    if isinstance(lane_override, (int, float, Decimal)):
        return float(lane_override)
    bucket = lane_idx % 20
    if bucket < 11:
        return 0.04  # Standard Dry-Van DC (55%) / Standard Inference
    if bucket < 16:
        return 0.10  # Regional Cross-Dock / Fine-Tuning Cluster (25%)
    return 0.22  # Refrigerated / Cold-Storage / High-Density Pretraining (20%)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65_536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _payload_hash(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _next_fiscal_month_start(dt: datetime) -> datetime:
    if dt.month == 12:
        return datetime(dt.year + 1, 1, 1, 0, 0, tzinfo=UTC)
    return datetime(dt.year, dt.month + 1, 1, 0, 0, tzinfo=UTC)


def _fiscal_period(dt: datetime) -> str:
    return f"{dt.year:04d}-{dt.month:02d}"


def _calc_detention_usd(
    dwell_minutes: int,
    free_minutes: int,
    rate_per_hour: Decimal,
) -> Decimal:
    billable_minutes = max(0, dwell_minutes - free_minutes)
    if billable_minutes == 0:
        return Decimal("0.00")
    return quantize_cents((Decimal(billable_minutes) / Decimal("60")) * rate_per_hour)


def _sample_continuous_dwell_minutes(
    rng: random.Random,
    has_detention: bool,
    free_minutes: int,
) -> int:
    """Sample realistic continuous dwell across the contractual free-time boundary (zero gap)."""
    if has_detention:
        # Right-skewed gamma/exponential tail right above free_minutes (heavy mass in 121..155m)
        excess = round(rng.expovariate(1.0 / 48.0)) + 1
        return min(320, free_minutes + max(1, excess))
    # Continuous pre-cliff distribution spanning [40, free_minutes] with ~30% mass in [105, 120]
    if rng.random() < 0.32:
        return rng.randint(max(40, free_minutes - 16), free_minutes)
    return round(rng.triangular(40.0, float(free_minutes), float(free_minutes - 12)))


def _lookup_eia_week(
    padd_weeks: dict[str, list[tuple[date, Decimal]]],
    padd_region: str,
    target_date: date,
    fallback_region: str = "US_AVG",
) -> tuple[date, Decimal, int]:
    """Return authoritative (effective_date <= target_date, price, index) for a rate region."""
    series = padd_weeks.get(padd_region) or padd_weeks.get(fallback_region)
    if series is None:
        first_key = sorted(padd_weeks)[0]
        series = padd_weeks[first_key]
    best_idx = 0
    for idx, (wk, _price) in enumerate(series):
        if wk <= target_date:
            best_idx = idx
        else:
            break
    wk, price = series[best_idx]
    return wk, price, best_idx


class SeededFreightStreamGenerator:
    """Concrete SyntheticEventStreamPort emitting deterministic JSONL streams & manifest.json."""

    def __init__(
        self,
        anchor_loader: DomainPackAnchorPort,
        profile: DomainGenerationProfile = FREIGHT_PROFILE,
    ) -> None:
        self.anchor_loader = anchor_loader
        self.profile = profile

    def generate(self, config: SynthesisConfig) -> Path:
        """Synthesize synchronized settlement streams and write deterministic JSONL outputs."""
        rng = random.Random(config.seed)
        out_dir = config.output_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        prof = self.profile

        carriers = self.anchor_loader.load_vendors(config.num_carriers, config.seed)
        lanes = self.anchor_loader.load_service_units(config.num_lanes, config.seed)
        eia_index = self.anchor_loader.load_rate_index()
        open_data_hashes = self.anchor_loader.get_provenance_hashes()

        padd_weeks: dict[str, list[tuple[date, Decimal]]] = {}
        for (padd, wk), price in eia_index.items():
            padd_weeks.setdefault(padd, []).append((wk, price))
        for series in padd_weeks.values():
            series.sort(key=lambda item: item[0])

        routing_guide: dict[str, list[dict[str, str | int]]] = {}
        facility_base_probs: dict[str, float] = {}
        primary_cohorts: list[tuple[str, str]] = []
        for lane_idx, lane in enumerate(lanes):
            fac_id = str(lane["facility_id"])
            facility_base_probs[fac_id] = _facility_baseline_prob(
                lane_idx,
                config.fault_regime.heterogeneous_facility_baselines,
                lane.get("facility_baseline_prob"),
            )
            primaries: list[dict[str, str | int]] = []
            for offset in range(min(3, len(carriers))):
                c = carriers[(lane_idx * 2 + offset) % len(carriers)]
                primaries.append(c)
                primary_cohorts.append((str(c["carrier_scac"]), fac_id))
            routing_guide[fac_id] = primaries

        drifting_cohorts: set[tuple[str, str]] = set()
        drifting_vendors: set[str] = set()
        if config.fault_regime.vendor_wide_drift:
            unique_vendors = sorted({str(c["carrier_scac"]) for c in carriers})
            drift_k = min(config.fault_regime.drift_cohort_size, len(unique_vendors))
            drifting_vendors = set(rng.sample(unique_vendors, k=drift_k)) if drift_k > 0 else set()
            LOGGER.info(
                "Seed=%d selected %d Class C vendor-wide drifting vendors (%s): %s",
                config.seed,
                len(drifting_vendors),
                prof.domain_name,
                sorted(drifting_vendors),
            )
        else:
            drift_k = min(config.fault_regime.drift_cohort_size, len(primary_cohorts))
            drift_indices = (
                sorted(rng.sample(range(len(primary_cohorts)), k=drift_k))
                if drift_k > 0
                else []
            )
            drifting_cohorts = {primary_cohorts[i] for i in drift_indices}
            LOGGER.info(
                "Seed=%d selected %d Class C drifting cohorts (%s): %s",
                config.seed,
                len(drifting_cohorts),
                prof.domain_name,
                sorted(drifting_cohorts),
            )

        start_dt = datetime.fromisoformat(f"{config.start_date}T00:00:00+00:00")
        fr = config.fault_regime
        drift_onset_day = max(30, config.duration_days // 4)

        contracts: list[RateContractSnapshot] = []
        evidence_events: list[PhysicalEvidenceEvent] = []
        shadow_invoices: list[ShadowInvoice] = []
        carrier_claims: list[CarrierInvoiceClaim] = []
        ground_truth_labels: list[GroundTruthLabel] = []

        y_in_lo, y_in_hi = prof.yard_in_min_range
        y_out_lo, y_out_hi = prof.yard_out_min_range

        for shp_idx in range(1, config.num_shipments + 1):
            shp_id = f"SHP-{shp_idx:06d}"
            ctr_id = f"CTR-{shp_idx:06d}"
            bol_no = f"BOL-{shp_idx:06d}"
            inv_no = f"INV-{shp_idx:06d}"

            lane = lanes[rng.randrange(len(lanes))]
            fac_id = str(lane["facility_id"])
            primaries = routing_guide[fac_id]
            if rng.random() < 0.80:
                carrier = primaries[rng.randrange(len(primaries))]
            else:
                carrier = carriers[rng.randrange(len(carriers))]

            scac = str(carrier["carrier_scac"])
            dot = str(carrier["carrier_dot"])
            miles = int(lane["contracted_miles"])
            rpm = Decimal(str(lane["base_rate_per_mile"]))
            padd = str(lane["eia_padd_region"])

            day_offset = rng.randrange(config.duration_days)
            hour_offset = rng.randrange(6, 20)
            tender_ts = start_dt + timedelta(days=day_offset, hours=hour_offset)
            eia_week, eia_price, eia_idx = _lookup_eia_week(
                padd_weeks, padd, tender_ts.date(), fallback_region=prof.fallback_rate_region
            )

            raw_divisor = lane.get("fsc_mpg_divisor")
            fsc_divisor = (
                Decimal(str(raw_divisor))
                if raw_divisor is not None
                else prof.fsc_mpg_divisor
            )

            contract = RateContractSnapshot(
                contract_id=ctr_id,
                carrier_scac=scac,
                carrier_dot=dot,
                origin_zone=str(lane["origin_zone"]),
                dest_zone=str(lane["dest_zone"]),
                contracted_miles=miles,
                base_rate_per_mile=rpm,
                eia_padd_region=padd,
                eia_index_week=eia_week,
                eia_diesel_price=eia_price,
                fsc_peg_price=prof.fsc_peg_price,
                fsc_mpg_divisor=fsc_divisor,
                free_detention_minutes=prof.free_detention_minutes,
                detention_rate_per_hour=prof.detention_rate_per_hour,
            )
            contracts.append(contract)

            if prof.uses_physical_transit_speed:
                transit_hours = max(4, round(miles / 42.0)) + rng.randint(0, 6)
            else:
                lo_hr, hi_hr = prof.provisioning_hours_range
                transit_hours = rng.randint(lo_hr, hi_hr)
            geofence_in_ts = tender_ts + timedelta(hours=transit_hours)
            dock_in_ts = geofence_in_ts + timedelta(minutes=rng.randint(y_in_lo, y_in_hi))

            fac_base_p = facility_base_probs[fac_id]
            is_class_c = False
            has_physical_detention = False
            in_drifting_scope = (scac in drifting_vendors) or (
                (scac, fac_id) in drifting_cohorts
            )
            if in_drifting_scope and day_offset >= drift_onset_day:
                months_past_onset = (day_offset - drift_onset_day) / 30.0
                max_uplift = max(0.02, fr.drift_target_cap - BASELINE_LEGIT_DETENTION_PROB)
                target_prob = min(
                    0.85,
                    fac_base_p + min(max_uplift, fr.drift_slope_per_30d * months_past_onset),
                )
                u_det = rng.random()
                if u_det < fac_base_p:
                    has_physical_detention = True
                elif u_det < target_prob:
                    has_physical_detention = True
                    is_class_c = True
            else:
                has_physical_detention = rng.random() < fac_base_p

            is_class_d2 = False
            if rng.random() < fr.out_of_order_ev_prob:
                is_class_d2 = True
                if not has_physical_detention and rng.random() < 0.15:
                    has_physical_detention = True

            if fr.continuous_boundary_dwell:
                dwell_minutes = _sample_continuous_dwell_minutes(
                    rng, has_physical_detention, contract.free_detention_minutes
                )
            else:
                dwell_minutes = (
                    rng.randint(155, 300) if has_physical_detention else rng.randint(35, 110)
                )
            dock_out_ts = dock_in_ts + timedelta(minutes=dwell_minutes)
            geofence_out_ts = dock_out_ts + timedelta(minutes=rng.randint(y_out_lo, y_out_hi))
            pod_ts = geofence_out_ts + timedelta(minutes=rng.randint(5, 20))
            close_period = _fiscal_period(pod_ts)

            if is_class_d2:
                next_month_start = _next_fiscal_month_start(pod_ts)
                dock_out_ingested = next_month_start + timedelta(
                    days=rng.randint(1, 5),
                    hours=rng.randint(8, 17),
                )
            else:
                dock_out_ingested = dock_out_ts + timedelta(minutes=rng.randint(1, 5))

            can_drop_dock = fr.allow_compound_faults or not is_class_d2
            dock_out_dropped = (
                fr.wms_dock_dropout_prob > 0.0
                and can_drop_dock
                and rng.random() < fr.wms_dock_dropout_prob
            )
            if dock_out_dropped and is_class_d2:
                is_class_d2 = False

            wms_dock_out_ts = dock_out_ts
            if fr.telemetry_clock_skew_max_min > 0 and not dock_out_dropped:
                if fr.continuous_boundary_dwell:
                    # Unbounded Gaussian clock jitter (sigma = 0.70 * max_min; tails > +-12m)
                    skew_min = round(
                        rng.gauss(0.0, float(fr.telemetry_clock_skew_max_min) * 0.70)
                    )
                else:
                    skew_min = rng.randint(
                        -fr.telemetry_clock_skew_max_min,
                        fr.telemetry_clock_skew_max_min,
                    )
                wms_dock_out_ts = max(
                    dock_in_ts + timedelta(minutes=10),
                    dock_out_ts + timedelta(minutes=skew_min),
                )

            source_type = Literal["TMS", "WMS", "ELD", "EDI_214"]
            ev_specs: list[tuple[EvidenceEventType, datetime, datetime, source_type]] = [
                (EvidenceEventType.TENDER_ACCEPTED, tender_ts, tender_ts, "TMS"),
                (
                    EvidenceEventType.GEOFENCE_IN,
                    geofence_in_ts,
                    geofence_in_ts + timedelta(minutes=1),
                    "ELD",
                ),
                (
                    EvidenceEventType.DOCK_IN,
                    dock_in_ts,
                    dock_in_ts + timedelta(minutes=2),
                    "WMS",
                ),
            ]
            if not dock_out_dropped:
                ev_specs.append(
                    (EvidenceEventType.DOCK_OUT, wms_dock_out_ts, dock_out_ingested, "WMS")
                )
            ev_specs.extend(
                [
                    (
                        EvidenceEventType.GEOFENCE_OUT,
                        geofence_out_ts,
                        geofence_out_ts + timedelta(minutes=1),
                        "ELD",
                    ),
                    (
                        EvidenceEventType.POD_SIGNED,
                        pod_ts,
                        pod_ts + timedelta(minutes=3),
                        "EDI_214",
                    ),
                ]
            )

            shp_events: list[PhysicalEvidenceEvent] = []
            geo_in_id = ""
            geo_out_id = ""
            dock_in_id = ""
            dock_out_id = ""
            pod_id = ""
            ev_start_idx = len(evidence_events)
            for ev_i, (ev_type, ev_ts, ing_ts, src) in enumerate(ev_specs, start=1):
                ev_id = f"EV-{shp_idx:06d}-{ev_i:02d}"
                if ev_type == EvidenceEventType.GEOFENCE_IN:
                    geo_in_id = ev_id
                elif ev_type == EvidenceEventType.GEOFENCE_OUT:
                    geo_out_id = ev_id
                elif ev_type == EvidenceEventType.DOCK_IN:
                    dock_in_id = ev_id
                elif ev_type == EvidenceEventType.DOCK_OUT:
                    dock_out_id = ev_id
                elif ev_type == EvidenceEventType.POD_SIGNED:
                    pod_id = ev_id
                ev = PhysicalEvidenceEvent(
                    event_id=ev_id,
                    shipment_id=shp_id,
                    facility_id=fac_id,
                    carrier_scac=scac,
                    event_type=ev_type,
                    event_timestamp_utc=ev_ts,
                    ingested_timestamp_utc=ing_ts,
                    source_system=src,
                    payload_hash=_payload_hash(
                        f"{ev_id}:{shp_id}:{ev_type.value}:{ev_ts.isoformat()}"
                    ),
                )
                shp_events.append(ev)
                evidence_events.append(ev)

            lnh_usd = contract.expected_linehaul_usd()
            fsc_usd = contract.expected_fsc_usd()
            det_usd = _calc_detention_usd(
                dwell_minutes,
                contract.free_detention_minutes,
                contract.detention_rate_per_hour,
            )

            shadow_items: list[LineItem] = [
                LineItem(
                    charge_code=ChargeCode.LINEHAUL,
                    amount_usd=lnh_usd,
                    evidence_event_ids=[shp_events[0].event_id, pod_id],
                ),
                LineItem(
                    charge_code=ChargeCode.FUEL_SURCHARGE,
                    amount_usd=fsc_usd,
                    evidence_event_ids=[shp_events[0].event_id],
                ),
            ]
            if has_physical_detention and not is_class_d2 and det_usd > Decimal("0.00"):
                det_shadow_ids = (
                    [geo_in_id, geo_out_id] if dock_out_dropped else [dock_in_id, dock_out_id]
                )
                shadow_items.append(
                    LineItem(
                        charge_code=ChargeCode.DETENTION,
                        amount_usd=det_usd,
                        evidence_event_ids=det_shadow_ids,
                    )
                )

            is_class_a = False
            is_class_b = False
            if fr.allow_compound_faults:
                if rng.random() < fr.stale_fsc_prob:
                    is_class_a = True
                if rng.random() < fr.unverified_acc_prob and not has_physical_detention:
                    is_class_b = True
            elif not is_class_d2:
                u_fault = rng.random()
                if u_fault < fr.stale_fsc_prob:
                    is_class_a = True
                elif (
                    u_fault < fr.stale_fsc_prob + fr.unverified_acc_prob
                    and not has_physical_detention
                ):
                    is_class_b = True

            legit_lmp_usd = Decimal("0.00")
            if (
                prof.supports_paper_lumper_receipts
                and fr.legit_unlinked_lumper_prob > 0.0
                and not is_class_b
                and (fr.allow_compound_faults or not is_class_d2)
                and rng.random() < fr.legit_unlinked_lumper_prob
            ):
                legit_lmp_usd = Decimal(rng.choice(LEGIT_PAPER_LMP_AMOUNTS))
                shadow_items.append(
                    LineItem(
                        charge_code=ChargeCode.LUMPER,
                        amount_usd=legit_lmp_usd,
                        evidence_event_ids=[],
                    )
                )

            shadow = ShadowInvoice(
                shipment_id=shp_id,
                contract_id=ctr_id,
                fiscal_period=close_period,
                computed_at_utc=pod_ts + timedelta(minutes=10),
                line_items=shadow_items,
            )
            shadow_invoices.append(shadow)

            claimed_fsc = fsc_usd
            stale_delta = Decimal("0.00")
            if is_class_a:
                series_opt = padd_weeks.get(padd) or padd_weeks.get(prof.fallback_rate_region)
                active_series = (
                    series_opt if series_opt is not None else padd_weeks[sorted(padd_weeks)[0]]
                )
                prior_slice = active_series[max(0, eia_idx - 6) : eia_idx]
                if fr.balanced_fsc_drift:
                    bal_priors = [
                        p
                        for _w, p in prior_slice
                        if abs(p - eia_price) >= prof.stale_balanced_min_delta
                    ]
                    if bal_priors:
                        stale_price = rng.choice(bal_priors)
                    else:
                        stale_price = eia_price + prof.stale_fallback_bump
                else:
                    higher_priors = [
                        p for _w, p in prior_slice if p > eia_price + prof.stale_min_delta
                    ]
                    diff_priors = [
                        p for _w, p in prior_slice if abs(p - eia_price) >= prof.stale_min_delta
                    ]
                    if higher_priors:
                        stale_price = max(higher_priors)
                    elif diff_priors:
                        stale_price = diff_priors[0]
                    else:
                        stale_price = eia_price + prof.stale_unbalanced_bump
                stale_spread = max(Decimal("0.00"), stale_price - contract.fsc_peg_price)
                claimed_fsc = quantize_cents(
                    (stale_spread / contract.fsc_mpg_divisor) * Decimal(miles)
                )
                stale_delta = claimed_fsc - fsc_usd
                if stale_delta == Decimal("0.00"):
                    is_class_a = False

            claim_items: list[LineItem] = [
                LineItem(
                    charge_code=ChargeCode.LINEHAUL,
                    amount_usd=lnh_usd,
                    evidence_event_ids=[pod_id],
                ),
                LineItem(
                    charge_code=ChargeCode.FUEL_SURCHARGE,
                    amount_usd=claimed_fsc,
                    evidence_event_ids=[],
                ),
            ]

            supplemental_det_item: LineItem | None = None
            unverified_delta = Decimal("0.00")
            if has_physical_detention and det_usd > Decimal("0.00"):
                if fr.continuous_boundary_dwell and dock_out_dropped:
                    # De-mirrored non-oracle carrier claim: carrier cites its dock check-in
                    # receipt (`dock_in_id`) without knowing internal shipper WMS dropped DOCK_OUT!
                    det_ev_ids = [dock_in_id]
                else:
                    det_ev_ids = (
                        [geo_in_id, geo_out_id] if dock_out_dropped else [dock_in_id, dock_out_id]
                    )
                det_item = LineItem(
                    charge_code=ChargeCode.DETENTION,
                    amount_usd=det_usd,
                    evidence_event_ids=det_ev_ids,
                )
                if (
                    fr.supplemental_det_invoice_prob > 0.0
                    and not is_class_a
                    and not is_class_b
                    and not is_class_d2
                    and rng.random() < fr.supplemental_det_invoice_prob
                ):
                    supplemental_det_item = det_item
                else:
                    claim_items.append(det_item)
            elif is_class_b:
                if rng.random() < 0.60:
                    det_pool = (
                        UNVERIFIED_DET_AMOUNTS + BOUNDARY_MICRO_DET_OVERBILLS
                        if fr.continuous_boundary_dwell
                        else UNVERIFIED_DET_AMOUNTS
                    )
                    unverified_delta = Decimal(rng.choice(det_pool))
                    if dock_out_dropped and rng.random() < 0.45:
                        extra_yard_min = rng.randint(55, 110)
                        for rel_idx, ev_obj in enumerate(shp_events):
                            if ev_obj.event_type == EvidenceEventType.GEOFENCE_OUT:
                                shifted_ts = ev_obj.event_timestamp_utc + timedelta(
                                    minutes=extra_yard_min
                                )
                                shifted_ev = ev_obj.model_copy(
                                    update={
                                        "event_timestamp_utc": shifted_ts,
                                        "ingested_timestamp_utc": shifted_ts + timedelta(minutes=1),
                                        "payload_hash": _payload_hash(
                                            f"{ev_obj.event_id}:{shp_id}:"
                                            f"{ev_obj.event_type.value}:{shifted_ts.isoformat()}"
                                        ),
                                    }
                                )
                                shp_events[rel_idx] = shifted_ev
                                evidence_events[ev_start_idx + rel_idx] = shifted_ev
                        ev_ids = [dock_in_id] if fr.continuous_boundary_dwell else [
                            geo_in_id,
                            geo_out_id,
                        ]
                    else:
                        ev_ids = (
                            []
                            if (rng.random() < 0.50 or dock_out_dropped)
                            else [dock_in_id, dock_out_id]
                        )
                    claim_items.append(
                        LineItem(
                            charge_code=ChargeCode.DETENTION,
                            amount_usd=unverified_delta,
                            evidence_event_ids=ev_ids,
                        )
                    )
                else:
                    unverified_delta = Decimal(rng.choice(UNVERIFIED_LMP_AMOUNTS))
                    claim_items.append(
                        LineItem(
                            charge_code=ChargeCode.LUMPER,
                            amount_usd=unverified_delta,
                            evidence_event_ids=[],
                        )
                    )

            if legit_lmp_usd > Decimal("0.00"):
                claim_items.append(
                    LineItem(
                        charge_code=ChargeCode.LUMPER,
                        amount_usd=legit_lmp_usd,
                        evidence_event_ids=[],
                    )
                )

            submitted_ts = pod_ts + timedelta(days=rng.randint(3, 21), hours=rng.randint(1, 12))
            if is_class_d2 and submitted_ts < dock_out_ingested:
                submitted_ts = dock_out_ingested + timedelta(days=rng.randint(1, 5))

            claim = CarrierInvoiceClaim(
                invoice_number=inv_no,
                shipment_id=shp_id,
                carrier_scac=scac,
                bol_number=bol_no,
                submitted_at_utc=submitted_ts,
                line_items=claim_items,
            )
            carrier_claims.append(claim)

            cohort_key = f"{scac}:{fac_id}"
            if supplemental_det_item is not None:
                supp_inv_no = f"{inv_no}-DET"
                supp_claim = CarrierInvoiceClaim(
                    invoice_number=supp_inv_no,
                    shipment_id=shp_id,
                    carrier_scac=scac,
                    bol_number=bol_no,
                    submitted_at_utc=submitted_ts + timedelta(days=rng.randint(4, 10)),
                    line_items=[supplemental_det_item],
                )
                carrier_claims.append(supp_claim)
                ground_truth_labels.append(
                    GroundTruthLabel(
                        shipment_id=shp_id,
                        invoice_number=supp_inv_no,
                        fault_class=(
                            FaultClass.CLASS_C_COHORT_DRIFT if is_class_c else FaultClass.NONE
                        ),
                        delta_usd=det_usd if is_class_c else Decimal("0.00"),
                        cohort_key=cohort_key,
                        notes=prof.supplemental_note,
                    )
                )
            if is_class_a:
                ground_truth_labels.append(
                    GroundTruthLabel(
                        shipment_id=shp_id,
                        invoice_number=inv_no,
                        fault_class=FaultClass.CLASS_A_STALE_FSC,
                        delta_usd=stale_delta,
                        cohort_key=cohort_key,
                        notes=prof.class_a_note,
                    )
                )
            if is_class_b:
                ground_truth_labels.append(
                    GroundTruthLabel(
                        shipment_id=shp_id,
                        invoice_number=inv_no,
                        fault_class=FaultClass.CLASS_B_UNVERIFIED_ACCESSORIAL,
                        delta_usd=unverified_delta,
                        cohort_key=cohort_key,
                        notes=prof.class_b_note,
                    )
                )
            if is_class_c:
                ground_truth_labels.append(
                    GroundTruthLabel(
                        shipment_id=shp_id,
                        invoice_number=inv_no,
                        fault_class=FaultClass.CLASS_C_COHORT_DRIFT,
                        delta_usd=det_usd,
                        cohort_key=cohort_key,
                        notes=prof.class_c_note,
                    )
                )
            if is_class_d2:
                ground_truth_labels.append(
                    GroundTruthLabel(
                        shipment_id=shp_id,
                        invoice_number=inv_no,
                        fault_class=FaultClass.CLASS_D_OUT_OF_ORDER_TELEMATICS,
                        delta_usd=det_usd,
                        cohort_key=cohort_key,
                        notes=prof.class_d2_note,
                    )
                )
            if not (is_class_a or is_class_b or is_class_c or is_class_d2):
                ground_truth_labels.append(
                    GroundTruthLabel(
                        shipment_id=shp_id,
                        invoice_number=inv_no,
                        fault_class=FaultClass.NONE,
                        delta_usd=Decimal("0.00"),
                        cohort_key=cohort_key,
                    )
                )

            if rng.random() < fr.duplicate_claim_prob:
                dup_inv_no = f"{inv_no}-DUP"
                dup_claim = CarrierInvoiceClaim(
                    invoice_number=dup_inv_no,
                    shipment_id=shp_id,
                    carrier_scac=scac,
                    bol_number=bol_no,
                    submitted_at_utc=submitted_ts + timedelta(days=rng.randint(2, 7)),
                    line_items=list(claim_items),
                )
                carrier_claims.append(dup_claim)
                ground_truth_labels.append(
                    GroundTruthLabel(
                        shipment_id=shp_id,
                        invoice_number=dup_inv_no,
                        fault_class=FaultClass.CLASS_D_DUPLICATE_CLAIM,
                        delta_usd=dup_claim.total_claimed_usd(),
                        cohort_key=cohort_key,
                        notes=prof.class_d1_note,
                    )
                )
            elif (
                fr.adversarial_rebill_dup_prob > 0.0
                and rng.random() < fr.adversarial_rebill_dup_prob
            ):
                # Adversarial split/subset re-submission attempting to double-collect LNH + FSC
                # under a distinct charge-code signature (`LNH` only or `[LNH, FSC]` after hold)
                subset_items = (
                    [claim_items[0], claim_items[1]]
                    if is_class_b and len(claim_items) >= 3
                    else [claim_items[0]]
                )
                adv_inv_no = f"{inv_no}-SUBDUP"
                adv_claim = CarrierInvoiceClaim(
                    invoice_number=adv_inv_no,
                    shipment_id=shp_id,
                    carrier_scac=scac,
                    bol_number=bol_no,
                    submitted_at_utc=submitted_ts + timedelta(days=rng.randint(3, 8)),
                    line_items=subset_items,
                )
                carrier_claims.append(adv_claim)
                ground_truth_labels.append(
                    GroundTruthLabel(
                        shipment_id=shp_id,
                        invoice_number=adv_inv_no,
                        fault_class=FaultClass.CLASS_D_DUPLICATE_CLAIM,
                        delta_usd=adv_claim.total_claimed_usd(),
                        cohort_key=cohort_key,
                        notes="Adversarial subset/split duplicate re-billing settled LNH/FSC.",
                    )
                )

        stream_writers: list[tuple[str, Sequence[BaseModel]]] = [
            ("contracts.jsonl", contracts),
            ("evidence_events.jsonl", evidence_events),
            ("shadow_invoices.jsonl", shadow_invoices),
            ("carrier_claims.jsonl", carrier_claims),
            ("ground_truth_labels.jsonl", ground_truth_labels),
        ]
        output_hashes: dict[str, str] = {}
        record_counts: dict[str, int] = {}
        for fname, records in stream_writers:
            target = out_dir / fname
            with target.open("w", encoding="utf-8", newline="\n") as handle:
                for rec in records:
                    handle.write(rec.model_dump_json() + "\n")
            output_hashes[fname] = _sha256_file(target)
            record_counts[fname] = len(records)

        horizon_ts = start_dt + timedelta(days=config.duration_days)
        cfg_dict = json.loads(config.model_dump_json())
        cfg_dict["output_dir"] = str(config.output_dir)

        manifest = RunManifest(
            seed=config.seed,
            generated_at_utc=horizon_ts,
            synthesis_config=cfg_dict,
            open_data_hashes=open_data_hashes,
            output_file_hashes=output_hashes,
            record_counts=record_counts,
        )
        manifest_path = out_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(json.loads(manifest.model_dump_json()), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

        LOGGER.info(
            "Generated deterministic %s streams in %s (seed=%d, shipments=%d, claims=%d).",
            prof.domain_name,
            out_dir,
            config.seed,
            len(contracts),
            len(carrier_claims),
        )
        return out_dir


SeededDomainStreamGenerator = SeededFreightStreamGenerator
