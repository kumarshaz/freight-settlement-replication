"""Pinned Open-Data Anchor Loader (FMCSA Census, BTS FAF5, U.S. EIA Weekly Diesel).

Reads authentic, SHA-256 verified federal open-data files from `data/raw/` and
provides deterministic seeded sampling for US Truckload (FTL) synthesis runs.
"""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import random
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import xlrd  # type: ignore[import-untyped]

from fcdg.schemas import quantize_cents

LOGGER = logging.getLogger("fcdg.anchors")

EIA_COLUMN_MAP: dict[int, str] = {
    1: "US_AVG",
    2: "PADD_1",
    3: "PADD_1A",
    4: "PADD_1B",
    5: "PADD_1C",
    6: "PADD_2",
    7: "PADD_3",
    8: "PADD_4",
    9: "PADD_5",
}


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65_536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _derive_scac(legal_name: str, dot_number: str, used: set[str]) -> str:
    """Deterministically derive a collision-free 4-letter SCAC handle from FMCSA records."""
    letters = re.sub(r"[^A-Z]", "", legal_name.upper())
    base = (letters + "XXXX")[:4]
    if base not in used:
        used.add(base)
        return base
    h = hashlib.sha256(f"{dot_number}:{legal_name}".encode()).hexdigest().upper()
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ"
    for offset in range(len(alphabet) * len(alphabet)):
        c3 = alphabet[(int(h[0:2], 16) + offset // len(alphabet)) % len(alphabet)]
        c4 = alphabet[(int(h[2:4], 16) + offset % len(alphabet)) % len(alphabet)]
        cand = f"{base[:2]}{c3}{c4}"
        if cand not in used:
            used.add(cand)
            return cand
    raise RuntimeError(f"Exhausted SCAC namespace for DOT {dot_number}")


def verify_provenance_manifest(raw_data_dir: Path) -> dict[str, str]:
    """Verify every pinned file in `raw_data_dir` against `provenance_manifest.json`."""
    manifest_path = raw_data_dir / "provenance_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Missing provenance manifest: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    expected_map: dict[str, str] = dict(manifest["file_sha256_map"])
    verified: dict[str, str] = {}
    for fname in sorted(expected_map):
        fpath = raw_data_dir / fname
        if not fpath.exists():
            raise FileNotFoundError(f"Missing pinned open-data file: {fpath}")
        actual = _sha256_file(fpath)
        expected = expected_map[fname]
        if actual != expected:
            raise RuntimeError(
                f"SHA-256 mismatch for pinned open-data file {fname}: "
                f"expected={expected}, actual={actual}"
            )
        verified[fname] = actual
    LOGGER.info(
        "Verified %d pinned open-data anchors in %s against SHA-256 provenance manifest.",
        len(verified),
        raw_data_dir,
    )
    return verified


class PinnedOpenDataAnchorLoader:
    """Concrete OpenDataAnchorLoader reading pinned federal extracts with SHA-256 verification."""

    def __init__(self, raw_data_dir: Path) -> None:
        self.raw_data_dir = raw_data_dir
        self._provenance_hashes = verify_provenance_manifest(raw_data_dir)

    def get_provenance_hashes(self) -> dict[str, str]:
        """Return deterministic filename -> SHA-256 map of verified raw open-data anchors."""
        return dict(self._provenance_hashes)

    def load_vendors(self, limit: int, seed: int) -> list[dict[str, str | int]]:
        """DomainPackAnchorPort entrypoint delegating to FMCSA carrier loader."""
        return self.load_fmcsa_carriers(limit=limit, seed=seed)

    def load_service_units(self, limit: int, seed: int) -> list[dict[str, str | int | Decimal]]:
        """DomainPackAnchorPort entrypoint delegating to BTS FAF5 lane loader."""
        return self.load_faf_lanes(limit=limit, seed=seed)

    def load_rate_index(self) -> dict[tuple[str, date], Decimal]:
        """DomainPackAnchorPort entrypoint delegating to U.S. EIA weekly diesel index."""
        return self.load_eia_diesel_index()

    def load_empirical_benchmarks(self) -> dict[str, object]:
        """Load pinned ATRI (2024), U.S. DOT OIG (2018), & 49 CFR regulatory benchmarks."""
        bench_path = self.raw_data_dir / "empirical_detention_and_regulatory_benchmarks.json"
        if not bench_path.exists():
            return {}
        data: dict[str, object] = json.loads(bench_path.read_text(encoding="utf-8"))
        return data

    def load_fmcsa_carriers(self, limit: int, seed: int) -> list[dict[str, str | int]]:
        """Load `limit` real FMCSA carriers stratified across small/mid/large fleets."""
        csv_path = self.raw_data_dir / "fmcsa_census_active_truckload.csv"
        small: list[dict[str, str | int]] = []
        medium: list[dict[str, str | int]] = []
        large: list[dict[str, str | int]] = []
        used_scacs: set[str] = set()

        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            rows = sorted(reader, key=lambda r: int(r["dot_number"]))
            for row in rows:
                pu = int(float(row["power_units"] or "0"))
                if pu <= 0:
                    continue
                dot = str(row["dot_number"]).strip()
                name = str(row["legal_name"]).strip()
                scac = _derive_scac(name, dot, used_scacs)
                rec: dict[str, str | int] = {
                    "carrier_scac": scac,
                    "carrier_dot": dot,
                    "legal_name": name,
                    "phy_state": str(row["phy_state"]).strip(),
                    "power_units": pu,
                }
                if pu < 10:
                    small.append(rec)
                elif pu < 100:
                    medium.append(rec)
                else:
                    large.append(rec)

        rng = random.Random(seed)
        rng.shuffle(small)
        rng.shuffle(medium)
        rng.shuffle(large)

        n_large = min(len(large), max(1, round(limit * 0.20)))
        n_med = min(len(medium), max(1, round(limit * 0.45)))
        n_small = min(len(small), max(0, limit - n_large - n_med))
        chosen = large[:n_large] + medium[:n_med] + small[:n_small]
        if len(chosen) < limit:
            remainder = large[n_large:] + medium[n_med:] + small[n_small:]
            chosen.extend(remainder[: limit - len(chosen)])

        chosen = chosen[:limit]
        chosen.sort(key=lambda r: str(r["carrier_scac"]))
        LOGGER.info(
            "Sampled %d FMCSA carriers (large=%d, mid=%d, small=%d, seed=%d).",
            len(chosen),
            n_large,
            n_med,
            n_small,
            seed,
        )
        return chosen

    def load_faf_lanes(self, limit: int, seed: int) -> list[dict[str, str | int | Decimal]]:
        """Load `limit` unique US O-D FTL lanes stratified across BTS FAF5 distance bands."""
        csv_path = self.raw_data_dir / "bts_faf5_domestic_truck_od.csv"
        by_band: dict[str, list[dict[str, str]]] = {
            "100-250": [],
            "250-500": [],
            "500-1000": [],
            "1000-2000": [],
            "2000+": [],
        }
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                band = row["distance_band"]
                if band in by_band:
                    by_band[band].append(row)

        rng = random.Random(seed + 101)
        seen_od: set[tuple[str, str]] = set()
        selected_rows: list[dict[str, str]] = []

        band_keys = list(by_band.keys())
        for b in band_keys:
            rng.shuffle(by_band[b])

        cursors = {b: 0 for b in band_keys}
        while len(selected_rows) < limit:
            progressed = False
            for b in band_keys:
                if len(selected_rows) >= limit:
                    break
                bucket = by_band[b]
                while cursors[b] < len(bucket):
                    cand = bucket[cursors[b]]
                    cursors[b] += 1
                    od = (cand["dms_orig"], cand["dms_dest"])
                    if od not in seen_od:
                        seen_od.add(od)
                        selected_rows.append(cand)
                        progressed = True
                        break
            if not progressed:
                break

        lanes: list[dict[str, str | int | Decimal]] = []
        for idx, row in enumerate(selected_rows, start=1):
            miles = int(row["implied_miles"])
            if miles < 250:
                base_rpm = Decimal("3.10") + Decimal(rng.randint(-20, 25)) / Decimal("100")
            elif miles < 500:
                base_rpm = Decimal("2.65") + Decimal(rng.randint(-20, 20)) / Decimal("100")
            elif miles < 1000:
                base_rpm = Decimal("2.35") + Decimal(rng.randint(-15, 20)) / Decimal("100")
            else:
                base_rpm = Decimal("2.10") + Decimal(rng.randint(-15, 20)) / Decimal("100")

            lanes.append(
                {
                    "lane_id": f"LANE-{idx:03d}",
                    "origin_zone": f"{row['dms_orig']}:{row['origin_zone_name']}",
                    "dest_zone": f"{row['dms_dest']}:{row['dest_zone_name']}",
                    "facility_id": f"FAC-{row['dms_dest']}-{idx:02d}",
                    "eia_padd_region": row["origin_eia_padd"],
                    "commodity_name": row["commodity_name"],
                    "contracted_miles": miles,
                    "base_rate_per_mile": quantize_cents(base_rpm),
                }
            )

        LOGGER.info(
            "Sampled %d unique BTS FAF5 domestic truck O-D lanes across 5 bands (seed=%d).",
            len(lanes),
            seed,
        )
        return lanes

    def load_eia_diesel_index(self) -> dict[tuple[str, date], Decimal]:
        """Parse pinned U.S. EIA weekly diesel workbook into exact Decimal USD/gal index."""
        xls_path = self.raw_data_dir / "eia_psw18vwall.xls"
        wb = xlrd.open_workbook(str(xls_path))
        sheet = wb.sheet_by_name("Data 1")
        index: dict[tuple[str, date], Decimal] = {}

        for row_idx in range(3, sheet.nrows):
            raw_dt = sheet.cell_value(row_idx, 0)
            if not isinstance(raw_dt, float):
                continue
            yr, mo, dy, *_ = xlrd.xldate_as_tuple(raw_dt, wb.datemode)
            week_date = date(yr, mo, dy)
            for col_idx, padd_name in EIA_COLUMN_MAP.items():
                raw_price = sheet.cell_value(row_idx, col_idx)
                if isinstance(raw_price, float) and raw_price > 0.0:
                    index[(padd_name, week_date)] = Decimal(f"{raw_price:.3f}")

        LOGGER.info(
            "Loaded %d (PADD, week) entries from pinned EIA workbook %s.",
            len(index),
            xls_path.name,
        )
        return index
