"""Ports & Adapters Interfaces for the Bi-Temporal Freight Settlement & Drift Framework.

Designed as a zero-infrastructure-bloat Engineering & Design-Science Framework
(Hexagonal Architecture — Parnas 1972; Cockburn 2005):
  - Core Transportation Financial & Statistical Ports (`ShadowInvoiceBuilderPort`,
    `Plane1MatcherPort`, `AccrualLedgerPort`, `Plane2DriftEnginePort`) operate over
    immutable Pydantic v2 contracts, balanced double-entry journal legs, and exact
    `Decimal` cent arithmetic.
  - Pluggable Anchor & Stream Ports (`DomainPackAnchorPort` / `OpenDataAnchorLoader`,
    `FreightStreamGenerator` / `SyntheticEventStreamPort`) bind SHA-256-verified
    empirical open-data anchors (US Truckload FTL flagship pack grounded in FMCSA +
    BTS FAF5 + U.S. EIA + ATRI/49 CFR/49 U.S.C., plus an auxiliary Cloud GPU FinOps
    interface-reuse adapter).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, Field

from fcdg.schemas import (
    AccountCode,
    CarrierInvoiceClaim,
    DriftAlert,
    LedgerEntry,
    MatchDecision,
    PhysicalEvidenceEvent,
    RateContractSnapshot,
    ShadowInvoice,
)


class FaultRegimeConfig(BaseModel, frozen=True):
    """Calibrated fault injection probabilities & adversarial boundary stress settings."""

    stale_fsc_prob: float = Field(ge=0.0, le=1.0, default=0.04)  # Class A
    unverified_acc_prob: float = Field(ge=0.0, le=1.0, default=0.03)  # Class B
    duplicate_claim_prob: float = Field(ge=0.0, le=1.0, default=0.02)  # Class D1
    out_of_order_ev_prob: float = Field(ge=0.0, le=1.0, default=0.05)  # Class D2
    drift_cohort_size: int = Field(ge=0, default=3)  # Class C (0 permitted for pure-null H0)
    drift_slope_per_30d: float = Field(ge=0.0, default=0.12)  # Frequency creep rate
    # v2 Adversarial stress-test parameters (default to v1 clean baseline for 100% compatibility)
    drift_target_cap: float = Field(ge=0.05, le=0.95, default=0.36)
    wms_dock_dropout_prob: float = Field(ge=0.0, le=1.0, default=0.0)
    telemetry_clock_skew_max_min: int = Field(ge=0, le=60, default=0)
    legit_unlinked_lumper_prob: float = Field(ge=0.0, le=1.0, default=0.0)
    supplemental_det_invoice_prob: float = Field(ge=0.0, le=1.0, default=0.0)
    heterogeneous_facility_baselines: bool = False
    balanced_fsc_drift: bool = False
    vendor_wide_drift: bool = False
    # De-mirrored continuous boundary dwell, compound faults, & adversarial rebill/split dups
    continuous_boundary_dwell: bool = False
    adversarial_rebill_dup_prob: float = Field(ge=0.0, le=1.0, default=0.0)
    allow_compound_faults: bool = False


class SynthesisConfig(BaseModel, frozen=True):
    """Deterministic configuration for an open-data-grounded benchmark run."""

    seed: int = 42
    num_carriers: int = Field(default=50, gt=0)
    num_lanes: int = Field(default=25, gt=0)
    num_shipments: int = Field(default=10_000, gt=0)
    start_date: str = "2025-01-01"
    duration_days: int = Field(default=180, gt=0)
    fault_regime: FaultRegimeConfig = Field(default_factory=FaultRegimeConfig)
    output_dir: Path = Path("./artifacts/synth_run")


@runtime_checkable
class DomainPackAnchorPort(Protocol):
    """Port for ingesting SHA-256-pinned settlement reference anchors."""

    def load_vendors(self, limit: int, seed: int) -> list[dict[str, str | int]]:
        """Load deterministically sampled vendor/provider master records."""
        ...

    def load_service_units(self, limit: int, seed: int) -> list[dict[str, str | int | Decimal]]:
        """Load deterministically sampled service lanes, clusters, or facility units."""
        ...

    def load_rate_index(self) -> dict[tuple[str, date], Decimal]:
        """Load historical (region_or_hub, effective_date) -> Decimal index prices."""
        ...

    def get_provenance_hashes(self) -> dict[str, str]:
        """Return filename -> SHA-256 hex digest for every pinned anchor file."""
        ...

    def load_empirical_benchmarks(self) -> dict[str, object]:
        """Return pinned empirical & regulatory calibration benchmarks."""
        ...


@runtime_checkable
class OpenDataAnchorLoader(DomainPackAnchorPort, Protocol):
    """Freight-specialized anchor port extending DomainPackAnchorPort."""

    def load_fmcsa_carriers(self, limit: int, seed: int) -> list[dict[str, str | int]]:
        """Load deterministically sampled US carriers from pinned FMCSA census."""
        ...

    def load_faf_lanes(self, limit: int, seed: int) -> list[dict[str, str | int | Decimal]]:
        """Load deterministically sampled US O-D corridors from pinned BTS FAF5/6."""
        ...

    def load_eia_diesel_index(self) -> dict[tuple[str, date], Decimal]:
        """Load historical (PADD_region, Monday_date) -> Decimal USD/gal diesel prices."""
        ...


@runtime_checkable
class FreightStreamGenerator(Protocol):
    """Port for generating synchronized, labeled settlement event streams."""

    def generate(self, config: SynthesisConfig) -> Path:
        """Write deterministic JSONL files and manifest.json to config.output_dir."""
        ...


@runtime_checkable
class ShadowInvoiceBuilderPort(Protocol):
    """Port for deterministic EBFA ShadowInvoice computation."""

    def build(
        self,
        contract: RateContractSnapshot,
        events: Sequence[PhysicalEvidenceEvent],
        fiscal_period: str,
    ) -> ShadowInvoice:
        """Compute deterministic expected settlement from contract + physical events."""
        ...


@runtime_checkable
class Plane1MatcherPort(Protocol):
    """Port for synchronous 4-way settlement matching with cumulative voucher tracking."""

    def match(
        self,
        claim: CarrierInvoiceClaim,
        shadow: ShadowInvoice,
        contract: RateContractSnapshot,
        events: Sequence[PhysicalEvidenceEvent],
    ) -> MatchDecision:
        """Evaluate incoming EDI 210 claim against pre-computed shadow accrual & evidence."""
        ...


@runtime_checkable
class AccrualLedgerPort(Protocol):
    """Port for double-entry bi-temporal accrual, voucher clearing, & closed-period immutability."""

    def close_period(self, fiscal_period: str) -> None:
        """Lock a fiscal period so closed ShadowInvoices and closed periods never mutate."""
        ...

    def is_period_closed(self, fiscal_period: str) -> bool:
        """Return True if the specified YYYY-MM fiscal period has been closed."""
        ...

    def register_shadow_invoice(
        self,
        shadow: ShadowInvoice,
        initial_events: Sequence[PhysicalEvidenceEvent] = (),
    ) -> LedgerEntry:
        """Post balanced double-entry proactive accrual (Dr Expense / Cr Accrued Liability)."""
        ...

    def record_late_evidence(
        self,
        event: PhysicalEvidenceEvent,
        closed_shadow: ShadowInvoice,
        contract: RateContractSnapshot,
        open_fiscal_period: str,
        prior_events: Sequence[PhysicalEvidenceEvent] = (),
    ) -> LedgerEntry | None:
        """Emit compensating open-period ledger entry for post-close telematics."""
        ...

    def record_settlement_decision(
        self,
        decision: MatchDecision,
        fiscal_period: str,
    ) -> LedgerEntry | None:
        """Clear Accrued Freight Liability into Accounts Payable, Dispute Reserve, & Variance."""
        ...

    def entries(self) -> list[LedgerEntry]:
        """Return append-only hash-chained ledger entries."""
        ...

    def period_total(self, fiscal_period: str) -> Decimal:
        """Return net P&L freight expense recognized in fiscal_period."""
        ...

    def account_balance(
        self,
        account: AccountCode,
        fiscal_period: str | None = None,
    ) -> Decimal:
        """Return net signed Decimal balance (Dr - Cr for expense; Cr - Dr for liability)."""
        ...


@runtime_checkable
class Plane2DriftEnginePort(Protocol):
    """Port for asynchronous sequential Carrier x Facility drift governance."""

    def evaluate_stream(
        self,
        approved_claims: Sequence[CarrierInvoiceClaim],
        events_by_shipment: Mapping[str, Sequence[PhysicalEvidenceEvent]],
    ) -> list[DriftAlert]:
        """Detect Class C cohort accessorial creep with explainable baseline & attribution."""
        ...


# Adapter interface aliases preserved for cross-pack portability
SyntheticEventStreamPort = FreightStreamGenerator
ExpectedLiabilityBuilderPort = ShadowInvoiceBuilderPort
SynchronousSettlementMatcherPort = Plane1MatcherPort
BiTemporalAccrualLedgerPort = AccrualLedgerPort
SequentialCohortDriftPort = Plane2DriftEnginePort
