#!/usr/bin/env python3
"""Result Archive & Snapshot Manager.

Utility to snapshot current canonical evaluation results into timestamped archive
folders, preventing historical runs from being clobbered while keeping canonical
working filenames invariant for manuscript and replication links.

Usage:
    # 1. Snapshot current canonical results with an optional tag:
    python3 scripts/archive_results.py --tag v0_2_0

    # 2. List all existing archived snapshots:
    python3 scripts/archive_results.py --list

    # 3. Restore a previous snapshot into canonical results:
    python3 scripts/archive_results.py --restore 20261129_120000_v0_2_0
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path


def default_results_dir(base_root: Path | None = None) -> Path:
    """Resolve default results directory relative to replication or workspace root."""
    root = base_root if base_root is not None else Path(__file__).resolve().parents[1]
    if (root / "results").is_dir():
        return root / "results"
    if (root / "artifacts").is_dir():
        return root / "artifacts"
    return root / "results"


def list_snapshots(results_dir: Path) -> None:
    """Print all archived result snapshots stored under ``results_dir/archive``."""
    archive_root = results_dir / "archive"
    if not archive_root.is_dir():
        print("No archived snapshots found. Archive directory is empty.")
        return

    snapshots = sorted(p for p in archive_root.iterdir() if p.is_dir())
    if not snapshots:
        print("No archived snapshots found.")
        return

    print(f"Found {len(snapshots)} archived result snapshot(s) in {archive_root}:")
    print("-" * 80)
    for snap in snapshots:
        meta_file = snap / "snapshot_manifest.json"
        tag_str = ""
        created_str = ""
        if meta_file.is_file():
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                tag_str = f" [Tag: {meta.get('tag', 'None')}]"
                created_str = f" (Created: {meta.get('created_utc', '')})"
            except (OSError, json.JSONDecodeError) as exc:
                print(
                    f"  [WARN] Unable to read manifest {meta_file.name}: {exc}",
                    file=sys.stderr,
                )

        sweeps_dir = snap / "sweeps"
        tables_dir = snap / "data_tables"
        file_count = (
            len(list(snap.glob("*.json")))
            + (len(list(sweeps_dir.glob("*.json"))) if sweeps_dir.is_dir() else 0)
            + (len(list(tables_dir.glob("*.csv"))) if tables_dir.is_dir() else 0)
            + len(list(snap.glob("validation_report*.md")))
        )
        print(f"  * {snap.name}{tag_str}{created_str} - {file_count} files")
    print("-" * 80)


def create_snapshot(results_dir: Path, tag: str | None = None) -> Path | None:
    """Archive canonical JSONs, sweep JSONs, CSV data tables, and reports."""
    if not results_dir.is_dir():
        print(f"No results directory found at {results_dir}; skipping snapshot.")
        return None

    top_jsons = sorted(results_dir.glob("*.json"))
    sweeps_dir = results_dir / "sweeps"
    sweep_jsons = sorted(sweeps_dir.glob("*.json")) if sweeps_dir.is_dir() else []
    reports = sorted(results_dir.glob("validation_report*.md"))
    tables_dir = results_dir / "data_tables"
    csv_files = sorted(tables_dir.glob("*.csv")) if tables_dir.is_dir() else []

    if not (top_jsons or sweep_jsons or reports or csv_files):
        print(f"No canonical result artifacts found in {results_dir}; skipping empty snapshot.")
        return None

    now = datetime.now(UTC)
    ts = now.strftime("%Y%m%d_%H%M%S")
    folder_name = f"{ts}_{tag}" if tag else ts
    archive_root = results_dir / "archive"
    target_dir = archive_root / folder_name
    target_dir.mkdir(parents=True, exist_ok=True)

    json_count = 0
    for src_json in top_jsons:
        shutil.copy2(src_json, target_dir / src_json.name)
        json_count += 1

    if sweep_jsons:
        target_sweeps = target_dir / "sweeps"
        target_sweeps.mkdir(parents=True, exist_ok=True)
        for src_sweep in sweep_jsons:
            shutil.copy2(src_sweep, target_sweeps / src_sweep.name)
            json_count += 1

    report_count = 0
    for src_report in reports:
        shutil.copy2(src_report, target_dir / src_report.name)
        report_count += 1

    csv_count = 0
    if csv_files:
        target_tables = target_dir / "data_tables"
        target_tables.mkdir(parents=True, exist_ok=True)
        for src_csv in csv_files:
            shutil.copy2(src_csv, target_tables / src_csv.name)
            csv_count += 1

    manifest = {
        "snapshot_id": folder_name,
        "tag": tag or "unlabeled",
        "created_utc": now.isoformat(),
        "archived_jsons": json_count,
        "archived_csvs": csv_count,
        "archived_reports": report_count,
    }
    (target_dir / "snapshot_manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )

    try:
        disp = target_dir.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        disp = target_dir.name
    print(f"Snapshot created successfully: {disp}")
    print(
        f"Archived {json_count} JSON result files, {csv_count} CSV data tables, "
        f"and {report_count} reports."
    )
    return target_dir


def restore_snapshot(results_dir: Path, snapshot_id: str) -> None:
    """Restore an archived snapshot back into ``results_dir``."""
    archive_root = (results_dir / "archive").resolve()
    if Path(snapshot_id).name != snapshot_id:
        print(f"ERROR: Invalid snapshot ID '{snapshot_id}'", file=sys.stderr)
        sys.exit(1)

    source_dir = (archive_root / snapshot_id).resolve()
    if not source_dir.is_dir() or source_dir.parent != archive_root:
        print(f"ERROR: Snapshot '{snapshot_id}' does not exist in {archive_root}", file=sys.stderr)
        sys.exit(1)

    print(f"Restoring snapshot '{snapshot_id}' into {results_dir}...")
    results_dir.mkdir(parents=True, exist_ok=True)

    for src_json in sorted(source_dir.glob("*.json")):
        if src_json.name == "snapshot_manifest.json":
            continue
        shutil.copy2(src_json, results_dir / src_json.name)

    src_sweeps = source_dir / "sweeps"
    if src_sweeps.is_dir():
        dst_sweeps = results_dir / "sweeps"
        dst_sweeps.mkdir(parents=True, exist_ok=True)
        for src_sweep in sorted(src_sweeps.glob("*.json")):
            shutil.copy2(src_sweep, dst_sweeps / src_sweep.name)

    for src_report in sorted(source_dir.glob("validation_report*.md")):
        shutil.copy2(src_report, results_dir / src_report.name)

    src_tables = source_dir / "data_tables"
    if src_tables.is_dir():
        tables_dir = results_dir / "data_tables"
        tables_dir.mkdir(parents=True, exist_ok=True)
        for src_csv in sorted(src_tables.glob("*.csv")):
            shutil.copy2(src_csv, tables_dir / src_csv.name)

    print("Snapshot restored successfully. Canonical results have been updated.")


def build_parser() -> argparse.ArgumentParser:
    """Construct CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Snapshot and archive canonical evaluation or replication results."
    )
    parser.add_argument(
        "--results-dir",
        type=Path,
        default=None,
        help="Canonical results directory (defaults to results/ or artifacts/ under repo root).",
    )
    parser.add_argument(
        "--tag",
        "-t",
        type=str,
        help="Optional tag/label for this snapshot (e.g., v0_2_0).",
    )
    parser.add_argument(
        "--list",
        "-l",
        action="store_true",
        help="List all existing snapshots.",
    )
    parser.add_argument(
        "--restore",
        "-r",
        type=str,
        help="Snapshot ID to restore into canonical results.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    results_dir = (
        args.results_dir.resolve()
        if args.results_dir is not None
        else default_results_dir().resolve()
    )

    if args.list:
        list_snapshots(results_dir)
    elif args.restore:
        restore_snapshot(results_dir, args.restore)
    else:
        create_snapshot(results_dir, tag=args.tag)
    return 0


if __name__ == "__main__":
    sys.exit(main())
