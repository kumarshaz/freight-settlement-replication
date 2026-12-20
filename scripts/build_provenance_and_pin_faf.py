"""Deterministic Open-Data Pinning & Provenance Manifest Builder.

Extracts a Git-friendly, 100% authentic contiguous-US domestic truck corridor
slice from the official BTS/ORNL FAF5.7.1 archive, verifies the pinned U.S. EIA
Weekly Diesel workbook, FMCSA Motor Carrier Census CSV, and ATRI/DOT/49 CFR
regulatory benchmark JSON, and emits `data/raw/provenance_manifest.json`.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import os
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import openpyxl
import xlrd

# Authoritative U.S. EIA PADD mapping by two-digit state FIPS code (contiguous US)
FIPS_TO_PADD: dict[str, tuple[str, str]] = {
    # PADD 1A (New England)
    "09": ("CT", "PADD_1A"),
    "23": ("ME", "PADD_1A"),
    "25": ("MA", "PADD_1A"),
    "33": ("NH", "PADD_1A"),
    "44": ("RI", "PADD_1A"),
    "50": ("VT", "PADD_1A"),
    # PADD 1B (Central Atlantic)
    "10": ("DE", "PADD_1B"),
    "11": ("DC", "PADD_1B"),
    "24": ("MD", "PADD_1B"),
    "34": ("NJ", "PADD_1B"),
    "36": ("NY", "PADD_1B"),
    "42": ("PA", "PADD_1B"),
    # PADD 1C (Lower Atlantic)
    "12": ("FL", "PADD_1C"),
    "13": ("GA", "PADD_1C"),
    "37": ("NC", "PADD_1C"),
    "45": ("SC", "PADD_1C"),
    "51": ("VA", "PADD_1C"),
    "54": ("WV", "PADD_1C"),
    # PADD 2 (Midwest)
    "17": ("IL", "PADD_2"),
    "18": ("IN", "PADD_2"),
    "19": ("IA", "PADD_2"),
    "20": ("KS", "PADD_2"),
    "21": ("KY", "PADD_2"),
    "26": ("MI", "PADD_2"),
    "27": ("MN", "PADD_2"),
    "29": ("MO", "PADD_2"),
    "31": ("NE", "PADD_2"),
    "38": ("ND", "PADD_2"),
    "39": ("OH", "PADD_2"),
    "40": ("OK", "PADD_2"),
    "46": ("SD", "PADD_2"),
    "47": ("TN", "PADD_2"),
    "55": ("WI", "PADD_2"),
    # PADD 3 (Gulf Coast)
    "01": ("AL", "PADD_3"),
    "05": ("AR", "PADD_3"),
    "22": ("LA", "PADD_3"),
    "28": ("MS", "PADD_3"),
    "35": ("NM", "PADD_3"),
    "48": ("TX", "PADD_3"),
    # PADD 4 (Rocky Mountain)
    "08": ("CO", "PADD_4"),
    "16": ("ID", "PADD_4"),
    "30": ("MT", "PADD_4"),
    "49": ("UT", "PADD_4"),
    "56": ("WY", "PADD_4"),
    # PADD 5 (West Coast - contiguous)
    "04": ("AZ", "PADD_5"),
    "06": ("CA", "PADD_5"),
    "32": ("NV", "PADD_5"),
    "41": ("OR", "PADD_5"),
    "53": ("WA", "PADD_5"),
}

HARNESS_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = HARNESS_DIR / "data" / "raw"
LOG_DIR = HARNESS_DIR / "artifacts" / "logs"
DEFAULT_FAF_ZIP_PATH = Path(
    os.environ.get(
        "FAF5_ZIP_PATH",
        str(HARNESS_DIR / "data" / "upstream" / "FAF5.7.1_2018-2024.zip"),
    )
)


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a local file."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_faf_metadata(meta_path: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Read FAF5 Domestic Zone names and SCTG2 commodity descriptions."""
    wb = openpyxl.load_workbook(meta_path, read_only=True)
    zones: dict[str, str] = {}
    for row in wb["FAF Zone (Domestic)"].iter_rows(min_row=2, values_only=True):
        if row[0] is not None and row[1] is not None:
            zones[str(row[0]).strip().zfill(3)] = str(row[1]).strip()

    commodities: dict[str, str] = {}
    for row in wb["Commodity (SCTG2)"].iter_rows(min_row=2, values_only=True):
        if row[0] is not None and row[1] is not None:
            commodities[str(row[0]).strip().zfill(2)] = str(row[1]).strip()

    wb.close()
    return zones, commodities


def extract_pinned_faf(
    zip_path: Path,
    meta_path: Path,
    out_csv: Path,
    top_n: int = 2500,
) -> dict[str, Any]:
    """Stream FAF5.7.1 CSV from official ZIP and write deterministic top-N truck corridors."""
    logger = logging.getLogger("fcdg.pin")
    zip_sha = sha256_file(zip_path)
    zip_bytes = zip_path.stat().st_size
    logger.info("FAF5 upstream ZIP: %s (%d bytes, sha256=%s)", zip_path.name, zip_bytes, zip_sha)

    zones, commodities = load_faf_metadata(meta_path)
    logger.info(
        "Loaded %d FAF5 domestic zones and %d SCTG2 commodities.",
        len(zones),
        len(commodities),
    )

    # Aggregate by (dms_orig, dms_dest, sctg2) summing 2024 tons, value, and ton-miles
    # for domestic (trade_type=1), truck (dms_mode=1), inter-zone contiguous US corridors.
    agg: dict[tuple[str, str, str], list[float]] = {}
    csv_hasher = hashlib.sha256()
    total_rows = 0
    matched_rows = 0

    with zipfile.ZipFile(zip_path) as zf:
        csv_member = "FAF5.7.1_2018-2024.csv"
        with zf.open(csv_member, "r") as raw_stream:

            def _hashed_lines() -> Any:
                for raw_line in raw_stream:
                    csv_hasher.update(raw_line)
                    yield raw_line.decode("utf-8")

            reader = csv.DictReader(_hashed_lines())
            for row in reader:
                total_rows += 1
                if row["trade_type"] != "1" or row["dms_mode"] != "1":
                    continue
                orig = row["dms_orig"].zfill(3)
                dest = row["dms_dest"].zfill(3)
                if orig == dest:
                    continue
                orig_fips = orig[:2]
                dest_fips = dest[:2]
                if orig_fips not in FIPS_TO_PADD or dest_fips not in FIPS_TO_PADD:
                    continue
                tons = float(row["tons_2024"] or 0.0)
                tmiles = float(row["tmiles_2024"] or 0.0)
                val = float(row["current_value_2024"] or row["value_2024"] or 0.0)
                if tons <= 0.0 or tmiles <= 0.0:
                    continue
                matched_rows += 1
                key = (orig, dest, row["sctg2"].zfill(2))
                bucket = agg.get(key)
                if bucket is None:
                    agg[key] = [tons, tmiles, val]
                else:
                    bucket[0] += tons
                    bucket[1] += tmiles
                    bucket[2] += val

    csv_sha = csv_hasher.hexdigest()
    logger.info(
        "Streamed %d FAF5 rows (%d domestic contiguous truck rows, %d unique O-D x SCTG pairs); "
        "internal CSV sha256=%s",
        total_rows,
        matched_rows,
        len(agg),
        csv_sha,
    )

    records_by_band: dict[str, list[dict[str, Any]]] = {
        "100-250": [],
        "250-500": [],
        "500-1000": [],
        "1000-2000": [],
        "2000+": [],
    }
    for (orig, dest, sctg2), (tons, tmiles, val) in agg.items():
        implied_miles = round((tmiles / tons) * 1000.0)
        if implied_miles < 100 or implied_miles > 3200:
            continue
        if implied_miles < 250:
            band = "100-250"
        elif implied_miles < 500:
            band = "250-500"
        elif implied_miles < 1000:
            band = "500-1000"
        elif implied_miles < 2000:
            band = "1000-2000"
        else:
            band = "2000+"
        orig_state, orig_padd = FIPS_TO_PADD[orig[:2]]
        dest_state, dest_padd = FIPS_TO_PADD[dest[:2]]
        records_by_band[band].append(
            {
                "dms_orig": orig,
                "origin_zone_name": zones.get(orig, f"Zone {orig}"),
                "origin_state": orig_state,
                "origin_eia_padd": orig_padd,
                "dms_dest": dest,
                "dest_zone_name": zones.get(dest, f"Zone {dest}"),
                "dest_state": dest_state,
                "dest_eia_padd": dest_padd,
                "sctg2": sctg2,
                "commodity_name": commodities.get(sctg2, f"SCTG {sctg2}"),
                "implied_miles": implied_miles,
                "distance_band": band,
                "tons_2024_k": f"{tons:.4f}",
                "tmiles_2024_m": f"{tmiles:.4f}",
                "current_value_2024_m": f"{val:.4f}",
                "_sort_tmiles": tmiles,
            }
        )

    per_band = top_n // len(records_by_band)
    selected: list[dict[str, Any]] = []
    for bucket in records_by_band.values():
        bucket.sort(key=lambda r: (-r["_sort_tmiles"], r["dms_orig"], r["dms_dest"], r["sctg2"]))
        selected.extend(bucket[:per_band])
    selected.sort(key=lambda r: (-r["_sort_tmiles"], r["dms_orig"], r["dms_dest"], r["sctg2"]))

    fieldnames = [
        "dms_orig",
        "origin_zone_name",
        "origin_state",
        "origin_eia_padd",
        "dms_dest",
        "dest_zone_name",
        "dest_state",
        "dest_eia_padd",
        "sctg2",
        "commodity_name",
        "implied_miles",
        "distance_band",
        "tons_2024_k",
        "tmiles_2024_m",
        "current_value_2024_m",
    ]
    with out_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for rec in selected:
            writer.writerow({k: rec[k] for k in fieldnames})

    out_sha = sha256_file(out_csv)
    logger.info(
        "Pinned %d BTS FAF5.7.1 domestic truck corridors -> %s (%d bytes, sha256=%s)",
        len(selected),
        out_csv.name,
        out_csv.stat().st_size,
        out_sha,
    )
    logger.info("Sample top-3 FAF5 corridors: %s", selected[:3])
    return {
        "pinned_file": out_csv.name,
        "sha256": out_sha,
        "bytes": out_csv.stat().st_size,
        "rows": len(selected),
        "upstream_archive_url": "https://faf.ornl.gov/faf5/Data/Download_Files/FAF5.7.1_2018-2024.zip",
        "upstream_archive_sha256": zip_sha,
        "upstream_archive_bytes": zip_bytes,
        "upstream_internal_csv": "FAF5.7.1_2018-2024.csv",
        "upstream_internal_csv_sha256": csv_sha,
        "upstream_total_rows": total_rows,
        "extraction_filter": (
            "trade_type=1 (Domestic), dms_mode=1 (Truck), dms_orig!=dms_dest, "
            "contiguous US states, 100 <= implied_miles <= 3200, "
            "stratified 500 top corridors per mileage band (100-250, 250-500, 500-1000, "
            "1000-2000, 2000+) sorted by (-tmiles_2024, dms_orig, dms_dest, sctg2)."
        ),
    }


def inspect_eia(eia_path: Path) -> dict[str, Any]:
    """Verify pinned EIA workbook coverage for 2025-01-01..2025-06-30."""
    logger = logging.getLogger("fcdg.pin")
    wb = xlrd.open_workbook(str(eia_path))
    sheet = wb.sheet_by_name("Data 1")
    weeks_2025_h1 = 0
    total_weeks = 0
    sample_2025: list[dict[str, Any]] = []
    for r in range(3, sheet.nrows):
        raw_dt = sheet.cell_value(r, 0)
        if not isinstance(raw_dt, float):
            continue
        yr, mo, dy, *_ = xlrd.xldate_as_tuple(raw_dt, wb.datemode)
        total_weeks += 1
        if yr == 2025 and 1 <= mo <= 6:
            weeks_2025_h1 += 1
            if len(sample_2025) < 3:
                sample_2025.append(
                    {
                        "week": f"{yr:04d}-{mo:02d}-{dy:02d}",
                        "US_AVG": sheet.cell_value(r, 1),
                        "PADD_1C": sheet.cell_value(r, 5),
                        "PADD_2": sheet.cell_value(r, 6),
                        "PADD_3": sheet.cell_value(r, 7),
                    }
                )
    digest = sha256_file(eia_path)
    logger.info(
        "Verified EIA %s (%d bytes, %d total weekly rows, %d weeks in 2025-H1, sha256=%s)",
        eia_path.name,
        eia_path.stat().st_size,
        total_weeks,
        weeks_2025_h1,
        digest,
    )
    logger.info("Sample 2025-H1 EIA weekly rows: %s", sample_2025)
    return {
        "pinned_file": eia_path.name,
        "sha256": digest,
        "bytes": eia_path.stat().st_size,
        "rows": total_weeks,
        "weeks_in_2025_h1": weeks_2025_h1,
        "source_url": "https://www.eia.gov/petroleum/gasdiesel/xls/psw18vwall.xls",
        "sheet": "Data 1",
        "padd_series_included": [
            "US_AVG",
            "PADD_1",
            "PADD_1A",
            "PADD_1B",
            "PADD_1C",
            "PADD_2",
            "PADD_3",
            "PADD_4",
            "PADD_5",
        ],
    }


def inspect_fmcsa(fmcsa_path: Path) -> dict[str, Any]:
    """Verify pinned FMCSA Motor Carrier Census CSV and log fleet-size summary."""
    logger = logging.getLogger("fcdg.pin")
    rows = 0
    fleet_ge_10 = 0
    samples: list[dict[str, str]] = []
    with fmcsa_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            rows += 1
            try:
                pu = int(float(row["power_units"] or "0"))
            except ValueError:
                pu = 0
            if pu >= 10:
                fleet_ge_10 += 1
            if len(samples) < 3:
                samples.append(
                    {
                        "dot_number": row["dot_number"],
                        "legal_name": row["legal_name"],
                        "phy_state": row["phy_state"],
                        "power_units": row["power_units"],
                    }
                )
    digest = sha256_file(fmcsa_path)
    logger.info(
        "Verified FMCSA %s (%d bytes, %d carriers, %d with >=10 power units, sha256=%s)",
        fmcsa_path.name,
        fmcsa_path.stat().st_size,
        rows,
        fleet_ge_10,
        digest,
    )
    logger.info("Sample FMCSA carriers: %s", samples)
    return {
        "pinned_file": fmcsa_path.name,
        "sha256": digest,
        "bytes": fmcsa_path.stat().st_size,
        "rows": rows,
        "carriers_ge_10_power_units": fleet_ge_10,
        "source_url": (
            "https://data.transportation.gov/resource/az4n-8mr2.csv"
            "?$select=dot_number,legal_name,dba_name,status_code,carrier_operation,"
            "classdef,phy_city,phy_state,phy_zip,power_units,truck_units,fleetsize,"
            "total_drivers,docket1prefix,docket1,crgo_genfreight,mcs150_date"
            "&$where=status_code='A' AND carrier_operation='A' AND crgo_genfreight='X' "
            "AND phy_country='US' AND power_units IS NOT NULL AND power_units != '0' "
            "AND classdef like '%AUTHORIZED FOR HIRE%'"
            "&$order=dot_number ASC&$limit=2500"
        ),
        "scac_disclosure": (
            "Public FMCSA MCMIS Company Census provides authentic USDOT numbers, legal names, "
            "states, and fleet sizes, whereas proprietary NMFTA SCAC codes require a paid "
            "registry license. The anchor loader deterministically derives collision-free "
            "4-character SCAC handles paired with each carrier's verified FMCSA USDOT number."
        ),
    }


def verify_provenance_manifest_on_disk(raw_dir: Path) -> bool:
    """Verify pinned files in ``raw_dir`` against ``provenance_manifest.json`` read-only."""
    logger = logging.getLogger("fcdg.pin")
    manifest_path = raw_dir / "provenance_manifest.json"
    if not manifest_path.is_file():
        logger.error("Missing provenance manifest: %s", manifest_path)
        return False

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.error("Failed reading %s: %s", manifest_path, exc)
        return False

    if not isinstance(manifest, dict):
        logger.error("Invalid manifest structure in %s", manifest_path)
        return False

    anchors = manifest.get("anchors")
    file_map = manifest.get("file_sha256_map")
    if (
        not isinstance(anchors, dict)
        or not anchors
        or not isinstance(file_map, dict)
        or not file_map
    ):
        logger.error("Manifest missing non-empty anchors or file_sha256_map: %s", manifest_path)
        return False

    ok = True
    verified_files: set[str] = set()

    for anchor_id, meta in sorted(anchors.items()):
        if not isinstance(meta, dict):
            logger.error("Anchor %s has invalid metadata", anchor_id)
            ok = False
            continue
        pinned_file = meta.get("pinned_file")
        if (
            not isinstance(pinned_file, str)
            or not pinned_file
            or Path(pinned_file).name != pinned_file
        ):
            logger.error("Anchor %s has invalid pinned_file=%r", anchor_id, pinned_file)
            ok = False
            continue

        target = raw_dir / pinned_file
        if not target.is_file():
            logger.error("Missing pinned file for anchor %s: %s", anchor_id, target)
            ok = False
            continue

        actual_sha = sha256_file(target)
        expected_sha = meta.get("sha256")
        if actual_sha != expected_sha:
            logger.error(
                "SHA-256 mismatch for %s (%s): expected=%s actual=%s",
                anchor_id,
                pinned_file,
                expected_sha,
                actual_sha,
            )
            ok = False

        if pinned_file not in file_map:
            logger.error("Anchor %s file %s missing from file_sha256_map", anchor_id, pinned_file)
            ok = False
        elif file_map[pinned_file] != actual_sha:
            logger.error(
                "file_sha256_map mismatch for %s: expected=%s actual=%s",
                pinned_file,
                file_map[pinned_file],
                actual_sha,
            )
            ok = False

        expected_bytes = meta.get("bytes")
        actual_bytes = target.stat().st_size
        if isinstance(expected_bytes, int) and actual_bytes != expected_bytes:
            logger.error(
                "Byte size mismatch for %s (%s): expected=%d actual=%d",
                anchor_id,
                pinned_file,
                expected_bytes,
                actual_bytes,
            )
            ok = False

        expected_rows = meta.get("rows")
        if pinned_file.endswith(".csv") and isinstance(expected_rows, int):
            with target.open("r", encoding="utf-8", newline="") as handle:
                actual_rows = sum(1 for _ in csv.DictReader(handle))
            if actual_rows != expected_rows:
                logger.error(
                    "CSV row count mismatch for %s (%s): expected=%d actual=%d",
                    anchor_id,
                    pinned_file,
                    expected_rows,
                    actual_rows,
                )
                ok = False

        verified_files.add(pinned_file)

    for fname, expected_sha in sorted(file_map.items()):
        if not isinstance(fname, str) or not fname or Path(fname).name != fname:
            logger.error("Invalid filename in file_sha256_map: %r", fname)
            ok = False
            continue
        if fname in verified_files:
            continue
        target = raw_dir / fname
        if not target.is_file():
            logger.error("Missing file listed in file_sha256_map: %s", target)
            ok = False
            continue
        actual_sha = sha256_file(target)
        if actual_sha != expected_sha:
            logger.error(
                "file_sha256_map SHA-256 mismatch for %s: expected=%s actual=%s",
                fname,
                expected_sha,
                actual_sha,
            )
            ok = False

    if ok:
        logger.info(
            "Verified %d pinned open-data anchors in %s (SHA-256, bytes, CSV rows).",
            len(anchors),
            raw_dir,
        )
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Rebuild or verify open-data provenance manifest."
    )
    parser.add_argument(
        "--faf-zip",
        type=Path,
        default=DEFAULT_FAF_ZIP_PATH,
        help="Path to upstream FAF5.7.1_2018-2024.zip archive.",
    )
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=RAW_DIR,
        help="Directory containing pinned raw open-data anchors and provenance_manifest.json.",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Read-only verification of provenance_manifest.json (SHA-256, bytes, CSV rows) "
        "without requiring the upstream FAF5 ZIP or writing files.",
    )
    args = parser.parse_args()

    if args.verify_only:
        logging.basicConfig(
            level=logging.INFO,
            format="[%(asctime)s] [%(levelname)s] %(message)s",
            handlers=[logging.StreamHandler()],
            force=True,
        )
        return 0 if verify_provenance_manifest_on_disk(args.raw_dir) else 1

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(tz=UTC).strftime("%Y%m%d_%H%M%S")
    log_path = LOG_DIR / f"verbose_execution_{stamp}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] [%(levelname)s] %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(log_path, encoding="utf-8")],
        force=True,
    )
    logger = logging.getLogger("fcdg.pin")
    logger.info("=== Open-Data Pinning & Provenance Verification Started ===")

    raw_dir = args.raw_dir
    meta_path = raw_dir / "FAF5_metadata.xlsx"
    meta_sha = sha256_file(meta_path)
    faf_info = extract_pinned_faf(
        args.faf_zip, meta_path, raw_dir / "bts_faf5_domestic_truck_od.csv"
    )
    eia_info = inspect_eia(raw_dir / "eia_psw18vwall.xls")
    fmcsa_info = inspect_fmcsa(raw_dir / "fmcsa_census_active_truckload.csv")
    bench_path = raw_dir / "empirical_detention_and_regulatory_benchmarks.json"
    bench_sha = sha256_file(bench_path)

    manifest = {
        "schema_version": "1.1",
        "pinned_at_utc": datetime.now(tz=UTC).isoformat(),
        "anchors": {
            "fmcsa_census": fmcsa_info,
            "bts_faf5_od": faf_info,
            "bts_faf5_metadata": {
                "pinned_file": meta_path.name,
                "sha256": meta_sha,
                "bytes": meta_path.stat().st_size,
                "source_url": "https://faf.ornl.gov/faf5/data/FAF5_metadata.xlsx",
            },
            "eia_weekly_diesel": eia_info,
            "atri_dot_49cfr_benchmarks": {
                "pinned_file": bench_path.name,
                "sha256": bench_sha,
                "bytes": bench_path.stat().st_size,
                "sources": [
                    "ATRI (2024) Costs and Consequences of Truck Driver Detention",
                    "U.S. DOT OIG Report CR-2018-019 (ST2018019, Jan 31, 2018)",
                    "49 CFR Parts 377.203, 377.205, and Part 378 (eCFR)",
                ],
            },
        },
        "file_sha256_map": {
            fmcsa_info["pinned_file"]: fmcsa_info["sha256"],
            faf_info["pinned_file"]: faf_info["sha256"],
            meta_path.name: meta_sha,
            eia_info["pinned_file"]: eia_info["sha256"],
            bench_path.name: bench_sha,
        },
    }

    manifest_path = raw_dir / "provenance_manifest.json"
    manifest_text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    manifest_path.write_text(manifest_text, encoding="utf-8")
    logger.info("Wrote provenance manifest -> %s", manifest_path)
    logger.info("Verbose provenance log saved -> %s", log_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
