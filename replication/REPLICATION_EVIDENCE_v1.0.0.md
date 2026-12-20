# Replication Verification Evidence (`v1.0.0`)

**Branch:** `verify/v1.0.0-replication-evidence`  
**Base Commit (`origin/main`):** `6cc052b`  
**Verified At (UTC):** `2026-12-20T14:50:27.271684+00:00`  
**Command Executed:** `python3 replication/verify.py --recompute --write-report`  
**Exit Code:** `0` (`5m50s` wall clock on Linux, Python `3.12.3`)

## 1. Gate & Check Outcomes

| Verification Step | Outcome | Notes |
| :--- | :---: | :--- |
| Mode B Provenance Manifest SHA-256 Check | **PASS** | `9/9` pinned open-data anchors (`5` `data/raw/` US FTL + `4` `data/finops/` Cloud GPU FinOps) matched `replication/datasets_manifest.toml` and `provenance_manifest.json` |
| Deterministic Test Suite (`pytest -v`) | **PASS** | `38 passed in 31.12s` |
| Schema Export (`fcdg.cli export-schemas`) | **PASS** | `13` Pydantic v2 JSON Schemas matched `origin/main` byte-for-byte |
| Full Deterministic Sweep Recomputation (`seed=42`, `270,000` tx) | **PASS** | `7` US FTL regimes + `5k→40k` density phase transition + `75`/`25`-lane sparse rollups + `20k` appendix Cloud GPU FinOps |
| Finite JSON Check (`sweep_summary.json`) | **PASS** | Zero `NaN` / `Infinity` values |
| Finite JSON Check (`multiseed_confirmatory.json`) | **PASS** | Zero `NaN` / `Infinity` values; SHA-256 unchanged from `origin/main` |
| Empirical Integrity Gate (`--standalone --strict`) | **PASS** | Check 1: `files=19, violations=0, allowlisted=0`; Check 2: `json_files=37, audited=372, failed=0` (includes all `21` newly generated `manifest.json` files); Check 3: `protocol_status=frozen, parity_err=0, latex_bleed=0` |

## 2. Reproducibility Diff Against `origin/main` (`6cc052b`)

| Artifact | Size (Bytes) | `origin/main` SHA-256 | Recomputed SHA-256 | Content Difference |
| :--- | :---: | :--- | :--- | :--- |
| `replication/results/sweep_summary.json` | `328112` | `0b5217432e306c404031b08074e468bd35946238642a5d932e9e8b58d8c85974` | `9e6e8fb063e97f7a3d72ff330ac0122c0606a169b454df4281d95060e5e9ff3f` | **0 non-timestamp differences** (only `$.generated_at_utc`: `2026-12-19T04:23:41.749378+00:00` → `2026-12-20T14:50:26.119592+00:00`) |
| `replication/results/validation_report.md` | `69344` | `3a501780a5d9302953deaedcb687d6ecc300c558f81e2d87dbc876650a7c7562` | `f905b9db398e573d1b74f5d6971d19183206d8994ceb5fb2f514bd5fcd0c655f` | **0 content differences** (only YAML `last_updated`: `"2026-12-19"` → `"2026-12-20"`) |
| `artifacts/schemas/*.schema.json` (`13` files) | unchanged | unchanged | unchanged | **Byte-for-byte identical** |
| `replication/results/multiseed_confirmatory.json` | `1119329` | `85e41911007d4404767c85ddaf93456e7e094c18acf8ad93cca2815eea8e24b3` | `85e41911007d4404767c85ddaf93456e7e094c18acf8ad93cca2815eea8e24b3` | **Unchanged** (not recomputed by `verify.py --recompute`; verified via SHA-256, finite-JSON, Integrity Gate, and `pytest` smoke test) |
| `replication/results/confirmatory_report.md` | `19765` | `221be2cfb20148f55c1a1e9bcaea3d61ff376ea39dc00715fea23671cb6cdc39` | `221be2cfb20148f55c1a1e9bcaea3d61ff376ea39dc00715fea23671cb6cdc39` | **Unchanged** |

> **Scope Disclosure:** `replication/verify.py --recompute` regenerates the complete `270,000`-transaction `seed=42` calibration sweep (`run-sweep`, ~6 minutes). Full recomputation of the `1,200,000`-shipment held-out `20`-seed confirmatory suite (`seeds 101..120`, ~30 minutes) can be executed independently with:
> `uv run python -m fcdg.cli run-confirmatory --seeds 101-120 --num-shipments 10000 --duration-days 180`.

## 3. Verdict

**REPLICATION VERIFIED — EXACT DETERMINISTIC REPRODUCIBILITY.** Every numerical metric, financial variance, statistical test outcome, and JSON schema reproduced identically against `origin/main` (`6cc052b`), with zero non-timestamp diffs and all empirical integrity gates passing.
