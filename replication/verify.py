#!/usr/bin/env python3
"""Single-Command Open-Science Replication & Integrity Runner (`replication/verify.py`).

Executes Mode B SHA-256 open-data verification against `datasets_manifest.toml`,
runs deterministic unit/invariant tests (`pytest -v`), optionally recomputes the
canonical benchmark sweep (`--recompute`), enforces the Empirical Integrity Gate
(`verify_empirical_integrity.py --standalone --strict`), updates
`replication/VERIFICATION_REPORT.md`, and routes verbose stdout to gitignored
`replication/logs/runs/*.stdout.log`.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import shutil
import subprocess
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65_536), b""):
            h.update(chunk)
    return h.hexdigest()


def _reject_nonfinite(token: str) -> Any:
    raise ValueError(f"Non-finite JSON constant `{token}` encountered")


def _check_finite_json(obj: Any, loc: str = "$") -> None:
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        raise ValueError(f"Non-finite float at {loc}")
    if isinstance(obj, dict):
        for k, v in obj.items():
            _check_finite_json(v, f"{loc}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _check_finite_json(v, f"{loc}[{i}]")


def _resolve_python_runner(repo_root: Path) -> list[str]:
    """Select an environment python/uv runner capable of running pytest and fcdg."""
    if importlib.util.find_spec("pytest") is not None:
        return [sys.executable]
    venv_py = repo_root / ".venv" / "bin" / "python"
    if venv_py.is_file():
        return [str(venv_py)]
    uv_bin = shutil.which("uv")
    if uv_bin and (repo_root / "pyproject.toml").is_file():
        return [uv_bin, "run", "python"]
    return [sys.executable]


def verify_pinned_manifests(repo_root: Path, log_lines: list[str]) -> list[dict[str, str]]:
    """Verify data/raw and data/finops provenance manifests against datasets_manifest.toml."""
    manifest_toml = repo_root / "replication" / "datasets_manifest.toml"
    if not manifest_toml.is_file():
        raise FileNotFoundError(f"Missing Mode B manifest: {manifest_toml}")
    parsed = tomllib.loads(manifest_toml.read_text(encoding="utf-8"))
    datasets = parsed.get("datasets", [])
    if not isinstance(datasets, list) or not datasets:
        raise ValueError("datasets_manifest.toml contains no [[datasets]] entries.")

    prov_cache: dict[str, dict[str, Any]] = {}
    verified: list[dict[str, str]] = []

    for entry in datasets:
        if not isinstance(entry, dict):
            continue
        target_dir = str(entry.get("target_dir", ""))
        pinned_file = str(entry.get("pinned_file", ""))
        expected_sha = str(entry.get("sha256", ""))
        expected_bytes = entry.get("size_bytes")

        fpath = repo_root / target_dir / pinned_file
        if not fpath.is_file():
            raise FileNotFoundError(f"Missing pinned anchor file: {fpath}")

        actual_sha = sha256_file(fpath)
        if actual_sha != expected_sha:
            raise RuntimeError(
                f"SHA-256 mismatch for {target_dir}/{pinned_file}: "
                f"expected={expected_sha}, actual={actual_sha}"
            )
        actual_bytes = fpath.stat().st_size
        if (
            isinstance(expected_bytes, int)
            and expected_bytes > 0
            and actual_bytes != expected_bytes
        ):
            raise RuntimeError(
                f"Byte size mismatch for {target_dir}/{pinned_file}: "
                f"expected={expected_bytes}, actual={actual_bytes}"
            )

        if target_dir not in prov_cache:
            prov_path = repo_root / target_dir / "provenance_manifest.json"
            if not prov_path.is_file():
                raise FileNotFoundError(f"Missing provenance manifest: {prov_path}")
            prov_cache[target_dir] = json.loads(prov_path.read_text(encoding="utf-8"))

        prov_map = prov_cache[target_dir].get("file_sha256_map", {})
        if prov_map.get(pinned_file) != actual_sha:
            raise RuntimeError(
                f"provenance_manifest.json mismatch for {target_dir}/{pinned_file}: "
                f"manifest={prov_map.get(pinned_file)}, disk={actual_sha}"
            )

        verified.append({
            "id": str(entry.get("id", pinned_file)),
            "path": f"{target_dir}/{pinned_file}",
            "bytes": str(actual_bytes),
            "sha256": actual_sha,
        })
        log_lines.append(f"[OK] Anchor {target_dir}/{pinned_file} sha256={actual_sha}")

    return verified


def _run_logged(
    cmd: list[str],
    cwd: Path,
    log_lines: list[str],
    *,
    extra_env: dict[str, str] | None = None,
) -> int:
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=True)
    log_lines.append(f"$ {' '.join(cmd)} -> exit={proc.returncode}")
    if proc.stdout:
        log_lines.append(proc.stdout.rstrip())
    if proc.stderr:
        log_lines.append(proc.stderr.rstrip())
    return proc.returncode


def write_verification_report(
    repo_root: Path,
    verified_anchors: list[dict[str, str]],
    step_statuses: list[tuple[str, str]],
) -> Path:
    """Write SHA-256 verification certificate to replication/VERIFICATION_REPORT.md."""
    report_path = repo_root / "replication" / "VERIFICATION_REPORT.md"
    tracked_rel_paths = (
        "uv.lock",
        "replication/datasets_manifest.toml",
        "replication/results/sweep_summary.json",
        "replication/results/validation_report.md",
        "replication/results/multiseed_confirmatory.json",
        "replication/results/confirmatory_report.md",
        "artifacts/sweeps/sweep_summary.json",
        "artifacts/validation_report.md",
        "artifacts/sweeps/multiseed_confirmatory.json",
        "artifacts/confirmatory_report.md",
        "paper/manuscript.md",
        "paper/references.bib",
    )
    artifact_rows: list[str] = []
    for rel in tracked_rel_paths:
        p = repo_root / rel
        if p.is_file():
            artifact_rows.append(
                f"| `{rel}` | `{p.stat().st_size}` | `{sha256_file(p)}` |"
            )

    anchor_rows = [
        f"| `{a['id']}` | `{a['path']}` | `{a['bytes']}` | `{a['sha256']}` |"
        for a in verified_anchors
    ]
    step_rows = [f"| {name} | **{status}** |" for name, status in step_statuses]
    ts = datetime.now(tz=UTC).isoformat()

    lines = [
        "# Replication Verification Report (`replication/VERIFICATION_REPORT.md`)",
        "",
        f"**Verified At (UTC):** `{ts}`",
        "",
        "## 1. Execution & Gate Status",
        "",
        "| Verification Step | Outcome |",
        "| :--- | :---: |",
        *step_rows,
        "",
        "## 2. Canonical Artifact & Manuscript SHA-256 Digests",
        "",
        "| Artifact Path | Size (Bytes) | SHA-256 |",
        "| :--- | :---: | :--- |",
        *artifact_rows,
        "",
        "## 3. Pinned Open-Data Anchor SHA-256 Digests",
        "",
        "| Anchor ID | File | Size (Bytes) | SHA-256 |",
        "| :--- | :--- | :---: | :--- |",
        *anchor_rows,
        "",
    ]
    report_path.write_text("\n".join(lines), encoding="utf-8")
    return report_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify standalone open-science replication bundle."
    )
    parser.add_argument(
        "--recompute",
        action="store_true",
        help="Re-run schema export and full 270,000-tx sweep (`fcdg.cli run-sweep`).",
    )
    parser.add_argument(
        "--write-report",
        action="store_true",
        help="Write replication/VERIFICATION_REPORT.md (enabled by default).",
    )
    parser.add_argument(
        "--skip-pytest",
        action="store_true",
        help="Skip pytest suite (for minimal metadata-only checks).",
    )
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parents[1]
    logs_dir = repo_root / "replication" / "logs"
    runs_dir = logs_dir / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(tz=UTC).strftime("%Y%m%d_%H%M%S")
    stdout_log = runs_dir / f"verify_{stamp}.stdout.log"
    latest_log = logs_dir / "latest_verification_run.stdout.log"

    log_lines: list[str] = [f"=== Replication Verification Started ({stamp} UTC) ==="]
    step_statuses: list[tuple[str, str]] = []
    py_runner = _resolve_python_runner(repo_root)
    src_env = {"PYTHONPATH": str(repo_root / "src")}

    verified_anchors = verify_pinned_manifests(repo_root, log_lines)
    step_statuses.append(("Mode B Provenance Manifest SHA-256 Check", "PASS"))

    tests_dir = repo_root / "tests"
    if not args.skip_pytest and tests_dir.is_dir() and any(tests_dir.glob("test_*.py")):
        rc = _run_logged(
            [*py_runner, "-m", "pytest", "-v"],
            repo_root,
            log_lines,
            extra_env=src_env,
        )
        step_statuses.append(
            ("Deterministic Test Suite (`pytest -v`)", "PASS" if rc == 0 else "FAIL")
        )
        if rc != 0:
            stdout_log.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
            latest_log.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
            print(f"ERROR: pytest failed (see {stdout_log})", file=sys.stderr)
            return rc

    if args.recompute:
        rc_exp = _run_logged(
            [*py_runner, "-m", "fcdg.cli", "export-schemas"],
            repo_root,
            log_lines,
            extra_env=src_env,
        )
        rc_sw = _run_logged(
            [
                *py_runner,
                "-m",
                "fcdg.cli",
                "run-sweep",
                "--seed",
                "42",
                "--num-shipments",
                "10000",
                "--duration-days",
                "180",
            ],
            repo_root,
            log_lines,
            extra_env=src_env,
        )
        ok_recompute = rc_exp == 0 and rc_sw == 0
        step_statuses.append(
            ("Full Deterministic Sweep Recomputation", "PASS" if ok_recompute else "FAIL")
        )
        if not ok_recompute:
            stdout_log.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
            latest_log.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
            print(f"ERROR: sweep recomputation failed (see {stdout_log})", file=sys.stderr)
            return 1
        src_sw = repo_root / "artifacts" / "sweeps" / "sweep_summary.json"
        src_vr = repo_root / "artifacts" / "validation_report.md"
        src_cf = repo_root / "artifacts" / "sweeps" / "multiseed_confirmatory.json"
        src_cr = repo_root / "artifacts" / "confirmatory_report.md"
        if src_sw.is_file():
            shutil.copy2(src_sw, repo_root / "replication" / "results" / "sweep_summary.json")
        if src_vr.is_file():
            shutil.copy2(src_vr, repo_root / "replication" / "results" / "validation_report.md")
        if src_cf.is_file():
            shutil.copy2(
                src_cf, repo_root / "replication" / "results" / "multiseed_confirmatory.json"
            )
        if src_cr.is_file():
            shutil.copy2(src_cr, repo_root / "replication" / "results" / "confirmatory_report.md")

    sweep_json = repo_root / "replication" / "results" / "sweep_summary.json"
    if sweep_json.is_file():
        parsed_sw = json.loads(
            sweep_json.read_text(encoding="utf-8"),
            parse_constant=_reject_nonfinite,
        )
        _check_finite_json(parsed_sw)
        step_statuses.append(("Finite JSON Check (`sweep_summary.json`)", "PASS"))

    conf_json = repo_root / "replication" / "results" / "multiseed_confirmatory.json"
    if conf_json.is_file():
        parsed_conf = json.loads(
            conf_json.read_text(encoding="utf-8"),
            parse_constant=_reject_nonfinite,
        )
        _check_finite_json(parsed_conf)
        step_statuses.append(("Finite JSON Check (`multiseed_confirmatory.json`)", "PASS"))

    integrity_script = repo_root / "replication" / "scripts" / "verify_empirical_integrity.py"
    if integrity_script.is_file():
        rc_int = _run_logged(
            [sys.executable, str(integrity_script), "--standalone", "--strict"],
            repo_root,
            log_lines,
        )
        step_statuses.append((
            "Empirical Integrity Gate (`--standalone --strict`)",
            "PASS" if rc_int == 0 else "FAIL",
        ))
        if rc_int != 0:
            stdout_log.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
            latest_log.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
            print(f"ERROR: Empirical Integrity Gate failed (see {stdout_log})", file=sys.stderr)
            return rc_int

    report_path = write_verification_report(repo_root, verified_anchors, step_statuses)
    log_lines.append(f"[OK] Wrote {report_path.relative_to(repo_root).as_posix()}")

    rendered_log = "\n".join(log_lines) + "\n"
    stdout_log.write_text(rendered_log, encoding="utf-8")
    latest_log.write_text(rendered_log, encoding="utf-8")

    print(f"Verified {len(verified_anchors)} pinned anchors cleanly.")
    print(f"Verification report written -> {report_path.relative_to(repo_root).as_posix()}")
    print(f"Verbose stdout log -> {stdout_log.relative_to(repo_root).as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
