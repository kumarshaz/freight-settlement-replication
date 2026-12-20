"""Command-line interface for Gate 1 schema exports and downstream harness workflows."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from fcdg.evaluator import run_multiseed_confirmatory, run_sensitivity_sweep
from fcdg.ports import FaultRegimeConfig, SynthesisConfig
from fcdg.schemas import (
    CarrierInvoiceClaim,
    DriftAlert,
    GroundTruthLabel,
    JournalLeg,
    LedgerEntry,
    LineItem,
    MatchDecision,
    PhysicalEvidenceEvent,
    RateContractSnapshot,
    RunManifest,
    ShadowInvoice,
)

LOGGER = logging.getLogger("fcdg.cli")

EXPORTABLE_MODELS: tuple[type[BaseModel], ...] = (
    RateContractSnapshot,
    PhysicalEvidenceEvent,
    LineItem,
    ShadowInvoice,
    CarrierInvoiceClaim,
    MatchDecision,
    JournalLeg,
    LedgerEntry,
    DriftAlert,
    GroundTruthLabel,
    RunManifest,
    FaultRegimeConfig,
    SynthesisConfig,
)


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file using streaming chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65_536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def export_json_schemas(output_dir: Path) -> dict[str, str]:
    """Export Pydantic v2 JSON Schemas via model_json_schema() and return SHA-256 map."""
    output_dir.mkdir(parents=True, exist_ok=True)
    hashes: dict[str, str] = {}
    for model_cls in EXPORTABLE_MODELS:
        schema = model_cls.model_json_schema(mode="serialization")
        target = output_dir / f"{model_cls.__name__}.schema.json"
        rendered = json.dumps(schema, indent=2, sort_keys=True) + "\n"
        target.write_text(rendered, encoding="utf-8")
        digest = sha256_file(target)
        hashes[target.name] = digest
        LOGGER.info(
            "Exported JSON Schema %s (%d bytes, sha256=%s)",
            target.name,
            target.stat().st_size,
            digest,
        )
    return hashes


def configure_logging(log_dir: Path | None) -> Path | None:
    """Configure Rule 6 timestamped verbose logging."""
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    log_path: Path | None = None
    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(tz=UTC).strftime("%Y%m%d_%H%M%S")
        log_path = log_dir / f"verbose_execution_{stamp}.log"
        handlers.append(logging.FileHandler(log_path, encoding="utf-8"))
    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] [%(levelname)s] %(message)s",
        handlers=handlers,
        force=True,
    )
    return log_path


def parse_seeds_spec(spec: str) -> list[int]:
    """Parse a comma-separated seed list or inclusive range (e.g., '101-120' or '101,102')."""
    tokens = [tok.strip() for tok in spec.split(",") if tok.strip()]
    if not tokens:
        raise ValueError(f"Empty seed specification: {spec!r}")
    parsed: list[int] = []
    seen: set[int] = set()
    for tok in tokens:
        if "-" in tok and not tok.startswith("-"):
            parts = tok.split("-")
            if len(parts) != 2:
                raise ValueError(f"Invalid seed range token: {tok!r}")
            lo = int(parts[0].strip())
            hi = int(parts[1].strip())
            if lo > hi:
                raise ValueError(f"Seed range start {lo} exceeds end {hi} in {tok!r}")
            for val in range(lo, hi + 1):
                if val not in seen:
                    seen.add(val)
                    parsed.append(val)
        else:
            val = int(tok)
            if val not in seen:
                seen.add(val)
                parsed.append(val)
    return parsed


def main(argv: list[str] | None = None) -> int:
    """Entry point for `python -m fcdg.cli`."""
    parser = argparse.ArgumentParser(
        prog="fcdg",
        description="EBFA & Dual-Plane FCDG Research Harness CLI",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    export_cmd = subparsers.add_parser(
        "export-schemas",
        help="Export Pydantic v2 JSON Schemas via model_json_schema().",
    )
    export_cmd.add_argument(
        "--output-dir",
        type=Path,
        default=Path("artifacts/schemas"),
        help="Target directory for exported JSON Schema files.",
    )
    export_cmd.add_argument(
        "--log-dir",
        type=Path,
        default=Path("artifacts/logs"),
        help="Directory for timestamped verbose execution logs.",
    )

    sweep_cmd = subparsers.add_parser(
        "run-sweep",
        help="Run calibrated clean, stress, & continuous boundary-dwell validation sweep.",
    )
    sweep_cmd.add_argument(
        "--regimes",
        type=str,
        default=(
            "low,medium,high,stress_noise,stress_subtle_drift,"
            "stress_heterogeneous,stress_boundary_continuous"
        ),
        help=(
            "Comma-separated list of regimes "
            "(low,medium,high,stress_noise,stress_subtle_drift,"
            "stress_heterogeneous,stress_boundary_continuous)."
        ),
    )
    sweep_cmd.add_argument("--seed", type=int, default=42)
    sweep_cmd.add_argument("--num-shipments", type=int, default=10_000)
    sweep_cmd.add_argument("--duration-days", type=int, default=180)
    sweep_cmd.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    sweep_cmd.add_argument("--finops-dir", type=Path, default=Path("data/finops"))
    sweep_cmd.add_argument("--artifacts-dir", type=Path, default=Path("artifacts"))
    sweep_cmd.add_argument("--log-dir", type=Path, default=Path("artifacts/logs"))

    conf_cmd = subparsers.add_parser(
        "run-confirmatory",
        help=(
            "Run multi-seed Monte Carlo stability & misspecification suite (FWER, FDR, ADD, "
            "Student-t clipped CIs, calibrated SPC/ML comparators)."
        ),
    )
    conf_cmd.add_argument(
        "--seeds",
        type=str,
        default="101-120",
        help="Seed range (e.g., '101-120') or comma-separated list (e.g., '101,102').",
    )
    conf_cmd.add_argument("--num-shipments", type=int, default=10_000)
    conf_cmd.add_argument("--duration-days", type=int, default=180)
    conf_cmd.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    conf_cmd.add_argument("--artifacts-dir", type=Path, default=Path("artifacts"))
    conf_cmd.add_argument("--log-dir", type=Path, default=Path("artifacts/logs"))

    args = parser.parse_args(argv)
    configure_logging(args.log_dir)

    if args.command == "export-schemas":
        hashes = export_json_schemas(args.output_dir)
        LOGGER.info("Exported %d JSON Schema files successfully.", len(hashes))
        return 0

    if args.command == "run-sweep":
        regimes = [r.strip().lower() for r in args.regimes.split(",") if r.strip()]
        finops_dir = args.finops_dir if args.finops_dir.exists() else None
        report_path = run_sensitivity_sweep(
            raw_data_dir=args.raw_dir,
            artifacts_dir=args.artifacts_dir,
            regimes=regimes,
            seed=args.seed,
            num_shipments=args.num_shipments,
            duration_days=args.duration_days,
            finops_data_dir=finops_dir,
        )
        LOGGER.info("Gate 5 sensitivity sweep complete -> %s", report_path)
        return 0

    if args.command == "run-confirmatory":
        try:
            seeds = parse_seeds_spec(args.seeds)
        except ValueError as exc:
            parser.error(str(exc))
        report_path = run_multiseed_confirmatory(
            raw_data_dir=args.raw_dir,
            artifacts_dir=args.artifacts_dir,
            seeds=seeds,
            num_shipments=args.num_shipments,
            duration_days=args.duration_days,
        )
        LOGGER.info("Multi-seed stability & misspecification suite complete -> %s", report_path)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
