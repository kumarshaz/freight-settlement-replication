"""Canonical Evidence & Settlement Domain Contracts (SDD — Pydantic v2).

All domain contracts are strictly immutable (`frozen=True`) and enforce exact
`Decimal` arithmetic for currency and rate fields (no IEEE-754 floats for money),
balanced double-entry journal invariants, and tamper-evident ledger hash chaining.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Literal

from pydantic import (
    BaseModel,
    Field,
    ValidationInfo,
    computed_field,
    field_validator,
    model_validator,
)

CENT = Decimal("0.01")


def quantize_cents(amount: Decimal) -> Decimal:
    """Round a Decimal monetary value to exact cents using ROUND_HALF_UP."""
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def _forbid_python_float(value: object, info: ValidationInfo) -> object:
    """Reject IEEE-754 `float` inputs on monetary/rate Decimal fields in Python & JSON."""
    if isinstance(value, float):
        raise TypeError(
            f"Field '{info.field_name}' forbids float inputs for money/rate math; "
            "pass Decimal or str."
        )
    return value


def _require_utc_datetime(value: datetime, info: ValidationInfo) -> datetime:
    """Ensure all `*_utc` timestamps are timezone-aware and normalized to UTC."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"Field '{info.field_name}' must be a timezone-aware UTC datetime.")
    return value.astimezone(UTC)


class EvidenceEventType(StrEnum):
    """Canonical cyber-physical execution milestones for an FTL shipment."""

    TENDER_ACCEPTED = "TENDER_ACCEPTED"  # EDI 204
    GEOFENCE_IN = "GEOFENCE_IN"  # ELD / Telematics
    DOCK_IN = "DOCK_IN"  # WMS
    DOCK_OUT = "DOCK_OUT"  # WMS
    GEOFENCE_OUT = "GEOFENCE_OUT"  # ELD / Telematics
    POD_SIGNED = "POD_SIGNED"  # EDI 214 / eBOL


class ChargeCode(StrEnum):
    """Standardized US Truckload (FTL) freight billing charge codes."""

    LINEHAUL = "LNH"
    FUEL_SURCHARGE = "FSC"
    DETENTION = "DET"
    LUMPER = "LMP"
    LIFTGATE = "LFG"


class FaultClass(StrEnum):
    """Calibrated fault taxonomy injected by the benchmark generator."""

    NONE = "NONE"
    CLASS_A_STALE_FSC = "CLASS_A"
    CLASS_B_UNVERIFIED_ACCESSORIAL = "CLASS_B"
    CLASS_C_COHORT_DRIFT = "CLASS_C"
    CLASS_D_DUPLICATE_CLAIM = "CLASS_D_DUP"
    CLASS_D_OUT_OF_ORDER_TELEMATICS = "CLASS_D_OOO"


class MatchStatus(StrEnum):
    """Plane 1 synchronous 4-way settlement disposition states."""

    AUTO_APPROVED = "AUTO_APPROVED"
    SHORT_PAY_PENDING = "SHORT_PAY_PENDING"
    DUPLICATE_REJECTED = "DUPLICATE_REJECTED"
    DISPUTE_HOLD = "DISPUTE_HOLD"


class LedgerEntryType(StrEnum):
    """Append-only financial accrual, voucher-clearing, and adjustment ledger event types."""

    INITIAL_ACCRUAL = "INITIAL_ACCRUAL"
    OPEN_PERIOD_ACCRUAL_UPDATE = "OPEN_PERIOD_ACCRUAL_UPDATE"
    SETTLEMENT_MATCH = "SETTLEMENT_MATCH"
    SHORT_PAY_HOLD = "SHORT_PAY_HOLD"
    DISPUTE_CLEARANCE = "DISPUTE_CLEARANCE"
    OPEN_PERIOD_COMPENSATION = "OPEN_PERIOD_COMPENSATION"


class AccountCode(StrEnum):
    """Double-entry Transportation Freight Subledger Chart of Accounts."""

    FREIGHT_EXPENSE = "5100_FREIGHT_EXPENSE"
    ACCRUED_FREIGHT_LIABILITY = "2110_ACCRUED_FREIGHT_LIABILITY"
    ACCOUNTS_PAYABLE = "2010_ACCOUNTS_PAYABLE"
    DISPUTE_HOLD_RESERVE = "2120_DISPUTE_HOLD_RESERVE"
    PURCHASE_PRICE_VARIANCE = "5190_PURCHASE_PRICE_VARIANCE"


class JournalLeg(BaseModel, frozen=True):
    """Single Debit or Credit leg within a balanced double-entry subledger posting."""

    account: AccountCode
    side: Literal["DEBIT", "CREDIT"]
    amount_usd: Decimal = Field(ge=Decimal("0.00"))

    @field_validator("amount_usd", mode="before")
    @classmethod
    def _reject_float_leg_amount(cls, value: object, info: ValidationInfo) -> object:
        return _forbid_python_float(value, info)

    @field_validator("amount_usd")
    @classmethod
    def _normalize_leg_cents(cls, value: Decimal) -> Decimal:
        q = quantize_cents(value)
        if value != q:
            raise ValueError(f"JournalLeg.amount_usd must be exact cents, got {value}.")
        return q


class RateContractSnapshot(BaseModel, frozen=True):
    """Immutable commercial & EIA rate-index binding captured at tender time."""

    contract_id: str
    carrier_scac: str
    carrier_dot: str  # Grounded in FMCSA Motor Carrier Census
    origin_zone: str  # Grounded in BTS FAF5/FAF6 O-D
    dest_zone: str
    contracted_miles: int = Field(gt=0)
    base_rate_per_mile: Decimal = Field(gt=Decimal("0"))
    eia_padd_region: str  # e.g., "PADD_1C", "US_AVG", or wholesale energy hub
    eia_index_week: date  # Authoritative effective date
    eia_diesel_price: Decimal = Field(gt=Decimal("-1000.00"))  # Supports negative wholesale LMPs
    fsc_peg_price: Decimal = Decimal("1.25")
    fsc_mpg_divisor: Decimal = Field(default=Decimal("6.0"), gt=Decimal("0"))
    free_detention_minutes: int = Field(default=120, ge=0)
    detention_rate_per_hour: Decimal = Field(default=Decimal("75.00"), ge=Decimal("0"))

    @field_validator(
        "base_rate_per_mile",
        "eia_diesel_price",
        "fsc_peg_price",
        "fsc_mpg_divisor",
        "detention_rate_per_hour",
        mode="before",
    )
    @classmethod
    def _reject_float_rates(cls, value: object, info: ValidationInfo) -> object:
        return _forbid_python_float(value, info)

    def expected_linehaul_usd(self) -> Decimal:
        """Compute exact Decimal linehaul amount to the cent."""
        return quantize_cents(self.base_rate_per_mile * Decimal(self.contracted_miles))

    def expected_fsc_usd(self) -> Decimal:
        """Compute exact Decimal index surcharge to the cent (floored at $0.00 below peg)."""
        spread = max(Decimal("0.00"), self.eia_diesel_price - self.fsc_peg_price)
        raw = (spread / self.fsc_mpg_divisor) * Decimal(self.contracted_miles)
        return quantize_cents(raw)


class PhysicalEvidenceEvent(BaseModel, frozen=True):
    """Append-only cyber-physical telemetry event."""

    event_id: str
    shipment_id: str
    facility_id: str
    carrier_scac: str
    event_type: EvidenceEventType
    event_timestamp_utc: datetime  # Physical occurrence time (valid time)
    ingested_timestamp_utc: datetime  # System receipt time (transaction time)
    source_system: Literal["TMS", "WMS", "ELD", "EDI_214"]
    payload_hash: str  # SHA-256 for non-repudiation

    @field_validator("event_timestamp_utc", "ingested_timestamp_utc")
    @classmethod
    def _ensure_utc(cls, value: datetime, info: ValidationInfo) -> datetime:
        return _require_utc_datetime(value, info)


class LineItem(BaseModel, frozen=True):
    """Immutable freight invoice or shadow-invoice line item."""

    charge_code: ChargeCode
    amount_usd: Decimal = Field(ge=Decimal("0.00"))
    evidence_event_ids: list[str] = Field(default_factory=list)
    facility_id: str = ""

    @field_validator("amount_usd", mode="before")
    @classmethod
    def _reject_float_amount(cls, value: object, info: ValidationInfo) -> object:
        return _forbid_python_float(value, info)

    @field_validator("amount_usd")
    @classmethod
    def _normalize_exact_cents(cls, value: Decimal) -> Decimal:
        q = quantize_cents(value)
        if value != q:
            raise ValueError(
                f"LineItem.amount_usd requires exact cent precision (<=2 decimals), got {value}."
            )
        return q


class ShadowInvoice(BaseModel, frozen=True):
    """Deterministically computed expected settlement before EDI 210 arrives."""

    shipment_id: str
    contract_id: str
    fiscal_period: str = Field(pattern=r"^\d{4}-\d{2}$")  # YYYY-MM
    computed_at_utc: datetime
    line_items: list[LineItem]

    @field_validator("computed_at_utc")
    @classmethod
    def _ensure_utc(cls, value: datetime, info: ValidationInfo) -> datetime:
        return _require_utc_datetime(value, info)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total_expected_usd(self) -> Decimal:
        """Exact Decimal sum of expected line items."""
        return quantize_cents(
            sum((item.amount_usd for item in self.line_items), Decimal("0.00"))
        )


class CarrierInvoiceClaim(BaseModel, frozen=True):
    """Incoming EDI 210 / Carrier billing claim."""

    invoice_number: str
    shipment_id: str
    carrier_scac: str
    bol_number: str
    submitted_at_utc: datetime
    line_items: list[LineItem]

    @field_validator("submitted_at_utc")
    @classmethod
    def _ensure_utc(cls, value: datetime, info: ValidationInfo) -> datetime:
        return _require_utc_datetime(value, info)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def idempotency_key(self) -> str:
        """Composite key to block duplicate EDI 210 / PDF submissions."""
        scac = self.carrier_scac.strip().upper()
        bol = self.bol_number.strip().upper()
        shp = self.shipment_id.strip().upper()
        codes = ",".join(sorted(item.charge_code.value for item in self.line_items))
        return f"{scac}:{bol}:{shp}:{codes}"

    def total_claimed_usd(self) -> Decimal:
        """Exact Decimal sum of claimed line items."""
        return quantize_cents(
            sum((item.amount_usd for item in self.line_items), Decimal("0.00"))
        )


class MatchDecision(BaseModel, frozen=True):
    """Plane 1 deterministic 4-way match decision for a single carrier claim."""

    invoice_number: str
    shipment_id: str
    idempotency_key: str
    status: MatchStatus
    approved_amount_usd: Decimal
    disputed_amount_usd: Decimal
    expected_amount_usd: Decimal
    claimed_amount_usd: Decimal
    prior_vouchered_credit_usd: Decimal = Decimal("0.00")
    detected_fault_classes: list[FaultClass] = Field(default_factory=list)
    reason_codes: list[str] = Field(default_factory=list)
    decided_at_utc: datetime

    @field_validator(
        "approved_amount_usd",
        "disputed_amount_usd",
        "expected_amount_usd",
        "claimed_amount_usd",
        "prior_vouchered_credit_usd",
        mode="before",
    )
    @classmethod
    def _reject_float_decision_money(cls, value: object, info: ValidationInfo) -> object:
        return _forbid_python_float(value, info)

    @field_validator("decided_at_utc")
    @classmethod
    def _ensure_utc(cls, value: datetime, info: ValidationInfo) -> datetime:
        return _require_utc_datetime(value, info)


class LedgerEntry(BaseModel, frozen=True):
    """Append-only double-entry financial ledger posting preserving closed-period immutability."""

    entry_id: str
    shipment_id: str
    fiscal_period: str = Field(pattern=r"^\d{4}-\d{2}$")
    entry_type: LedgerEntryType
    amount_delta_usd: Decimal
    reference_id: str  # ShadowInvoice shipment_id, invoice_number, or late event_id
    posted_at_utc: datetime
    notes: str = ""
    journal_legs: tuple[JournalLeg, ...] = ()
    prev_entry_hash: str = ""
    entry_hash: str = ""

    @field_validator("amount_delta_usd", mode="before")
    @classmethod
    def _reject_float_ledger_money(cls, value: object, info: ValidationInfo) -> object:
        return _forbid_python_float(value, info)

    @field_validator("posted_at_utc")
    @classmethod
    def _ensure_utc(cls, value: datetime, info: ValidationInfo) -> datetime:
        return _require_utc_datetime(value, info)

    @model_validator(mode="after")
    def _enforce_double_entry_balance(self) -> LedgerEntry:
        if self.journal_legs:
            debits = quantize_cents(
                sum(
                    (leg.amount_usd for leg in self.journal_legs if leg.side == "DEBIT"),
                    Decimal("0.00"),
                )
            )
            credits = quantize_cents(
                sum(
                    (leg.amount_usd for leg in self.journal_legs if leg.side == "CREDIT"),
                    Decimal("0.00"),
                )
            )
            if debits != credits:
                raise ValueError(
                    f"Unbalanced double-entry LedgerEntry {self.entry_id}: "
                    f"debits={debits} != credits={credits}."
                )
        return self


class DriftAlert(BaseModel, frozen=True):
    """Plane 2 explainable cohort drift alert with shipper-vs.-carrier attribution."""

    alert_id: str
    carrier_scac: str
    facility_id: str
    charge_code: ChargeCode
    window_days: int = Field(gt=0)
    window_start_utc: datetime
    window_end_utc: datetime
    first_triggered_utc: datetime | None = None
    n_shipments: int = Field(gt=0)
    baseline_rate: Decimal
    observed_rate: Decimal
    ewma_value: Decimal
    z_score: Decimal
    exact_binomial_p: Decimal = Decimal("0.000000")
    bonferroni_alpha: Decimal | None = None
    e_value: Decimal | None = None
    detector_mode: str = "exact_binomial_bonferroni"
    cohort_scope: Literal["carrier_facility", "vendor_rollup"] = "carrier_facility"
    attribution: Literal["carrier_moral_hazard", "facility_congestion", "mixed"] = (
        "carrier_moral_hazard"
    )
    facility_peer_rate: Decimal | None = None
    estimated_exposure_usd: Decimal
    explanation: str

    @field_validator(
        "baseline_rate",
        "observed_rate",
        "ewma_value",
        "z_score",
        "exact_binomial_p",
        "bonferroni_alpha",
        "e_value",
        "facility_peer_rate",
        "estimated_exposure_usd",
        mode="before",
    )
    @classmethod
    def _reject_float_drift_fields(cls, value: object, info: ValidationInfo) -> object:
        return _forbid_python_float(value, info)

    @field_validator("window_start_utc", "window_end_utc")
    @classmethod
    def _ensure_utc(cls, value: datetime, info: ValidationInfo) -> datetime:
        return _require_utc_datetime(value, info)

    @field_validator("first_triggered_utc")
    @classmethod
    def _ensure_optional_utc(cls, value: datetime | None, info: ValidationInfo) -> datetime | None:
        if value is None:
            return None
        return _require_utc_datetime(value, info)


class GroundTruthLabel(BaseModel, frozen=True):
    """Benchmark evaluation ground-truth record emitted alongside synthetic streams."""

    shipment_id: str
    invoice_number: str
    fault_class: FaultClass
    delta_usd: Decimal
    cohort_key: str = ""
    notes: str = ""

    @field_validator("delta_usd", mode="before")
    @classmethod
    def _reject_float_delta(cls, value: object, info: ValidationInfo) -> object:
        return _forbid_python_float(value, info)


class RunManifest(BaseModel, frozen=True):
    """100% reproducibility manifest emitted for every benchmark synthesis run."""

    seed: int
    generated_at_utc: datetime
    synthesis_config: dict[str, object]
    open_data_hashes: dict[str, str]
    output_file_hashes: dict[str, str]
    record_counts: dict[str, int]

    @field_validator("generated_at_utc")
    @classmethod
    def _ensure_utc(cls, value: datetime, info: ValidationInfo) -> datetime:
        return _require_utc_datetime(value, info)
