#!/usr/bin/env python3
"""Automated Empirical Integrity Gate (3-Check Verification Harness).

Stdlib-only Python 3.12 CLI enforcing the three-part Empirical Integrity Gate across
standalone simulation repositories (``freight-settlement`` / ``fcdg-harness``) and
isolated observational study workspaces:

  1. Check 1 — Static Anti-Fabrication & Domain Anti-Leakage Scan (AST + regex):
     - In ``observational`` mode: flags ``random``, ``np.random``, ``numpy.random``,
       ``faker``, ``mock_data``, ``arm_pass = True``, and ``unittest.mock`` unless
       annotated with ``# integrity-allow: <reason>``.
     - In ``simulation`` mode (auto-selected when ``src/fcdg`` exists): permits
       explicit deterministic ``random.Random(seed)`` instantiation and
       ``rng: random.Random`` type references while still banning module-level
       unseeded ``random.*`` calls (``random.random()``, ``random.randint()``,
       ``random.choice()``, etc.), unseeded ``random.Random()``, ``np.random``
       without allowlist, ``faker``, ``mock_data``, and ``arm_pass = True``.
     - In all modes: bans silent broad ``except`` handlers (``pass`` / ``continue`` /
       ``...`` with no logging or re-raise), and flags ``ground_truth_labels`` /
       ``GroundTruthLabel`` references in non-evaluator inference/matcher/detector/
       ledger/baseline modules (``shadow_builder.py``, ``plane1_matcher.py``,
       ``ledger.py``, ``plane2_drift.py``, ``baselines.py``, ``isolation_forest.py``).

  2. Check 2 — Row-Count & Simulation Conservation Audit:
     Scans JSON ledgers for attrition records (``n_raw``/``n_excluded``/``n_final`` or
     ``raw_count``/``excluded_count``/``final_count``) and, in ``simulation`` mode,
     sweep regime conservation invariants, verifying exact non-negative conservation
     and finite JSON (zero ``NaN`` / ``Infinity``).

  3. Check 3 — Manuscript-to-Ledger Parity & Hygiene Audit:
     When a manuscript or validation report ``.md`` is provided or discovered,
     verifies referenced JSON existence/validity, explicit ledger assertions and
     same-line backticked numeric claims, absence of raw LaTeX table/figure bleed,
     and protocol freeze status (warning when optional protocol is absent alongside
     ``validation_report.md`` unless ``--manuscript`` points to a drafted
     manuscript or ``--strict`` is enabled).

Usage:
    python3 scripts/verify_empirical_integrity.py --standalone
    python3 scripts/verify_empirical_integrity.py --mode simulation --strict
    python3 scripts/verify_empirical_integrity.py --study <slug> --mode observational
    python3 scripts/verify_empirical_integrity.py --topic <slug> --strict --json-out report.json
    python3 scripts/verify_empirical_integrity.py --self-test
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import math
import re
import sys
import tempfile
import tokenize
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeGuard

SKIP_DIRS = frozenset({
    "__pycache__",
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "_synthetic_superseded",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
})

RESTRICTED_NON_EVALUATOR_FILES = frozenset({
    "shadow_builder.py",
    "plane1_matcher.py",
    "ledger.py",
    "plane2_drift.py",
    "baselines.py",
    "isolation_forest.py",
})

EXEMPT_FCDG_FILES = frozenset({
    "__init__.py",
    "generator.py",
    "finops_pack.py",
    "evaluator.py",
    "cli.py",
    "anchors.py",
    "ports.py",
    "schemas.py",
})

MONETARY_RATE_FIELDS = frozenset({
    "amount_usd",
    "rate_per_mile",
    "base_rate_per_mile",
    "detention_rate_per_hour",
    "eia_diesel_price",
    "fsc_peg_price",
    "fsc_mpg_divisor",
    "expected_usd",
    "expected_amount_usd",
    "claimed_usd",
    "claimed_amount_usd",
    "approved_usd",
    "approved_amount_usd",
    "disputed_usd",
    "disputed_amount_usd",
    "amount_delta_usd",
    "delta_usd",
    "total_expected_usd",
    "estimated_exposure_usd",
})

ALLOWLIST_RE = re.compile(r"#\s*integrity-allow:\s*([A-Za-z0-9_.\-][^\n]*)")
RAW_LATEX_RE = re.compile(r"\\begin\{(?:table|figure|tabular)\*?\}")
JSON_REF_RE = re.compile(
    r"(?<![\w*<{\[])"
    r"((?:[A-Za-z0-9_.\-]+/)*(?:results|data|artifacts)/[A-Za-z0-9_.\-/]+\.json)"
    r"(?![\w*>}\]])"
)
LEDGER_KEY_RE = re.compile(
    r"((?:[A-Za-z0-9_.\-]+/)*(?:results|data|artifacts)/[A-Za-z0-9_.\-/]+\.json)"
    r"(?:::|#|:)([A-Za-z0-9_.\[\]-]+)\s*={1,2}\s*([+-]?\$?\d[\d,]*(?:\.\d+)?(?:%|d)?)"
)
BACKTICK_RE = re.compile(r"`([^`\n]+)`")
NUM_TOKEN_RE = re.compile(
    r"^(?:[A-Za-z_][A-Za-z0-9_]*\s*=\s*)?"
    r"([+-]?)\$?(\d[\d,]*(?:\.\d+)?)(%|d)?$"
)
DECIMAL_STR_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?$")

REGEX_BANNED_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("regex-numpy-random", re.compile(r"\b(?:np|numpy)\.random\b")),
    ("regex-faker", re.compile(r"\bfaker\b")),
    ("regex-mock-data", re.compile(r"\bmock_data\b")),
    ("regex-arm-pass", re.compile(r"\barm_pass\s*=\s*True\b")),
)

SKIP_TOKEN_TYPES: frozenset[int] = frozenset(
    t
    for t in (
        tokenize.COMMENT,
        tokenize.STRING,
        tokenize.NL,
        tokenize.NEWLINE,
        tokenize.ENCODING,
        tokenize.ENDMARKER,
        getattr(tokenize, "FSTRING_START", -1),
        getattr(tokenize, "FSTRING_MIDDLE", -1),
        getattr(tokenize, "FSTRING_END", -1),
    )
    if t >= 0
)


@dataclass
class Finding:
    """Represents a single check error, warning, or allowlisted suppression."""

    check: str
    severity: str  # "ERROR" | "WARNING" | "ALLOW"
    file: str
    line: int
    rule: str
    message: str
    snippet: str = ""
    allow_reason: str = ""


@dataclass
class AttritionRecord:
    """Represents one audited row-count or simulation conservation record."""

    file: str
    json_path: str
    schema: str
    n_raw: Any
    n_excluded: Any
    n_final: Any
    valid: bool
    message: str


@dataclass
class ResolvedInputs:
    """Resolved directories and artifact paths for a verification run."""

    workspace_root: Path
    mode: str  # "simulation" | "observational"
    standalone: bool
    topic: str | None
    topic_dir: Path | None
    scripts_dirs: list[Path]
    results_dirs: list[Path]
    manuscript: Path | None
    protocol: Path | None
    scripts_explicit: bool = False
    results_explicit: bool = False
    manuscript_explicit: bool = False
    protocol_explicit: bool = False


@dataclass
class IntegrityReport:
    """Aggregated machine- and human-readable Empirical Integrity Gate report."""

    schema_version: str
    generated_at_utc: str
    strict: bool
    overall_status: str
    exit_code: int
    inputs: dict[str, Any]
    check1_static_anti_fabrication: dict[str, Any] = field(default_factory=dict)
    check2_row_count_conservation: dict[str, Any] = field(default_factory=dict)
    check3_manuscript_parity_and_hygiene: dict[str, Any] = field(default_factory=dict)
    errors: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    allowlisted: list[dict[str, Any]] = field(default_factory=list)


def _reject_nonfinite_json(token: str) -> Any:
    """Reject NaN/Infinity constants during JSON parsing."""
    raise ValueError(f"Non-finite JSON constant '{token}' is forbidden")


def _load_json_strict(path: Path) -> Any:
    """Load JSON strictly rejecting NaN/Infinity tokens and non-finite floats."""
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw, parse_constant=_reject_nonfinite_json)
    bad = _find_nonfinite_float(data)
    if bad is not None:
        raise ValueError(f"Non-finite float detected at {bad}")
    return data


def _find_nonfinite_float(obj: Any, path: str = "$") -> str | None:
    """Recursively verify all floats in a parsed JSON value are finite."""
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return f"{path}={obj}"
    elif isinstance(obj, dict):
        for k, v in obj.items():
            bad = _find_nonfinite_float(v, f"{path}.{k}")
            if bad is not None:
                return bad
    elif isinstance(obj, list):
        for idx, v in enumerate(obj):
            bad = _find_nonfinite_float(v, f"{path}[{idx}]")
            if bad is not None:
                return bad
    return None


def _is_nonbool_int(val: Any) -> TypeGuard[int]:
    """Return True iff val is an int and not a bool."""
    return isinstance(val, int) and not isinstance(val, bool)


def _rel_display(path: Path, base: Path) -> str:
    """Format a path relative to base when possible."""
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _should_skip_path(path: Path) -> bool:
    """Return True if any path segment is in SKIP_DIRS."""
    return any(part in SKIP_DIRS for part in path.parts)


def _discover_workspace_root() -> Path:
    """Resolve repository root containing src/fcdg, studies, topics, or pyproject.toml."""
    resolved = Path(__file__).resolve()
    for parent_idx in (1, 2):
        if len(resolved.parents) <= parent_idx:
            continue
        cand = resolved.parents[parent_idx]
        if (cand / "src" / "fcdg").is_dir():
            return cand
        for marker in ("studies", "topics", "pyproject.toml"):
            if (cand / marker).exists():
                return cand
    return Path.cwd()


def _discover_manuscript(topic_dir: Path) -> Path | None:
    """Discover the active canonical manuscript or newest draft in topic_dir."""
    direct_candidates = (
        topic_dir / "manuscript.md",
        topic_dir / "paper" / "manuscript.md",
        topic_dir / "drafts" / "manuscript.md",
    )
    for cand in direct_candidates:
        if cand.is_file():
            return cand

    drafts_dir = topic_dir / "drafts"
    if not drafts_dir.is_dir():
        return None

    candidates: list[Path] = []
    for md in drafts_dir.glob("*.md"):
        low = md.name.lower()
        if (
            low == "readme.md"
            or low.startswith("plagiarism_audit")
            or low.startswith("review")
            or "publication_guide" in low
        ):
            continue
        candidates.append(md)

    if not candidates:
        return None
    candidates.sort(key=lambda p: p.name, reverse=True)
    return candidates[0]


def _discover_standalone_manuscript(workspace_root: Path) -> Path | None:
    """Discover canonical paper/manuscript.md, draft, or artifacts/validation_report.md."""
    for cand in (
        workspace_root / "paper" / "manuscript.md",
        workspace_root / "manuscript.md",
    ):
        if cand.is_file():
            return cand

    paper_dir = workspace_root / "paper"
    if paper_dir.is_dir():
        drafts = sorted(
            (
                p
                for p in paper_dir.glob("draft_v*_*.md")
                if p.is_file() and "publication_guide" not in p.name.lower()
            ),
            key=lambda p: p.name,
            reverse=True,
        )
        if drafts:
            return drafts[0]

    val_report = workspace_root / "artifacts" / "validation_report.md"
    if val_report.is_file():
        return val_report
    rep_report = workspace_root / "replication" / "results" / "validation_report.md"
    if rep_report.is_file():
        return rep_report
    return None


def _resolve_study_dir(workspace_root: Path, slug: str, prefer_studies: bool) -> Path:
    """Resolve study or topic directory under the studies or topics container."""
    order = ("studies", "topics") if prefer_studies else ("topics", "studies")
    for root_name in order:
        cand = workspace_root / root_name / slug
        if cand.is_dir():
            return cand
    preferred = workspace_root / order[0] / slug
    raise FileNotFoundError(f"Study/topic directory not found: {preferred}")


def _resolve_mode(requested_mode: str, workspace_root: Path, scripts_dirs: list[Path]) -> str:
    """Resolve simulation vs observational mode from CLI flag or workspace layout."""
    if requested_mode in ("simulation", "observational"):
        return requested_mode
    if (workspace_root / "src" / "fcdg").is_dir():
        return "simulation"
    if any("fcdg" in sd.parts for sd in scripts_dirs):
        return "simulation"
    return "observational"


def _dedup_paths(paths: list[Path]) -> list[Path]:
    """Preserve path order while removing resolved duplicates."""
    seen: set[Path] = set()
    unique: list[Path] = []
    for p in paths:
        rp = p.resolve()
        if rp not in seen:
            seen.add(rp)
            unique.append(p)
    return unique


def resolve_inputs(args: argparse.Namespace) -> ResolvedInputs:
    """Resolve standalone, study/topic, and explicit directory/file inputs."""
    workspace_root = Path(args.root).resolve() if args.root else _discover_workspace_root()
    requested_mode = getattr(args, "mode", "auto") or "auto"
    standalone_flag = bool(getattr(args, "standalone", False))
    study_slug = getattr(args, "study", None)
    topic_slug = getattr(args, "topic", None)
    slug = study_slug or topic_slug

    def _resolve_arg_path(raw_arg: str | None) -> Path | None:
        if not raw_arg:
            return None
        p = Path(raw_arg)
        if not p.is_absolute() and not p.exists() and (workspace_root / p).exists():
            return workspace_root / p
        return p

    scripts_dirs: list[Path] = (
        [p for p in (_resolve_arg_path(args.scripts_dir),) if p is not None]
        if args.scripts_dir
        else []
    )
    results_dirs: list[Path] = (
        [p for p in (_resolve_arg_path(args.results_dir),) if p is not None]
        if args.results_dir
        else []
    )
    manuscript: Path | None = _resolve_arg_path(args.manuscript)
    protocol: Path | None = _resolve_arg_path(args.protocol)
    topic_dir: Path | None = None

    use_standalone = standalone_flag or (
        slug is None and (workspace_root / "src" / "fcdg").is_dir()
    )

    if slug:
        topic_dir = _resolve_study_dir(
            workspace_root,
            slug,
            prefer_studies=bool(study_slug),
        )
        if not scripts_dirs:
            if (topic_dir / "data").is_dir():
                scripts_dirs = [topic_dir / "data"]
            elif (topic_dir / "scripts").is_dir():
                scripts_dirs = [topic_dir / "scripts"]
            else:
                scripts_dirs = [topic_dir / "data"]

        if not results_dirs:
            for cand in (topic_dir / "results", topic_dir / "data" / "results"):
                if cand.is_dir():
                    results_dirs.append(cand)
            if not results_dirs and (topic_dir / "data").is_dir():
                results_dirs.append(topic_dir / "data")

        if manuscript is None:
            manuscript = _discover_manuscript(topic_dir)

        if protocol is None:
            if (topic_dir / "data" / "study_protocol.md").exists():
                protocol = topic_dir / "data" / "study_protocol.md"
            elif (topic_dir / "study_protocol.md").exists():
                protocol = topic_dir / "study_protocol.md"
            else:
                protocol = topic_dir / "data" / "study_protocol.md"

    elif use_standalone:
        if not scripts_dirs:
            cands = [
                d
                for d in (workspace_root / "scripts", workspace_root / "src" / "fcdg")
                if d.is_dir()
            ]
            if not (workspace_root / "scripts").is_dir() and (
                workspace_root / "replication" / "scripts"
            ).is_dir():
                cands.append(workspace_root / "replication" / "scripts")
            scripts_dirs = cands if cands else [workspace_root / "scripts"]

        if not results_dirs:
            res_cands = [
                d
                for d in (
                    workspace_root / "artifacts" / "sweeps",
                    workspace_root / "artifacts",
                    workspace_root / "results",
                    workspace_root / "replication" / "results",
                )
                if d.is_dir()
            ]
            results_dirs = _dedup_paths(res_cands)

        if manuscript is None:
            manuscript = _discover_standalone_manuscript(workspace_root)

        if protocol is None:
            proto_cands = (
                workspace_root / "study_protocol.md",
                workspace_root / "planning" / "study_protocol.md",
                workspace_root / "replication" / "study_protocol.md",
                workspace_root / "docs" / "study_protocol.md",
            )
            protocol = next(
                (p for p in proto_cands if p.is_file()),
                workspace_root / "study_protocol.md",
            )

    resolved_mode = _resolve_mode(requested_mode, workspace_root, scripts_dirs)

    return ResolvedInputs(
        workspace_root=workspace_root,
        mode=resolved_mode,
        standalone=use_standalone,
        topic=slug,
        topic_dir=topic_dir,
        scripts_dirs=scripts_dirs,
        results_dirs=results_dirs,
        manuscript=manuscript,
        protocol=protocol,
        scripts_explicit=bool(args.scripts_dir),
        results_explicit=bool(args.results_dir),
        manuscript_explicit=bool(args.manuscript),
        protocol_explicit=bool(args.protocol),
    )


# ---------------------------------------------------------------------------
# Check 1: Static Anti-Fabrication & Domain Anti-Leakage Scan (AST + Regex)
# ---------------------------------------------------------------------------

def _collect_docstring_lines(tree: ast.AST) -> set[int]:
    """Return 1-indexed line numbers belonging to module/class/function docstrings."""
    doc_lines: set[int] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
            and isinstance(node.body[0].value.value, str)
        ):
            start = node.body[0].lineno
            end = getattr(node.body[0], "end_lineno", start) or start
            doc_lines.update(range(start, end + 1))
    return doc_lines


def _build_stmt_span_map(tree: ast.AST) -> dict[int, tuple[int, int]]:
    """Map id(ast_node) -> (start_line, end_line) of its enclosing statement."""
    spans: dict[int, tuple[int, int]] = {}

    def visit(node: ast.AST, stmt_span: tuple[int, int]) -> None:
        cur_span = stmt_span
        if isinstance(node, ast.stmt):
            start = getattr(node, "lineno", stmt_span[0])
            end = getattr(node, "end_lineno", start) or start
            cur_span = (start, end)
        spans[id(node)] = cur_span
        for child in ast.iter_child_nodes(node):
            visit(child, cur_span)

    visit(tree, (1, 1))
    return spans


def _extract_allowlist_reason(lines: list[str], start_line: int, end_line: int) -> str | None:
    """Return allowlist reason if any line in [start_line, end_line] carries # integrity-allow:."""
    lo = max(1, start_line)
    hi = min(len(lines), end_line)
    for idx in range(lo, hi + 1):
        match = ALLOWLIST_RE.search(lines[idx - 1])
        if match:
            return match.group(1).strip()
    return None


def _handler_catches_broad_exception(exc_type: ast.expr | None) -> bool:
    """Return True if ExceptHandler catches bare except, Exception, or BaseException."""
    if exc_type is None:
        return True
    if isinstance(exc_type, ast.Name):
        return exc_type.id in {"Exception", "BaseException"}
    if isinstance(exc_type, ast.Tuple):
        return any(_handler_catches_broad_exception(elt) for elt in exc_type.elts)
    return False


def _is_noop_stmt(stmt: ast.stmt) -> bool:
    """Return True if statement performs no logging, assignment, or control flow."""
    if isinstance(stmt, (ast.Pass, ast.Continue)):
        return True
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
        return stmt.value.value is Ellipsis or isinstance(stmt.value.value, str)
    return False


def _strip_comments_and_docstrings(text: str, doc_lines: set[int]) -> dict[int, str]:
    """Return {lineno: code_without_comments_or_strings} via Python's tokenize."""
    code_by_line: dict[int, list[str]] = {}
    try:
        tokens = tokenize.generate_tokens(io.StringIO(text).readline)
        for tok in tokens:
            if tok.type in SKIP_TOKEN_TYPES:
                continue
            start_line = tok.start[0]
            if start_line in doc_lines and tok.type == tokenize.STRING:
                continue
            code_by_line.setdefault(start_line, []).append(tok.string)
    except tokenize.TokenError:
        for idx, line in enumerate(text.splitlines(), start=1):
            if idx not in doc_lines:
                code_by_line[idx] = [line.split("#", 1)[0]]
    return {ln: " ".join(parts) for ln, parts in code_by_line.items()}


def _index_ast_context(
    tree: ast.AST,
) -> tuple[dict[int, ast.AST], dict[int, frozenset[str]]]:
    """Build parent-node map and enclosing function parameter-name map for every AST node."""
    parents: dict[int, ast.AST] = {}
    func_params: dict[int, frozenset[str]] = {}

    def _params_of(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda) -> set[str]:
        args = node.args
        names = [a.arg for a in (*args.posonlyargs, *args.args, *args.kwonlyargs)]
        if args.vararg is not None:
            names.append(args.vararg.arg)
        if args.kwarg is not None:
            names.append(args.kwarg.arg)
        return set(names)

    def visit(node: ast.AST, active_params: frozenset[str]) -> None:
        func_params[id(node)] = active_params
        next_params = active_params
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            next_params = frozenset(active_params | _params_of(node))
        for child in ast.iter_child_nodes(node):
            parents[id(child)] = node
            visit(child, next_params)

    visit(tree, frozenset())
    return parents, func_params


def _extract_seed_expr(call_node: ast.Call) -> ast.expr | None:
    """Return the seed argument expression for Random(...) or default_rng(...)."""
    if call_node.args:
        return call_node.args[0]
    for kw in call_node.keywords:
        if kw.arg in {"x", "a", "seed"}:
            return kw.value
    return None


def _is_deterministic_seed_expr(expr: ast.expr, enclosing_params: frozenset[str]) -> bool:
    """Return True iff expr is an explicit deterministic literal or parameter-derived seed."""
    if isinstance(expr, ast.Constant):
        return (
            isinstance(expr.value, (int, str, bytes))
            and not isinstance(expr.value, bool)
        )
    if isinstance(expr, ast.Name):
        return expr.id in enclosing_params and expr.id != "self"
    if isinstance(expr, ast.Attribute):
        cur: ast.expr = expr
        if not expr.attr.lower().endswith("seed"):
            return False
        while isinstance(cur, ast.Attribute):
            cur = cur.value
        return isinstance(cur, ast.Name) and cur.id in enclosing_params
    if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, (ast.UAdd, ast.USub)):
        return _is_deterministic_seed_expr(expr.operand, enclosing_params)
    if isinstance(expr, ast.BinOp) and isinstance(
        expr.op, (ast.Add, ast.Sub, ast.Mult, ast.FloorDiv, ast.Mod, ast.BitXor)
    ):
        return _is_deterministic_seed_expr(
            expr.left, enclosing_params
        ) and _is_deterministic_seed_expr(expr.right, enclosing_params)
    return False


def _is_seeded_random_call(
    call_node: ast.Call, enclosing_params: frozenset[str] = frozenset()
) -> bool:
    """Return True when Random(...)/default_rng(...) has an explicit deterministic seed."""
    seed_expr = _extract_seed_expr(call_node)
    if seed_expr is None:
        return False
    return _is_deterministic_seed_expr(seed_expr, enclosing_params)


def _extract_static_concat_str(node: ast.AST) -> str:
    """Collapse string constants, f-strings, and '+' concatenations into static text."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(_extract_static_concat_str(val) for val in node.values)
    if isinstance(node, ast.FormattedValue):
        return _extract_static_concat_str(node.value)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _extract_static_concat_str(node.left) + _extract_static_concat_str(node.right)
    return ""


def _expr_contains_float(expr: ast.AST, *, ignore_fstring_args: bool = False) -> bool:
    """Return True if expr tree contains a float literal or float(...) call."""
    if ignore_fstring_args and isinstance(expr, ast.JoinedStr):
        return any(
            isinstance(part, ast.Constant) and isinstance(part.value, float)
            for part in ast.walk(expr)
        )
    for sub in ast.walk(expr):
        if isinstance(sub, ast.Constant) and isinstance(sub.value, float):
            return True
        if (
            isinstance(sub, ast.Call)
            and isinstance(sub.func, ast.Name)
            and sub.func.id == "float"
        ):
            return True
    return False


def _expr_references_monetary_field(expr: ast.AST) -> bool:
    """Return True if expr references any monetary or rate field identifier."""
    for sub in ast.walk(expr):
        if isinstance(sub, ast.Name) and sub.id in MONETARY_RATE_FIELDS:
            return True
        if isinstance(sub, ast.Attribute) and sub.attr in MONETARY_RATE_FIELDS:
            return True
    return False


def _is_monetary_rate_identifier(name: str) -> bool:
    """Return True if name is a tracked monetary or rate identifier."""
    return name in MONETARY_RATE_FIELDS


def _annotation_references_decimal(ann: ast.expr | None) -> bool:
    """Return True if a type annotation references Decimal."""
    if ann is None:
        return False
    return any(
        (isinstance(sub, ast.Name) and sub.id == "Decimal")
        or (isinstance(sub, ast.Attribute) and sub.attr == "Decimal")
        for sub in ast.walk(ann)
    )


def _handler_has_reporting_or_propagation(body: list[ast.stmt]) -> bool:
    """Return True if an exception handler logs, prints, raises, returns, or propagates failure."""
    log_methods = frozenset({
        "debug", "info", "warning", "warn", "error", "exception", "critical", "fatal", "log",
    })
    failure_list_names = frozenset({"errors", "failures", "violations", "warnings", "findings"})
    failure_flag_names = frozenset({"has_error", "failed", "ok", "status", "exit_code"})

    for stmt in body:
        for node in ast.walk(stmt):
            if isinstance(node, (ast.Raise, ast.Return)):
                return True
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name) and func.id == "print":
                    return True
                if isinstance(func, ast.Attribute):
                    if func.attr in log_methods or func.attr == "exit":
                        return True
                    if (
                        func.attr in {"append", "extend"}
                        and isinstance(func.value, ast.Name)
                        and func.value.id in failure_list_names
                    ):
                        return True
                    if (
                        func.attr == "write"
                        and isinstance(func.value, ast.Attribute)
                        and func.value.attr == "stderr"
                    ):
                        return True
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and tgt.id in failure_flag_names:
                        return True
    return False


def _collect_random_aliases(
    tree: ast.AST,
) -> tuple[set[str], set[str], set[str], set[str]]:
    """Collect aliases bound to random, Random, numpy/np, and numpy.random.default_rng."""
    mod_aliases: set[str] = {"random"}
    cls_aliases: set[str] = set()
    np_aliases: set[str] = {"np", "numpy"}
    np_default_rng_aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "random":
                    mod_aliases.add(alias.asname or "random")
                elif alias.name == "numpy":
                    np_aliases.add(alias.asname or "numpy")
        elif isinstance(node, ast.ImportFrom):
            if node.module == "random":
                for alias in node.names:
                    if alias.name == "Random":
                        cls_aliases.add(alias.asname or "Random")
            elif node.module == "numpy.random":
                for alias in node.names:
                    if alias.name == "default_rng":
                        np_default_rng_aliases.add(alias.asname or "default_rng")
    return mod_aliases, cls_aliases, np_aliases, np_default_rng_aliases


def scan_python_file(
    py_path: Path,
    display_path: str,
    mode: str = "observational",
) -> tuple[list[Finding], list[Finding]]:
    """Scan one Python file for banned RNG/synthetic patterns, silent excepts, and leakage."""
    violations: list[Finding] = []
    allowlisted: list[Finding] = []
    text = py_path.read_text(encoding="utf-8", errors="ignore")
    lines = text.splitlines()

    try:
        tree = ast.parse(text, filename=display_path)
    except SyntaxError as exc:
        lineno = exc.lineno or 1
        violations.append(
            Finding(
                check="check1",
                severity="ERROR",
                file=display_path,
                line=lineno,
                rule="syntax-error",
                message=f"Python syntax error prevents AST inspection: {exc.msg}",
                snippet=lines[lineno - 1].strip() if lines else "",
            )
        )
        return violations, allowlisted

    doc_lines = _collect_docstring_lines(tree)
    stmt_spans = _build_stmt_span_map(tree)
    parents, func_params_map = _index_ast_context(tree)
    (
        random_mod_aliases,
        random_cls_aliases,
        np_mod_aliases,
        np_default_rng_aliases,
    ) = _collect_random_aliases(tree)
    in_fcdg_pkg = py_path.parent.name == "fcdg"
    check_leakage = (
        (in_fcdg_pkg and py_path.name not in EXEMPT_FCDG_FILES)
        or (py_path.name in RESTRICTED_NON_EVALUATOR_FILES)
    )

    raw_candidates: list[tuple[int, tuple[int, int], str, str, bool]] = []
    # tuple: (lineno, span, rule, message, allowlist_eligible)

    for node in ast.walk(tree):
        span = stmt_spans.get(
            id(node), (getattr(node, "lineno", 1), getattr(node, "end_lineno", 1) or 1)
        )
        enclosing_params = func_params_map.get(id(node), frozenset())

        if isinstance(node, ast.Import):
            for alias in node.names:
                nm = alias.name.lower()
                base = nm.split(".")[0]
                is_random_banned = base == "random" and (mode == "observational" or nm != "random")
                if (
                    is_random_banned
                    or base in {"faker", "mock"}
                    or nm == "numpy.random"
                    or nm.startswith("numpy.random.")
                    or nm.startswith("unittest.mock")
                    or "mock_data" in nm
                ):
                    raw_candidates.append(
                        (
                            node.lineno,
                            span,
                            "banned-import",
                            f"Banned import `{alias.name}`",
                            True,
                        )
                    )
                if check_leakage and ("ground_truth_labels" in nm or "groundtruthlabel" in nm):
                    raw_candidates.append(
                        (
                            node.lineno,
                            span,
                            "ground-truth-label-leakage",
                            f"Anti-leakage violation: `{alias.name}` imported in {py_path.name}",
                            False,
                        )
                    )

        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").lower()
            base = mod.split(".")[0] if mod else ""
            imported = [a.name for a in node.names]
            imported_low = [name.lower() for name in imported]

            if base == "random":
                if mode == "observational":
                    raw_candidates.append(
                        (
                            node.lineno,
                            span,
                            "banned-import-from",
                            f"Banned import `from {node.module} import ...`",
                            True,
                        )
                    )
                else:
                    non_random_cls = [name for name in imported if name != "Random"]
                    if non_random_cls:
                        joined = ", ".join(non_random_cls)
                        raw_candidates.append(
                            (
                                node.lineno,
                                span,
                                "banned-unseeded-random-import",
                                f"Banned unseeded random import `from random import {joined}` "
                                "(only `Random` class is permitted in simulation mode)",
                                True,
                            )
                        )
            elif mod == "numpy.random" and mode == "simulation":
                non_default_rng = [name for name in imported if name != "default_rng"]
                if non_default_rng:
                    raw_candidates.append(
                        (
                            node.lineno,
                            span,
                            "banned-import-from",
                            f"Banned unseeded numpy.random import `from {node.module} import "
                            f"{', '.join(non_default_rng)}`",
                            True,
                        )
                    )
            elif (
                base in {"faker", "mock"}
                or mod == "numpy.random"
                or mod.startswith("numpy.random.")
                or mod == "unittest.mock"
                or mod.startswith("unittest.mock.")
                or (mod == "unittest" and "mock" in imported_low)
                or (mod in {"numpy", "np"} and "random" in imported_low)
                or "mock_data" in mod
                or any("mock_data" in name for name in imported_low)
            ):
                raw_candidates.append(
                    (
                        node.lineno,
                        span,
                        "banned-import-from",
                        f"Banned import `from {node.module} import ...`",
                        True,
                    )
                )

            if check_leakage and (
                "ground_truth_labels" in mod
                or "groundtruthlabel" in mod
                or any(
                    "ground_truth_labels" in nm or "groundtruthlabel" in nm
                    for nm in imported_low
                )
            ):
                raw_candidates.append(
                    (
                        node.lineno,
                        span,
                        "ground-truth-label-leakage",
                        f"Anti-leakage violation in `{py_path.name}`: "
                        f"import from `{node.module}` references ground truth labels",
                        False,
                    )
                )

        elif isinstance(node, ast.Call):
            func = node.func
            if (
                mode == "simulation"
                and isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id in random_mod_aliases
                and func.attr == "Random"
                and not _is_seeded_random_call(node, enclosing_params)
            ):
                raw_candidates.append(
                    (
                        node.lineno,
                        span,
                        "unseeded-random-class",
                        f"Unseeded `{func.value.id}.Random()` requires an explicit deterministic "
                        "seed argument",
                        True,
                    )
                )
            elif (
                mode == "simulation"
                and isinstance(func, ast.Name)
                and func.id in random_cls_aliases
                and not _is_seeded_random_call(node, enclosing_params)
            ):
                raw_candidates.append(
                    (
                        node.lineno,
                        span,
                        "unseeded-random-class",
                        f"Unseeded `{func.id}()` requires an explicit deterministic seed argument",
                        True,
                    )
                )
            elif (
                mode == "simulation"
                and isinstance(func, ast.Name)
                and func.id in np_default_rng_aliases
                and not _is_seeded_random_call(node, enclosing_params)
            ):
                raw_candidates.append(
                    (
                        node.lineno,
                        span,
                        "unseeded-numpy-random",
                        f"Unseeded `{func.id}()` requires an explicit deterministic seed argument",
                        True,
                    )
                )

            # Monetary/rate precision checks on Decimal(...), quantize_cents(...), float(...)
            if isinstance(func, ast.Name) and func.id in {"Decimal", "quantize_cents"}:
                ignore_f = func.id == "Decimal"
                has_float = any(
                    _expr_contains_float(arg, ignore_fstring_args=ignore_f) for arg in node.args
                )
                if has_float:
                    raw_candidates.append(
                        (
                            node.lineno,
                            span,
                            "monetary-float-precision",
                            f"Raw float or float() passed to `{func.id}(...)` violates exact "
                            "Decimal precision",
                            True,
                        )
                    )
            elif (
                isinstance(func, ast.Name)
                and func.id == "float"
                and any(_expr_references_monetary_field(arg) for arg in node.args)
            ):
                raw_candidates.append(
                    (
                        node.lineno,
                        span,
                        "monetary-float-precision",
                        "Raw `float(...)` cast on monetary/rate field violates exact Decimal math",
                        True,
                    )
                )

            for kw in node.keywords:
                if (
                    kw.arg is not None
                    and _is_monetary_rate_identifier(kw.arg)
                    and _expr_contains_float(kw.value)
                ):
                    raw_candidates.append(
                        (
                            kw.lineno,
                            span,
                            "monetary-float-precision",
                            f"Raw float literal/cast passed to monetary/rate field `{kw.arg}`",
                            True,
                        )
                    )

        elif isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name):
                val = node.value.id
                if val in random_mod_aliases and node.attr != "__name__":
                    if mode == "observational":
                        raw_candidates.append(
                            (
                                node.lineno,
                                span,
                               "banned-random-attr",
                                f"Banned `{val}.{node.attr}` reference",
                                True,
                            )
                        )
                    elif node.attr != "Random":
                        raw_candidates.append(
                            (
                                node.lineno,
                                span,
                                "banned-unseeded-random",
                                f"Banned module-level unseeded `{val}.{node.attr}` call/reference",
                                True,
                            )
                        )
                elif val in np_mod_aliases and node.attr == "random":
                    if mode == "observational":
                        raw_candidates.append(
                            (
                                node.lineno,
                                span,
                                "banned-numpy-random",
                                f"Banned `{val}.random` reference",
                                True,
                            )
                        )
                    else:
                        parent = parents.get(id(node))
                        grandparent = parents.get(id(parent)) if parent is not None else None
                        is_default_rng_call = (
                            isinstance(parent, ast.Attribute)
                            and parent.value is node
                            and parent.attr == "default_rng"
                            and isinstance(grandparent, ast.Call)
                            and grandparent.func is parent
                        )
                        if is_default_rng_call:
                            assert isinstance(grandparent, ast.Call)
                            if not _is_seeded_random_call(grandparent, enclosing_params):
                                raw_candidates.append(
                                    (
                                        grandparent.lineno,
                                        span,
                                        "unseeded-numpy-random",
                                        f"Unseeded `{val}.random.default_rng()` requires an "
                                        "explicit deterministic seed argument",
                                        True,
                                    )
                                )
                        else:
                            raw_candidates.append(
                                (
                                    node.lineno,
                                    span,
                                    "banned-numpy-random",
                                    f"Banned unseeded `{val}.random` call/reference",
                                    True,
                                )
                            )
                elif val == "faker":
                    raw_candidates.append(
                        (
                            node.lineno,
                            span,
                            "banned-faker-attr",
                            f"Banned `faker.{node.attr}` reference",
                            True,
                        )
                    )
            if node.attr == "mock_data":
                raw_candidates.append(
                    (
                        node.lineno,
                        span,
                        "banned-mock-data",
                        "Banned `mock_data` attribute reference",
                        True,
                    )
                )
            if check_leakage and (
                "ground_truth_labels" in node.attr.lower()
                or "groundtruthlabel" in node.attr.lower()
            ):
                raw_candidates.append(
                    (
                        node.lineno,
                        span,
                        "ground-truth-label-leakage",
                        f"Anti-leakage violation: attribute `{node.attr}` in `{py_path.name}`",
                        False,
                    )
                )

        elif isinstance(node, ast.Name):
            if node.id in {"mock_data", "Faker"}:
                raw_candidates.append(
                    (
                        node.lineno,
                        span,
                        f"banned-{node.id.lower()}",
                        f"Banned `{node.id}` symbol reference",
                        True,
                    )
                )
            if check_leakage and (
                "ground_truth_labels" in node.id.lower()
                or "groundtruthlabel" in node.id.lower()
            ):
                raw_candidates.append(
                    (
                        node.lineno,
                        span,
                        "ground-truth-label-leakage",
                        f"Anti-leakage violation: `{node.id}` referenced in `{py_path.name}`",
                        False,
                    )
                )

        elif isinstance(node, ast.Constant):
            if (
                check_leakage
                and isinstance(node.value, str)
                and node.lineno not in doc_lines
                and (
                    "ground_truth_labels" in node.value.lower()
                    or "groundtruthlabel" in node.value.lower()
                )
            ):
                raw_candidates.append(
                    (
                        node.lineno,
                        span,
                        "ground-truth-label-leakage",
                        f"Anti-leakage violation: string literal references "
                        f"`ground_truth_labels` in `{py_path.name}`",
                        False,
                    )
                )

        elif isinstance(node, ast.JoinedStr):
            if check_leakage and node.lineno not in doc_lines:
                joined_text = _extract_static_concat_str(node).lower()
                if "ground_truth_labels" in joined_text or "groundtruthlabel" in joined_text:
                    raw_candidates.append(
                        (
                            node.lineno,
                            span,
                            "ground-truth-label-leakage",
                            f"Anti-leakage violation: f-string references `ground_truth_labels` "
                            f"in `{py_path.name}`",
                            False,
                        )
                    )

        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            if check_leakage and node.lineno not in doc_lines:
                joined_text = _extract_static_concat_str(node).lower()
                if "ground_truth_labels" in joined_text or "groundtruthlabel" in joined_text:
                    raw_candidates.append(
                        (
                            node.lineno,
                            span,
                            "ground-truth-label-leakage",
                            f"Anti-leakage violation: string concatenation references "
                            f"`ground_truth_labels` in `{py_path.name}`",
                            False,
                        )
                    )

        elif isinstance(node, ast.Assign):
            val_is_true = isinstance(node.value, ast.Constant) and node.value.value is True
            if val_is_true and any(
                isinstance(t, ast.Name) and t.id == "arm_pass" for t in node.targets
            ):
                raw_candidates.append(
                    (
                        node.lineno,
                        span,
                        "hardcoded-arm-pass",
                        "Hardcoded synthetic outcome `arm_pass = True`",
                        True,
                    )
                )
            for tgt in node.targets:
                tgt_name = (
                    tgt.id
                    if isinstance(tgt, ast.Name)
                    else (tgt.attr if isinstance(tgt, ast.Attribute) else None)
                )
                if (
                    tgt_name is not None
                    and _is_monetary_rate_identifier(tgt_name)
                    and _expr_contains_float(node.value)
                ):
                    raw_candidates.append(
                        (
                            node.lineno,
                            span,
                            "monetary-float-precision",
                            f"Raw float assigned to monetary/rate variable `{tgt_name}`",
                            True,
                        )
                    )

        elif isinstance(node, ast.AnnAssign):
            val_is_true = isinstance(node.value, ast.Constant) and node.value.value is True
            if val_is_true and isinstance(node.target, ast.Name) and node.target.id == "arm_pass":
                raw_candidates.append(
                    (
                        node.lineno,
                        span,
                        "hardcoded-arm-pass",
                        "Hardcoded synthetic outcome `arm_pass = True`",
                        True,
                    )
                )
            if node.value is not None:
                tgt_name = (
                    node.target.id
                    if isinstance(node.target, ast.Name)
                    else (node.target.attr if isinstance(node.target, ast.Attribute) else None)
                )
                is_dec_field = _annotation_references_decimal(node.annotation)
                if (
                    (is_dec_field or (tgt_name and _is_monetary_rate_identifier(tgt_name)))
                    and _expr_contains_float(node.value)
                ):
                    raw_candidates.append(
                        (
                            node.lineno,
                            span,
                            "monetary-float-precision",
                            f"Raw float assigned to Decimal/monetary field `{tgt_name or ''}`",
                            True,
                        )
                    )

        elif isinstance(node, ast.ExceptHandler) and _handler_catches_broad_exception(node.type):
            if node.body and all(_is_noop_stmt(s) for s in node.body):
                exc_label = (
                    "except:" if node.type is None else f"except {ast.unparse(node.type)}:"
                )
                handler_end = getattr(node, "end_lineno", node.lineno) or node.lineno
                raw_candidates.append(
                    (
                        node.lineno,
                        (node.lineno, handler_end),
                        "silent-except",
                        f"Silent exception handler `{exc_label}` swallows errors "
                        "without logging or re-raise",
                        False,
                    )
                )
            elif node.body and not _handler_has_reporting_or_propagation(node.body):
                exc_label = (
                    "except:" if node.type is None else f"except {ast.unparse(node.type)}:"
                )
                handler_end = getattr(node, "end_lineno", node.lineno) or node.lineno
                raw_candidates.append(
                    (
                        node.lineno,
                        (node.lineno, handler_end),
                        "unlogged-broad-except",
                        f"Broad handler `{exc_label}` hides potential row drops without "
                        "logging, raise, return, or failure propagation",
                        True,
                    )
                )

        if isinstance(node, ast.stmt) and not isinstance(
            node,
            (
                ast.FunctionDef,
                ast.AsyncFunctionDef,
                ast.ClassDef,
                ast.If,
                ast.For,
                ast.AsyncFor,
                ast.While,
                ast.With,
                ast.AsyncWith,
                ast.Try,
            ),
        ):
            stmt_names = {
                n.id
                for n in ast.walk(node)
                if isinstance(n, ast.Name)
            } | {
                n.attr
                for n in ast.walk(node)
                if isinstance(n, ast.Attribute)
            }
            if "ROUND_HALF_UP" in stmt_names and _expr_contains_float(
                node, ignore_fstring_args=True
            ):
                raw_candidates.append(
                    (
                        getattr(node, "lineno", 1),
                        span,
                        "monetary-float-precision",
                        "Raw float/float() used alongside `ROUND_HALF_UP` rounding",
                        True,
                    )
                )

    ast_flagged_lines = {ln for ln, _, _, _, eligible in raw_candidates if eligible}
    stmt_lines_index: list[tuple[int, int]] = sorted(set(stmt_spans.values()))
    code_only_lines = _strip_comments_and_docstrings(text, doc_lines)

    for ln, code_text in sorted(code_only_lines.items()):
        if ln in ast_flagged_lines:
            continue
        effective_code = (
            re.sub(r"\b(?:np|numpy)\s*\.\s*random\s*\.\s*default_rng\b", "", code_text)
            if mode == "simulation"
            else code_text
        )
        for rule_id, pattern in REGEX_BANNED_RULES:
            if pattern.search(effective_code):
                enclosing = (ln, ln)
                for s_lo, s_hi in stmt_lines_index:
                    if s_lo <= ln <= s_hi and (s_hi - s_lo) >= (enclosing[1] - enclosing[0]):
                        enclosing = (s_lo, s_hi)
                raw_candidates.append(
                    (
                        ln,
                        enclosing,
                        rule_id,
                        f"Regex matched banned synthetic/RNG marker ({rule_id})",
                        True,
                    )
                )

    seen_keys: set[tuple[int, str]] = set()
    for ln, span, rule_id, message, allow_eligible in sorted(
        raw_candidates, key=lambda x: (x[0], x[2])
    ):
        dedup_key = (ln, rule_id)
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        snippet = lines[ln - 1].strip() if 1 <= ln <= len(lines) else ""
        if allow_eligible:
            reason = _extract_allowlist_reason(lines, min(ln, span[0]), max(ln, span[1]))
            if reason:
                allowlisted.append(
                    Finding(
                        check="check1",
                        severity="ALLOW",
                        file=display_path,
                        line=ln,
                        rule=rule_id,
                        message=f"Allowlisted {rule_id}: {message}",
                        snippet=snippet,
                        allow_reason=reason,
                    )
                )
                continue

        violations.append(
            Finding(
                check="check1",
                severity="ERROR",
                file=display_path,
                line=ln,
                rule=rule_id,
                message=message,
                snippet=snippet,
            )
        )

    return violations, allowlisted


def run_check1(
    inputs: ResolvedInputs, strict: bool
) -> tuple[dict[str, Any], list[Finding], list[Finding], list[Finding]]:
    """Execute Check 1 across all Python scripts in scripts_dirs."""
    errors: list[Finding] = []
    warnings: list[Finding] = []
    allowlisted: list[Finding] = []

    if not inputs.scripts_dirs:
        return (
            {
                "status": "SKIPPED",
                "mode": inputs.mode,
                "files_scanned": 0,
                "violation_count": 0,
                "allowlisted_count": 0,
            },
            errors,
            warnings,
            allowlisted,
        )

    py_files_map: dict[Path, Path] = {}
    for sdir in inputs.scripts_dirs:
        if not sdir.is_dir():
            msg = f"Scripts directory not found: {sdir}"
            finding = Finding(
                check="check1",
                severity="ERROR" if (inputs.scripts_explicit or strict) else "WARNING",
                file=_rel_display(sdir, inputs.workspace_root),
                line=0,
                rule="missing-scripts-dir",
                message=msg,
            )
            if finding.severity == "ERROR":
                errors.append(finding)
            else:
                warnings.append(finding)
            continue
        for py_path in sorted(sdir.rglob("*.py")):
            if not _should_skip_path(py_path.relative_to(sdir)):
                py_files_map[py_path.resolve()] = py_path

    py_files = sorted(py_files_map.values(), key=lambda p: p.as_posix())

    if not py_files and not errors:
        loc = _rel_display(inputs.scripts_dirs[0], inputs.workspace_root)
        finding = Finding(
            check="check1",
            severity="ERROR" if strict else "WARNING",
            file=loc,
            line=0,
            rule="no-python-scripts",
            message="No Python analysis scripts found in scripts directory.",
        )
        if strict:
            errors.append(finding)
        else:
            warnings.append(finding)

    for py_path in py_files:
        disp = _rel_display(py_path, inputs.workspace_root)
        file_violations, file_allows = scan_python_file(py_path, disp, mode=inputs.mode)
        errors.extend(file_violations)
        allowlisted.extend(file_allows)

    status = "FAIL" if errors else "PASS"
    return (
        {
            "status": status,
            "mode": inputs.mode,
            "files_scanned": len(py_files),
            "violation_count": len(errors),
            "allowlisted_count": len(allowlisted),
        },
        errors,
        warnings,
        allowlisted,
    )


# ---------------------------------------------------------------------------
# Check 2: Row-Count & Simulation Conservation Audit
# ---------------------------------------------------------------------------

def _audit_attrition_in_obj(
    obj: Any, file_disp: str, json_path: str = "$"
) -> list[AttritionRecord]:
    """Recursively collect and validate attrition conservation objects."""
    records: list[AttritionRecord] = []
    if isinstance(obj, dict):
        schemas = (
            ("n_raw/n_excluded/n_final", "n_raw", "n_excluded", "n_final"),
            ("raw_count/excluded_count/final_count", "raw_count", "excluded_count", "final_count"),
        )
        for schema_name, k_raw, k_excl, k_final in schemas:
            if k_raw in obj and k_excl in obj and k_final in obj:
                v_raw = obj[k_raw]
                v_excl = obj[k_excl]
                v_final = obj[k_final]
                if not (
                    _is_nonbool_int(v_raw)
                    and _is_nonbool_int(v_excl)
                    and _is_nonbool_int(v_final)
                ):
                    records.append(
                        AttritionRecord(
                            file=file_disp,
                            json_path=json_path,
                            schema=schema_name,
                            n_raw=v_raw,
                            n_excluded=v_excl,
                            n_final=v_final,
                            valid=False,
                            message=(
                                f"Non-integer attrition counts at {file_disp}::{json_path} "
                                f"({k_raw}={v_raw!r}, {k_excl}={v_excl!r}, {k_final}={v_final!r})"
                            ),
                        )
                    )
                elif v_raw < 0 or v_excl < 0 or v_final < 0:
                    records.append(
                        AttritionRecord(
                            file=file_disp,
                            json_path=json_path,
                            schema=schema_name,
                            n_raw=v_raw,
                            n_excluded=v_excl,
                            n_final=v_final,
                            valid=False,
                            message=(
                                f"Negative attrition count at {file_disp}::{json_path} "
                                f"({k_raw}={v_raw}, {k_excl}={v_excl}, {k_final}={v_final})"
                            ),
                        )
                    )
                elif v_raw - v_excl != v_final:
                    records.append(
                        AttritionRecord(
                            file=file_disp,
                            json_path=json_path,
                            schema=schema_name,
                            n_raw=v_raw,
                            n_excluded=v_excl,
                            n_final=v_final,
                            valid=False,
                            message=(
                                f"Row-count conservation mismatch at {file_disp}::{json_path}: "
                                f"{v_raw} - {v_excl} != {v_final}"
                            ),
                        )
                    )
                else:
                    records.append(
                        AttritionRecord(
                            file=file_disp,
                            json_path=json_path,
                            schema=schema_name,
                            n_raw=v_raw,
                            n_excluded=v_excl,
                            n_final=v_final,
                            valid=True,
                            message=f"{v_raw} - {v_excl} == {v_final}",
                        )
                    )
        for key, val in obj.items():
            records.extend(_audit_attrition_in_obj(val, file_disp, f"{json_path}.{key}"))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            records.extend(_audit_attrition_in_obj(item, file_disp, f"{json_path}[{idx}]"))
    return records


def _audit_confusion_group(
    records: list[AttritionRecord],
    file_disp: str,
    json_path_prefix: str,
    schema: str,
    entries: list[dict[str, Any]],
    expected_k: int | None = None,
) -> None:
    """Audit tp + fn == k and non-negative confusion counts across a list of metric dicts."""
    baseline_k = expected_k
    for idx, entry in enumerate(entries):
        tp = entry.get("tp")
        fp = entry.get("fp")
        fn = entry.get("fn")
        if not (_is_nonbool_int(tp) and _is_nonbool_int(fp) and _is_nonbool_int(fn)):
            continue
        row_total = tp + fn
        if baseline_k is None:
            baseline_k = row_total
        valid = (row_total == baseline_k) and tp >= 0 and fp >= 0 and fn >= 0
        records.append(
            AttritionRecord(
                file=file_disp,
                json_path=f"{json_path_prefix}[{idx}]",
                schema=schema,
                n_raw=baseline_k,
                n_excluded=fn,
                n_final=tp,
                valid=valid,
                message=(
                    f"tp({tp}) + fn({fn}) == {baseline_k}"
                    if valid
                    else f"Confusion conservation mismatch at {json_path_prefix}[{idx}]: "
                    f"{tp} + {fn} != {baseline_k}"
                ),
            )
        )


def _audit_simulation_conservation(obj: Any, file_disp: str) -> list[AttritionRecord]:
    """Audit simulation sweep conservation invariants across FTL, phase, rollup, and FinOps."""
    records: list[AttritionRecord] = []
    if not isinstance(obj, dict):
        return records
    regimes = obj.get("regimes")
    regime_c_totals: dict[str, int] = {}

    if isinstance(regimes, dict):
        for rname, rdata in sorted(regimes.items()):
            if not isinstance(rdata, dict):
                continue
            manifest = rdata.get("manifest")
            diag = rdata.get("diagnostics")
            systems = rdata.get("systems")
            if not (isinstance(manifest, dict) and isinstance(diag, dict)):
                continue
            rc = manifest.get("record_counts")
            if not isinstance(rc, dict):
                continue

            contracts = rc.get("contracts.jsonl")
            claims = rc.get("carrier_claims.jsonl")
            d1 = diag.get("class_d1_total")
            supp = diag.get("supplemental_det_invoices", 0)
            if (
                _is_nonbool_int(contracts)
                and _is_nonbool_int(claims)
                and _is_nonbool_int(d1)
                and _is_nonbool_int(supp)
            ):
                expected = contracts + d1 + supp
                valid = expected == claims and contracts >= 0 and d1 >= 0 and supp >= 0
                records.append(
                    AttritionRecord(
                        file=file_disp,
                        json_path=f"$.regimes.{rname}.record_counts",
                        schema="simulation_claim_conservation",
                        n_raw=claims,
                        n_excluded=d1 + supp,
                        n_final=contracts,
                        valid=valid,
                        message=(
                            f"{contracts} + {d1} + {supp} == {claims}"
                            if valid
                            else f"Simulation claim mismatch in {rname}: "
                            f"{contracts} + {d1} + {supp} != {claims}"
                        ),
                    )
                )

            class_c_list = diag.get("class_c_cohorts")
            c_total = len(class_c_list) if isinstance(class_c_list, list) else None
            if _is_nonbool_int(c_total):
                regime_c_totals[rname] = c_total

            z_sens = diag.get("plane2_z_sensitivity")
            if isinstance(z_sens, list) and _is_nonbool_int(c_total):
                _audit_confusion_group(
                    records,
                    file_disp,
                    f"$.regimes.{rname}.diagnostics.plane2_z_sensitivity",
                    "plane2_ablation_conservation",
                    [r for r in z_sens if isinstance(r, dict)],
                    expected_k=c_total,
                )

            if isinstance(systems, list) and _is_nonbool_int(claims):
                fault_totals: list[tuple[str, str, int | None]] = [
                    ("class_a", "class_a_total", diag.get("class_a_total")),
                    ("class_b", "class_b_total", diag.get("class_b_total")),
                    ("class_c_cohort", "class_c_cohorts", c_total),
                    ("class_d1_duplicate", "class_d1_total", d1),
                ]
                for sys_idx, sys_entry in enumerate(systems):
                    if not isinstance(sys_entry, dict):
                        continue
                    for metric_key, _diag_key, expected_total in fault_totals:
                        metric_obj = sys_entry.get(metric_key)
                        if not (isinstance(metric_obj, dict) and _is_nonbool_int(expected_total)):
                            continue
                        tp = metric_obj.get("tp")
                        fp = metric_obj.get("fp")
                        fn = metric_obj.get("fn")
                        if _is_nonbool_int(tp) and _is_nonbool_int(fp) and _is_nonbool_int(fn):
                            valid = (tp + fn == expected_total) and tp >= 0 and fp >= 0 and fn >= 0
                            records.append(
                                AttritionRecord(
                                    file=file_disp,
                                    json_path=f"$.regimes.{rname}.systems[{sys_idx}].{metric_key}",
                                    schema="simulation_confusion_conservation",
                                    n_raw=expected_total,
                                    n_excluded=fn,
                                    n_final=tp,
                                    valid=valid,
                                    message=(
                                        f"tp({tp}) + fn({fn}) == {expected_total}"
                                        if valid
                                        else f"Confusion conservation mismatch at {rname} "
                                        f"systems[{sys_idx}].{metric_key}: {tp} + {fn} != "
                                        f"{expected_total}"
                                    ),
                                )
                            )

    density_rows = obj.get("density_phase_transition")
    if isinstance(density_rows, list):
        by_regime: dict[str, list[dict[str, Any]]] = {}
        for row in density_rows:
            if isinstance(row, dict) and isinstance(row.get("regime"), str):
                by_regime.setdefault(row["regime"], []).append(row)
        for dreg, d_entries in sorted(by_regime.items()):
            _audit_confusion_group(
                records,
                file_disp,
                f"$.density_phase_transition[{dreg}]",
                "density_phase_transition_conservation",
                d_entries,
                expected_k=regime_c_totals.get(dreg),
            )

    rollup_rows = obj.get("hierarchical_sparse_rollup")
    if isinstance(rollup_rows, list):
        by_scenario: dict[str, list[dict[str, Any]]] = {}
        for row in rollup_rows:
            if isinstance(row, dict) and isinstance(row.get("scenario"), str):
                by_scenario.setdefault(row["scenario"], []).append(row)
        for scen_name, s_entries in sorted(by_scenario.items()):
            _audit_confusion_group(
                records,
                file_disp,
                f"$.hierarchical_sparse_rollup[{scen_name}]",
                "hierarchical_rollup_conservation",
                s_entries,
            )

    finops = obj.get("finops_cross_domain")
    if isinstance(finops, dict) and isinstance(finops.get("regimes"), dict):
        n_res = finops.get("num_reservations_per_regime")
        for freg, sys_list in sorted(finops["regimes"].items()):
            if not isinstance(sys_list, list):
                continue
            dict_sys = [s for s in sys_list if isinstance(s, dict)]
            claims_vals = [
                s["total_claims"] for s in dict_sys if _is_nonbool_int(s.get("total_claims"))
            ]
            if claims_vals:
                base_claims = claims_vals[0]
                valid_claims = all(c == base_claims for c in claims_vals) and (
                    not _is_nonbool_int(n_res) or base_claims >= n_res
                )
                records.append(
                    AttritionRecord(
                        file=file_disp,
                        json_path=f"$.finops_cross_domain.regimes.{freg}.total_claims",
                        schema="finops_claim_conservation",
                        n_raw=base_claims,
                        n_excluded=base_claims - n_res if _is_nonbool_int(n_res) else 0,
                        n_final=n_res if _is_nonbool_int(n_res) else base_claims,
                        valid=valid_claims,
                        message=(
                            f"finops {freg}: total_claims({base_claims}) conserved across "
                            f"{len(claims_vals)} systems"
                            if valid_claims
                            else f"FinOps claim conservation mismatch in {freg}: "
                            f"claims={claims_vals}, n_res={n_res}"
                        ),
                    )
                )
            for metric_key in ("class_a", "class_b", "class_c_cohort", "class_d1_duplicate"):
                metric_entries = [
                    s[metric_key]
                    for s in dict_sys
                    if isinstance(s.get(metric_key), dict)
                ]
                if metric_entries:
                    _audit_confusion_group(
                        records,
                        file_disp,
                        f"$.finops_cross_domain.regimes.{freg}.{metric_key}",
                        "finops_confusion_conservation",
                        metric_entries,
                    )
    return records


def run_check2(
    inputs: ResolvedInputs, strict: bool
) -> tuple[dict[str, Any], list[Finding], list[Finding]]:
    """Execute Check 2 across results JSON and attrition JSON files."""
    errors: list[Finding] = []
    warnings: list[Finding] = []

    if not inputs.results_dirs and inputs.topic_dir is None:
        return (
            {
                "status": "SKIPPED",
                "files_scanned": 0,
                "attrition_records_audited": 0,
                "valid_records": 0,
                "failed_records": 0,
            },
            errors,
            warnings,
        )

    json_paths_map: dict[Path, Path] = {}
    for rdir in inputs.results_dirs:
        if not rdir.is_dir():
            finding = Finding(
                check="check2",
                severity="ERROR" if (inputs.results_explicit or strict) else "WARNING",
                file=_rel_display(rdir, inputs.workspace_root),
                line=0,
                rule="missing-results-dir",
                message=f"Results directory not found: {rdir}",
            )
            if finding.severity == "ERROR":
                errors.append(finding)
            else:
                warnings.append(finding)
            continue
        for jp in sorted(rdir.rglob("*.json")):
            rel_parts = jp.relative_to(rdir).parts
            if "archive" in rel_parts or _should_skip_path(jp.relative_to(rdir)):
                continue
            json_paths_map[jp.resolve()] = jp

    if inputs.topic_dir is not None and inputs.topic_dir.is_dir():
        for jp in sorted(inputs.topic_dir.rglob("attrition*.json")):
            rel_parts = jp.relative_to(inputs.topic_dir).parts
            if "archive" in rel_parts or _should_skip_path(jp.relative_to(inputs.topic_dir)):
                continue
            json_paths_map[jp.resolve()] = jp

    raw_json_files = sorted(json_paths_map.values(), key=lambda p: p.as_posix())
    json_files: list[Path] = []
    seen_sweep_digests: set[str] = set()
    for jp in raw_json_files:
        if jp.name == "sweep_summary.json":
            try:
                digest = hashlib.sha256(jp.read_bytes()).hexdigest()
            except OSError:
                digest = jp.as_posix()
            if digest in seen_sweep_digests:
                continue
            seen_sweep_digests.add(digest)
        json_files.append(jp)
    all_records: list[AttritionRecord] = []

    for jp in json_files:
        disp = _rel_display(jp, inputs.workspace_root)
        try:
            data = _load_json_strict(jp)
        except (json.JSONDecodeError, ValueError, OSError) as exc:
            errors.append(
                Finding(
                    check="check2",
                    severity="ERROR",
                    file=disp,
                    line=0,
                    rule="invalid-json",
                    message=f"Invalid or non-finite JSON: {exc}",
                )
            )
            continue
        all_records.extend(_audit_attrition_in_obj(data, disp))
        if inputs.mode == "simulation":
            all_records.extend(_audit_simulation_conservation(data, disp))

    failed_records = [r for r in all_records if not r.valid]
    for rec in failed_records:
        errors.append(
            Finding(
                check="check2",
                severity="ERROR",
                file=rec.file,
                line=0,
                rule="attrition-conservation-mismatch",
                message=rec.message,
            )
        )

    if not all_records:
        msg = (
            f"No attrition conservation records (n_raw/n_excluded/n_final) found across "
            f"{len(json_files)} JSON file(s)."
        )
        if inputs.results_dirs:
            loc_fallback = _rel_display(inputs.results_dirs[0], inputs.workspace_root)
        elif inputs.topic_dir:
            loc_fallback = _rel_display(inputs.topic_dir, inputs.workspace_root)
        else:
            loc_fallback = "results"
        finding = Finding(
            check="check2",
            severity="ERROR" if strict else "WARNING",
            file=loc_fallback,
            line=0,
            rule="no-attrition-records",
            message=msg,
        )
        if strict:
            errors.append(finding)
        else:
            warnings.append(finding)

    status = "FAIL" if errors else "PASS"
    return (
        {
            "status": status,
            "files_scanned": len(json_files),
            "attrition_records_audited": len(all_records),
            "valid_records": len(all_records) - len(failed_records),
            "failed_records": len(failed_records),
            "records": [asdict(r) for r in all_records],
        },
        errors,
        warnings,
    )


# ---------------------------------------------------------------------------
# Check 3: Manuscript-to-Ledger Parity & Hygiene Audit
# ---------------------------------------------------------------------------

def _strip_frontmatter_and_fences(text: str) -> list[tuple[int, str]]:
    """Return 1-indexed (lineno, line) pairs outside YAML frontmatter and fenced code blocks."""
    lines = text.splitlines()
    result: list[tuple[int, str]] = []
    idx = 0

    if lines and lines[0].strip() == "---":
        for j in range(1, len(lines)):
            if lines[j].strip() == "---":
                idx = j + 1
                break

    in_fence = False
    fence_char = ""
    while idx < len(lines):
        lineno = idx + 1
        line = lines[idx]
        stripped = line.lstrip()
        if not in_fence:
            if stripped.startswith("```") or stripped.startswith("~~~"):
                in_fence = True
                fence_char = stripped[:3]
            else:
                result.append((lineno, line))
        else:
            if stripped.startswith(fence_char):
                in_fence = False
                fence_char = ""
        idx += 1
    return result


def _resolve_referenced_json(ref_str: str, inputs: ResolvedInputs) -> Path | None:
    """Resolve a JSON reference mentioned in a manuscript against candidate roots."""
    candidates: list[Path] = []
    if inputs.manuscript is not None:
        candidates.append(inputs.manuscript.parent / ref_str)
        candidates.append(inputs.manuscript.parent.parent / ref_str)
    if inputs.topic_dir is not None:
        candidates.append(inputs.topic_dir / ref_str)
    ref_name = Path(ref_str).name
    for rdir in inputs.results_dirs:
        candidates.append(rdir / ref_name)
        candidates.append(rdir / ref_str)
        candidates.append(rdir.parent / ref_str)
    candidates.append(inputs.workspace_root / ref_str)

    for cand in candidates:
        if cand.is_file():
            return cand.resolve()
    return None


def _collect_json_numbers(obj: Any) -> list[float]:
    """Collect all finite numeric values (including numeric strings) inside JSON."""
    nums: list[float] = []
    if isinstance(obj, bool):
        return nums
    if isinstance(obj, (int, float)):
        nums.append(float(obj))
    elif isinstance(obj, str):
        stripped = obj.strip()
        if DECIMAL_STR_RE.match(stripped):
            try:
                val = float(stripped)
            except ValueError:
                return nums
            if math.isfinite(val):
                nums.append(val)
    elif isinstance(obj, dict):
        for val in obj.values():
            nums.extend(_collect_json_numbers(val))
    elif isinstance(obj, list):
        for item in obj:
            nums.extend(_collect_json_numbers(item))
    return nums


def _lookup_json_key_path(data: Any, key_path: str) -> tuple[bool, Any]:
    """Traverse dot/bracket path (e.g. 'cohort.n_final' or 'items[0].rate') inside JSON."""
    tokens = [tok for tok in re.split(r"\.|\[|\]", key_path) if tok]
    cur = data
    for tok in tokens:
        if isinstance(cur, dict) and tok in cur:
            cur = cur[tok]
        elif isinstance(cur, list) and tok.isdigit():
            idx = int(tok)
            if 0 <= idx < len(cur):
                cur = cur[idx]
            else:
                return False, None
        else:
            return False, None
    return True, cur


def _number_matches_value(expected_str: str, is_pct: bool, target: float) -> bool:
    """Check whether expected_str matches target within its printed decimal precision."""
    clean = expected_str.replace(",", "")
    exp_val = float(clean)
    dp = len(clean.split(".")[1]) if "." in clean else 0
    tol = (0.5 * (10.0 ** (-dp)) + 1e-9) if dp > 0 else 1e-9
    if abs(exp_val - target) <= tol:
        return True
    return bool(is_pct and abs(exp_val - (target * 100.0)) <= tol)


def _discover_sweep_summary(inputs: ResolvedInputs) -> Path | None:
    """Locate canonical sweep_summary.json for validation_report.md or manuscript.md parity."""
    candidates: list[Path] = [
        inputs.workspace_root / "artifacts" / "sweeps" / "sweep_summary.json",
        inputs.workspace_root / "replication" / "results" / "sweep_summary.json",
    ]
    for rdir in inputs.results_dirs:
        candidates.append(rdir / "sweep_summary.json")
    if inputs.manuscript is not None:
        candidates.append(inputs.manuscript.parent / "sweeps" / "sweep_summary.json")
        candidates.append(inputs.manuscript.parent / "results" / "sweep_summary.json")
    for cand in candidates:
        if cand.is_file():
            return cand.resolve()
    return None


def _strip_md_formatting(cell: str) -> str:
    """Strip surrounding Markdown emphasis/backticks and whitespace from a table cell."""
    s = cell.strip()
    while len(s) >= 2 and (
        (s.startswith("**") and s.endswith("**"))
        or (s.startswith("`") and s.endswith("`"))
    ):
        if s.startswith("**") and s.endswith("**"):
            s = s[2:-2].strip()
        elif s.startswith("`") and s.endswith("`"):
            s = s[1:-1].strip()
    return s


def _parse_num_token(raw_tok: str) -> tuple[str, bool] | None:
    """Parse '$146,925.35', '96.39%', '85.2d', or '-12.50' into (clean_num_str, is_pct)."""
    cleaned = _strip_md_formatting(raw_tok)
    m = NUM_TOKEN_RE.match(cleaned)
    if not m:
        return None
    sign, digits, suffix = m.group(1), m.group(2), m.group(3)
    return f"{sign}{digits.replace(',', '')}", suffix == "%"


def _parse_prf_triple(cell: str) -> list[str] | None:
    """Parse '1.000 / 0.008 / **0.016**' into 3 clean numeric strings."""
    parts = [p.strip() for p in cell.split("/")]
    if len(parts) != 3:
        return None
    parsed: list[str] = []
    for p in parts:
        tok = _parse_num_token(p)
        if tok is None or tok[1]:
            return None
        parsed.append(tok[0])
    return parsed


def _resolve_regime_scope(
    heading_text: str,
    caption_text: str,
    sweep_data: dict[str, Any],
) -> tuple[bool, str | None]:
    """Infer (is_finops, regime_key) from enclosing markdown headings and caption."""
    combined = f"{heading_text} {caption_text}".lower()
    is_finops = "finops" in combined
    regimes_map = (
        sweep_data.get("finops_cross_domain", {}).get("regimes", {})
        if is_finops
        else sweep_data.get("regimes", {})
    )
    if not isinstance(regimes_map, dict):
        regimes_map = {}

    if not is_finops:
        for rk, rdata in regimes_map.items():
            if isinstance(rdata, dict):
                diag = rdata.get("diagnostics")
                if isinstance(diag, dict):
                    title = str(diag.get("title", "")).lower()
                    if title and title in combined:
                        return False, rk

    ordered_checks: tuple[tuple[str, str], ...] = (
        (r"\bstress_subtle_drift\b|\bstress\s+b\b", "stress_subtle_drift"),
        (r"\bstress_heterogeneous\b|\bstress\s+c\b", "stress_heterogeneous"),
        (
            r"\bstress_boundary_continuous\b|\bstress\s+d\b|\bboundary[- ]continuous\b",
            "stress_boundary_continuous",
        ),
        (r"\bstress_noise\b|\bstress\s+a\b", "stress_noise"),
        (r"\blow\b", "low"),
        (r"\bmedium\b", "medium"),
        (r"\bhigh\b", "high"),
    )
    for pat, rk in ordered_checks:
        if re.search(pat, combined) and rk in regimes_map:
            return is_finops, rk
    return is_finops, None


def _lookup_numeric_float(val: Any) -> float | None:
    """Convert int/float/numeric-string to finite float or None."""
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        fval = float(val)
        return fval if math.isfinite(fval) else None
    if isinstance(val, str):
        s = val.strip()
        if DECIMAL_STR_RE.match(s):
            fval = float(s)
            return fval if math.isfinite(fval) else None
    return None


def _check_table_value(
    errors: list[Finding],
    ms_disp: str,
    lineno: int,
    raw_line: str,
    label: str,
    printed_str: str,
    is_pct: bool,
    target_val: Any,
) -> None:
    """Record table-ledger-mismatch error if printed_str disagrees with target_val."""
    t_float = _lookup_numeric_float(target_val)
    if t_float is None:
        return
    if not _number_matches_value(printed_str, is_pct, t_float):
        errors.append(
            Finding(
                check="check3",
                severity="ERROR",
                file=ms_disp,
                line=lineno,
                rule="table-ledger-mismatch",
                message=(
                    f"Table/ledger mismatch for {label}: markdown reports `{printed_str}` "
                    f"while sweep_summary.json records `{target_val}`."
                ),
                snippet=raw_line.strip(),
            )
        )


def _is_delay_header(col_h: str) -> bool:
    """Return True if column header represents lead time or Average Detection Delay (ADD)."""
    return (
        "lead time" in col_h
        or "mean lead" in col_h
        or "detection delay" in col_h
        or "mean add" in col_h
        or "delay (d)" in col_h
        or re.search(r"\badd\b", col_h) is not None
    )


def _match_system_entry(sys_cell: str, sys_list: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Match a system cell string against sweep_summary system_name entries."""
    clean = _strip_md_formatting(sys_cell)
    for entry in sys_list:
        if str(entry.get("system_name", "")).strip() == clean:
            return entry
    low = clean.lower()
    matches = [
        entry
        for entry in sys_list
        if low and str(entry.get("system_name", "")).strip().lower().startswith(low)
    ]
    return matches[0] if len(matches) == 1 else None


def _verify_sweep_summary_parity(
    ms_disp: str,
    prose_lines: list[tuple[int, str]],
    sweep_data: dict[str, Any],
    errors: list[Finding],
) -> None:
    """Perform tabular and scoped prose parity verification against sweep_summary.json."""
    if not isinstance(sweep_data, dict):
        return

    h2 = ""
    h3 = ""
    h4 = ""
    last_caption = ""
    idx = 0
    n_lines = len(prose_lines)

    while idx < n_lines:
        lineno, line = prose_lines[idx]
        stripped = line.strip()

        if stripped.startswith("## "):
            h2 = stripped[3:].strip()
            h3 = ""
            h4 = ""
            last_caption = ""
            idx += 1
            continue
        if stripped.startswith("### "):
            h3 = stripped[4:].strip()
            h4 = ""
            last_caption = ""
            idx += 1
            continue
        if stripped.startswith("#### "):
            h4 = stripped[5:].strip()
            last_caption = ""
            idx += 1
            continue
        if (
            stripped.startswith("**")
            and not stripped.startswith("**Baseline")
            and not stripped.startswith("**Proposed")
        ):
            last_caption = stripped

        # Scoped prose verification: Benchmark Configuration & Injected Faults
        if stripped.startswith("**Benchmark Configuration"):
            seed_m = re.search(r"seed\s*=\s*(\d+)", stripped)
            if seed_m and _is_nonbool_int(sweep_data.get("seed")):
                _check_table_value(
                    errors, ms_disp, lineno, line, "benchmark.seed",
                    seed_m.group(1), False, sweep_data["seed"],
                )
            per_reg_m = re.search(
                r"`?([\d,]+)`?\s+US\s+Truckload.*?shipments\s+per\s+regime\s*\(`?([\d,]+)`?\s+total",
                stripped,
                re.IGNORECASE,
            )
            if per_reg_m and _is_nonbool_int(sweep_data.get("num_shipments_per_regime")):
                n_per = sweep_data["num_shipments_per_regime"]
                _check_table_value(
                    errors, ms_disp, lineno, line, "num_shipments_per_regime",
                    per_reg_m.group(1).replace(",", ""), False, n_per,
                )
                n_reg = len(sweep_data.get("regimes", {}))
                if n_reg > 0:
                    _check_table_value(
                        errors, ms_disp, lineno, line, "total_ftl_regime_shipments",
                        per_reg_m.group(2).replace(",", ""), False, n_per * n_reg,
                    )
            days_m = re.search(r"`?(\d+)`?\s+days\b", stripped)
            if days_m and _is_nonbool_int(sweep_data.get("duration_days")):
                _check_table_value(
                    errors, ms_disp, lineno, line, "duration_days",
                    days_m.group(1), False, sweep_data["duration_days"],
                )

        if stripped.startswith("*Injected Faults:*"):
            _, rk = _resolve_regime_scope(f"{h2} {h3} {h4}", "", sweep_data)
            if rk and isinstance(sweep_data.get("regimes", {}).get(rk), dict):
                diag = sweep_data["regimes"][rk].get("diagnostics", {})
                fault_patterns: tuple[tuple[str, str, Any], ...] = (
                    (r"Class A[^=]*=\s*`?([\d,]+)`?", "class_a_total", diag.get("class_a_total")),
                    (r"`?([\d,]+)`?\s+overbills", "class_a_overbill", diag.get("class_a_overbill")),
                    (
                        r"`?([\d,]+)`?\s+micro-underbills",
                        "class_a_micro_underbill_le_1usd",
                        diag.get("class_a_micro_underbill_le_1usd"),
                    ),
                    (r"Class B[^=]*=\s*`?([\d,]+)`?", "class_b_total", diag.get("class_b_total")),
                    (
                        r"Class C Drifting Cohorts\s*=\s*`?([\d,]+)`?",
                        "class_c_cohorts_count",
                        len(diag["class_c_cohorts"])
                        if isinstance(diag.get("class_c_cohorts"), list)
                        else None,
                    ),
                    (
                        r"Class D1 Duplicates\s*=\s*`?([\d,]+)`?",
                        "class_d1_total",
                        diag.get("class_d1_total"),
                    ),
                    (
                        r"Class D2[^=]*=\s*`?([\d,]+)`?",
                        "class_d2_total",
                        diag.get("class_d2_total"),
                    ),
                    (
                        r"Supplemental\s+`?DET`?\s+Invoices\s*=\s*`?([\d,]+)`?",
                        "supplemental_det_invoices",
                        diag.get("supplemental_det_invoices"),
                    ),
                )
                for pat, dkey, expected_val in fault_patterns:
                    fm = re.search(pat, stripped)
                    if fm and expected_val is not None:
                        _check_table_value(
                            errors, ms_disp, lineno, line, f"{rk}.{dkey}",
                            fm.group(1).replace(",", ""), False, expected_val,
                        )

        if "gpu reservations per regime" in stripped.lower():
            fin = sweep_data.get("finops_cross_domain")
            if isinstance(fin, dict):
                gm = re.search(
                    r"over\s+`?([\d,]+)`?\s+GPU reservations per regime\s*"
                    r"\(`?([\d,]+)`?\s+providers\s*x\s*`?([\d,]+)`?\s+clusters",
                    stripped,
                    re.IGNORECASE,
                )
                if gm:
                    _check_table_value(
                        errors, ms_disp, lineno, line, "finops.num_reservations_per_regime",
                        gm.group(1).replace(",", ""), False, fin.get("num_reservations_per_regime"),
                    )
                    _check_table_value(
                        errors, ms_disp, lineno, line, "finops.num_providers",
                        gm.group(2).replace(",", ""), False, fin.get("num_providers"),
                    )
                    _check_table_value(
                        errors, ms_disp, lineno, line, "finops.num_clusters",
                        gm.group(3).replace(",", ""), False, fin.get("num_clusters"),
                    )

        # Parse Markdown pipe table
        if (
            stripped.startswith("|")
            and idx + 1 < n_lines
            and prose_lines[idx + 1][1].strip().startswith("|")
            and re.match(r"^\|[\s:\-|]+\|$", prose_lines[idx + 1][1].strip())
        ):
            headers = [_strip_md_formatting(h).lower() for h in stripped.strip("|").split("|")]
            row_idx = idx + 2
            heading_ctx = f"{h2} {h3} {h4}"
            is_finops, scoped_rk = _resolve_regime_scope(heading_ctx, last_caption, sweep_data)

            while row_idx < n_lines:
                r_lineno, r_line = prose_lines[row_idx]
                r_strip = r_line.strip()
                if not r_strip.startswith("|"):
                    break
                cells = [c.strip() for c in r_strip.strip("|").split("|")]
                if len(cells) != len(headers):
                    row_idx += 1
                    continue

                # 1. Comparative System Performance Table (Main & Class D Decomposition)
                if "system" in headers and any(
                    any(
                        k in h
                        for k in (
                            "class a",
                            "class d",
                            "stp",
                            "fp exc",
                            "gross",
                            "net",
                            "ap voucher var",
                            "dispute admin",
                            "unrecovered",
                            "leakage",
                        )
                    )
                    for h in headers
                ):
                    row_rk = scoped_rk
                    if "regime" in headers:
                        row_rk = _strip_md_formatting(cells[headers.index("regime")]).lower()
                    sys_list: list[dict[str, Any]] = []
                    if row_rk:
                        if is_finops:
                            raw_sl = (
                                sweep_data.get("finops_cross_domain", {})
                                .get("regimes", {})
                                .get(row_rk, [])
                            )
                        else:
                            raw_sl = (
                                sweep_data.get("regimes", {})
                                .get(row_rk, {})
                                .get("systems", [])
                            )
                        if isinstance(raw_sl, list):
                            sys_list = [s for s in raw_sl if isinstance(s, dict)]

                    sys_cell = cells[headers.index("system")]
                    sys_entry = _match_system_entry(sys_cell, sys_list) if sys_list else None
                    if sys_entry is not None:
                        sname = str(sys_entry.get("system_name", sys_cell))
                        for col_i, col_h in enumerate(headers):
                            cell = cells[col_i]
                            if "class a" in col_h:
                                prf = _parse_prf_triple(cell)
                                ca = sys_entry.get("class_a")
                                if prf and isinstance(ca, dict):
                                    for val_s, mk in zip(
                                        prf, ("precision", "recall", "f1"), strict=True
                                    ):
                                        _check_table_value(
                                            errors,
                                            ms_disp,
                                            r_lineno,
                                            r_line,
                                            f"{row_rk}/{sname}.class_a.{mk}",
                                            val_s,
                                            False,
                                            ca.get(mk),
                                        )
                            elif "class b" in col_h:
                                prf = _parse_prf_triple(cell)
                                cb = sys_entry.get("class_b")
                                if prf and isinstance(cb, dict):
                                    for val_s, mk in zip(
                                        prf, ("precision", "recall", "f1"), strict=True
                                    ):
                                        _check_table_value(
                                            errors,
                                            ms_disp,
                                            r_lineno,
                                            r_line,
                                            f"{row_rk}/{sname}.class_b.{mk}",
                                            val_s,
                                            False,
                                            cb.get(mk),
                                        )
                            elif "class c" in col_h:
                                prf = _parse_prf_triple(cell)
                                cc = sys_entry.get("class_c_cohort")
                                if prf and isinstance(cc, dict):
                                    for val_s, mk in zip(
                                        prf, ("precision", "recall", "f1"), strict=True
                                    ):
                                        _check_table_value(
                                            errors,
                                            ms_disp,
                                            r_lineno,
                                            r_line,
                                            f"{row_rk}/{sname}.class_c_cohort.{mk}",
                                            val_s,
                                            False,
                                            cc.get(mk),
                                        )
                            elif "class d1" in col_h:
                                prf = _parse_prf_triple(cell)
                                cd1 = sys_entry.get("class_d1_duplicate")
                                if prf and isinstance(cd1, dict):
                                    for val_s, mk in zip(
                                        prf, ("precision", "recall", "f1"), strict=True
                                    ):
                                        _check_table_value(
                                            errors,
                                            ms_disp,
                                            r_lineno,
                                            r_line,
                                            f"{row_rk}/{sname}.class_d1_duplicate.{mk}",
                                            val_s,
                                            False,
                                            cd1.get(mk),
                                        )
                            elif "class d2" in col_h or "late-event" in col_h:
                                tok = _parse_num_token(cell)
                                if tok:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"{row_rk}/{sname}.class_d2_ooo_handled_pct",
                                        tok[0],
                                        tok[1],
                                        sys_entry.get("class_d2_ooo_handled_pct"),
                                    )
                            elif "class d" in col_h:
                                prf = _parse_prf_triple(cell)
                                cd = sys_entry.get("class_d_combined")
                                if prf and isinstance(cd, dict):
                                    for val_s, mk in zip(
                                        prf, ("precision", "recall", "f1"), strict=True
                                    ):
                                        _check_table_value(
                                            errors,
                                            ms_disp,
                                            r_lineno,
                                            r_line,
                                            f"{row_rk}/{sname}.class_d_combined.{mk}",
                                            val_s,
                                            False,
                                            cd.get(mk),
                                        )
                            elif "stp" in col_h:
                                tok = _parse_num_token(cell)
                                if tok:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"{row_rk}/{sname}.stp_pct",
                                        tok[0],
                                        tok[1],
                                        sys_entry.get("stp_pct"),
                                    )
                            elif "fp exc" in col_h or "fpr" in col_h:
                                tok = _parse_num_token(cell)
                                if tok:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"{row_rk}/{sname}.false_positive_exception_rate_pct",
                                        tok[0],
                                        tok[1],
                                        sys_entry.get("false_positive_exception_rate_pct"),
                                    )
                            elif "gross" in col_h:
                                clean_c = cell.replace("`", "").replace("*", "")
                                gm = re.search(r"([+-]?\$?\d[\d,]*(?:\.\d+)?)", clean_c)
                                if gm:
                                    tok = _parse_num_token(gm.group(1))
                                    if tok:
                                        _check_table_value(
                                            errors,
                                            ms_disp,
                                            r_lineno,
                                            r_line,
                                            f"{row_rk}/{sname}.gross_month_end_accrual_variance_usd",
                                            tok[0],
                                            False,
                                            sys_entry.get("gross_month_end_accrual_variance_usd"),
                                        )
                                pm = re.search(r"\(\s*(\d+(?:\.\d+)?)%\s*\)", clean_c)
                                if pm:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"{row_rk}/{sname}.gross_accrual_variance_pct_spend",
                                        pm.group(1),
                                        True,
                                        sys_entry.get("gross_accrual_variance_pct_spend"),
                                    )
                            elif (
                                "net reconciled" in col_h
                                or "net var" in col_h
                                or "net accrual" in col_h
                            ):
                                tok = _parse_num_token(cell)
                                if tok:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"{row_rk}/{sname}.net_reconciled_accrual_variance_usd",
                                        tok[0],
                                        False,
                                        sys_entry.get("net_reconciled_accrual_variance_usd"),
                                    )
                            elif "ap voucher var" in col_h:
                                if "ap_voucher_variance_usd" in sys_entry:
                                    tok = _parse_num_token(cell)
                                    if tok:
                                        _check_table_value(
                                            errors,
                                            ms_disp,
                                            r_lineno,
                                            r_line,
                                            f"{row_rk}/{sname}.ap_voucher_variance_usd",
                                            tok[0],
                                            False,
                                            sys_entry.get("ap_voucher_variance_usd"),
                                        )
                            elif "dispute admin" in col_h:
                                if "bilateral_dispute_admin_cost_usd" in sys_entry:
                                    tok = _parse_num_token(cell)
                                    if tok:
                                        _check_table_value(
                                            errors,
                                            ms_disp,
                                            r_lineno,
                                            r_line,
                                            f"{row_rk}/{sname}.bilateral_dispute_admin_cost_usd",
                                            tok[0],
                                            False,
                                            sys_entry.get("bilateral_dispute_admin_cost_usd"),
                                        )
                            elif "unrecovered" in col_h or "leakage" in col_h:
                                tok = _parse_num_token(cell)
                                if tok:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"{row_rk}/{sname}.unrecovered_billing_leakage_usd",
                                        tok[0],
                                        False,
                                        sys_entry.get("unrecovered_billing_leakage_usd"),
                                    )

                # 2. Plane 2 Detector Ablation Table
                elif (
                    ("detector rule" in headers or "detector" in headers)
                    and "tp" in headers
                    and "scenario" not in headers
                ):
                    det_idx = (
                        headers.index("detector rule")
                        if "detector rule" in headers
                        else headers.index("detector")
                    )
                    det_name = _strip_md_formatting(cells[det_idx])
                    z_rows = (
                        sweep_data.get("regimes", {})
                        .get(scoped_rk or "", {})
                        .get("diagnostics", {})
                        .get("plane2_z_sensitivity", [])
                        if scoped_rk
                        else []
                    )
                    matched_zr = next(
                        (
                            zr
                            for zr in z_rows
                            if isinstance(zr, dict)
                            and str(zr.get("detector", "")).strip() == det_name
                        ),
                        None,
                    )
                    if matched_zr is not None:
                        _verify_confusion_row(
                            errors,
                            ms_disp,
                            r_lineno,
                            r_line,
                            f"{scoped_rk}/{det_name}",
                            headers,
                            cells,
                            matched_zr,
                        )

                # 3. SUT v2 Fired Cohort Alerts Table
                elif any("cohort" in h for h in headers) and "e-value" in headers:
                    coh_idx = next(i for i, h in enumerate(headers) if "cohort" in h)
                    cohort_key = _strip_md_formatting(cells[coh_idx])
                    sys_list = (
                        sweep_data.get("regimes", {}).get(scoped_rk or "", {}).get("systems", [])
                        if scoped_rk
                        else []
                    )
                    alerts = []
                    for s in reversed(sys_list):
                        if isinstance(s, dict) and s.get("drift_alerts_detail"):
                            alerts = s["drift_alerts_detail"]
                            break
                    matched_al = next(
                        (
                            a
                            for a in alerts
                            if isinstance(a, dict)
                            and str(a.get("cohort_key", "")).strip() == cohort_key
                        ),
                        None,
                    )
                    if matched_al is not None:
                        for col_i, col_h in enumerate(headers):
                            cell = _strip_md_formatting(cells[col_i])
                            if col_h == "n":
                                tok = _parse_num_token(cell)
                                if tok:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"{scoped_rk}/{cohort_key}.n_shipments",
                                        tok[0],
                                        False,
                                        matched_al.get("n_shipments"),
                                    )
                            elif "baseline" in col_h:
                                tok = _parse_num_token(cell)
                                if tok:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"{scoped_rk}/{cohort_key}.baseline_rate",
                                        tok[0],
                                        False,
                                        matched_al.get("baseline_rate"),
                                    )
                            elif "observed" in col_h:
                                tok = _parse_num_token(cell)
                                if tok:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"{scoped_rk}/{cohort_key}.observed_rate",
                                        tok[0],
                                        False,
                                        matched_al.get("observed_rate"),
                                    )
                            elif "e-value" in col_h:
                                tok = _parse_num_token(cell)
                                if tok:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"{scoped_rk}/{cohort_key}.e_value",
                                        tok[0],
                                        False,
                                        matched_al.get("e_value"),
                                    )
                            elif "normal z" in col_h:
                                tok = _parse_num_token(cell)
                                if tok:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"{scoped_rk}/{cohort_key}.z_score",
                                        tok[0],
                                        False,
                                        matched_al.get("z_score"),
                                    )
                            elif _is_delay_header(col_h):
                                _verify_lead_cell(
                                    errors,
                                    ms_disp,
                                    r_lineno,
                                    r_line,
                                    f"{scoped_rk}/{cohort_key}.lead_time_days",
                                    cell,
                                    matched_al.get("lead_time_days"),
                                )
                            elif "exposure" in col_h:
                                tok = _parse_num_token(cell)
                                if tok:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"{scoped_rk}/{cohort_key}.estimated_exposure_usd",
                                        tok[0],
                                        False,
                                        matched_al.get("estimated_exposure_usd"),
                                    )

                # 4. Density Phase-Transition Table
                elif "stress regime" in headers and any("total loads" in h for h in headers):
                    reg_val = _strip_md_formatting(cells[headers.index("stress regime")]).lower()
                    loads_idx = next(i for i, h in enumerate(headers) if "total loads" in h)
                    loads_tok = _parse_num_token(cells[loads_idx])
                    d_rows = sweep_data.get("density_phase_transition", [])
                    if loads_tok and isinstance(d_rows, list):
                        n_loads = int(loads_tok[0])
                        matched_dr = next(
                            (
                                dr
                                for dr in d_rows
                                if isinstance(dr, dict)
                                and str(dr.get("regime", "")).lower() == reg_val
                                and dr.get("num_shipments") == n_loads
                            ),
                            None,
                        )
                        if matched_dr is not None:
                            _verify_confusion_row(
                                errors, ms_disp, r_lineno, r_line, f"density/{reg_val}/{n_loads}",
                                headers, cells, matched_dr,
                            )
                            for col_i, col_h in enumerate(headers):
                                tok = _parse_num_token(cells[col_i])
                                if not tok:
                                    continue
                                if "post-warmup" in col_h:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"density/{reg_val}/{n_loads}.approx_post_warmup",
                                        tok[0],
                                        False,
                                        matched_dr.get("approx_post_warmup_loads_per_cohort"),
                                    )
                                elif "wald/kl" in col_h:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"density/{reg_val}/{n_loads}.kl_min",
                                        tok[0],
                                        False,
                                        matched_dr.get("kl_theoretical_min_loads"),
                                    )

                # 5. Hierarchical Sparse Rollup Table
                elif "scenario" in headers and "lanes" in headers and "detector" in headers:
                    scen = _strip_md_formatting(cells[headers.index("scenario")])
                    lanes_tok = _parse_num_token(cells[headers.index("lanes")])
                    loads_idx = next((i for i, h in enumerate(headers) if "total loads" in h), -1)
                    loads_tok = _parse_num_token(cells[loads_idx]) if loads_idx >= 0 else None
                    det = _strip_md_formatting(cells[headers.index("detector")])
                    r_rows = sweep_data.get("hierarchical_sparse_rollup", [])
                    if lanes_tok and loads_tok and isinstance(r_rows, list):
                        n_lanes, n_loads = int(lanes_tok[0]), int(loads_tok[0])
                        matched_rr = next(
                            (
                                rr
                                for rr in r_rows
                                if isinstance(rr, dict)
                                and rr.get("scenario") == scen
                                and rr.get("num_lanes") == n_lanes
                                and rr.get("num_shipments") == n_loads
                                and rr.get("detector") == det
                            ),
                            None,
                        )
                        if matched_rr is not None:
                            _verify_confusion_row(
                                errors, ms_disp, r_lineno, r_line, f"rollup/{scen}/{n_loads}/{det}",
                                headers, cells, matched_rr,
                            )
                            for col_i, col_h in enumerate(headers):
                                tok = _parse_num_token(cells[col_i])
                                if not tok:
                                    continue
                                if "post/lane" in col_h:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"rollup/{scen}/{n_loads}.avg_post_loads_per_lane",
                                        tok[0],
                                        False,
                                        matched_rr.get("avg_post_loads_per_lane"),
                                    )
                                elif "post/vendor" in col_h:
                                    _check_table_value(
                                        errors,
                                        ms_disp,
                                        r_lineno,
                                        r_line,
                                        f"rollup/{scen}/{n_loads}.avg_post_loads_per_vendor",
                                        tok[0],
                                        False,
                                        matched_rr.get("avg_post_loads_per_vendor"),
                                    )

                # 6. SHA-256 Digest Tables
                elif headers == ["file", "sha-256"]:
                    fname = _strip_md_formatting(cells[0])
                    digest_md = _strip_md_formatting(cells[1])
                    hash_map = (
                        sweep_data.get("finops_cross_domain", {}).get("provenance_hashes", {})
                        if is_finops
                        else sweep_data.get("open_data_hashes", {})
                    )
                    if isinstance(hash_map, dict) and fname in hash_map:
                        expected_sha = str(hash_map[fname])
                        if digest_md != expected_sha:
                            errors.append(
                                Finding(
                                    check="check3",
                                    severity="ERROR",
                                    file=ms_disp,
                                    line=r_lineno,
                                    rule="table-ledger-mismatch",
                                    message=(
                                        f"SHA-256 mismatch for `{fname}`: markdown has "
                                        f"`{digest_md}`, sweep_summary has `{expected_sha}`."
                                    ),
                                    snippet=r_line.strip(),
                                )
                            )

                elif headers[0] == "regime" and "contracts.jsonl" in headers:
                    rk_cell = _strip_md_formatting(cells[0]).lower()
                    hashes = (
                        sweep_data.get("regimes", {})
                        .get(rk_cell, {})
                        .get("manifest", {})
                        .get("output_file_hashes", {})
                    )
                    if isinstance(hashes, dict):
                        for col_i in range(1, len(headers)):
                            col_fn = headers[col_i]
                            cell_val = _strip_md_formatting(cells[col_i])
                            prefix = cell_val[:-3] if cell_val.endswith("...") else cell_val
                            expected_sha = hashes.get(col_fn)
                            if (
                                isinstance(expected_sha, str)
                                and prefix
                                and not expected_sha.startswith(prefix)
                            ):
                                errors.append(
                                    Finding(
                                        check="check3",
                                        severity="ERROR",
                                        file=ms_disp,
                                        line=r_lineno,
                                        rule="table-ledger-mismatch",
                                        message=(
                                            f"Stream digest mismatch for `{rk_cell}/{col_fn}`: "
                                            f"`{cell_val}` does not match `{expected_sha}`."
                                        ),
                                        snippet=r_line.strip(),
                                    )
                                )

                row_idx += 1

            idx = row_idx
            continue

        idx += 1


def _verify_lead_cell(
    errors: list[Finding],
    ms_disp: str,
    lineno: int,
    raw_line: str,
    label: str,
    cell: str,
    expected_lead: Any,
) -> None:
    """Verify Mean Lead Time cell (e.g. '85.2d' or 'N/A') against expected_lead."""
    clean = _strip_md_formatting(cell)
    if clean.upper() in {"N/A", "-", "—"}:
        if expected_lead is not None:
            errors.append(
                Finding(
                    check="check3",
                    severity="ERROR",
                    file=ms_disp,
                    line=lineno,
                    rule="table-ledger-mismatch",
                    message=(
                        f"Lead time mismatch for {label}: markdown reports `{clean}`, "
                        f"expected `{expected_lead}`."
                    ),
                    snippet=raw_line.strip(),
                )
            )
        return
    if expected_lead is None:
        errors.append(
            Finding(
                check="check3",
                severity="ERROR",
                file=ms_disp,
                line=lineno,
                rule="table-ledger-mismatch",
                message=(
                    f"Lead time mismatch for {label}: markdown reports `{clean}`, expected `N/A`."
                ),
                snippet=raw_line.strip(),
            )
        )
        return
    tok = _parse_num_token(clean)
    if tok:
        _check_table_value(errors, ms_disp, lineno, raw_line, label, tok[0], False, expected_lead)


def _verify_confusion_row(
    errors: list[Finding],
    ms_disp: str,
    lineno: int,
    raw_line: str,
    label_prefix: str,
    headers: list[str],
    cells: list[str],
    expected_obj: dict[str, Any],
) -> None:
    """Verify tp/fp/fn/precision/recall/f1/mean_lead_days columns in a markdown table row."""
    for col_i, col_h in enumerate(headers):
        cell = _strip_md_formatting(cells[col_i])
        if col_h in {"tp", "fp", "fn", "precision", "recall", "f1"}:
            tok = _parse_num_token(cell)
            if tok and col_h in expected_obj:
                _check_table_value(
                    errors, ms_disp, lineno, raw_line, f"{label_prefix}.{col_h}",
                    tok[0], tok[1], expected_obj.get(col_h),
                )
        elif _is_delay_header(col_h):
            _verify_lead_cell(
                errors, ms_disp, lineno, raw_line, f"{label_prefix}.mean_lead_days",
                cell, expected_obj.get("mean_lead_days"),
            )


def _read_protocol_status(protocol_path: Path) -> str | None:
    """Parse YAML frontmatter ``status:`` field from protocol markdown."""
    lines = protocol_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    if len(lines) < 3 or lines[0].strip() != "---":
        return None
    for line in lines[1:60]:
        if line.strip() == "---":
            break
        match = re.match(r"^status\s*:\s*(.+)$", line.strip())
        if match:
            raw_val = match.group(1)
            if "#" in raw_val:
                raw_val = raw_val.split("#", 1)[0]
            return raw_val.strip().strip('"').strip("'").lower()
    return None


CI_INTERVAL_RE = re.compile(
    r"\[\s*([+-]?\d[\d,]*(?:\.\d+)?)\s*(%?)\s*,\s*([+-]?\d[\d,]*(?:\.\d+)?)\s*(%?)\s*\]"
)
LEADING_NUM_RE = re.compile(r"^([+-]?)\$?(\d[\d,]*(?:\.\d+)?)(%?)(?!\s*/)")


def _norm_conf_key(raw: str) -> str:
    """Normalize a scenario or detector label for confirmatory parity matching."""
    cleaned = _strip_md_formatting(raw).lower()
    return re.sub(r"[^a-z0-9]+", "_", cleaned).strip("_")


def _extract_conf_fwer_rate(entry: dict[str, Any]) -> Any:
    """Extract empirical_fwer.rate (or numeric empirical_fwer) from a confirmatory record."""
    fwer = entry.get("empirical_fwer")
    if isinstance(fwer, dict):
        for key in ("rate", "point", "mean", "value"):
            if key in fwer and _lookup_numeric_float(fwer.get(key)) is not None:
                return fwer.get(key)
        return fwer.get("rate")
    return fwer


def _extract_conf_fdr_value(entry: dict[str, Any]) -> Any:
    """Extract empirical_fdr (or nested rate/mean/value) from a confirmatory record."""
    fdr = entry.get("empirical_fdr")
    if isinstance(fdr, dict):
        for key in ("rate", "mean", "point", "value"):
            if key in fdr and _lookup_numeric_float(fdr.get(key)) is not None:
                return fdr.get(key)
        return None
    return fdr


def _has_conf_metrics(obj: Any) -> bool:
    """Return True if dict carries confirmatory FWER or FDR fields."""
    return isinstance(obj, dict) and ("empirical_fwer" in obj or "empirical_fdr" in obj)


def _index_confirmatory_json(
    conf_data: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], dict[tuple[str, str], dict[str, Any]]]:
    """Index scenario-level and (scenario, detector)-level records in multiseed JSON."""
    scenario_map: dict[str, dict[str, Any]] = {}
    detector_map: dict[tuple[str, str], dict[str, Any]] = {}

    det_container_keys = (
        "plane2_ablations",
        "plane2_ablation",
        "plane2_detector_ablation",
        "detector_ablation",
        "plane2_detectors",
        "plane2",
        "ablation",
        "ablations",
        "detectors",
    )
    scen_container_keys = (
        "scenarios",
        "end_to_end",
        "end_to_end_scenarios",
        "sut_v2",
        "sut_v2_summary",
        "section1",
        "section_1",
        "regimes",
    )

    def _index_detector_container(scen_norm: str, container: Any) -> None:
        if isinstance(container, dict):
            for k, v in container.items():
                if not isinstance(v, dict):
                    continue
                if _has_conf_metrics(v):
                    det_norm = _norm_conf_key(
                        str(v.get("label") or v.get("detector") or v.get("rule") or k)
                    )
                    row_scen = _norm_conf_key(str(v.get("scenario") or v.get("regime") or ""))
                    eff_scen = row_scen or scen_norm
                    detector_map[(eff_scen, det_norm)] = v
                    detector_map.setdefault((eff_scen, _norm_conf_key(k)), v)
                elif isinstance(v.get("aggregate"), dict) and _has_conf_metrics(v["aggregate"]):
                    agg_rec = v["aggregate"]
                    row_scen = _norm_conf_key(str(v.get("scenario") or v.get("regime") or ""))
                    eff_scen = row_scen or scen_norm
                    lbl_raw = str(v.get("label") or v.get("detector") or v.get("rule") or k)
                    detector_map[(eff_scen, _norm_conf_key(lbl_raw))] = agg_rec
                    detector_map.setdefault((eff_scen, _norm_conf_key(k)), agg_rec)
                else:
                    # Could be scenario -> {detector -> entry}
                    _index_detector_container(_norm_conf_key(k), v)
        elif isinstance(container, list):
            for item in container:
                if not isinstance(item, dict) or not _has_conf_metrics(item):
                    continue
                row_scen = _norm_conf_key(str(item.get("scenario") or item.get("regime") or ""))
                eff_scen = row_scen or scen_norm
                det_raw = str(
                    item.get("detector")
                    or item.get("detector_rule")
                    or item.get("rule")
                    or item.get("name")
                    or ""
                )
                if det_raw:
                    detector_map[(eff_scen, _norm_conf_key(det_raw))] = item

    def _index_scenario_entry(scen_key: str, obj: dict[str, Any]) -> None:
        scen_norm = _norm_conf_key(scen_key)
        if _has_conf_metrics(obj):
            scenario_map[scen_norm] = obj
        for nested_key in ("sut_v2", "end_to_end", "proposed_sut_v2", "summary"):
            nested = obj.get(nested_key)
            if isinstance(nested, dict) and _has_conf_metrics(nested):
                scenario_map.setdefault(scen_norm, nested)
        for dkey in det_container_keys:
            if dkey in obj:
                _index_detector_container(scen_norm, obj[dkey])

    def _index_scenario_container(container: Any) -> None:
        if isinstance(container, dict):
            for k, v in container.items():
                if isinstance(v, dict):
                    _index_scenario_entry(k, v)
        elif isinstance(container, list):
            for item in container:
                if not isinstance(item, dict):
                    continue
                sraw = str(
                    item.get("scenario")
                    or item.get("regime")
                    or item.get("key")
                    or item.get("name")
                    or item.get("id")
                    or ""
                )
                if sraw:
                    _index_scenario_entry(sraw, item)

    for skey in scen_container_keys:
        if skey in conf_data:
            _index_scenario_container(conf_data[skey])

    for dkey in (*det_container_keys, "section2", "section_2"):
        if dkey in conf_data:
            _index_detector_container("", conf_data[dkey])

    for fk in ("finops_cross_domain", "finops"):
        sub = conf_data.get(fk)
        if isinstance(sub, dict):
            for skey in scen_container_keys:
                if skey in sub:
                    _index_scenario_container(sub[skey])

    # Fallback: top-level scenario dicts directly holding confirmatory metrics
    if not scenario_map:
        for k, v in conf_data.items():
            if isinstance(v, dict) and _has_conf_metrics(v):
                _index_scenario_entry(k, v)

    return scenario_map, detector_map


def _canonical_regime_alias(raw: str) -> str | None:
    """Map descriptive scenario labels (e.g. 'Stress D (Boundary)') to canonical regime keys."""
    low = _strip_md_formatting(raw).lower()
    ordered_checks: tuple[tuple[str, str], ...] = (
        (r"\bstress_subtle_drift\b|\bstress\s+b\b", "stress_subtle_drift"),
        (r"\bstress_heterogeneous\b|\bstress\s+c\b", "stress_heterogeneous"),
        (
            r"\bstress_boundary_continuous\b|\bstress\s+d\b|\bboundary[- ]continuous\b",
            "stress_boundary_continuous",
        ),
        (r"\bstress_noise\b|\bstress\s+a\b", "stress_noise"),
        (r"\blow\b", "low"),
        (r"\bmedium\b", "medium"),
        (r"\bhigh\b", "high"),
    )
    for pat, rk in ordered_checks:
        if re.search(pat, low):
            return rk
    return None


def _match_conf_scenario(
    scen_label: str,
    scenario_map: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    """Match a markdown scenario label against indexed confirmatory scenario records."""
    norm = _norm_conf_key(scen_label)
    if norm in scenario_map:
        return scenario_map[norm]
    alias = _canonical_regime_alias(scen_label)
    if alias and alias in scenario_map:
        return scenario_map[alias]
    if alias:
        matches = [v for k, v in scenario_map.items() if alias in k]
        if len(matches) == 1:
            return matches[0]
    prefix_matches = [
        v for k, v in scenario_map.items() if norm and (k.startswith(norm) or norm.startswith(k))
    ]
    return prefix_matches[0] if len(prefix_matches) == 1 else None


def _match_conf_detector(
    scen_label: str,
    det_label: str,
    detector_map: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, Any] | None:
    """Match a markdown (scenario, detector) row against indexed Plane 2 detector records."""
    s_norm = _norm_conf_key(scen_label)
    d_norm = _norm_conf_key(det_label)
    alias = _canonical_regime_alias(scen_label) or ""

    for s_cand in (s_norm, alias, ""):
        if (s_cand, d_norm) in detector_map:
            return detector_map[(s_cand, d_norm)]

    matches: list[dict[str, Any]] = []
    for (mk_s, mk_d), val in detector_map.items():
        scen_ok = (
            (not s_norm and not alias)
            or mk_s == s_norm
            or (alias and (mk_s == alias or alias in mk_s))
            or (s_norm and (mk_s.startswith(s_norm) or s_norm.startswith(mk_s)))
        )
        det_ok = mk_d == d_norm or (d_norm and (mk_d.startswith(d_norm) or d_norm.startswith(mk_d)))
        if scen_ok and det_ok:
            matches.append(val)
    return matches[0] if len(matches) == 1 else None


def _check_conf_metric_cell(
    errors: list[Finding],
    conf_disp: str,
    lineno: int,
    raw_line: str,
    label: str,
    cell: str,
    expected_val: Any,
) -> None:
    """Verify a confirmatory Empirical FWER or Empirical FDR table cell against JSON."""
    clean = _strip_md_formatting(cell)
    if clean.upper() in {"N/A", "-", "—", "NONE"}:
        if expected_val is not None:
            errors.append(
                Finding(
                    check="check3",
                    severity="ERROR",
                    file=conf_disp,
                    line=lineno,
                    rule="table-ledger-mismatch",
                    message=(
                        f"Confirmatory mismatch for {label}: markdown reports `{clean}` "
                        f"while multiseed_confirmatory.json records `{expected_val}`."
                    ),
                    snippet=raw_line.strip(),
                )
            )
        return
    m = LEADING_NUM_RE.match(clean)
    if not m:
        return
    num_str = f"{m.group(1)}{m.group(2).replace(',', '')}"
    is_pct = m.group(3) == "%"
    if expected_val is None:
        errors.append(
            Finding(
                check="check3",
                severity="ERROR",
                file=conf_disp,
                line=lineno,
                rule="table-ledger-mismatch",
                message=(
                    f"Confirmatory mismatch for {label}: markdown reports `{num_str}` "
                    f"while multiseed_confirmatory.json records `null`."
                ),
                snippet=raw_line.strip(),
            )
        )
        return
    _check_table_value(
        errors, conf_disp, lineno, raw_line, label, num_str, is_pct, expected_val
    )


def _check_conf_ci_bounds(
    errors: list[Finding],
    conf_disp: str,
    lineno: int,
    raw_line: str,
    col_h: str,
    cell: str,
) -> None:
    """Verify printed [lo, hi] confidence intervals stay within mathematical domain bounds."""
    col_no_ci = re.sub(
        r"\b\d+(?:\.\d+)?%\s*(?:ci|wilson|bootstrap|exact|clopper)?",
        "",
        col_h,
    )
    is_pct_col = (
        "stp" in col_h
        or "fpr" in col_h
        or "pct" in col_h
        or "%" in col_no_ci
    )
    is_unit_ratio_col = not is_pct_col and any(
        tok in col_h
        for tok in ("empirical fwer", "fwer", "empirical fdr", "fdr", "recall", "precision", "f1")
    )
    if not is_pct_col and not is_unit_ratio_col:
        return

    for match in CI_INTERVAL_RE.finditer(_strip_md_formatting(cell)):
        lo = float(match.group(1).replace(",", ""))
        hi = float(match.group(3).replace(",", ""))
        has_pct = bool(match.group(2) or match.group(4))
        if is_pct_col or has_pct:
            min_b, max_b = -0.01, 100.01
            domain_label = "[0%, 100%]"
        else:
            min_b, max_b = -0.0001, 1.0001
            domain_label = "[0, 1]"
        if lo < min_b or hi > max_b:
            errors.append(
                Finding(
                    check="check3",
                    severity="ERROR",
                    file=conf_disp,
                    line=lineno,
                    rule="confirmatory-ci-out-of-bounds",
                    message=(
                        f"Out-of-bounds CI `[{match.group(1)}{match.group(2)}, "
                        f"{match.group(3)}{match.group(4)}]` in column `{col_h}` "
                        f"(expected within {domain_label})."
                    ),
                    snippet=raw_line.strip(),
                )
            )


def _verify_confirmatory_report_parity(
    inputs: ResolvedInputs,
    strict: bool,
    errors: list[Finding],
    warnings: list[Finding],
) -> tuple[bool, int]:
    """Run Gate 5B confirmatory report hygiene, CI bounds, and JSON parity checks."""
    if not inputs.standalone:
        return False, 0

    report_cands = (
        inputs.workspace_root / "artifacts" / "confirmatory_report.md",
        inputs.workspace_root / "replication" / "results" / "confirmatory_report.md",
    )
    json_cands = (
        inputs.workspace_root / "artifacts" / "sweeps" / "multiseed_confirmatory.json",
        inputs.workspace_root / "replication" / "results" / "multiseed_confirmatory.json",
    )
    conf_report_path = next((p for p in report_cands if p.is_file()), None)
    conf_json_path = next((p for p in json_cands if p.is_file()), None)
    if conf_report_path is None or conf_json_path is None:
        return False, 0

    conf_disp = _rel_display(conf_report_path, inputs.workspace_root)
    conf_json_disp = _rel_display(conf_json_path, inputs.workspace_root)
    try:
        conf_data = _load_json_strict(conf_json_path)
    except (json.JSONDecodeError, ValueError, OSError) as exc:
        errors.append(
            Finding(
                check="check3",
                severity="ERROR",
                file=conf_disp,
                line=0,
                rule="invalid-referenced-json",
                message=f"Confirmatory JSON `{conf_json_disp}` is invalid: {exc}",
            )
        )
        return True, 0

    if not isinstance(conf_data, dict):
        errors.append(
            Finding(
                check="check3",
                severity="ERROR",
                file=conf_disp,
                line=0,
                rule="invalid-referenced-json",
                message=f"Confirmatory JSON `{conf_json_disp}` must be a JSON object.",
            )
        )
        return True, 0

    conf_text = conf_report_path.read_text(encoding="utf-8", errors="ignore")
    prose_lines = _strip_frontmatter_and_fences(conf_text)

    # 1. Raw LaTeX bleed check (avoid duplicate findings if manuscript IS confirmatory_report.md)
    latex_bleeds = 0
    is_same_as_ms = (
        inputs.manuscript is not None
        and inputs.manuscript.resolve() == conf_report_path.resolve()
    )
    if not is_same_as_ms:
        for lineno, line in prose_lines:
            if RAW_LATEX_RE.search(line):
                latex_bleeds += 1
                finding = Finding(
                    check="check3",
                    severity="ERROR" if strict else "WARNING",
                    file=conf_disp,
                    line=lineno,
                    rule="raw-latex-bleed",
                    message=(
                        "Raw LaTeX block (`\\begin{table|figure|tabular}`) detected "
                        "in confirmatory_report.md."
                    ),
                    snippet=line.strip(),
                )
                if strict:
                    errors.append(finding)
                else:
                    warnings.append(finding)

    # 2. Index multiseed_confirmatory.json + check tables for CI bounds and FWER/FDR parity
    scenario_map, detector_map = _index_confirmatory_json(conf_data)

    h2 = ""
    h3 = ""
    h4 = ""
    idx = 0
    n_lines = len(prose_lines)
    while idx < n_lines:
        lineno, line = prose_lines[idx]
        stripped = line.strip()

        if stripped.startswith("## "):
            h2 = stripped[3:].strip()
            h3 = ""
            h4 = ""
            idx += 1
            continue
        if stripped.startswith("### "):
            h3 = stripped[4:].strip()
            h4 = ""
            idx += 1
            continue
        if stripped.startswith("#### "):
            h4 = stripped[5:].strip()
            idx += 1
            continue

        if (
            stripped.startswith("|")
            and idx + 1 < n_lines
            and prose_lines[idx + 1][1].strip().startswith("|")
            and re.match(r"^\|[\s:\-|]+\|$", prose_lines[idx + 1][1].strip())
        ):
            headers = [_strip_md_formatting(h).lower() for h in stripped.strip("|").split("|")]
            heading_ctx = f"{h2} {h3} {h4}".lower()
            has_det_col = any(h in {"detector", "detector rule"} for h in headers)
            has_scen_col = any(h in {"scenario", "regime"} for h in headers)
            has_fwer_or_fdr = any("fwer" in h or "fdr" in h for h in headers)

            is_section2 = has_fwer_or_fdr and (
                has_det_col
                or "plane 2" in heading_ctx
                or "multi-seed detector ablation" in heading_ctx
                or "detector ablation" in heading_ctx
                or "section 2" in heading_ctx
            )
            is_section1 = not is_section2 and has_fwer_or_fdr and (
                has_scen_col
                or "proposed sut v2" in heading_ctx
                or "end-to-end confirmatory" in heading_ctx
                or "section 1" in heading_ctx
            )

            row_idx = idx + 2
            while row_idx < n_lines:
                r_lineno, r_line = prose_lines[row_idx]
                r_strip = r_line.strip()
                if not r_strip.startswith("|"):
                    break
                cells = [c.strip() for c in r_strip.strip("|").split("|")]
                if len(cells) != len(headers):
                    row_idx += 1
                    continue

                # Check CI domain bounds on every applicable column
                for col_i, col_h in enumerate(headers):
                    _check_conf_ci_bounds(
                        errors, conf_disp, r_lineno, r_line, col_h, cells[col_i]
                    )

                if is_section1:
                    scen_label = ""
                    if has_scen_col:
                        s_idx = next(
                            i for i, h in enumerate(headers) if h in {"scenario", "regime"}
                        )
                        scen_label = _strip_md_formatting(cells[s_idx])
                    matched_s = _match_conf_scenario(scen_label, scenario_map)
                    if matched_s is not None:
                        for col_i, col_h in enumerate(headers):
                            if "fwer" in col_h:
                                _check_conf_metric_cell(
                                    errors,
                                    conf_disp,
                                    r_lineno,
                                    r_line,
                                    f"confirmatory/sec1/{scen_label}.empirical_fwer.rate",
                                    cells[col_i],
                                    _extract_conf_fwer_rate(matched_s),
                                )
                            elif "fdr" in col_h:
                                _check_conf_metric_cell(
                                    errors,
                                    conf_disp,
                                    r_lineno,
                                    r_line,
                                    f"confirmatory/sec1/{scen_label}.empirical_fdr",
                                    cells[col_i],
                                    _extract_conf_fdr_value(matched_s),
                                )
                elif is_section2:
                    scen_label = ""
                    if has_scen_col:
                        s_idx = next(
                            i for i, h in enumerate(headers) if h in {"scenario", "regime"}
                        )
                        scen_label = _strip_md_formatting(cells[s_idx])
                    else:
                        scen_label = heading_ctx
                    det_label = ""
                    if has_det_col:
                        d_idx = next(
                            i for i, h in enumerate(headers) if h in {"detector", "detector rule"}
                        )
                        det_label = _strip_md_formatting(cells[d_idx])
                    matched_d = (
                        _match_conf_detector(scen_label, det_label, detector_map)
                        if det_label
                        else None
                    )
                    if matched_d is not None:
                        for col_i, col_h in enumerate(headers):
                            if "fwer" in col_h:
                                _check_conf_metric_cell(
                                    errors,
                                    conf_disp,
                                    r_lineno,
                                    r_line,
                                    f"confirmatory/sec2/{scen_label}/{det_label}.empirical_fwer.rate",
                                    cells[col_i],
                                    _extract_conf_fwer_rate(matched_d),
                                )
                            elif "fdr" in col_h:
                                _check_conf_metric_cell(
                                    errors,
                                    conf_disp,
                                    r_lineno,
                                    r_line,
                                    f"confirmatory/sec2/{scen_label}/{det_label}.empirical_fdr",
                                    cells[col_i],
                                    _extract_conf_fdr_value(matched_d),
                                )

                row_idx += 1

            idx = row_idx
            continue

        idx += 1

    return True, latex_bleeds


def run_check3(
    inputs: ResolvedInputs, strict: bool
) -> tuple[dict[str, Any], list[Finding], list[Finding]]:
    """Execute Check 3 on manuscript parity, raw LaTeX bleed, and protocol freeze."""
    errors: list[Finding] = []
    warnings: list[Finding] = []

    if inputs.manuscript is None:
        if inputs.protocol is not None and inputs.protocol.is_file():
            proto_status = _read_protocol_status(inputs.protocol)
        else:
            proto_status = None
        conf_checked, conf_latex_bleed = _verify_confirmatory_report_parity(
            inputs, strict, errors, warnings
        )
        return (
            {
                "status": "FAIL" if errors else ("PASS" if conf_checked else "SKIPPED"),
                "manuscript_checked": None,
                "protocol_status": proto_status,
                "referenced_json_count": 0,
                "parity_error_count": len(errors),
                "latex_bleed_count": conf_latex_bleed,
                "confirmatory_checked": conf_checked,
            },
            errors,
            warnings,
        )

    if not inputs.manuscript.is_file():
        errors.append(
            Finding(
                check="check3",
                severity="ERROR",
                file=_rel_display(inputs.manuscript, inputs.workspace_root),
                line=0,
                rule="missing-manuscript",
                message=f"Manuscript file not found: {inputs.manuscript}",
            )
        )
        return (
            {
                "status": "FAIL",
                "manuscript_checked": _rel_display(inputs.manuscript, inputs.workspace_root),
                "protocol_status": None,
                "referenced_json_count": 0,
                "parity_error_count": 1,
                "latex_bleed_count": 0,
            },
            errors,
            warnings,
        )

    ms_disp = _rel_display(inputs.manuscript, inputs.workspace_root)
    ms_text = inputs.manuscript.read_text(encoding="utf-8", errors="ignore")
    prose_lines = _strip_frontmatter_and_fences(ms_text)

    # 3(a): Referenced JSON existence/validity + explicit ledger assertions + backticked numbers
    loaded_jsons: dict[str, tuple[Path, Any, list[float]]] = {}
    failed_jsons: set[str] = set()
    parity_errors_before = len(errors)

    for lineno, line in prose_lines:
        for ref_match in JSON_REF_RE.finditer(line):
            ref_str = ref_match.group(1)
            if ref_str in loaded_jsons or ref_str in failed_jsons:
                continue
            resolved = _resolve_referenced_json(ref_str, inputs)
            if resolved is None:
                failed_jsons.add(ref_str)
                errors.append(
                    Finding(
                        check="check3",
                        severity="ERROR",
                        file=ms_disp,
                        line=lineno,
                        rule="missing-referenced-json",
                        message=f"Referenced JSON `{ref_str}` does not exist on disk.",
                        snippet=line.strip(),
                    )
                )
                continue
            try:
                data = _load_json_strict(resolved)
            except (json.JSONDecodeError, ValueError, OSError) as exc:
                failed_jsons.add(ref_str)
                errors.append(
                    Finding(
                        check="check3",
                        severity="ERROR",
                        file=ms_disp,
                        line=lineno,
                        rule="invalid-referenced-json",
                        message=(
                            f"Referenced JSON `{ref_str}` is invalid or has NaN/Infinity: {exc}"
                        ),
                        snippet=line.strip(),
                    )
                )
                continue
            if not data:
                failed_jsons.add(ref_str)
                errors.append(
                    Finding(
                        check="check3",
                        severity="ERROR",
                        file=ms_disp,
                        line=lineno,
                        rule="empty-referenced-json",
                        message=f"Referenced JSON `{ref_str}` is empty.",
                        snippet=line.strip(),
                    )
                )
                continue
            loaded_jsons[ref_str] = (resolved, data, _collect_json_numbers(data))

        # Check explicit ledger key assertions (e.g. results/cohort.json::n_final=88)
        for key_match in LEDGER_KEY_RE.finditer(line):
            ref_str = key_match.group(1)
            key_path = key_match.group(2)
            val_token = key_match.group(3)
            if ref_str not in loaded_jsons:
                continue
            _, data, _ = loaded_jsons[ref_str]
            found, actual_val = _lookup_json_key_path(data, key_path)
            if not found:
                errors.append(
                    Finding(
                        check="check3",
                        severity="ERROR",
                        file=ms_disp,
                        line=lineno,
                        rule="ledger-key-missing",
                        message=f"Ledger assertion `{ref_str}::{key_path}` not found in JSON.",
                        snippet=line.strip(),
                    )
                )
                continue
            parsed_tok = _parse_num_token(val_token)
            is_pct = parsed_tok[1] if parsed_tok else val_token.endswith("%")
            num_part = parsed_tok[0] if parsed_tok else val_token.rstrip("%d")
            numeric_actual: float | None = None
            if not isinstance(actual_val, bool):
                if isinstance(actual_val, (int, float)):
                    numeric_actual = float(actual_val)
                elif isinstance(actual_val, str) and DECIMAL_STR_RE.match(actual_val.strip()):
                    numeric_actual = float(actual_val.strip())

            if numeric_actual is None:
                errors.append(
                    Finding(
                        check="check3",
                        severity="ERROR",
                        file=ms_disp,
                        line=lineno,
                        rule="ledger-value-type",
                        message=(
                            f"Ledger assertion `{ref_str}::{key_path}={val_token}` "
                            f"points to non-numeric {actual_val!r}."
                        ),
                        snippet=line.strip(),
                    )
                )
            elif not _number_matches_value(num_part, is_pct, numeric_actual):
                errors.append(
                    Finding(
                        check="check3",
                        severity="ERROR",
                        file=ms_disp,
                        line=lineno,
                        rule="ledger-parity-mismatch",
                        message=(
                            f"Ledger assertion `{ref_str}::{key_path}={val_token}` "
                            f"mismatches JSON value `{actual_val}`."
                        ),
                        snippet=line.strip(),
                    )
                )

        # Check backticked numeric values appearing on the same line as results/ or artifacts/ JSON
        line_refs = [
            m.group(1)
            for m in JSON_REF_RE.finditer(line)
            if ("results/" in m.group(1) or "artifacts/" in m.group(1))
            and m.group(1) in loaded_jsons
        ]
        if line_refs:
            candidate_nums: list[float] = []
            for ref in line_refs:
                candidate_nums.extend(loaded_jsons[ref][2])
            for bt_match in BACKTICK_RE.finditer(line):
                bt_inner = bt_match.group(1).strip()
                num_match = NUM_TOKEN_RE.match(bt_inner)
                if not num_match:
                    continue
                num_part = f"{num_match.group(1)}{num_match.group(2)}"
                pct_flag = num_match.group(3) == "%"
                if not any(_number_matches_value(num_part, pct_flag, jv) for jv in candidate_nums):
                    errors.append(
                        Finding(
                            check="check3",
                            severity="ERROR",
                            file=ms_disp,
                            line=lineno,
                            rule="backtick-ledger-mismatch",
                            message=(
                                f"Backticked metric `{bt_inner}` alongside "
                                f"`{', '.join(line_refs)}` does not match any value "
                                "in referenced ledger(s)."
                            ),
                            snippet=line.strip(),
                        )
                    )

    # Automatic sweep_summary.json discovery + tabular/prose parity for reports & manuscripts
    if inputs.manuscript.name in {"validation_report.md", "manuscript.md"}:
        sweep_path = _discover_sweep_summary(inputs)
        if sweep_path is not None:
            sweep_disp = _rel_display(sweep_path, inputs.workspace_root)
            loaded_resolved = {val[0].resolve() for val in loaded_jsons.values()}
            sweep_data: Any = None
            if sweep_path.resolve() in loaded_resolved:
                for val in loaded_jsons.values():
                    if val[0].resolve() == sweep_path.resolve():
                        sweep_data = val[1]
                        break
            else:
                try:
                    sweep_data = _load_json_strict(sweep_path)
                    if sweep_data:
                        loaded_jsons[sweep_disp] = (
                            sweep_path,
                            sweep_data,
                            _collect_json_numbers(sweep_data),
                        )
                except (json.JSONDecodeError, ValueError, OSError) as exc:
                    failed_jsons.add(sweep_disp)
                    errors.append(
                        Finding(
                            check="check3",
                            severity="ERROR",
                            file=ms_disp,
                            line=0,
                            rule="invalid-referenced-json",
                            message=f"Auto-discovered `{sweep_disp}` is invalid: {exc}",
                        )
                    )
            if isinstance(sweep_data, dict) and sweep_data:
                _verify_sweep_summary_parity(ms_disp, prose_lines, sweep_data, errors)

    parity_error_count = len(errors) - parity_errors_before

    # 3(b): Raw LaTeX bleed-through
    latex_bleed_count = 0
    for lineno, line in prose_lines:
        if RAW_LATEX_RE.search(line):
            latex_bleed_count += 1
            finding = Finding(
                check="check3",
                severity="ERROR" if strict else "WARNING",
                file=ms_disp,
                line=lineno,
                rule="raw-latex-bleed",
                message="Raw LaTeX block (`\\begin{table|figure|tabular}`) detected in markdown.",
                snippet=line.strip(),
            )
            if strict:
                errors.append(finding)
            else:
                warnings.append(finding)

    # 3(c): study_protocol.md freeze-creep check
    proto_status = None
    explicit_draft_manuscript = (
        inputs.manuscript_explicit and inputs.manuscript.name != "validation_report.md"
    )
    if inputs.protocol is not None:
        proto_disp = _rel_display(inputs.protocol, inputs.workspace_root)
        if not inputs.protocol.is_file():
            require_protocol_error = (
                strict or inputs.protocol_explicit or explicit_draft_manuscript
            )
            finding = Finding(
                check="check3",
                severity="ERROR" if require_protocol_error else "WARNING",
                file=proto_disp,
                line=0,
                rule="missing-study-protocol",
                message=f"Document `{ms_disp}` inspected while protocol is absent: {proto_disp}",
            )
            if finding.severity == "ERROR":
                errors.append(finding)
            else:
                warnings.append(finding)
        else:
            proto_status = _read_protocol_status(inputs.protocol)
            if proto_status != "frozen":
                finding = Finding(
                    check="check3",
                    severity="ERROR" if strict else "WARNING",
                    file=proto_disp,
                    line=0,
                    rule="unfrozen-study-protocol",
                    message=(
                        f"Freeze-creep warning: `{ms_disp}` exists while "
                        f"`{proto_disp}` has `status: {proto_status!r}` instead of `'frozen'`."
                    ),
                )
                if strict:
                    errors.append(finding)
                else:
                    warnings.append(finding)

    # 3(d): Gate 5B Confirmatory Parity Verification (standalone mode)
    conf_checked, conf_latex_bleed = _verify_confirmatory_report_parity(
        inputs, strict, errors, warnings
    )
    latex_bleed_count += conf_latex_bleed
    parity_error_count = len(errors) - parity_errors_before

    status = "FAIL" if errors else "PASS"
    return (
        {
            "status": status,
            "manuscript_checked": ms_disp,
            "protocol_status": proto_status,
            "referenced_json_count": len(loaded_jsons) + len(failed_jsons),
            "referenced_jsons": sorted(loaded_jsons.keys()),
            "parity_error_count": parity_error_count,
            "latex_bleed_count": latex_bleed_count,
            "confirmatory_checked": conf_checked,
        },
        errors,
        warnings,
    )


def evaluate_integrity(inputs: ResolvedInputs, strict: bool = False) -> IntegrityReport:
    """Run Checks 1, 2, and 3 and return a consolidated IntegrityReport."""
    c1_summary, c1_err, c1_warn, c1_allow = run_check1(inputs, strict=strict)
    c2_summary, c2_err, c2_warn = run_check2(inputs, strict=strict)
    c3_summary, c3_err, c3_warn = run_check3(inputs, strict=strict)

    all_errors = c1_err + c2_err + c3_err
    all_warnings = c1_warn + c2_warn + c3_warn
    overall_status = "FAIL" if all_errors else "PASS"
    exit_code = 1 if all_errors else 0

    return IntegrityReport(
        schema_version="1.1",
        generated_at_utc=datetime.now(UTC).isoformat(),
        strict=strict,
        overall_status=overall_status,
        exit_code=exit_code,
        inputs={
            "mode": inputs.mode,
            "standalone": inputs.standalone,
            "topic": inputs.topic,
            "scripts_dirs": [_rel_display(p, inputs.workspace_root) for p in inputs.scripts_dirs],
            "results_dirs": [_rel_display(p, inputs.workspace_root) for p in inputs.results_dirs],
            "manuscript": (
                _rel_display(inputs.manuscript, inputs.workspace_root)
                if inputs.manuscript
                else None
            ),
            "protocol": (
                _rel_display(inputs.protocol, inputs.workspace_root)
                if inputs.protocol
                else None
            ),
        },
        check1_static_anti_fabrication=c1_summary,
        check2_row_count_conservation=c2_summary,
        check3_manuscript_parity_and_hygiene=c3_summary,
        errors=[asdict(f) for f in all_errors],
        warnings=[asdict(f) for f in all_warnings],
        allowlisted=[asdict(f) for f in c1_allow],
    )


def print_report(report: IntegrityReport) -> None:
    """Print human-readable gate summary, allowlisted suppressions, warnings, and errors."""
    mode = report.inputs.get("mode", "unknown")
    print("=" * 72)
    print(
        f"EMPIRICAL INTEGRITY GATE | Mode: {mode} | Status: {report.overall_status} "
        f"| Strict: {report.strict}"
    )
    print("=" * 72)
    c1 = report.check1_static_anti_fabrication
    c2 = report.check2_row_count_conservation
    c3 = report.check3_manuscript_parity_and_hygiene
    print(
        f"[Check 1] Static Anti-Fabrication : {c1.get('status')} "
        f"(files={c1.get('files_scanned', 0)}, violations={c1.get('violation_count', 0)}, "
        f"allowlisted={c1.get('allowlisted_count', 0)})"
    )
    print(
        f"[Check 2] Row-Count Conservation  : {c2.get('status')} "
        f"(json_files={c2.get('files_scanned', 0)}, "
        f"audited={c2.get('attrition_records_audited', 0)}, "
        f"failed={c2.get('failed_records', 0)})"
    )
    print(
        f"[Check 3] Manuscript & Hygiene    : {c3.get('status')} "
        f"(manuscript={c3.get('manuscript_checked')}, "
        f"protocol_status={c3.get('protocol_status')}, "
        f"jsons={c3.get('referenced_json_count', 0)}, "
        f"parity_err={c3.get('parity_error_count', 0)}, "
        f"latex_bleed={c3.get('latex_bleed_count', 0)})"
    )

    if report.allowlisted:
        print("\n[Allowlisted Resampling / Annotated Exceptions (Logged Transparently)]")
        for item in report.allowlisted:
            print(
                f"  ALLOW {item['file']}:{item['line']} [{item['rule']}] "
                f"reason='{item['allow_reason']}' :: {item['snippet']}"
            )

    if report.warnings:
        print("\n[Warnings]")
        for item in report.warnings:
            loc = f"{item['file']}:{item['line']}" if item["line"] else item["file"]
            print(f"  WARN  {loc} [{item['rule']}]: {item['message']}")

    if report.errors:
        print("\n[Errors]")
        for item in report.errors:
            loc = f"{item['file']}:{item['line']}" if item["line"] else item["file"]
            print(f"  ERROR {loc} [{item['rule']}]: {item['message']}")

    print("-" * 72)


# ---------------------------------------------------------------------------
# Built-In Self-Test Suite (--self-test)
# ---------------------------------------------------------------------------

def _write_fixture_tree(
    base: Path,
    slug: str,
    script_code: str,
    results_obj: dict[str, Any],
    manuscript_text: str | None = None,
    protocol_status: str = "frozen",
    results_filename: str = "cohort.json",
    *,
    container: str = "topics",
    mode: str = "observational",
    script_filename: str = "pipeline.py",
) -> ResolvedInputs:
    """Create a synthetic self-test study/topic workspace inside a temporary directory."""
    topic_dir = base / container / slug
    data_dir = topic_dir / "data"
    res_dir = topic_dir / "results"
    drafts_dir = topic_dir / "drafts"
    data_dir.mkdir(parents=True, exist_ok=True)
    res_dir.mkdir(parents=True, exist_ok=True)
    drafts_dir.mkdir(parents=True, exist_ok=True)

    (data_dir / script_filename).write_text(script_code, encoding="utf-8")
    (res_dir / results_filename).write_text(json.dumps(results_obj, indent=2), encoding="utf-8")
    (data_dir / "study_protocol.md").write_text(
        '---\ntitle: "Test Protocol"\nintent: "Self-test protocol."\n'
        f'type: "study-protocol"\nstatus: "{protocol_status}"\n---\n',
        encoding="utf-8",
    )
    if manuscript_text is not None:
        (drafts_dir / "manuscript.md").write_text(manuscript_text, encoding="utf-8")

    ns = argparse.Namespace(
        root=str(base),
        mode=mode,
        standalone=False,
        study=slug if container == "studies" else None,
        topic=slug if container == "topics" else None,
        scripts_dir=None,
        results_dir=None,
        manuscript=None,
        protocol=None,
    )
    return resolve_inputs(ns)


def run_self_tests() -> int:
    """Execute self-contained verification scenarios inside a temporary directory."""
    clean_script = (
        "import logging\n"
        "def run_query():\n"
        "    try:\n"
        "        return {'n_raw': 100, 'n_excluded': 12, 'n_final': 88}\n"
        "    except ValueError as exc:\n"
        "        logging.error('Query error: %s', exc)\n"
        "        raise\n"
    )
    valid_results = {
        "cohort": {"n_raw": 100, "n_excluded": 12, "n_final": 88},
        "secondary": {"raw_count": 50, "excluded_count": 5, "final_count": 45},
        "veto_rate": 0.1403,
    }
    clean_manuscript = (
        '---\ntitle: "Clean Draft"\nintent: "Test."\n'
        'type: "manuscript-draft"\nstatus: "draft"\n---\n\n'
        "Per `results/cohort.json`, final cohort size is `88` PRs "
        "(`14.03%` rate, `results/cohort.json::secondary.final_count=45`).\n"
    )

    tests_passed = 0
    tests_failed = 0

    def assert_case(name: str, condition: bool, detail: str) -> None:
        nonlocal tests_passed, tests_failed
        if condition:
            tests_passed += 1
            print(f"  [PASS] {name}")
        else:
            tests_failed += 1
            print(f"  [FAIL] {name} -> {detail}")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        # 1. Clean PASS (strict mode + strict JSON serialization)
        inp = _write_fixture_tree(
            root, "t1_clean", clean_script, valid_results, clean_manuscript, "frozen"
        )
        rep = evaluate_integrity(inp, strict=True)
        serialized = json.dumps(asdict(rep), allow_nan=False)
        assert_case(
            "1. Clean topic PASS (strict + JSON serialize)",
            rep.overall_status == "PASS"
            and rep.check2_row_count_conservation["attrition_records_audited"] == 2
            and '"overall_status": "PASS"' in serialized,
            f"status={rep.overall_status}, errors={rep.errors}",
        )

        # 2. Banned np.random FAIL
        bad_rng = "import numpy as np\nx = np.random.default_rng(42)\n"
        inp = _write_fixture_tree(
            root, "t2_nprandom", bad_rng, valid_results, clean_manuscript, "frozen"
        )
        rep = evaluate_integrity(inp, strict=False)
        assert_case(
            "2. Unannotated np.random FAIL",
            rep.overall_status == "FAIL"
            and any(e["rule"] == "banned-numpy-random" for e in rep.errors),
            f"errors={rep.errors}",
        )

        # 3. Allowlisted # integrity-allow: seeded-bootstrap PASS (single + multi-line)
        allow_rng = (
            "import numpy as np\n"
            "rng = np.random.default_rng(42)  # integrity-allow: seeded-bootstrap\n"
            "boot = np.random.default_rng(7).choice(\n"
            "    [1, 2, 3], size=2\n"
            ")  # integrity-allow: seeded-bootstrap\n"
        )
        inp = _write_fixture_tree(
            root, "t3_allow_rng", allow_rng, valid_results, clean_manuscript, "frozen"
        )
        rep = evaluate_integrity(inp, strict=True)
        assert_case(
            "3. Allowlisted # integrity-allow: seeded-bootstrap PASS + logged",
            rep.overall_status == "PASS" and len(rep.allowlisted) == 2,
            f"status={rep.overall_status}, allow={rep.allowlisted}, errors={rep.errors}",
        )

        # 4. Observational mode: banned random/faker/mock_data/arm_pass=True FAIL
        fab_script = (
            "import random\n"
            "from faker import Faker\n"
            "mock_data = [{'id': 1}]\n"
            "arm_pass = True\n"
            "val = random.Random(42).random()\n"
        )
        inp = _write_fixture_tree(
            root,
            "t4_fab_obs",
            fab_script,
            valid_results,
            clean_manuscript,
            "frozen",
            mode="observational",
        )
        rep = evaluate_integrity(inp, strict=False)
        rules = {e["rule"] for e in rep.errors}
        assert_case(
            "4. Observational strict random/faker/mock_data/arm_pass=True FAIL",
            rep.overall_status == "FAIL"
            and "banned-import" in rules
            and "hardcoded-arm-pass" in rules
            and len(rep.errors) >= 5,
            f"rules={rules}, errors={rep.errors}",
        )

        # 5. Silent except handlers FAIL (pass, continue, Ellipsis)
        silent_exc = (
            "for i in range(3):\n"
            "    try:\n"
            "        x = 1 / i\n"
            "    except Exception:\n"
            "        pass\n"
            "    try:\n"
            "        y = 2 / i\n"
            "    except:\n"
            "        continue\n"
            "try:\n"
            "    z = int('x')\n"
            "except Exception:\n"
            "    ...\n"
        )
        inp = _write_fixture_tree(
            root, "t5_silent_except", silent_exc, valid_results, clean_manuscript, "frozen"
        )
        rep = evaluate_integrity(inp, strict=False)
        assert_case(
            "5. Silent except handlers (pass/continue/...) FAIL",
            rep.overall_status == "FAIL"
            and sum(1 for e in rep.errors if e["rule"] == "silent-except") == 3,
            f"errors={rep.errors}",
        )

        # 6. Broken row-count conservation FAIL
        broken_attrition = {"cohort": {"n_raw": 100, "n_excluded": 15, "n_final": 90}}
        inp = _write_fixture_tree(
            root, "t6_broken_attrition", clean_script, broken_attrition, None, "frozen"
        )
        rep = evaluate_integrity(inp, strict=False)
        assert_case(
            "6. Broken row-count conservation FAIL",
            rep.overall_status == "FAIL"
            and any(e["rule"] == "attrition-conservation-mismatch" for e in rep.errors),
            f"errors={rep.errors}",
        )

        # 7. Raw LaTeX bleed-through & unfrozen protocol detection
        bleed_manuscript = (
            '---\ntitle: "Bleed"\n---\n\n'
            "Per `results/cohort.json`, final cohort is `88`.\n"
            "\\begin{table*}\n\\centering\n\\end{table*}\n"
        )
        inp = _write_fixture_tree(
            root,
            "t7_bleed_unfrozen",
            clean_script,
            valid_results,
            bleed_manuscript,
            "active",
        )
        rep_warn = evaluate_integrity(inp, strict=False)
        rep_strict = evaluate_integrity(inp, strict=True)
        warn_rules = {w["rule"] for w in rep_warn.warnings}
        err_rules = {e["rule"] for e in rep_strict.errors}
        assert_case(
            "7. Raw LaTeX bleed & unfrozen protocol (WARN -> strict FAIL)",
            rep_warn.overall_status == "PASS"
            and {"raw-latex-bleed", "unfrozen-study-protocol"} <= warn_rules
            and rep_strict.overall_status == "FAIL"
            and {"raw-latex-bleed", "unfrozen-study-protocol"} <= err_rules,
            f"warn_rules={warn_rules}, strict_err_rules={err_rules}",
        )

        # 8. Manuscript-to-ledger mismatch FAIL
        stale_manuscript = (
            '---\ntitle: "Stale"\n---\n\n'
            "Per `results/cohort.json`, final cohort is `999` "
            "(`results/cohort.json::cohort.n_final=77`).\n"
        )
        inp = _write_fixture_tree(
            root,
            "t8_stale_parity",
            clean_script,
            valid_results,
            stale_manuscript,
            "frozen",
        )
        rep = evaluate_integrity(inp, strict=False)
        parity_rules = {e["rule"] for e in rep.errors}
        assert_case(
            "8. Manuscript-to-ledger parity mismatch FAIL",
            rep.overall_status == "FAIL"
            and {"backtick-ledger-mismatch", "ledger-parity-mismatch"} <= parity_rules,
            f"parity_rules={parity_rules}, errors={rep.errors}",
        )

        # 9. Zero attrition records WARN in default, FAIL in strict (observational --study)
        no_attrition = {"summary_metric": 0.42}
        inp = _write_fixture_tree(
            root,
            "t9_no_attrition",
            clean_script,
            no_attrition,
            None,
            "frozen",
            container="studies",
            mode="observational",
        )
        rep_w = evaluate_integrity(inp, strict=False)
        rep_s = evaluate_integrity(inp, strict=True)
        assert_case(
            "9. Zero attrition records under --study (WARN -> strict FAIL)",
            rep_w.overall_status == "PASS"
            and any(w["rule"] == "no-attrition-records" for w in rep_w.warnings)
            and rep_s.overall_status == "FAIL"
            and any(e["rule"] == "no-attrition-records" for e in rep_s.errors),
            f"warn={rep_w.warnings}, strict_err={rep_s.errors}",
        )

        # 10. Simulation mode: seeded random.Random(42) PASS; unseeded random.* FAIL
        sim_good = (
            "import random\n"
            "def sample(seed: int, rng_hint: random.Random | None = None) -> float:\n"
            "    rng = rng_hint or random.Random(seed)\n"
            "    return rng.random()\n"
        )
        inp = _write_fixture_tree(
            root,
            "t10_sim_good",
            sim_good,
            valid_results,
            clean_manuscript,
            "frozen",
            mode="simulation",
        )
        rep = evaluate_integrity(inp, strict=True)
        assert_case(
            "10. Simulation mode allows explicit seeded random.Random(seed)",
            rep.overall_status == "PASS" and rep.inputs["mode"] == "simulation",
            f"status={rep.overall_status}, errors={rep.errors}",
        )

        sim_bad = (
            "import random\n"
            "from random import randint\n"
            "a = random.random()\n"
            "b = random.choice([1, 2])\n"
            "c = random.Random()\n"
            "d = randint(1, 3)\n"
        )
        inp = _write_fixture_tree(
            root,
            "t11_sim_bad",
            sim_bad,
            valid_results,
            clean_manuscript,
            "frozen",
            mode="simulation",
        )
        rep = evaluate_integrity(inp, strict=False)
        bad_rules = {e["rule"] for e in rep.errors}
        assert_case(
            "11. Simulation mode bans unseeded random.* and unseeded random.Random()",
            rep.overall_status == "FAIL"
            and {
                "banned-unseeded-random",
                "banned-unseeded-random-import",
                "unseeded-random-class",
            }
            <= bad_rules,
            f"bad_rules={bad_rules}, errors={rep.errors}",
        )

        # 12. Domain anti-leakage check: docstring mention PASS, code reference FAIL
        baseline_doc_only = (
            '"""Baseline engine operating without inspecting `ground_truth_labels.jsonl`."""\n'
            "import random\n"
            "def decide(seed: int) -> float:\n"
            "    return random.Random(seed).random()\n"
        )
        inp = _write_fixture_tree(
            root,
            "t12_leak_ok",
            baseline_doc_only,
            valid_results,
            clean_manuscript,
            "frozen",
            mode="simulation",
            script_filename="baselines.py",
        )
        rep = evaluate_integrity(inp, strict=True)
        assert_case(
            "12a. Docstring mention of ground_truth_labels in baselines.py PASS",
            rep.overall_status == "PASS",
            f"errors={rep.errors}",
        )

        baseline_leak = (
            '"""Baseline."""\n'
            "def cheat(path):\n"
            '    return (path / "ground_truth_labels.jsonl").read_text()\n'
        )
        inp = _write_fixture_tree(
            root,
            "t12_leak_fail",
            baseline_leak,
            valid_results,
            clean_manuscript,
            "frozen",
            mode="simulation",
            script_filename="plane1_matcher.py",
        )
        rep = evaluate_integrity(inp, strict=False)
        assert_case(
            "12b. ground_truth_labels access in plane1_matcher.py FAIL",
            rep.overall_status == "FAIL"
            and any(e["rule"] == "ground-truth-label-leakage" for e in rep.errors),
            f"errors={rep.errors}",
        )

        # 13. Standalone auto-discovery (src/fcdg -> auto simulation + optional protocol WARN)
        sa_root = root / "standalone_repo"
        (sa_root / "src" / "fcdg").mkdir(parents=True)
        (sa_root / "scripts").mkdir(parents=True)
        (sa_root / "artifacts" / "sweeps").mkdir(parents=True)
        (sa_root / "paper").mkdir(parents=True)
        (sa_root / "src" / "fcdg" / "shadow_builder.py").write_text(
            "import random\ndef f(seed: int) -> float:\n    return random.Random(seed).random()\n",
            encoding="utf-8",
        )
        (sa_root / "scripts" / "helper.py").write_text(
            "def ok() -> int:\n    return 1\n", encoding="utf-8"
        )
        sweep_obj = {
            "regimes": {
                "low": {
                    "manifest": {
                        "record_counts": {"contracts.jsonl": 100, "carrier_claims.jsonl": 103}
                    },
                    "diagnostics": {
                        "class_a_total": 2,
                        "class_b_total": 1,
                        "class_c_cohorts": ["A:1"],
                        "class_d1_total": 2,
                        "supplemental_det_invoices": 1,
                    },
                    "systems": [
                        {
                            "class_a": {"tp": 2, "fp": 0, "fn": 0},
                            "class_b": {"tp": 1, "fp": 0, "fn": 0},
                            "class_c_cohort": {"tp": 1, "fp": 0, "fn": 0},
                            "class_d1_duplicate": {"tp": 2, "fp": 0, "fn": 0},
                        }
                    ],
                }
            }
        }
        (sa_root / "artifacts" / "sweeps" / "sweep_summary.json").write_text(
            json.dumps(sweep_obj), encoding="utf-8"
        )
        (sa_root / "artifacts" / "validation_report.md").write_text(
            "# Validation Report\n\nAll `100` contracts verified via "
            "`artifacts/sweeps/sweep_summary.json`.\n",
            encoding="utf-8",
        )

        ns_sa = argparse.Namespace(
            root=str(sa_root),
            mode="auto",
            standalone=True,
            study=None,
            topic=None,
            scripts_dir=None,
            results_dir=None,
            manuscript=None,
            protocol=None,
        )
        inp_sa = resolve_inputs(ns_sa)
        rep_sa = evaluate_integrity(inp_sa, strict=False)
        rep_sa_strict = evaluate_integrity(inp_sa, strict=True)
        assert_case(
            "13a. Standalone auto-mode + validation_report + missing protocol (WARN/strict FAIL)",
            inp_sa.mode == "simulation"
            and rep_sa.overall_status == "PASS"
            and any(w["rule"] == "missing-study-protocol" for w in rep_sa.warnings)
            and rep_sa_strict.overall_status == "FAIL"
            and any(e["rule"] == "missing-study-protocol" for e in rep_sa_strict.errors),
            f"mode={inp_sa.mode}, warn={rep_sa.warnings}, strict_err={rep_sa_strict.errors}",
        )

        draft_ms = sa_root / "paper" / "manuscript.md"
        draft_ms.write_text("# Manuscript Draft\n\nBody.\n", encoding="utf-8")
        ns_ms = argparse.Namespace(
            root=str(sa_root),
            mode="auto",
            standalone=True,
            study=None,
            topic=None,
            scripts_dir=None,
            results_dir=None,
            manuscript=str(draft_ms),
            protocol=None,
        )
        inp_ms = resolve_inputs(ns_ms)
        rep_ms = evaluate_integrity(inp_ms, strict=False)
        assert_case(
            "13b. Explicit --manuscript draft without protocol FAIL",
            rep_ms.overall_status == "FAIL"
            and any(e["rule"] == "missing-study-protocol" for e in rep_ms.errors),
            f"errors={rep_ms.errors}",
        )

        # 14. --manuscript in standalone repo without --scripts-dir/--results-dir still runs C1+C2
        (sa_root / "study_protocol.md").write_text(
            '---\ntitle: "P"\nintent: "P"\ntype: "study-protocol"\nstatus: "frozen"\n---\n',
            encoding="utf-8",
        )
        ns_ms_only = argparse.Namespace(
            root=str(sa_root),
            mode="auto",
            standalone=False,
            study=None,
            topic=None,
            scripts_dir=None,
            results_dir=None,
            manuscript=str(draft_ms),
            protocol=None,
        )
        inp_ms_only = resolve_inputs(ns_ms_only)
        rep_ms_only = evaluate_integrity(inp_ms_only, strict=True)
        assert_case(
            "14. Standalone --manuscript without --scripts-dir/--results-dir executes C1+C2+C3",
            rep_ms_only.overall_status == "PASS"
            and rep_ms_only.check1_static_anti_fabrication["status"] == "PASS"
            and rep_ms_only.check2_row_count_conservation["status"] == "PASS"
            and rep_ms_only.check1_static_anti_fabrication["files_scanned"] >= 2
            and rep_ms_only.check3_manuscript_parity_and_hygiene["referenced_json_count"] >= 1,
            f"c1={rep_ms_only.check1_static_anti_fabrication}, "
            f"c2={rep_ms_only.check2_row_count_conservation}, "
            f"c3={rep_ms_only.check3_manuscript_parity_and_hygiene}",
        )

        # 15. Check 1: dynamic fcdg leakage (f-string / '+' concat), unseeded Random(time.time()),
        #     np.random.default_rng(seed) vs np.random.rand(), monetary float, unlogged except
        adv_sa = root / "adv_standalone"
        (adv_sa / "src" / "fcdg").mkdir(parents=True)
        (adv_sa / "scripts").mkdir(parents=True)
        (adv_sa / "src" / "fcdg" / "new_custom_detector.py").write_text(
            "def f(base):\n"
            "    p1 = f'ground_truth_{\"labels\"}.jsonl'\n"
            "    p2 = 'ground_truth_' + 'labels.jsonl'\n"
            "    return p1, p2\n",
            encoding="utf-8",
        )
        (adv_sa / "scripts" / "checks.py").write_text(
            "import logging\n"
            "import random\n"
            "import time\n"
            "from decimal import Decimal, ROUND_HALF_UP\n"
            "import numpy as np\n"
            "def ok_sim(seed: int) -> None:\n"
            "    r1 = random.Random(seed + 1)\n"
            "    r2 = np.random.default_rng(seed)\n"
            "    try:\n"
            "        _ = r1.random(), r2.random()\n"
            "    except Exception as exc:\n"
            "        logging.warning('ok: %s', exc)\n"
            "def bad_sim() -> None:\n"
            "    dyn = time.time()\n"
            "    _ = random.Random(time.time())\n"
            "    _ = random.Random(dyn)\n"
            "    _ = np.random.default_rng()\n"
            "    _ = np.random.rand()\n"
            "    amount_usd = 12.50\n"
            "    _ = Decimal(1.25)\n"
            "    _ = Decimal(float(amount_usd)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)\n"
            "    dropped = 0\n"
            "    try:\n"
            "        int('bad')\n"
            "    except Exception:\n"
            "        dropped += 1\n",
            encoding="utf-8",
        )
        ns_adv = argparse.Namespace(
            root=str(adv_sa),
            mode="simulation",
            standalone=True,
            study=None,
            topic=None,
            scripts_dir=None,
            results_dir=None,
            manuscript=None,
            protocol=None,
        )
        rep_adv = evaluate_integrity(resolve_inputs(ns_adv), strict=False)
        adv_rules = {e["rule"] for e in rep_adv.errors}
        leak_hits = [
            e for e in rep_adv.errors if e["rule"] == "ground-truth-label-leakage"
        ]
        assert_case(
            "15. Check 1 catches dynamic fcdg concat/f-string leakage, unseeded RNG, "
            "monetary float, and unlogged except counter",
            rep_adv.overall_status == "FAIL"
            and len(leak_hits) == 2
            and {
                "ground-truth-label-leakage",
                "unseeded-random-class",
                "unseeded-numpy-random",
                "banned-numpy-random",
                "monetary-float-precision",
                "unlogged-broad-except",
            }
            <= adv_rules,
            f"rules={adv_rules}, errors={rep_adv.errors}",
        )

        # 16. Check 1 allows explicit np.random.default_rng(seed) in simulation mode
        np_ok_root = root / "np_ok"
        (np_ok_root / "src" / "fcdg").mkdir(parents=True)
        (np_ok_root / "scripts").mkdir(parents=True)
        (np_ok_root / "scripts" / "sim.py").write_text(
            "import numpy as np\n"
            "def draw(seed: int) -> float:\n"
            "    rng = np.random.default_rng(seed)\n"
            "    return float(rng.random())\n",
            encoding="utf-8",
        )
        ns_np_ok = argparse.Namespace(
            root=str(np_ok_root),
            mode="simulation",
            standalone=True,
            study=None,
            topic=None,
            scripts_dir=None,
            results_dir=None,
            manuscript=None,
            protocol=None,
        )
        rep_np_ok = evaluate_integrity(resolve_inputs(ns_np_ok), strict=False)
        assert_case(
            "16. Simulation mode allows explicit seeded np.random.default_rng(seed)",
            rep_np_ok.check1_static_anti_fabrication["status"] == "PASS",
            f"errors={rep_np_ok.errors}",
        )

        # 17. Check 2 skips artifacts/archive/, deduplicates sweep_summary.json,
        #     and catches density_phase_transition / finops / rollup mismatches
        c2_root = root / "c2_check"
        (c2_root / "src" / "fcdg").mkdir(parents=True)
        (c2_root / "scripts").mkdir(parents=True)
        (c2_root / "artifacts" / "sweeps").mkdir(parents=True)
        (c2_root / "artifacts" / "archive" / "old_snap").mkdir(parents=True)
        (c2_root / "replication" / "results").mkdir(parents=True)
        (c2_root / "scripts" / "ok.py").write_text("x = 1\n", encoding="utf-8")
        # Broken archive snapshot should be ignored
        (c2_root / "artifacts" / "archive" / "old_snap" / "bad.json").write_text(
            '{"cohort": {"n_raw": 10, "n_excluded": 1, "n_final": 999}}',
            encoding="utf-8",
        )
        good_sw = {
            "density_phase_transition": [
                {
                    "regime": "stress_subtle_drift",
                    "num_shipments": 5000,
                    "tp": 1,
                    "fp": 0,
                    "fn": 4,
                },
                {
                    "regime": "stress_subtle_drift",
                    "num_shipments": 10000,
                    "tp": 2,
                    "fp": 0,
                    "fn": 3,
                },
            ],
            "hierarchical_sparse_rollup": [
                {
                    "scenario": "sparse",
                    "num_lanes": 75,
                    "num_shipments": 5000,
                    "detector": "A",
                    "tp": 1,
                    "fp": 0,
                    "fn": 4,
                },
                {
                    "scenario": "sparse",
                    "num_lanes": 75,
                    "num_shipments": 5000,
                    "detector": "B",
                    "tp": 5,
                    "fp": 0,
                    "fn": 0,
                },
            ],
            "finops_cross_domain": {
                "num_reservations_per_regime": 10000,
                "regimes": {
                    "stress_noise": [
                        {
                            "system_name": "S1",
                            "total_claims": 10200,
                            "class_a": {"tp": 10, "fp": 0, "fn": 90},
                        },
                        {
                            "system_name": "S2",
                            "total_claims": 10200,
                            "class_a": {"tp": 90, "fp": 0, "fn": 10},
                        },
                    ]
                },
            },
        }
        sw_bytes = json.dumps(good_sw)
        (c2_root / "artifacts" / "sweeps" / "sweep_summary.json").write_text(
            sw_bytes, encoding="utf-8"
        )
        (c2_root / "replication" / "results" / "sweep_summary.json").write_text(
            sw_bytes, encoding="utf-8"
        )
        ns_c2 = argparse.Namespace(
            root=str(c2_root),
            mode="simulation",
            standalone=True,
            study=None,
            topic=None,
            scripts_dir=None,
            results_dir=None,
            manuscript=None,
            protocol=None,
        )
        rep_c2 = evaluate_integrity(resolve_inputs(ns_c2), strict=False)
        assert_case(
            "17a. Check 2 skips archive/ and deduplicates identical sweep_summary.json",
            rep_c2.check2_row_count_conservation["status"] == "PASS"
            and rep_c2.check2_row_count_conservation["files_scanned"] == 1,
            f"c2={rep_c2.check2_row_count_conservation}, errors={rep_c2.errors}",
        )

        # Now break density_phase_transition tp+fn != k
        bad_sw = json.loads(sw_bytes)
        bad_sw["density_phase_transition"][1]["fn"] = 1  # 2+1=3 != 5
        fin_s2 = bad_sw["finops_cross_domain"]["regimes"]["stress_noise"][1]
        fin_s2["class_a"]["fn"] = 2  # 90+2 != 100
        (c2_root / "artifacts" / "sweeps" / "sweep_summary.json").write_text(
            json.dumps(bad_sw), encoding="utf-8"
        )
        (c2_root / "replication" / "results" / "sweep_summary.json").write_text(
            json.dumps(bad_sw), encoding="utf-8"
        )
        rep_c2_bad = evaluate_integrity(resolve_inputs(ns_c2), strict=False)
        assert_case(
            "17b. Check 2 catches density_phase_transition & finops tp+fn mismatch",
            rep_c2_bad.check2_row_count_conservation["status"] == "FAIL"
            and rep_c2_bad.check2_row_count_conservation["failed_records"] >= 2,
            f"c2={rep_c2_bad.check2_row_count_conservation}",
        )

        # 18. Check 3 tabular parity catches tampered $amount, %, and d-suffixed lead time
        tab_root = root / "tab_parity"
        (tab_root / "src" / "fcdg").mkdir(parents=True)
        (tab_root / "scripts").mkdir(parents=True)
        (tab_root / "artifacts" / "sweeps").mkdir(parents=True)
        (tab_root / "paper").mkdir(parents=True)
        (tab_root / "scripts" / "ok.py").write_text("x = 1\n", encoding="utf-8")
        (tab_root / "study_protocol.md").write_text(
            '---\ntitle: "P"\nintent: "P"\ntype: "study-protocol"\nstatus: "frozen"\n---\n',
            encoding="utf-8",
        )
        tab_sw = {
            "regimes": {
                "stress_noise": {
                    "diagnostics": {
                        "title": "Stress A",
                        "class_a_total": 341,
                        "class_b_total": 248,
                        "class_c_cohorts": ["A:1", "B:2", "C:3"],
                        "class_d1_total": 186,
                        "plane2_z_sensitivity": [
                            {
                                "detector": (
                                    "Anytime-Valid SR e-Detector + e-BH "
                                    "(MoM Facility-EB, FDR=0.05)"
                                ),
                                "tp": 3,
                                "fp": 0,
                                "fn": 0,
                                "precision": 1.0,
                                "recall": 1.0,
                                "f1": 1.0,
                                "mean_lead_days": 85.2,
                            }
                        ],
                    },
                    "manifest": {
                        "record_counts": {"contracts.jsonl": 100, "carrier_claims.jsonl": 286}
                    },
                    "systems": [
                        {
                            "system_name": "Baseline 1 (2-Way AP + 20% Sampling)",
                            "class_a": {
                                "tp": 5,
                                "fp": 0,
                                "fn": 336,
                                "precision": 1.0,
                                "recall": 0.015,
                                "f1": 0.029,
                            },
                            "class_b": {
                                "tp": 52,
                                "fp": 33,
                                "fn": 196,
                                "precision": 0.612,
                                "recall": 0.210,
                                "f1": 0.312,
                            },
                            "class_c_cohort": {
                                "tp": 0,
                                "fp": 0,
                                "fn": 3,
                                "precision": 0.0,
                                "recall": 0.0,
                                "f1": 0.0,
                            },
                            "class_d_combined": {
                                "tp": 0,
                                "fp": 0,
                                "fn": 678,
                                "precision": 0.0,
                                "recall": 0.0,
                                "f1": 0.0,
                            },
                            "class_d1_duplicate": {
                                "tp": 0,
                                "fp": 0,
                                "fn": 186,
                                "precision": 0.0,
                                "recall": 0.0,
                                "f1": 0.0,
                            },
                            "stp_pct": 95.64,
                            "false_positive_exception_rate_pct": 3.95,
                            "gross_month_end_accrual_variance_usd": "146925.35",
                            "gross_accrual_variance_pct_spend": 0.58,
                            "net_reconciled_accrual_variance_usd": "146925.35",
                            "unrecovered_billing_leakage_usd": "540493.01",
                        }
                    ],
                }
            }
        }
        (tab_root / "artifacts" / "sweeps" / "sweep_summary.json").write_text(
            json.dumps(tab_sw), encoding="utf-8"
        )
        ok_ms_path = tab_root / "paper" / "manuscript.md"
        ok_ms_path.write_text(
            '---\ntitle: "Paper"\nintent: "Test"\n'
            'type: "manuscript-draft"\nstatus: "draft"\n---\n\n'
            "### `STRESS_NOISE` — Stress A\n\n"
            "| System | Class A (P/R/F1) | STP % | FP Exc. Rate | "
            "Gross Month-End Accrual Var ($) | Net Reconciled Var ($) | Unrecovered Leakage ($) |\n"
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |\n"
            "| **Baseline 1 (2-Way AP + 20% Sampling)** | 1.000 / 0.015 / **0.029** | `95.64%` "
            "| `3.95%` | `$146,925.35` (`0.58%`) | `$146925.35` | `$540,493.01` |\n\n"
            "| Detector Rule | TP | FP | FN | Precision | Recall | "
            "**F1** | Mean Lead Time (d) |\n"
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |\n"
            "| `Anytime-Valid SR e-Detector + e-BH (MoM Facility-EB, FDR=0.05)` | `3` | `0` | "
            "`0` | `1.000` | `1.000` | **`1.000`** | `85.2d` |\n\n"
            "Per `artifacts/sweeps/sweep_summary.json`, gross variance is `$146,925.35`, "
            "STP is `95.64%`, and lead time is `85.2d`.\n",
            encoding="utf-8",
        )
        ns_tab = argparse.Namespace(
            root=str(tab_root),
            mode="simulation",
            standalone=False,
            study=None,
            topic=None,
            scripts_dir=None,
            results_dir=None,
            manuscript=str(ok_ms_path),
            protocol=None,
        )
        rep_tab_ok = evaluate_integrity(resolve_inputs(ns_tab), strict=True)
        assert_case(
            "18a. Check 3 tabular + $currency/%/d-lead-time parity PASS",
            rep_tab_ok.overall_status == "PASS"
            and rep_tab_ok.check3_manuscript_parity_and_hygiene["referenced_json_count"] == 1
            and rep_tab_ok.check3_manuscript_parity_and_hygiene["parity_error_count"] == 0,
            f"c3={rep_tab_ok.check3_manuscript_parity_and_hygiene}, errors={rep_tab_ok.errors}",
        )

        # Tamper $146,925.35 -> $199,999.00 and 85.2d -> 12.0d
        ok_ms_path.write_text(
            ok_ms_path.read_text(encoding="utf-8")
            .replace("$146,925.35", "$199,999.00")
            .replace("85.2d", "12.0d"),
            encoding="utf-8",
        )
        rep_tab_bad = evaluate_integrity(resolve_inputs(ns_tab), strict=True)
        assert_case(
            "18b. Check 3 catches tampered $currency table figure & d-suffixed lead time",
            rep_tab_bad.overall_status == "FAIL"
            and rep_tab_bad.check3_manuscript_parity_and_hygiene["parity_error_count"] >= 4,
            f"c3={rep_tab_bad.check3_manuscript_parity_and_hygiene}, errors={rep_tab_bad.errors}",
        )

    print(f"\nSelf-Test Summary: {tests_passed} passed, {tests_failed} failed")
    return 0 if tests_failed == 0 else 1


def build_arg_parser() -> argparse.ArgumentParser:
    """Construct CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Automated 3-Check Empirical Integrity Gate."
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "simulation", "observational"],
        default="auto",
        help="Verification mode (default: auto; selects simulation when src/fcdg exists).",
    )
    parser.add_argument(
        "--standalone",
        action="store_true",
        help="Scan standalone root workspace (scripts/, src/fcdg/, artifacts/, paper/).",
    )
    parser.add_argument("--study", help="Study slug under studies or topics directory.")
    parser.add_argument("--topic", help="Topic slug under topics or studies directory.")
    parser.add_argument("--root", help="Optional workspace root override (defaults to repo root).")
    parser.add_argument("--scripts-dir", help="Directory containing empirical Python scripts.")
    parser.add_argument("--results-dir", help="Directory containing exported JSON result ledgers.")
    parser.add_argument("--manuscript", help="Path to canonical manuscript or report .md file.")
    parser.add_argument("--protocol", help="Path to study protocol .md for freeze verification.")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Promote warnings (raw LaTeX bleed, unfrozen/missing protocol, missing attrition) "
        "to blocking errors.",
    )
    parser.add_argument("--json-out", help="Write full structured IntegrityReport JSON here.")
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run built-in integrity checks in a temporary directory and exit 0 iff all pass.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_tests()

    ws_root = Path(args.root).resolve() if args.root else _discover_workspace_root()
    has_any_input = any([
        args.standalone,
        args.study,
        args.topic,
        args.scripts_dir,
        args.results_dir,
        args.manuscript,
        args.protocol,
        (ws_root / "src" / "fcdg").is_dir(),
    ])
    if not has_any_input:
        parser.print_help()
        return 2

    try:
        inputs = resolve_inputs(args)
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    report = evaluate_integrity(inputs, strict=args.strict)
    print_report(report)

    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8")
        print(f"Wrote Integrity Gate report JSON: {out_path}")

    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
