# Replication Verification Report (`replication/VERIFICATION_REPORT.md`)

**Verified At (UTC):** `2026-12-20T14:50:27.271684+00:00`

## 1. Execution & Gate Status

| Verification Step | Outcome |
| :--- | :---: |
| Mode B Provenance Manifest SHA-256 Check | **PASS** |
| Deterministic Test Suite (`pytest -v`) | **PASS** |
| Full Deterministic Sweep Recomputation | **PASS** |
| Finite JSON Check (`sweep_summary.json`) | **PASS** |
| Finite JSON Check (`multiseed_confirmatory.json`) | **PASS** |
| Empirical Integrity Gate (`--standalone --strict`) | **PASS** |

## 2. Canonical Artifact & Manuscript SHA-256 Digests

| Artifact Path | Size (Bytes) | SHA-256 |
| :--- | :---: | :--- |
| `uv.lock` | `112902` | `f1a185311c28f5b68659667c1b1c7b46608346ea3fabfe21798bc7bb1a80e32d` |
| `replication/datasets_manifest.toml` | `3041` | `a7b2c0b456a4dfd0186bdc3e480020d077ae06a9109ca6c3029a5edf58d7e9e8` |
| `replication/results/sweep_summary.json` | `328112` | `9e6e8fb063e97f7a3d72ff330ac0122c0606a169b454df4281d95060e5e9ff3f` |
| `replication/results/validation_report.md` | `69344` | `f905b9db398e573d1b74f5d6971d19183206d8994ceb5fb2f514bd5fcd0c655f` |
| `replication/results/multiseed_confirmatory.json` | `1119329` | `85e41911007d4404767c85ddaf93456e7e094c18acf8ad93cca2815eea8e24b3` |
| `replication/results/confirmatory_report.md` | `19765` | `221be2cfb20148f55c1a1e9bcaea3d61ff376ea39dc00715fea23671cb6cdc39` |
| `artifacts/sweeps/sweep_summary.json` | `328112` | `9e6e8fb063e97f7a3d72ff330ac0122c0606a169b454df4281d95060e5e9ff3f` |
| `artifacts/validation_report.md` | `69344` | `f905b9db398e573d1b74f5d6971d19183206d8994ceb5fb2f514bd5fcd0c655f` |
| `artifacts/sweeps/multiseed_confirmatory.json` | `1119329` | `85e41911007d4404767c85ddaf93456e7e094c18acf8ad93cca2815eea8e24b3` |
| `artifacts/confirmatory_report.md` | `19765` | `221be2cfb20148f55c1a1e9bcaea3d61ff376ea39dc00715fea23671cb6cdc39` |
| `paper/manuscript.md` | `52865` | `59d0cc1c14c44d28d836dee8bd5fa005e1e2114a5890da3a128f5f083789589e` |
| `paper/references.bib` | `19696` | `74c0ceed7d16e539a679c93ad9336944c0161946fe470a300c486667d7162a53` |

## 3. Pinned Open-Data Anchor SHA-256 Digests

| Anchor ID | File | Size (Bytes) | SHA-256 |
| :--- | :--- | :---: | :--- |
| `atri_dot_49cfr_benchmarks` | `data/raw/empirical_detention_and_regulatory_benchmarks.json` | `2555` | `b5ca0259fd81ee166803430ddd33e62e8176d0e1b52a5e1fc146072c1abfb8a5` |
| `bts_faf5_metadata` | `data/raw/FAF5_metadata.xlsx` | `28768` | `f48e2cc5be9e305a5c4dabe1de6f15632d85744e1c318e172c8989bfd601c119` |
| `bts_faf5_od` | `data/raw/bts_faf5_domestic_truck_od.csv` | `291911` | `e704bbc32af43ea345fa56d9a017621944a72ec470803d17491e8464a40b7241` |
| `eia_weekly_diesel` | `data/raw/eia_psw18vwall.xls` | `767488` | `ff2fd9a59e0e2f6d983f858c7591a2bff28bfc299d9fce02f000b44901cf9e2a` |
| `fmcsa_census` | `data/raw/fmcsa_census_active_truckload.csv` | `373144` | `62a59ade1b5d8ab1393c04a059392a6f72bcc3af47cc8086122f3bcb43636794` |
| `cluster_workload_queues_reference` | `data/finops/cluster_workload_queues.csv` | `5484` | `869dee79e049d95ea2cc36a06f1673a265116d8aa1759634aaafea90a034d7de` |
| `eia_wholesale_electricity_2025` | `data/finops/eia_ice_electric_2025final.xlsx` | `92432` | `5890d90e227ddff14e2beadf231a7a5792c6328f697466f4e2383982a600780b` |
| `finops_focus_and_lbnl_benchmarks` | `data/finops/finops_focus_and_lbnl_benchmarks.json` | `2502` | `ba956fb5046c46690410748508db59d511ed46fc51317671c733326e4a3d9f89` |
| `gpu_providers_reference` | `data/finops/gpu_providers.csv` | `3967` | `9a74da071b66532480aa2a3c2b330d799542acbdd07f3a156cb7d395793d76c9` |
