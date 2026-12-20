"""Bi-Temporal Double-Entry Freight Accrual & Voucher-Clearing Subledger (Gate 4).

Enforces GAAP bi-temporal accounting conservation and closed-period immutability:
1. Proactive shadow accruals (`INITIAL_ACCRUAL`):
   `Dr 5100_FREIGHT_EXPENSE / Cr 2110_ACCRUED_FREIGHT_LIABILITY`.
2. Intra-period open telemetry updates (`OPEN_PERIOD_ACCRUAL_UPDATE`) and post-close
   open-period compensating entries (`OPEN_PERIOD_COMPENSATION`) without mutating closed
   fiscal periods (`YYYY-MM`).
3. Synchronous Plane 1 voucher clearing (`SETTLEMENT_MATCH` & `SHORT_PAY_HOLD`):
   reverses `2110_ACCRUED_FREIGHT_LIABILITY` into `2010_ACCOUNTS_PAYABLE`, isolates
   short-paid/held amounts in `2120_DISPUTE_HOLD_RESERVE`, and recognizes favorable
   micro-underbill / tolerance deltas in `5190_PURCHASE_PRICE_VARIANCE`.
4. Secondary OCR/clerk clearance (`DISPUTE_CLEARANCE`) for lawful paper-receipt
   reimbursements (e.g., paper Comchek lumper receipts).
5. Cryptographic SHA-256 hash chaining (`prev_entry_hash` -> `entry_hash`) across all
   append-only journal entries.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal

from fcdg.schemas import (
    AccountCode,
    JournalLeg,
    LedgerEntry,
    LedgerEntryType,
    MatchDecision,
    MatchStatus,
    PhysicalEvidenceEvent,
    RateContractSnapshot,
    ShadowInvoice,
    quantize_cents,
)
from fcdg.shadow_builder import ShadowInvoiceBuilder, sort_evidence_events

_FISCAL_PERIOD_RE = re.compile(r"^\d{4}-\d{2}$")
_GENESIS_HASH = "0" * 64
_EXPENSE_ACCOUNTS: frozenset[AccountCode] = frozenset(
    {AccountCode.FREIGHT_EXPENSE, AccountCode.PURCHASE_PRICE_VARIANCE}
)


def _compute_entry_hash(
    prev_hash: str,
    entry_id: str,
    shipment_id: str,
    fiscal_period: str,
    entry_type: LedgerEntryType,
    amount_delta_usd: Decimal,
    reference_id: str,
    posted_at_utc: datetime,
    legs: tuple[JournalLeg, ...],
) -> str:
    legs_sig = "|".join(
        f"{leg.side}:{leg.account.value}:{leg.amount_usd}" for leg in legs
    )
    payload = (
        f"{prev_hash}||{entry_id}||{shipment_id}||{fiscal_period}||"
        f"{entry_type.value}||{amount_delta_usd}||{reference_id}||"
        f"{posted_at_utc.isoformat()}||{legs_sig}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class AccrualLedger:
    """Append-only double-entry subledger guaranteeing closed-period immutability."""

    def __init__(
        self,
        allow_geofence_fallback: bool = False,
        geofence_yard_buffer_min: int = 32,
    ) -> None:
        self._entries: list[LedgerEntry] = []
        self._closed_periods: set[str] = set()
        self._shadow_hashes: dict[str, str] = {}
        self._registered_shadows: dict[str, ShadowInvoice] = {}
        self._registered_periods: dict[str, str] = {}
        self._events_by_shipment: dict[str, list[PhysicalEvidenceEvent]] = {}
        self._recognized_total_by_shipment: dict[str, Decimal] = {}
        self._open_accrual_by_shipment: dict[str, Decimal] = {}
        self._dispute_reserve_by_shipment: dict[str, Decimal] = {}
        self._vouchered_ap_by_shipment: dict[str, Decimal] = {}
        self._builder = ShadowInvoiceBuilder(
            allow_geofence_fallback=allow_geofence_fallback,
            geofence_yard_buffer_min=geofence_yard_buffer_min,
        )

    def close_period(self, fiscal_period: str) -> None:
        """Lock a fiscal period so closed accruals and closed periods can never be mutated."""
        if not _FISCAL_PERIOD_RE.fullmatch(fiscal_period):
            raise ValueError(f"Fiscal period {fiscal_period!r} must match YYYY-MM format.")
        self._closed_periods.add(fiscal_period)

    def is_period_closed(self, fiscal_period: str) -> bool:
        """Return True if the specified YYYY-MM fiscal period has been closed."""
        return fiscal_period in self._closed_periods

    @property
    def closed_period_mutations(self) -> int:
        """Return count of registered closed-period snapshots whose serialized hash changed."""
        mutations = 0
        for shipment_id, expected_hash in self._shadow_hashes.items():
            if self._registered_periods.get(shipment_id) not in self._closed_periods:
                continue
            shadow = self._registered_shadows.get(shipment_id)
            if shadow is None:
                continue
            current_hash = hashlib.sha256(
                shadow.model_dump_json().encode("utf-8")
            ).hexdigest()
            if current_hash != expected_hash:
                mutations += 1
        return mutations

    def _append_entry(
        self,
        *,
        shipment_id: str,
        fiscal_period: str,
        entry_type: LedgerEntryType,
        amount_delta_usd: Decimal,
        reference_id: str,
        posted_at_utc: datetime,
        notes: str,
        journal_legs: tuple[JournalLeg, ...],
    ) -> LedgerEntry:
        entry_id = f"LED-{len(self._entries) + 1:07d}"
        prev_hash = self._entries[-1].entry_hash if self._entries else _GENESIS_HASH
        q_delta = quantize_cents(amount_delta_usd)
        entry_hash = _compute_entry_hash(
            prev_hash=prev_hash,
            entry_id=entry_id,
            shipment_id=shipment_id,
            fiscal_period=fiscal_period,
            entry_type=entry_type,
            amount_delta_usd=q_delta,
            reference_id=reference_id,
            posted_at_utc=posted_at_utc,
            legs=journal_legs,
        )
        entry = LedgerEntry(
            entry_id=entry_id,
            shipment_id=shipment_id,
            fiscal_period=fiscal_period,
            entry_type=entry_type,
            amount_delta_usd=q_delta,
            reference_id=reference_id,
            posted_at_utc=posted_at_utc,
            notes=notes,
            journal_legs=journal_legs,
            prev_entry_hash=prev_hash,
            entry_hash=entry_hash,
        )
        self._entries.append(entry)
        return entry

    def verify_hash_chain(self) -> bool:
        """Verify cryptographic SHA-256 continuity across all append-only ledger entries."""
        prev = _GENESIS_HASH
        for e in self._entries:
            if e.prev_entry_hash != prev:
                return False
            expected = _compute_entry_hash(
                prev_hash=prev,
                entry_id=e.entry_id,
                shipment_id=e.shipment_id,
                fiscal_period=e.fiscal_period,
                entry_type=e.entry_type,
                amount_delta_usd=e.amount_delta_usd,
                reference_id=e.reference_id,
                posted_at_utc=e.posted_at_utc,
                legs=e.journal_legs,
            )
            if e.entry_hash != expected:
                return False
            prev = e.entry_hash
        return True

    def trial_balance_is_zero(self) -> bool:
        """Return True iff total Debits equal total Credits across the entire subledger."""
        total_debits = quantize_cents(
            sum(
                (
                    leg.amount_usd
                    for e in self._entries
                    for leg in e.journal_legs
                    if leg.side == "DEBIT"
                ),
                Decimal("0.00"),
            )
        )
        total_credits = quantize_cents(
            sum(
                (
                    leg.amount_usd
                    for e in self._entries
                    for leg in e.journal_legs
                    if leg.side == "CREDIT"
                ),
                Decimal("0.00"),
            )
        )
        return total_debits == total_credits

    def register_shadow_invoice(
        self,
        shadow: ShadowInvoice,
        initial_events: Sequence[PhysicalEvidenceEvent] = (),
    ) -> LedgerEntry:
        """Post initial proactive EBFA accrual entry (`Dr Freight Expense / Cr Accrued Liab`)."""
        if shadow.fiscal_period in self._closed_periods:
            raise ValueError(
                f"Cannot register new ShadowInvoice into closed fiscal period "
                f"{shadow.fiscal_period}."
            )
        if shadow.shipment_id in self._shadow_hashes:
            raise ValueError(
                f"ShadowInvoice already registered for shipment {shadow.shipment_id}."
            )
        snap_hash = hashlib.sha256(shadow.model_dump_json().encode("utf-8")).hexdigest()
        amt = quantize_cents(shadow.total_expected_usd)
        self._shadow_hashes[shadow.shipment_id] = snap_hash
        self._registered_shadows[shadow.shipment_id] = shadow
        self._registered_periods[shadow.shipment_id] = shadow.fiscal_period
        self._recognized_total_by_shipment[shadow.shipment_id] = amt
        self._open_accrual_by_shipment[shadow.shipment_id] = amt
        self._dispute_reserve_by_shipment[shadow.shipment_id] = Decimal("0.00")
        self._vouchered_ap_by_shipment[shadow.shipment_id] = Decimal("0.00")
        if initial_events:
            deduped = {ev.event_id: ev for ev in initial_events}
            self._events_by_shipment[shadow.shipment_id] = sort_evidence_events(
                list(deduped.values())
            )

        legs: tuple[JournalLeg, ...] = (
            (
                JournalLeg(
                    account=AccountCode.FREIGHT_EXPENSE,
                    side="DEBIT",
                    amount_usd=amt,
                ),
                JournalLeg(
                    account=AccountCode.ACCRUED_FREIGHT_LIABILITY,
                    side="CREDIT",
                    amount_usd=amt,
                ),
            )
            if amt > Decimal("0.00")
            else ()
        )
        return self._append_entry(
            shipment_id=shadow.shipment_id,
            fiscal_period=shadow.fiscal_period,
            entry_type=LedgerEntryType.INITIAL_ACCRUAL,
            amount_delta_usd=amt,
            reference_id=shadow.shipment_id,
            posted_at_utc=shadow.computed_at_utc,
            notes=f"Proactive EBFA ShadowInvoice accrual for contract {shadow.contract_id}.",
            journal_legs=legs,
        )

    def record_late_evidence(
        self,
        event: PhysicalEvidenceEvent,
        closed_shadow: ShadowInvoice,
        contract: RateContractSnapshot,
        open_fiscal_period: str,
        prior_events: Sequence[PhysicalEvidenceEvent] = (),
    ) -> LedgerEntry | None:
        """Emit append-only compensating or intra-period update entry for late telematics."""
        if not _FISCAL_PERIOD_RE.fullmatch(open_fiscal_period):
            raise ValueError(
                f"Open fiscal period {open_fiscal_period!r} must match YYYY-MM format."
            )
        if open_fiscal_period in self._closed_periods:
            raise ValueError(
                f"Target compensation period {open_fiscal_period} is already closed."
            )
        is_same_open_period = (
            open_fiscal_period == closed_shadow.fiscal_period
            and closed_shadow.fiscal_period not in self._closed_periods
        )
        if not is_same_open_period and open_fiscal_period <= closed_shadow.fiscal_period:
            raise ValueError(
                f"Open fiscal period {open_fiscal_period} must be strictly after closed period "
                f"{closed_shadow.fiscal_period}."
            )
        if event.shipment_id != closed_shadow.shipment_id:
            raise ValueError(
                f"Late event shipment_id {event.shipment_id} does not match closed shadow "
                f"shipment_id {closed_shadow.shipment_id}."
            )

        recorded_hash = self._shadow_hashes.get(closed_shadow.shipment_id)
        if recorded_hash is not None:
            current_hash = hashlib.sha256(
                closed_shadow.model_dump_json().encode("utf-8")
            ).hexdigest()
            if current_hash != recorded_hash:
                raise RuntimeError(
                    f"Closed ShadowInvoice immutability violated for {closed_shadow.shipment_id}."
                )

        shp_id = closed_shadow.shipment_id
        existing_events = self._events_by_shipment.get(shp_id)
        merged_raw = [
            *(existing_events if existing_events is not None else prior_events),
            event,
        ]
        deduped_by_id: dict[str, PhysicalEvidenceEvent] = {}
        for ev in merged_raw:
            deduped_by_id[ev.event_id] = ev
        combined_events = sort_evidence_events(list(deduped_by_id.values()))

        recomputed = self._builder.build(
            contract=contract,
            events=combined_events,
            fiscal_period=open_fiscal_period,
        )
        prior_recognized = self._recognized_total_by_shipment.get(
            shp_id, closed_shadow.total_expected_usd
        )
        delta_usd = quantize_cents(recomputed.total_expected_usd - prior_recognized)

        self._events_by_shipment[shp_id] = combined_events
        self._recognized_total_by_shipment[shp_id] = recomputed.total_expected_usd
        cur_open_acc = self._open_accrual_by_shipment.get(shp_id, prior_recognized)
        self._open_accrual_by_shipment[shp_id] = max(
            Decimal("0.00"), quantize_cents(cur_open_acc + delta_usd)
        )

        if delta_usd == Decimal("0.00"):
            return None

        abs_delta = abs(delta_usd)
        if delta_usd > Decimal("0.00"):
            legs = (
                JournalLeg(
                    account=AccountCode.FREIGHT_EXPENSE,
                    side="DEBIT",
                    amount_usd=abs_delta,
                ),
                JournalLeg(
                    account=AccountCode.ACCRUED_FREIGHT_LIABILITY,
                    side="CREDIT",
                    amount_usd=abs_delta,
                ),
            )
        else:
            legs = (
                JournalLeg(
                    account=AccountCode.ACCRUED_FREIGHT_LIABILITY,
                    side="DEBIT",
                    amount_usd=abs_delta,
                ),
                JournalLeg(
                    account=AccountCode.FREIGHT_EXPENSE,
                    side="CREDIT",
                    amount_usd=abs_delta,
                ),
            )

        etype = (
            LedgerEntryType.OPEN_PERIOD_ACCRUAL_UPDATE
            if is_same_open_period
            else LedgerEntryType.OPEN_PERIOD_COMPENSATION
        )
        note_str = (
            f"Intra-period accrual update in open period {open_fiscal_period} for "
            f"{event.event_type.value}."
            if is_same_open_period
            else f"Compensating open-period adjustment in {open_fiscal_period} for late "
            f"{event.event_type.value} affecting closed period {closed_shadow.fiscal_period}."
        )
        return self._append_entry(
            shipment_id=shp_id,
            fiscal_period=open_fiscal_period,
            entry_type=etype,
            amount_delta_usd=delta_usd,
            reference_id=event.event_id,
            posted_at_utc=event.ingested_timestamp_utc,
            notes=note_str,
            journal_legs=legs,
        )

    def record_settlement_decision(
        self,
        decision: MatchDecision,
        fiscal_period: str,
    ) -> LedgerEntry | None:
        """Clear Accrued Freight Liability into Accounts Payable, Dispute Reserve, & Variance."""
        if not _FISCAL_PERIOD_RE.fullmatch(fiscal_period):
            raise ValueError(f"Fiscal period {fiscal_period!r} must match YYYY-MM format.")
        if fiscal_period in self._closed_periods:
            raise ValueError(
                f"Cannot post settlement voucher into closed fiscal period {fiscal_period}."
            )
        if decision.status == MatchStatus.DUPLICATE_REJECTED:
            return None

        shp_id = decision.shipment_id
        vouchered = quantize_cents(decision.approved_amount_usd)
        disputed = quantize_cents(decision.disputed_amount_usd)
        open_acc = self._open_accrual_by_shipment.get(shp_id, Decimal("0.00"))
        open_res = self._dispute_reserve_by_shipment.get(shp_id, Decimal("0.00"))

        legs_list: list[JournalLeg] = []
        pnl_delta = Decimal("0.00")

        # 1. Clear dispute reserve first (on corrected rebills), then open accrued liability
        from_reserve = min(open_res, vouchered)
        rem_to_clear = quantize_cents(vouchered - from_reserve)
        from_accrual = min(open_acc, rem_to_clear)
        price_var_debit = quantize_cents(rem_to_clear - from_accrual)

        if from_reserve > Decimal("0.00"):
            legs_list.append(
                JournalLeg(
                    account=AccountCode.DISPUTE_HOLD_RESERVE,
                    side="DEBIT",
                    amount_usd=from_reserve,
                )
            )
            open_res = quantize_cents(open_res - from_reserve)
        if from_accrual > Decimal("0.00"):
            legs_list.append(
                JournalLeg(
                    account=AccountCode.ACCRUED_FREIGHT_LIABILITY,
                    side="DEBIT",
                    amount_usd=from_accrual,
                )
            )
            open_acc = quantize_cents(open_acc - from_accrual)
        if price_var_debit > Decimal("0.00"):
            legs_list.append(
                JournalLeg(
                    account=AccountCode.PURCHASE_PRICE_VARIANCE,
                    side="DEBIT",
                    amount_usd=price_var_debit,
                )
            )
            pnl_delta = quantize_cents(pnl_delta + price_var_debit)
        if vouchered > Decimal("0.00"):
            legs_list.append(
                JournalLeg(
                    account=AccountCode.ACCOUNTS_PAYABLE,
                    side="CREDIT",
                    amount_usd=vouchered,
                )
            )

        # 2. Recognize favorable micro-underbill savings on clean full auto-approvals
        if (
            decision.status == MatchStatus.AUTO_APPROVED
            and decision.prior_vouchered_credit_usd == Decimal("0.00")
            and decision.claimed_amount_usd < decision.expected_amount_usd
            and open_acc > Decimal("0.00")
        ):
            fav_saving = min(
                open_acc,
                quantize_cents(decision.expected_amount_usd - decision.claimed_amount_usd),
            )
            if fav_saving > Decimal("0.00"):
                legs_list.append(
                    JournalLeg(
                        account=AccountCode.ACCRUED_FREIGHT_LIABILITY,
                        side="DEBIT",
                        amount_usd=fav_saving,
                    )
                )
                legs_list.append(
                    JournalLeg(
                        account=AccountCode.PURCHASE_PRICE_VARIANCE,
                        side="CREDIT",
                        amount_usd=fav_saving,
                    )
                )
                open_acc = quantize_cents(open_acc - fav_saving)
                pnl_delta = quantize_cents(pnl_delta - fav_saving)

        # 3. Reclassify accrued portion of disputed/held claims into Dispute Hold Reserve
        is_hold_or_short = decision.status in {
            MatchStatus.SHORT_PAY_PENDING,
            MatchStatus.DISPUTE_HOLD,
        }
        if is_hold_or_short:
            target_reserve = (
                min(open_acc, disputed)
                if disputed > Decimal("0.00")
                else open_acc
            )
            if target_reserve > Decimal("0.00"):
                legs_list.append(
                    JournalLeg(
                        account=AccountCode.ACCRUED_FREIGHT_LIABILITY,
                        side="DEBIT",
                        amount_usd=target_reserve,
                    )
                )
                legs_list.append(
                    JournalLeg(
                        account=AccountCode.DISPUTE_HOLD_RESERVE,
                        side="CREDIT",
                        amount_usd=target_reserve,
                    )
                )
                open_acc = quantize_cents(open_acc - target_reserve)
                open_res = quantize_cents(open_res + target_reserve)

        self._open_accrual_by_shipment[shp_id] = open_acc
        self._dispute_reserve_by_shipment[shp_id] = open_res
        self._vouchered_ap_by_shipment[shp_id] = quantize_cents(
            self._vouchered_ap_by_shipment.get(shp_id, Decimal("0.00")) + vouchered
        )
        if pnl_delta != Decimal("0.00"):
            self._recognized_total_by_shipment[shp_id] = quantize_cents(
                self._recognized_total_by_shipment.get(shp_id, Decimal("0.00")) + pnl_delta
            )

        if not legs_list:
            return None

        etype = (
            LedgerEntryType.SHORT_PAY_HOLD
            if is_hold_or_short
            else LedgerEntryType.SETTLEMENT_MATCH
        )
        return self._append_entry(
            shipment_id=shp_id,
            fiscal_period=fiscal_period,
            entry_type=etype,
            amount_delta_usd=pnl_delta,
            reference_id=decision.invoice_number,
            posted_at_utc=decision.decided_at_utc,
            notes=(
                f"Plane 1 voucher clearing ({decision.status.value}) for "
                f"{decision.invoice_number}: vouchered=${vouchered}, disputed=${disputed}."
            ),
            journal_legs=tuple(legs_list),
        )

    def record_secondary_dispute_clearance(
        self,
        shipment_id: str,
        invoice_number: str,
        cleared_amount_usd: Decimal,
        fiscal_period: str,
        posted_at_utc: datetime,
    ) -> LedgerEntry | None:
        """Clear a verified paper-receipt reimbursement (e.g., OCR paper lumper) into AP."""
        if not _FISCAL_PERIOD_RE.fullmatch(fiscal_period):
            raise ValueError(f"Fiscal period {fiscal_period!r} must match YYYY-MM format.")
        if fiscal_period in self._closed_periods:
            raise ValueError(
                f"Cannot post secondary clearance into closed fiscal period {fiscal_period}."
            )
        amt = quantize_cents(cleared_amount_usd)
        if amt <= Decimal("0.00"):
            return None

        open_res = self._dispute_reserve_by_shipment.get(shipment_id, Decimal("0.00"))
        from_res = min(open_res, amt)
        exp_add = quantize_cents(amt - from_res)

        legs_list: list[JournalLeg] = []
        if from_res > Decimal("0.00"):
            legs_list.append(
                JournalLeg(
                    account=AccountCode.DISPUTE_HOLD_RESERVE,
                    side="DEBIT",
                    amount_usd=from_res,
                )
            )
            self._dispute_reserve_by_shipment[shipment_id] = quantize_cents(open_res - from_res)
        if exp_add > Decimal("0.00"):
            legs_list.append(
                JournalLeg(
                    account=AccountCode.FREIGHT_EXPENSE,
                    side="DEBIT",
                    amount_usd=exp_add,
                )
            )
            self._recognized_total_by_shipment[shipment_id] = quantize_cents(
                self._recognized_total_by_shipment.get(shipment_id, Decimal("0.00")) + exp_add
            )
        legs_list.append(
            JournalLeg(
                account=AccountCode.ACCOUNTS_PAYABLE,
                side="CREDIT",
                amount_usd=amt,
            )
        )
        self._vouchered_ap_by_shipment[shipment_id] = quantize_cents(
            self._vouchered_ap_by_shipment.get(shipment_id, Decimal("0.00")) + amt
        )
        return self._append_entry(
            shipment_id=shipment_id,
            fiscal_period=fiscal_period,
            entry_type=LedgerEntryType.DISPUTE_CLEARANCE,
            amount_delta_usd=exp_add,
            reference_id=invoice_number,
            posted_at_utc=posted_at_utc,
            notes=f"Secondary OCR/clerk paper-receipt clearance for {invoice_number} (${amt}).",
            journal_legs=tuple(legs_list),
        )

    def entries(self) -> list[LedgerEntry]:
        """Return a shallow copy of all append-only ledger entries."""
        return list(self._entries)

    def period_total(self, fiscal_period: str) -> Decimal:
        """Return net P&L freight expense & price variance recognized in `fiscal_period`."""
        return quantize_cents(
            sum(
                (e.amount_delta_usd for e in self._entries if e.fiscal_period == fiscal_period),
                Decimal("0.00"),
            )
        )

    def account_balance(
        self,
        account: AccountCode,
        fiscal_period: str | None = None,
    ) -> Decimal:
        """Return natural-sign Decimal balance (Dr-Cr for expense; Cr-Dr for liability/AP)."""
        debits = Decimal("0.00")
        credits = Decimal("0.00")
        for e in self._entries:
            if fiscal_period is not None and e.fiscal_period != fiscal_period:
                continue
            for leg in e.journal_legs:
                if leg.account == account:
                    if leg.side == "DEBIT":
                        debits += leg.amount_usd
                    else:
                        credits += leg.amount_usd
        if account in _EXPENSE_ACCOUNTS:
            return quantize_cents(debits - credits)
        return quantize_cents(credits - debits)
