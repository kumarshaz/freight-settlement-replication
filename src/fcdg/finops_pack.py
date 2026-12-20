"""Auxiliary Interface Check (Domain Pack B): Cloud / AI GPU Cluster FinOps Adapter.

Validates Hexagonal port reuse (`DomainPackAnchorPort` + `SyntheticEventStreamPort`)
as a concise appendix interface check without modifying the core settlement and
sequential drift engines (`ShadowInvoiceBuilder`, `Plane1Matcher`, `AccrualLedger`,
`Plane2DriftEngine`).

Remediation Hygiene (S-3):
  - Preserves authentic negative CAISO SP15 solar-curtailment wholesale electricity
    prices (`-$5.23/MWh` in `eia_ice_electric_2025final.xlsx`) without clamping.
  - Uses sub-2-minute VPC heartbeat jitter (`yard_in_min_range=(1, 2)`,
    `yard_out_min_range=(0, 2)`, `default_yard_buffer_min=2`) rather than a 32-minute
    trucking yard-jockey buffer.
  - Disables physical warehouse paper Comchek lumper receipts
    (`supports_paper_lumper_receipts=False`).
"""

from __future__ import annotations

import csv
import json
import logging
import random
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import openpyxl  # type: ignore[import-untyped]

from fcdg.anchors import verify_provenance_manifest
from fcdg.generator import DomainGenerationProfile, SeededFreightStreamGenerator
from fcdg.schemas import quantize_cents

LOGGER = logging.getLogger("fcdg.finops_pack")

WORKLOAD_BASELINE_PROBS: dict[str, Decimal] = {
    "inference": Decimal("0.04"),
    "finetune": Decimal("0.10"),
    "pretrain": Decimal("0.22"),
}

FINOPS_PROFILE = DomainGenerationProfile(
    domain_name="cloud_gpu_finops",
    fsc_peg_price=Decimal("30.00"),
    fsc_mpg_divisor=Decimal("1000.0"),
    fallback_rate_region="PJM WH Real Time Peak",
    stale_min_delta=Decimal("1.00"),
    stale_balanced_min_delta=Decimal("0.50"),
    stale_fallback_bump=Decimal("4.00"),
    stale_unbalanced_bump=Decimal("8.00"),
    free_detention_minutes=120,
    detention_rate_per_hour=Decimal("75.00"),
    uses_physical_transit_speed=False,
    provisioning_hours_range=(1, 4),
    yard_in_min_range=(1, 2),
    yard_out_min_range=(0, 2),
    default_yard_buffer_min=2,
    legacy_flat_surcharge_per_unit=Decimal("0.02"),
    supports_paper_lumper_receipts=False,
    class_a_note="Stale prior-day EIA wholesale power hub rate applied to grid surcharge.",
    class_b_note="Unverified node-hold / egress fee billed without pod/heartbeat evidence.",
    class_c_note="Incremental Class C Provider x Cluster retry/over-provisioning creep.",
    class_d1_note="Duplicate API + CSV billing claim sharing composite idempotency_key.",
    class_d2_note="Multi-region pod completion log ingested post-close; requires open-period comp.",
    supplemental_note=(
        "Legitimate supplemental FOCUS overage invoice sharing (Provider, Reservation)."
    ),
)


class CloudFinOpsAnchorLoader:
    """Concrete DomainPackAnchorPort grounded in EIA wholesale electricity & FinOps FOCUS."""

    def __init__(self, finops_data_dir: Path) -> None:
        self.finops_data_dir = finops_data_dir
        self._provenance_hashes = verify_provenance_manifest(finops_data_dir)

    def get_provenance_hashes(self) -> dict[str, str]:
        """Return deterministic filename -> SHA-256 map of verified FinOps anchor files."""
        return dict(self._provenance_hashes)

    def load_empirical_benchmarks(self) -> dict[str, object]:
        """Load pinned FinOps FOCUS 1.0, LBNL (2024), and public GPU list-rate anchors."""
        bench_path = self.finops_data_dir / "finops_focus_and_lbnl_benchmarks.json"
        if not bench_path.exists():
            return {}
        data: dict[str, object] = json.loads(bench_path.read_text(encoding="utf-8"))
        return data

    def load_vendors(self, limit: int, seed: int) -> list[dict[str, str | int]]:
        """Load `limit` GPU compute providers stratified across hyperscale/neocloud/edge tiers."""
        csv_path = self.finops_data_dir / "gpu_providers.csv"
        tier1: list[dict[str, str | int]] = []
        tier2: list[dict[str, str | int]] = []
        tier3: list[dict[str, str | int]] = []

        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                rec: dict[str, str | int] = {
                    "carrier_scac": row["provider_code"].strip(),
                    "carrier_dot": row["account_id"].strip(),
                    "legal_name": row["provider_name"].strip(),
                    "phy_state": row["region_primary"].strip(),
                    "power_units": int(row["committed_gpus"]),
                }
                tier = row["tier"].strip()
                if tier == "Tier-1":
                    tier1.append(rec)
                elif tier == "Tier-2":
                    tier2.append(rec)
                else:
                    tier3.append(rec)

        rng = random.Random(seed)
        rng.shuffle(tier1)
        rng.shuffle(tier2)
        rng.shuffle(tier3)

        n_t1 = min(len(tier1), max(1, round(limit * 0.25)))
        n_t2 = min(len(tier2), max(1, round(limit * 0.45)))
        n_t3 = min(len(tier3), max(0, limit - n_t1 - n_t2))
        chosen = tier1[:n_t1] + tier2[:n_t2] + tier3[:n_t3]
        if len(chosen) < limit:
            rem = tier1[n_t1:] + tier2[n_t2:] + tier3[n_t3:]
            chosen.extend(rem[: limit - len(chosen)])

        chosen = chosen[:limit]
        chosen.sort(key=lambda r: str(r["carrier_scac"]))
        LOGGER.info(
            "Sampled %d Cloud GPU FinOps providers (seed=%d).",
            len(chosen),
            seed,
        )
        return chosen

    def load_service_units(self, limit: int, seed: int) -> list[dict[str, str | int | Decimal]]:
        """Load `limit` regional GPU cluster workload queues anchored to EIA wholesale hubs."""
        csv_path = self.finops_data_dir / "cluster_workload_queues.csv"
        by_profile: dict[str, list[dict[str, str]]] = {
            "inference": [],
            "finetune": [],
            "pretrain": [],
        }
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                prof = row["workload_profile"].strip()
                by_profile.setdefault(prof, []).append(row)

        rng = random.Random(seed + 101)
        for rows in by_profile.values():
            rng.shuffle(rows)

        target_weights = [("inference", 0.55), ("finetune", 0.25), ("pretrain", 0.20)]
        selected: list[dict[str, str]] = []
        used_ids: set[str] = set()
        for prof_name, frac in target_weights:
            want = max(1, round(limit * frac))
            for row in by_profile.get(prof_name, []):
                if len(selected) >= limit or want <= 0:
                    break
                cid = row["cluster_id"].strip()
                if cid not in used_ids:
                    used_ids.add(cid)
                    selected.append(row)
                    want -= 1

        if len(selected) < limit:
            for prof_name in ("inference", "finetune", "pretrain"):
                for row in by_profile.get(prof_name, []):
                    if len(selected) >= limit:
                        break
                    cid = row["cluster_id"].strip()
                    if cid not in used_ids:
                        used_ids.add(cid)
                        selected.append(row)

        units: list[dict[str, str | int | Decimal]] = []
        for idx, row in enumerate(selected[:limit], start=1):
            prof_name = row["workload_profile"].strip()
            base_prob = WORKLOAD_BASELINE_PROBS.get(prof_name, Decimal("0.04"))
            pue = Decimal(row["pue"].strip())
            if pue <= Decimal("0"):
                raise ValueError(f"Cluster {row['cluster_id']} has non-positive PUE {pue}.")
            fsc_mpg_divisor = quantize_cents(Decimal("1000.0") / pue)
            units.append(
                {
                    "lane_id": f"GPUQ-{idx:03d}",
                    "origin_zone": row["cluster_zone"].strip(),
                    "dest_zone": f"{row['cluster_id'].strip()}:{prof_name}",
                    "facility_id": row["cluster_id"].strip(),
                    "eia_padd_region": row["eia_power_hub"].strip(),
                    "commodity_name": row["gpu_sku"].strip(),
                    "contracted_miles": int(row["committed_gpu_hours"]),
                    "base_rate_per_mile": quantize_cents(
                        Decimal(row["committed_rate_per_gpu_hr"].strip())
                    ),
                    "fsc_mpg_divisor": fsc_mpg_divisor,
                    "facility_baseline_prob": base_prob,
                }
            )

        LOGGER.info(
            "Sampled %d GPU cluster workload queues across EIA wholesale power hubs (seed=%d).",
            len(units),
            seed,
        )
        return units

    def load_rate_index(self) -> dict[tuple[str, date], Decimal]:
        """Parse pinned U.S. EIA 2025 wholesale electricity workbook into exact Decimal $/MWh.

        Preserves authentic negative CAISO SP15 solar curtailment LMPs (e.g., `-$5.23/MWh`)
        without clamping; `RateContractSnapshot.expected_fsc_usd()` floors `(LMP - $30.00 peg)`
        at exact `$0.00`.
        """
        xlsx_path = self.finops_data_dir / "eia_ice_electric_2025final.xlsx"
        wb = openpyxl.load_workbook(xlsx_path, read_only=True)
        ws = wb[wb.sheetnames[0]]
        index: dict[tuple[str, date], Decimal] = {}

        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row or row[0] is None or row[1] is None or row[6] is None:
                continue
            hub = str(row[0]).strip()
            raw_dt = row[1]
            trade_dt = raw_dt.date() if isinstance(raw_dt, datetime) else raw_dt
            if not isinstance(trade_dt, date):
                continue
            raw_price = row[6]
            if isinstance(raw_price, (int, float)):
                index[(hub, trade_dt)] = quantize_cents(Decimal(str(raw_price)))
        wb.close()

        LOGGER.info(
            "Loaded %d (EIA_hub, trade_date) wholesale electricity entries from %s.",
            len(index),
            xlsx_path.name,
        )
        return index


class CloudFinOpsStreamGenerator(SeededFreightStreamGenerator):
    """SyntheticEventStreamPort generating Cloud / AI GPU Cluster FinOps billing streams."""

    def __init__(self, anchor_loader: CloudFinOpsAnchorLoader) -> None:
        super().__init__(anchor_loader=anchor_loader, profile=FINOPS_PROFILE)
