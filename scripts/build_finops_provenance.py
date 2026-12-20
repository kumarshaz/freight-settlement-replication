"""Deterministic FinOps Domain Pack Reference & Provenance Manifest Builder.

Pins the official U.S. EIA 2025 Wholesale Electricity Market workbook alongside
FinOps Foundation FOCUS 1.0, LBNL (2024) U.S. Data Center Energy Usage Report,
and public hyperscaler GPU catalog calibration tables into `data/finops/`,
emitting `data/finops/provenance_manifest.json` with SHA-256 digests.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
FINOPS_DIR = ROOT_DIR / "data" / "finops"

EIA_WHOLESALE_URL = (
    "https://www.eia.gov/electricity/wholesale/xls/archive/ice_electric-2025final.xlsx"
)


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a local file."""
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65_536), b""):
            h.update(chunk)
    return h.hexdigest()


def write_benchmarks_json(target: Path) -> None:
    """Write pinned FOCUS 1.0, LBNL (2024), and hyperscaler GPU list-rate anchors."""
    payload = {
        "benchmark_id": "cloud-gpu-finops-focus-lbnl-calibration-v1",
        "description": (
            "Pinned public reference taxonomy and empirical benchmarks for Domain Pack B "
            "(Cloud / AI GPU Cluster FinOps) grounded in FinOps FOCUS 1.0, LBNL (Dec 2024), "
            "public hyperscaler 8xH100 node pricing, and U.S. EIA 2025 wholesale power hubs."
        ),
        "sources": {
            "finops_focus_1_0": {
                "citation": (
                    "FinOps Foundation, FinOps Open Cost and Usage Specification (FOCUS) v1.0."
                ),
                "charge_categories": ["Usage", "Purchase", "Adjustment", "Credit", "Tax"],
                "committed_pricing_category": "Committed",
                "overage_pricing_category": "Standard",
                "commitment_used_status": "Used",
                "mapping_note": (
                    "Committed GPU reservation usage maps to LNH; regional wholesale power index "
                    "pass-through maps to FSC; provisioning/retry overage beyond SLA grace maps "
                    "to DET; egress/mount fees map to LMP."
                ),
            },
            "lbnl_2024_datacenter_energy": {
                "citation": (
                    "Lawrence Berkeley National Laboratory (LBNL), '2024 United States Data "
                    "Center Energy Usage Report', U.S. Department of Energy, December 2024."
                ),
                "us_fleet_average_pue_2023": 1.40,
                "projected_liquid_cooled_pue_2028_range": [1.15, 1.35],
                "total_us_datacenter_twh_2023": 176.0,
                "projected_us_datacenter_twh_2028_range": [325.0, 580.0],
                "ai_rack_kw_range": [40, 120],
            },
            "public_gpu_list_rate_anchors_usd_per_gpu_hr": {
                "aws_p5_48xlarge_8x_h100_range": [6.88, 12.29],
                "gcp_a3_highgpu_8g_8x_h100_range": [10.98, 11.06],
                "azure_nd96isr_h100_v5": 12.29,
                "note": (
                    "Synthetic reference provider catalogs in gpu_providers.csv and "
                    "cluster_workload_queues.csv model discounted 1-yr committed reservation rates "
                    "($1.45-$6.95/GPU-hr across L40S/A100/H100 SKUs) with explicit simulation "
                    "framing."
                ),
            },
            "eia_wholesale_electricity_2025": {
                "citation": (
                    "U.S. Energy Information Administration (EIA), Wholesale Electricity and "
                    "Natural Gas Market Data (ICE 2025 Final)."
                ),
                "source_url": EIA_WHOLESALE_URL,
                "hubs_covered": [
                    "PJM WH Real Time Peak",
                    "Indiana Hub RT Peak",
                    "Mid C Peak",
                    "NP15 EZ Gen DA LMP Peak",
                    "SP15 EZ Gen DA LMP Peak",
                    "Nepool MH DA LMP Peak",
                    "Palo Verde Peak",
                ],
            },
        },
    }
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def write_providers_csv(target: Path) -> int:
    """Write 50 deterministic reference GPU compute provider account profiles."""
    tiers = [
        ("HYPR", "Hyperscale Reserve Pool", "Tier-1", 512),
        ("NEOC", "Neocloud Bare-Metal GPU", "Tier-1", 256),
        ("COLO", "Colocation Liquid-Cooled", "Tier-2", 128),
        ("EDGE", "Regional Inference Fleet", "Tier-3", 64),
    ]
    regions = ["US-EAST", "US-WEST", "US-CENTRAL", "US-NORTHEAST", "US-SOUTHWEST"]
    rows: list[dict[str, str | int]] = []
    for idx in range(1, 51):
        prefix, desc, tier, gpus = tiers[(idx - 1) % len(tiers)]
        scac = f"{prefix[:2]}{chr(65 + (idx - 1) // 26)}{chr(65 + (idx - 1) % 26)}"
        rows.append(
            {
                "provider_code": scac,
                "account_id": f"ACCT-{1000 + idx}",
                "provider_name": f"{desc} #{idx:02d} (Reference)",
                "region_primary": regions[(idx - 1) % len(regions)],
                "tier": tier,
                "committed_gpus": gpus + (idx % 4) * 32,
            }
        )

    with target.open("w", encoding="utf-8", newline="\n") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "provider_code",
                "account_id",
                "provider_name",
                "region_primary",
                "tier",
                "committed_gpus",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def write_clusters_csv(target: Path) -> int:
    """Write 50 reference (Region x GPU Cluster Queue) definitions pinned to EIA power hubs."""
    hub_specs = [
        ("US-EAST-VA", "PJM WH Real Time Peak", "H100-SXM5-80GB", "6.88", 1.18, 960, "pretrain"),
        ("US-WEST-OR", "Mid C Peak", "H100-SXM5-80GB", "6.45", 1.15, 1120, "pretrain"),
        ("US-CA-NORTH", "NP15 EZ Gen DA LMP Peak", "A100-80GB", "3.40", 1.28, 640, "finetune"),
        ("US-CA-SOUTH", "SP15 EZ Gen DA LMP Peak", "A100-80GB", "3.25", 1.30, 560, "inference"),
        ("US-NE-MA", "Nepool MH DA LMP Peak", "H100-SXM5-80GB", "6.95", 1.20, 880, "pretrain"),
        ("US-MW-IN", "Indiana Hub RT Peak", "L40S-48GB", "1.45", 1.36, 480, "inference"),
        ("US-SW-AZ", "Palo Verde Peak", "A100-80GB", "3.15", 1.34, 720, "finetune"),
    ]
    rows: list[dict[str, str | int | float]] = []
    for idx in range(1, 51):
        region, hub, sku, rate, pue, base_gpu_hrs, workload = hub_specs[(idx - 1) % len(hub_specs)]
        rows.append(
            {
                "cluster_id": f"CLU-{region}-{idx:02d}",
                "origin_region": region,
                "cluster_zone": f"{region}:{sku}",
                "eia_power_hub": hub,
                "gpu_sku": sku,
                "committed_rate_per_gpu_hr": rate,
                "pue": pue,
                "committed_gpu_hours": base_gpu_hrs + ((idx * 40) % 480),
                "workload_profile": workload,
            }
        )

    with target.open("w", encoding="utf-8", newline="\n") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "cluster_id",
                "origin_region",
                "cluster_zone",
                "eia_power_hub",
                "gpu_sku",
                "committed_rate_per_gpu_hr",
                "pue",
                "committed_gpu_hours",
                "workload_profile",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def verify_finops_provenance_manifest(finops_dir: Path) -> bool:
    """Verify all pinned FinOps files in ``finops_dir`` against ``provenance_manifest.json``."""
    logger = logging.getLogger("fcdg.finops_pin")
    manifest_path = finops_dir / "provenance_manifest.json"
    if not manifest_path.is_file():
        logger.error("Missing FinOps provenance manifest: %s", manifest_path)
        return False

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.error("Failed reading %s: %s", manifest_path, exc)
        return False

    if not isinstance(manifest, dict):
        logger.error("Invalid FinOps manifest structure in %s", manifest_path)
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

        target = finops_dir / pinned_file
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
        target = finops_dir / fname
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
            "Verified %d pinned FinOps anchors in %s (SHA-256, bytes, CSV rows).",
            len(anchors),
            finops_dir,
        )
    return ok


def main() -> int:
    """Build or verify FinOps reference files and provenance_manifest.json."""
    parser = argparse.ArgumentParser(
        description="Build or verify Cloud GPU FinOps provenance manifest."
    )
    parser.add_argument(
        "--finops-dir",
        type=Path,
        default=FINOPS_DIR,
        help="Directory containing FinOps reference files and provenance_manifest.json.",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Read-only verification of provenance_manifest.json (SHA-256, bytes, CSV rows).",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] [%(levelname)s] %(message)s",
        handlers=[logging.StreamHandler()],
        force=True,
    )

    finops_dir = args.finops_dir
    if args.verify_only:
        return 0 if verify_finops_provenance_manifest(finops_dir) else 1

    finops_dir.mkdir(parents=True, exist_ok=True)
    eia_path = finops_dir / "eia_ice_electric_2025final.xlsx"
    if not eia_path.exists():
        raise FileNotFoundError(
            f"Missing {eia_path}. Download from {EIA_WHOLESALE_URL} first."
        )

    bench_path = finops_dir / "finops_focus_and_lbnl_benchmarks.json"
    prov_csv = finops_dir / "gpu_providers.csv"
    clus_csv = finops_dir / "cluster_workload_queues.csv"

    write_benchmarks_json(bench_path)
    n_prov = write_providers_csv(prov_csv)
    n_clus = write_clusters_csv(clus_csv)

    files = [eia_path, bench_path, prov_csv, clus_csv]
    file_sha_map = {f.name: sha256_file(f) for f in sorted(files, key=lambda p: p.name)}

    manifest = {
        "schema_version": "1.0",
        "domain_pack": "cloud_gpu_finops",
        "pinned_at_utc": datetime.now(tz=UTC).isoformat(),
        "disclosure": (
            "Wholesale electricity prices are authentic U.S. EIA 2025 ICE market trades; "
            "gpu_providers.csv and cluster_workload_queues.csv are reference calibration catalogs "
            "bounded to LBNL (2024) PUE and public hyperscaler GPU list rates for simulation."
        ),
        "anchors": {
            "eia_wholesale_electricity_2025": {
                "pinned_file": eia_path.name,
                "source_url": EIA_WHOLESALE_URL,
                "bytes": eia_path.stat().st_size,
                "sha256": file_sha_map[eia_path.name],
            },
            "finops_focus_and_lbnl_benchmarks": {
                "pinned_file": bench_path.name,
                "bytes": bench_path.stat().st_size,
                "sha256": file_sha_map[bench_path.name],
            },
            "gpu_providers_reference": {
                "pinned_file": prov_csv.name,
                "rows": n_prov,
                "bytes": prov_csv.stat().st_size,
                "sha256": file_sha_map[prov_csv.name],
            },
            "cluster_workload_queues_reference": {
                "pinned_file": clus_csv.name,
                "rows": n_clus,
                "bytes": clus_csv.stat().st_size,
                "sha256": file_sha_map[clus_csv.name],
            },
        },
        "file_sha256_map": file_sha_map,
    }
    manifest_path = finops_dir / "provenance_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {manifest_path} covering {len(file_sha_map)} SHA-256 pinned files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
