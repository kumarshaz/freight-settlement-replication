#!/usr/bin/env python3
"""Generate 300-DPI Okabe-Ito publication figures and compile the SSRN Working Paper PDF.

Dynamically loads canonical empirical ledgers (`sweep_summary.json` and
`multiseed_confirmatory.json` from `artifacts/sweeps/` or `replication/results/`)
to render four publication-grade PNG figures in `paper/figures/`, then compiles
`paper/manuscript.md` + `paper/references.bib` into a Classic Academic STIX-serif
SSRN Working Paper PDF via headless Chromium.

Usage:
  uv run --with matplotlib --with numpy python scripts/build_figures_and_pdf.py --figures-only
  uv run --with matplotlib --with numpy python scripts/build_figures_and_pdf.py --compile-pdf
  uv run --with matplotlib --with numpy python scripts/build_figures_and_pdf.py \
      --zenodo-doi 10.5281/zenodo.XXXXXXX --ssrn-id YYYYYYY
"""

# ruff: noqa: E501, RUF001
from __future__ import annotations

import argparse
import base64
import glob
import html
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np

mpl.use("Agg")

OKABE_ITO: dict[str, str] = {
    "orange": "#E69F00",
    "sky": "#56B4E9",
    "green": "#009E73",
    "yellow": "#F0E442",
    "blue": "#0072B2",
    "vermilion": "#D55E00",
    "purple": "#CC79A7",
    "slate": "#4B5563",
    "black": "#111827",
}

DEFAULT_PDF_NAME = "Bi_Temporal_Shadow_Settlement_SSRN_Working_Paper.pdf"

FIGURE_FILENAMES: tuple[str, ...] = (
    "fig1_plane1_settlement_and_subledger.png",
    "fig2_plane2_fwer_and_spc_comparison.png",
    "fig3_kl_phase_transition_and_sparse_rollup.png",
    "fig4_misspecification_pareto_and_if_calibration.png",
)


def _setup_pub_rc() -> None:
    plt.rcParams.update(
        {
            "figure.facecolor": "#FFFFFF",
            "axes.facecolor": "#FFFFFF",
            "axes.edgecolor": "#374151",
            "axes.linewidth": 0.85,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.color": "#E5E7EB",
            "grid.linewidth": 0.6,
            "grid.linestyle": "--",
            "font.family": "STIXGeneral",
            "mathtext.fontset": "stix",
            "font.size": 9.0,
            "axes.titlesize": 10.0,
            "axes.titleweight": "bold",
            "axes.labelsize": 9.0,
            "xtick.labelsize": 8.0,
            "ytick.labelsize": 8.0,
            "legend.fontsize": 7.7,
            "legend.frameon": True,
            "legend.facecolor": "#FFFFFF",
            "legend.edgecolor": "#D1D5DB",
            "savefig.dpi": 300,
        }
    )


def _resolve_results_paths(repo_root: Path, results_override: str) -> tuple[Path, Path]:
    if results_override:
        base = Path(results_override)
        return base / "sweep_summary.json", base / "multiseed_confirmatory.json"
    candidates = [
        repo_root / "artifacts" / "sweeps",
        repo_root / "replication" / "results",
    ]
    for cand in candidates:
        sw = cand / "sweep_summary.json"
        cf = cand / "multiseed_confirmatory.json"
        if sw.is_file() and cf.is_file():
            return sw, cf
    msg = "Could not locate sweep_summary.json and multiseed_confirmatory.json."
    raise FileNotFoundError(msg)


def _find_system(regime_data: dict[str, Any], prefix: str) -> dict[str, Any]:
    for row in regime_data["systems"]:
        if str(row["system_name"]).startswith(prefix):
            return dict(row)
    raise KeyError(f"System prefix not found: {prefix}")


def build_figure_1(out_path: Path, sweep: dict[str, Any]) -> None:
    """Plane 1 leakage, AP voucher variance, and STRESS_NOISE pre/post-OCR Pareto."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 4.15))

    sn = sweep["regimes"]["stress_noise"]
    sb = sweep["regimes"]["stress_boundary_continuous"]

    systems = [
        ("Baseline 2b", "B2b\n(Header)"),
        ("Baseline 2c", "B2c\n(Line TMS)"),
        ("Baseline 3", "B3\n(Isol. Forest)"),
        ("Proposed SUT v2", "SUT v2\n(Proposed)"),
    ]
    x = np.arange(len(systems))
    w = 0.20

    sn_leak = [float(_find_system(sn, p)["unrecovered_billing_leakage_usd"]) for p, _ in systems]
    sb_leak = [float(_find_system(sb, p)["unrecovered_billing_leakage_usd"]) for p, _ in systems]
    sn_apv = [float(_find_system(sn, p)["ap_voucher_variance_usd"]) for p, _ in systems]
    sb_apv = [float(_find_system(sb, p)["ap_voucher_variance_usd"]) for p, _ in systems]

    ax1.bar(
        x - 1.5 * w, sn_leak, w, label="STRESS_NOISE Leakage", color=OKABE_ITO["sky"], zorder=3
    )
    ax1.bar(
        x - 0.5 * w, sb_leak, w, label="BOUNDARY Leakage", color=OKABE_ITO["blue"], zorder=3
    )
    ax1.bar(
        x + 0.5 * w, sn_apv, w, label="STRESS_NOISE AP Var", color=OKABE_ITO["orange"], zorder=3
    )
    ax1.bar(
        x + 1.5 * w, sb_apv, w, label="BOUNDARY AP Var", color=OKABE_ITO["vermilion"], zorder=3
    )
    ax1.set_yscale("log")
    ax1.set_ylim(10, 5.5e6)
    ax1.set_xticks(x)
    ax1.set_xticklabels([lbl for _, lbl in systems])
    ax1.set_ylabel("USD (log scale, 10,000 loads)")
    ax1.set_title("A. Leakage vs. AP Voucher Variance")
    ax1.legend(loc="upper right", ncol=1, fontsize=7.0)

    # Annotate flagship contrast on BOUNDARY leakage dynamically from JSON
    ax1.text(
        1 - 0.5 * w,
        sb_leak[1] * 1.25,
        f"${sb_leak[1] / 1000.0:.0f}k",
        ha="center",
        va="bottom",
        fontsize=6.8,
        fontweight="bold",
        color=OKABE_ITO["blue"],
    )
    ax1.text(
        3 - 0.5 * w,
        sb_leak[3] * 1.25,
        f"${sb_leak[3]:,.0f}",
        ha="center",
        va="bottom",
        fontsize=6.8,
        fontweight="bold",
        color=OKABE_ITO["blue"],
    )

    # Panel B: STRESS_NOISE FPR vs Net / Post-OCR variance
    pts = [
        ("B2b (Header)", _find_system(sn, "Baseline 2b"), "net", OKABE_ITO["slate"], "s"),
        ("B2c (Line TMS)", _find_system(sn, "Baseline 2c"), "net", OKABE_ITO["orange"], "^"),
        ("SUT v1 (Strict)", _find_system(sn, "Proposed SUT ("), "net", OKABE_ITO["purple"], "D"),
        ("SUT v2 (Pre-OCR)", _find_system(sn, "Proposed SUT v2"), "net", OKABE_ITO["blue"], "o"),
        ("SUT v2 (Post-OCR)", _find_system(sn, "Proposed SUT v2"), "ocr", OKABE_ITO["green"], "o"),
    ]
    for label, row, mode, color, marker in pts:
        fpr = float(row["false_positive_exception_rate_pct"])
        var_usd = (
            float(row["post_ocr_reconciled_variance_usd"])
            if mode == "ocr"
            else float(row["net_reconciled_accrual_variance_usd"])
        ) / 1000.0
        ax2.scatter(fpr, var_usd, s=85, color=color, marker=marker, zorder=4, edgecolor="#111827")
        dx, dy = (0.14, 1.3)
        if "B2c" in label:
            dx, dy = (-0.55, 3.2)
        elif "B2b" in label:
            dx, dy = (-0.95, 2.6)
        elif "SUT v1" in label:
            dx, dy = (-1.15, -8.5)
        elif "Post-OCR" in label:
            dx, dy = (0.16, 1.1)
        elif "Pre-OCR" in label:
            dx, dy = (0.16, -2.1)
        ax2.annotate(
            f"{label}\n(${var_usd * 1000:,.0f}, {fpr:.2f}%)",
            (fpr, var_usd),
            xytext=(fpr + dx, var_usd + dy),
            fontsize=6.9,
            color="#111827",
        )
    ax2.axvline(1.5, color=OKABE_ITO["green"], linestyle=":", linewidth=1.1, zorder=2)
    ax2.text(1.55, 55.5, "1.5% paper-\nlumper floor", fontsize=6.7, color=OKABE_ITO["green"])
    ax2.set_xlim(0.7, 7.3)
    ax2.set_ylim(-4, 62)
    ax2.set_xlabel("False-Positive Exception Rate (%)")
    ax2.set_ylabel("Reconciled Net Variance ($ Thousands)")
    ax2.set_title("B. STRESS_NOISE FPR vs. Net Variance")

    fig.tight_layout(pad=1.4)
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


def build_figure_2(out_path: Path, conf: dict[str, Any]) -> None:
    """Held-out 20-seed pure-null FWER (Wilson CI) and stress-regime F1 / ADD."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.8, 4.35))

    det_specs = [
        ("e_bonferroni", "SR e-Bonf.\n(α=0.05)"),
        ("cusum_calibrated", "CUSUM\n(Siegmund)"),
        ("ewma_calibrated", "EWMA\n(Cornish-F.)"),
        ("e_bh", "SR e-BH\n(α=0.10)"),
        ("cusum", "CUSUM\n(ln M/α)"),
        ("exact_binomial_bonferroni", "Exact Binom.\n(Bonf.)"),
        ("ewma_chart", "EWMA\n(L=3.0)"),
    ]
    y = np.arange(len(det_specs))
    h = 0.34

    p_hom = conf["scenarios"]["pure_null_homogeneous"]["plane2_ablations"]
    p_het = conf["scenarios"]["pure_null_heterogeneous"]["plane2_ablations"]

    hom_r = [float(p_hom[k]["aggregate"]["empirical_fwer"]["rate"]) for k, _ in det_specs]
    hom_lo = [
        max(0.0, hom_r[i] - float(p_hom[k]["aggregate"]["empirical_fwer"]["ci95_low"]))
        for i, (k, _) in enumerate(det_specs)
    ]
    hom_hi = [
        max(0.0, float(p_hom[k]["aggregate"]["empirical_fwer"]["ci95_high"]) - hom_r[i])
        for i, (k, _) in enumerate(det_specs)
    ]

    het_r = [float(p_het[k]["aggregate"]["empirical_fwer"]["rate"]) for k, _ in det_specs]
    het_lo = [
        max(0.0, het_r[i] - float(p_het[k]["aggregate"]["empirical_fwer"]["ci95_low"]))
        for i, (k, _) in enumerate(det_specs)
    ]
    het_hi = [
        max(0.0, float(p_het[k]["aggregate"]["empirical_fwer"]["ci95_high"]) - het_r[i])
        for i, (k, _) in enumerate(det_specs)
    ]

    ax1.barh(
        y + h / 2,
        hom_r,
        h,
        xerr=[hom_lo, hom_hi],
        capsize=2.5,
        label="Pure Null (Homogeneous)",
        color=OKABE_ITO["blue"],
        ecolor="#1F2937",
        error_kw={"lw": 0.8},
        zorder=3,
    )
    ax1.barh(
        y - h / 2,
        het_r,
        h,
        xerr=[het_lo, het_hi],
        capsize=2.5,
        label="Pure Null (Heterogeneous)",
        color=OKABE_ITO["orange"],
        ecolor="#1F2937",
        error_kw={"lw": 0.8},
        zorder=3,
    )
    ax1.axvline(0.05, color=OKABE_ITO["green"], linestyle="--", linewidth=0.9, label="Nominal 0.05")
    ax1.axvline(0.10, color=OKABE_ITO["vermilion"], linestyle=":", linewidth=1.0, label="Nominal 0.10")
    ax1.set_yticks(y)
    ax1.set_yticklabels([lbl for _, lbl in det_specs], fontsize=7.6)
    ax1.set_xlim(-0.02, 1.08)
    ax1.set_xlabel("Empirical Null FWER (95% Wilson CI, 20 Seeds)")
    ax1.set_title("A. Pure-Null FWER Across 7 Plane 2 Monitors")
    ax1.legend(loc="lower right", fontsize=6.9)

    # Panel B: SUT v2 stress-regime Recall, F1, and Mean ADD annotation
    stresses = [
        ("stress_noise", "STRESS\nNOISE"),
        ("stress_subtle_drift", "SUBTLE\nDRIFT"),
        ("stress_heterogeneous", "HETERO-\nGENEOUS"),
        ("stress_boundary_continuous", "BOUNDARY\nCONT."),
    ]
    sx = np.arange(len(stresses))
    bw = 0.34
    rec_m, rec_lo, rec_hi, f1_m, f1_lo, f1_hi, adds = [], [], [], [], [], [], []
    for sk, _ in stresses:
        agg = conf["scenarios"][sk]["sut_v2"]
        rm = float(agg["recall"]["mean"])
        rec_m.append(rm)
        rec_lo.append(max(0.0, rm - float(agg["recall"]["ci95_low"])))
        rec_hi.append(max(0.0, float(agg["recall"]["ci95_high"]) - rm))
        fm = float(agg["f1"]["mean"])
        f1_m.append(fm)
        f1_lo.append(max(0.0, fm - float(agg["f1"]["ci95_low"])))
        f1_hi.append(max(0.0, float(agg["f1"]["ci95_high"]) - fm))
        adds.append(float(agg["lead_time_days"]["mean"]))

    ax2.bar(
        sx - bw / 2,
        rec_m,
        bw,
        yerr=[rec_lo, rec_hi],
        capsize=3,
        label="Recall (95% Student-t CI)",
        color=OKABE_ITO["sky"],
        ecolor="#1F2937",
        error_kw={"lw": 0.9},
        zorder=3,
    )
    ax2.bar(
        sx + bw / 2,
        f1_m,
        bw,
        yerr=[f1_lo, f1_hi],
        capsize=3,
        label="F1 Score (95% Student-t CI)",
        color=OKABE_ITO["blue"],
        ecolor="#1F2937",
        error_kw={"lw": 0.9},
        zorder=3,
    )
    for i, add_d in enumerate(adds):
        top_y = max(rec_m[i] + rec_hi[i], f1_m[i] + f1_hi[i]) + 0.03
        ax2.text(
            i,
            min(1.06, top_y),
            f"ADD\n{add_d:.1f}d",
            ha="center",
            va="bottom",
            fontsize=7.0,
            color=OKABE_ITO["slate"],
            fontweight="bold",
        )
    ax2.set_xticks(sx)
    ax2.set_xticklabels([lbl for _, lbl in stresses])
    ax2.set_ylim(0.0, 1.18)
    ax2.set_ylabel("Cohort Detection Score (10k Loads/Seed)")
    ax2.set_title("B. SUT v2 Held-Out Stress Recall, F1 & ADD")
    ax2.legend(loc="upper right", fontsize=7.2)

    fig.tight_layout(pad=1.4)
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


def build_figure_3(out_path: Path, sweep: dict[str, Any]) -> None:
    """5k -> 40k cohort-density phase transition vs N_min^KL and sparse rollup."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 4.15))

    rows = sweep["density_phase_transition"]
    subtle = sorted(
        [r for r in rows if r["regime"] == "stress_subtle_drift"],
        key=lambda r: r["num_shipments"],
    )
    hetero = sorted(
        [r for r in rows if r["regime"] == "stress_heterogeneous"],
        key=lambda r: r["num_shipments"],
    )

    sx = [float(r["approx_post_warmup_loads_per_cohort"]) for r in subtle]
    sy = [float(r["recall"]) for r in subtle]
    hx = [float(r["approx_post_warmup_loads_per_cohort"]) for r in hetero]
    hy = [float(r["recall"]) for r in hetero]
    kl_s = int(subtle[0]["kl_theoretical_min_loads"])
    kl_h = int(hetero[0]["kl_theoretical_min_loads"])

    ax1.plot(sx, sy, "-o", color=OKABE_ITO["blue"], lw=2.0, ms=6.5, label="STRESS_SUBTLE_DRIFT")
    ax1.plot(hx, hy, "-s", color=OKABE_ITO["vermilion"], lw=2.0, ms=6.5, label="STRESS_HETEROGENEOUS")
    ax1.axvline(kl_s, color=OKABE_ITO["blue"], linestyle=":", lw=1.2)
    ax1.axvline(kl_h, color=OKABE_ITO["vermilion"], linestyle=":", lw=1.2)
    ax1.text(kl_s + 4, 0.56, f"KL={kl_s}", fontsize=7.0, color=OKABE_ITO["blue"])
    ax1.text(kl_h + 4, 0.06, f"KL={kl_h}", fontsize=7.0, color=OKABE_ITO["vermilion"])
    ax1.annotate(
        f"3.35× KL\n({subtle[2]['mean_lead_days']}d ADD)",
        (sx[2], sy[2]),
        xytext=(sx[2] + 18, 0.80),
        arrowprops={"arrowstyle": "->", "color": OKABE_ITO["blue"], "lw": 0.9},
        fontsize=6.9,
        color=OKABE_ITO["blue"],
    )
    ax1.annotate(
        f"4.39× KL\n({hetero[3]['mean_lead_days']}d ADD)",
        (hx[3], hy[3]),
        xytext=(hx[3] - 62, 0.56),
        arrowprops={"arrowstyle": "->", "color": OKABE_ITO["vermilion"], "lw": 0.9},
        fontsize=6.9,
        color=OKABE_ITO["vermilion"],
    )
    ax1.set_xlabel("Post-Warmup Shipments per Cohort (5k → 40k Total)")
    ax1.set_ylabel("Class C Cohort Recall")
    ax1.set_ylim(-0.04, 1.12)
    ax1.set_title("A. Cohort-Density Phase Transition vs. Wald/KL Floor")
    ax1.legend(loc="lower right", fontsize=7.2)

    # Panel B: Sparse-lane hierarchical rollup F1
    rrows = sweep["hierarchical_sparse_rollup"]
    groups = [
        ("sparse_vendor_creep_75lanes", 5000, "75-Lane\n5k Loads"),
        ("sparse_vendor_creep_75lanes", 10000, "75-Lane\n10k Loads"),
        ("single_lane_localized_25lanes", 5000, "25-Lane Loc.\n5k Loads"),
        ("single_lane_localized_25lanes", 10000, "25-Lane Loc.\n10k Loads"),
    ]
    det_prefixes = [
        ("Flat Fine-Grain", "Flat Carrier×Fac", OKABE_ITO["slate"]),
        ("Naive Global-p0", "Naive Global-p0", OKABE_ITO["orange"]),
        ("Hierarchical Vendor", "Hier. MoM-EB Rollup", OKABE_ITO["green"]),
    ]
    gx = np.arange(len(groups))
    bw = 0.25
    for j, (dp, dlbl, dcol) in enumerate(det_prefixes):
        vals: list[float] = []
        for scen, n_sh, _ in groups:
            hit = next(
                r
                for r in rrows
                if r["scenario"] == scen
                and int(r["num_shipments"]) == n_sh
                and str(r["detector"]).startswith(dp)
            )
            vals.append(float(hit["f1"]))
        bars = ax2.bar(gx + (j - 1) * bw, vals, bw, label=dlbl, color=dcol, zorder=3)
        for rect, v in zip(bars, vals, strict=True):
            ax2.text(
                rect.get_x() + rect.get_width() / 2,
                v + 0.02,
                f"{v:.2f}",
                ha="center",
                va="bottom",
                fontsize=6.5,
            )
    ax2.set_xticks(gx)
    ax2.set_xticklabels([g[2] for g in groups], fontsize=7.6)
    ax2.set_ylim(0.0, 1.12)
    ax2.set_ylabel("Class C Cohort F1 Score")
    ax2.set_title("B. Sparse-Lane Vendor Rollup vs. Localization Boundary")
    ax2.legend(loc="upper right", fontsize=7.0)

    fig.tight_layout(pad=1.4)
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


def build_figure_4(out_path: Path, conf: dict[str, Any]) -> None:
    """5-seed clock-skew / yard-buffer Pareto curves and Baseline 3 FPR matching."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 4.15))

    ms = conf["misspecification_sensitivity"]
    sk_rows = ms["clock_skew_misspecification"]
    sk_x = [int(r["telemetry_clock_skew_max_min"]) for r in sk_rows]
    sk_fpr = [float(r["summary"]["fpr_pct"]["mean"]) for r in sk_rows]
    sk_bf1 = [float(r["summary"]["class_b_f1"]["mean"]) for r in sk_rows]

    yb_rows = ms["yard_buffer_pareto"]
    yb_x = [int(r["geofence_yard_buffer_min"]) for r in yb_rows]
    yb_fpr = [float(r["summary"]["fpr_pct"]["mean"]) for r in yb_rows]

    l1 = ax1.plot(
        sk_x, sk_fpr, "-o", color=OKABE_ITO["vermilion"], lw=2.0, ms=6, label="FPR % (Clock Skew)"
    )
    l2 = ax1.plot(
        yb_x,
        yb_fpr,
        "--s",
        color=OKABE_ITO["blue"],
        lw=1.8,
        ms=5.5,
        label="FPR % (Yard Buffer, ±12m)",
    )
    ax1.set_xlabel("Parameter Value (minutes: Skew ±m or Yard Buffer m)")
    ax1.set_ylabel("False-Positive Exception Rate (%)")
    ax1.set_ylim(0.8, 5.1)
    ax1_r = ax1.twinx()
    ax1_r.spines["top"].set_visible(False)
    l3 = ax1_r.plot(
        sk_x,
        sk_bf1,
        ":^",
        color=OKABE_ITO["green"],
        lw=1.8,
        ms=6,
        label="Class B F1 (Clock Skew)",
    )
    ax1_r.set_ylabel("Class B F1 Score", color=OKABE_ITO["green"])
    ax1_r.set_ylim(0.55, 0.85)
    lines = l1 + l2 + l3
    ax1.legend(lines, [ln.get_label() for ln in lines], loc="upper left", fontsize=6.9)
    ax1.set_title("A. Misspecification & Yard-Buffer Pareto (5 Seeds)")

    # Panel B: Baseline 3 fixed vs FPR-matched vs SUT v2
    b3_rows = ms["baseline3_comparators"]

    def _b3(regime: str, comp: str) -> dict[str, Any]:
        return next(
            r for r in b3_rows if r["regime"] == regime and r["comparator"] == comp
        )["summary"]

    sn_fix = _b3("stress_noise", "b3_threshold_0.60")
    sn_mat = _b3("stress_noise", "b3_target_fpr_0.015")
    lo_fix = _b3("low", "b3_threshold_0.60")
    lo_mat = _b3("low", "b3_target_fpr_0.015")

    labels = ["NOISE\nB3 (0.60)", "NOISE\nB3 (1.5% FPR)", "LOW\nB3 (0.60)", "LOW\nB3 (1.5% FPR)"]
    bf1_vals = [
        float(sn_fix["class_b_f1"]["mean"]),
        float(sn_mat["class_b_f1"]["mean"]),
        float(lo_fix["class_b_f1"]["mean"]),
        float(lo_mat["class_b_f1"]["mean"]),
    ]
    leaks = [
        float(sn_fix["unrecovered_leakage_usd"]["mean"]) / 1000.0,
        float(sn_mat["unrecovered_leakage_usd"]["mean"]) / 1000.0,
        float(lo_fix["unrecovered_leakage_usd"]["mean"]) / 1000.0,
        float(lo_mat["unrecovered_leakage_usd"]["mean"]) / 1000.0,
    ]
    bx = np.arange(len(labels))
    bars = ax2.bar(
        bx,
        bf1_vals,
        0.52,
        color=[OKABE_ITO["orange"], OKABE_ITO["vermilion"], OKABE_ITO["sky"], OKABE_ITO["blue"]],
        zorder=3,
    )
    for rect, fv, lk in zip(bars, bf1_vals, leaks, strict=True):
        ax2.text(
            rect.get_x() + rect.get_width() / 2,
            fv + 0.025,
            f"F1={fv:.3f}\n(${lk:.0f}k leak)",
            ha="center",
            va="bottom",
            fontsize=6.7,
        )
    sut_yb32 = next(r for r in ms["yard_buffer_pareto"] if int(r["geofence_yard_buffer_min"]) == 32)
    sut_b_f1 = float(sut_yb32["summary"]["class_b_f1"]["mean"])
    ax2.axhline(
        sut_b_f1,
        color=OKABE_ITO["green"],
        linestyle="--",
        lw=1.2,
        label=f"SUT v2 NOISE B F1 ({sut_b_f1:.3f})",
    )
    ax2.set_xticks(bx)
    ax2.set_xticklabels(labels, fontsize=7.5)
    ax2.set_ylim(0.0, 1.00)
    ax2.set_ylabel("Class B F1 Score (5-Seed Mean)")
    ax2.set_title("B. Isolation Forest FPR Matching Collapse")
    ax2.legend(loc="upper right", fontsize=7.0)

    fig.tight_layout(pad=1.4)
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)


# =============================================================================
# BibTeX Parser & Formatter
# =============================================================================


def _clean_latex_text(raw: str) -> str:
    txt = raw.strip()
    # Replace longest patterns first so --- does not turn into en-dash + hyphen
    replacements: list[tuple[str, str]] = [
        (r"---", "—"),
        (r"--", "–"),
        (r"``", "“"),
        (r"''", "”"),
        (r"\&", "&"),
        (r"\%", "%"),
        (r"\$", "$"),
        (r"\_", "_"),
        (r"\S", "§"),
        (r"\'E", "É"),
        (r"\'{E}", "É"),
        (r"\'e", "é"),
        (r"\'{e}", "é"),
        (r"\'a", "á"),
        (r"\'{a}", "á"),
        (r"\'o", "ó"),
        (r"\'{o}", "ó"),
        (r'\"o', "ö"),
        (r'\"{o}', "ö"),
        (r'\"u', "ü"),
        (r'\"{u}', "ü"),
        (r"\v c", "č"),
        (r"\v{c}", "č"),
        (r"\v r", "ř"),
        (r"\v{r}", "ř"),
        (r"\~{n}", "ñ"),
        (r"~", " "),
    ]
    for k, v in replacements:
        txt = txt.replace(k, v)
    txt = re.sub(r"[{}]", "", txt)
    return re.sub(r"\s+", " ", txt).strip()


def _parse_bibtex(bib_path: Path) -> dict[str, dict[str, str]]:
    text = bib_path.read_text(encoding="utf-8")
    entries: dict[str, dict[str, str]] = {}
    i = 0
    n = len(text)
    while i < n:
        at = text.find("@", i)
        if at == -1:
            break
        m = re.match(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", text[at:])
        if not m:
            i = at + 1
            continue
        etype, key = m.group(1).lower(), m.group(2).strip()
        pos = at + m.end()
        depth = 1
        while pos < n and depth > 0:
            if text[pos] == "{":
                depth += 1
            elif text[pos] == "}":
                depth -= 1
            pos += 1
        body = text[at + m.end() : pos - 1]
        fields: dict[str, str] = {"_type": etype, "_key": key}
        fp = 0
        bn = len(body)
        while fp < bn:
            fm = re.match(r"\s*([a-zA-Z_][a-zA-Z0-9_-]*)\s*=\s*", body[fp:])
            if not fm:
                fp += 1
                continue
            fname = fm.group(1).lower()
            fp += fm.end()
            if fp >= bn:
                break
            if body[fp] == "{":
                d = 1
                start = fp + 1
                fp += 1
                while fp < bn and d > 0:
                    if body[fp] == "{":
                        d += 1
                    elif body[fp] == "}":
                        d -= 1
                    fp += 1
                fval = body[start : fp - 1]
            elif body[fp] == '"':
                start = fp + 1
                fp += 1
                while fp < bn and not (body[fp] == '"' and body[fp - 1] != "\\"):
                    fp += 1
                fval = body[start:fp]
                fp += 1
            else:
                start = fp
                while fp < bn and body[fp] not in ",\n":
                    fp += 1
                fval = body[start:fp].strip()
            fields[fname] = _clean_latex_text(fval)
        author_raw = fields.get("author", "Unknown")
        first_author = author_raw.split(" and ")[0].strip()
        if "," in first_author:
            surname = first_author.split(",", 1)[0].strip()
        else:
            surname = first_author.split()[-1].strip() if first_author else key
        fields["_surname"] = surname
        fields["_sort_key"] = f"{surname.lower()}|{fields.get('year', '9999')}|{key.lower()}"
        entries[key] = fields
        i = pos
    return entries


_INSTITUTION_SHORT: dict[str, str] = {
    "atri2024detention": "ATRI",
    "eia2025diesel": "EIA",
    "eia2025wholesale": "EIA",
    "bts2024faf5": "BTS & ORNL",
    "dotoig2018detention": "DOT OIG",
    "fmcsa2024pocket": "FMCSA",
    "finops2024focus": "FinOps Foundation",
    "ecfr49cfr377_378": "49 CFR Parts 377–378",
    "usc49_13710_14101": "49 U.S.C.",
}


def _format_authors_short(author_raw: str, key: str = "") -> str:
    if key in _INSTITUTION_SHORT:
        return _INSTITUTION_SHORT[key]
    parts = [p.strip() for p in author_raw.split(" and ") if p.strip()]
    if not parts:
        return "Anon."

    def _last(p: str) -> str:
        return p.split(",", 1)[0].strip() if "," in p else p.split()[-1].strip()

    if len(parts) == 1:
        return _last(parts[0])
    if len(parts) == 2:
        return f"{_last(parts[0])} & {_last(parts[1])}"
    return f"{_last(parts[0])} et al."


def _format_ref_html(entry: dict[str, str]) -> str:
    key = entry["_key"]
    author = html.escape(entry.get("author", ""))
    year = html.escape(entry.get("year", "n.d."))
    title = html.escape(entry.get("title", ""))
    venue = entry.get("journal") or entry.get("booktitle") or entry.get("institution") or ""
    if not venue:
        venue = entry.get("publisher") or entry.get("howpublished") or ""
    venue_html = f"<em>{html.escape(venue)}</em>" if venue else ""
    extra_parts: list[str] = []
    if entry.get("volume"):
        v = html.escape(entry["volume"])
        if entry.get("number"):
            v += f"({html.escape(entry['number'])})"
        extra_parts.append(v)
    if entry.get("pages"):
        extra_parts.append(html.escape(entry["pages"]))
    tail = f", {', '.join(extra_parts)}" if extra_parts else ""
    link_html = ""
    if entry.get("doi"):
        doi = entry["doi"]
        link_html = f' <a href="https://doi.org/{html.escape(doi, quote=True)}">doi:{html.escape(doi)}</a>'
    elif entry.get("eprint"):
        ep = entry["eprint"]
        link_html = (
            f' <a href="https://arxiv.org/abs/{html.escape(ep, quote=True)}">'
            f"arXiv:{html.escape(ep)}</a>"
        )
    elif entry.get("url"):
        u = entry["url"]
        link_html = f' <a href="{html.escape(u, quote=True)}">{html.escape(u)}</a>'
    sep = f" {venue_html}{tail}." if venue_html else ""
    return (
        f'<p class="ref-entry" id="ref-{html.escape(key, quote=True)}">'
        f"{author} ({year}). {title}.{sep}{link_html}</p>"
    )


# =============================================================================
# Math, Inline Markdown, SVG Architecture Diagram & HTML Compiler
# =============================================================================


def _extract_braced(s: str, pos: int) -> tuple[str, int] | None:
    if pos >= len(s) or s[pos] != "{":
        return None
    depth = 1
    i = pos + 1
    while i < len(s) and depth > 0:
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
        i += 1
    return (s[pos + 1 : i - 1], i) if depth == 0 else None


def _replace_fracs(expr: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(expr):
        if expr.startswith(r"\frac", i):
            p = i + 5
            while p < len(expr) and expr[p].isspace():
                p += 1
            num = _extract_braced(expr, p)
            if num is not None:
                p2 = num[1]
                while p2 < len(expr) and expr[p2].isspace():
                    p2 += 1
                den = _extract_braced(expr, p2)
                if den is not None:
                    out.append(f"({_replace_fracs(num[0])}) / ({_replace_fracs(den[0])})")
                    i = den[1]
                    continue
        out.append(expr[i])
        i += 1
    return "".join(out)


def _latex_math_to_html(expr: str) -> str:
    s = expr.strip()
    # Preserve literal escaped braces \{ \} as sentinels before stripping TeX grouping braces
    s = s.replace(r"\{", "\x01LBRACE\x01").replace(r"\}", "\x01RBRACE\x01")
    s = re.sub(r"\\(?:,|;|!|quad|qquad)", " ", s)
    s = re.sub(r"\\(?:left|right)", "", s)
    s = s.replace(r"\lceil", "⌈").replace(r"\rceil", "⌉")
    s = s.replace(r"\Big(", "(").replace(r"\Big)", ")")
    s = s.replace(r"\big(", "(").replace(r"\big)", ")")
    # Strip \text{...} / \texttt{...} first so nested \frac braces simplify cleanly
    for _ in range(3):
        s = re.sub(r"\\text(?:tt)?\{([^{}]*)\}", r"\1", s)
    s = _replace_fracs(s)
    s = s.replace(r"\hat{\tau}", "τ̂").replace(r"\bar{v}", "v̄").replace(r"\tilde{v}", "ṽ")
    s = s.replace(r"\tilde{p}", "p̃")
    s = re.sub(r"\\sqrt\{([^{}]*)\}", r"√(\1)", s)
    toks = {
        r"\alpha": "α",
        r"\epsilon": "ε",
        r"\tau": "τ",
        r"\Delta": "Δ",
        r"\Lambda": "Λ",
        r"\sum": "∑",
        r"\infty": "∞",
        r"\cdot": "·",
        r"\times": "×",
        r"\approx": "≈",
        r"\ge": "≥",
        r"\le": "≤",
        r"\max": "max",
        r"\min": "min",
        r"\ln": "ln",
        r"\to": "→",
        r"\cup": "∪",
        r"\in": "∈",
    }
    for k, v in toks.items():
        s = s.replace(k, v)
    s = html.escape(s)
    s = re.sub(r"_\{([^{}]+)\}", r"<sub>\1</sub>", s)
    s = re.sub(r"\^\{([^{}]+)\}", r"<sup>\1</sup>", s)
    s = re.sub(r"_([A-Za-z0-9])", r"<sub>\1</sub>", s)
    s = re.sub(r"\^([A-Za-z0-9])", r"<sup>\1</sup>", s)
    s = s.replace("{", "").replace("}", "")
    s = s.replace("\x01LBRACE\x01", "{").replace("\x01RBRACE\x01", "}")
    return f'<span class="math-inline">{s}</span>'


def _inline_md_to_html(text: str, bib: dict[str, dict[str, str]]) -> str:
    # Protect inline code first
    code_slots: list[str] = []

    def _save_code(m: re.Match[str]) -> str:
        idx = len(code_slots)
        code_slots.append(f'<code class="id-code">{html.escape(m.group(1))}</code>')
        return f"\x00CODE{idx}\x00"

    s = re.sub(r"`([^`]+)`", _save_code, text)

    # Protect inline LaTeX math ($...$) ONLY when NOT currency (currency starts with digit/space/-)
    math_slots: list[str] = []

    def _save_math(m: re.Match[str]) -> str:
        inner = m.group(1)
        is_latex = any(ch in inner for ch in ("\\", "^", "_", "{", "}"))
        if not inner.strip() or (not is_latex and re.match(r"^\d", inner.strip())):
            return m.group(0)
        idx = len(math_slots)
        math_slots.append(_latex_math_to_html(inner))
        return f"\x00MATH{idx}\x00"

    s = re.sub(r"(?<!\\)\$([^$\n]+?)\$", _save_math, s)

    # Protect bracket citations [@k1; @k2]
    cite_slots: list[str] = []

    def _save_cite(m: re.Match[str]) -> str:
        raw_keys = re.findall(r"@([A-Za-z0-9_:-]+)", m.group(1))
        parts: list[str] = []
        for rk in raw_keys:
            if rk in bib:
                lbl = f"{_format_authors_short(bib[rk].get('author', ''), rk)}, {bib[rk].get('year', '')}"
                parts.append(f'<a class="cite-link" href="#ref-{html.escape(rk, quote=True)}">{html.escape(lbl)}</a>')
            else:
                parts.append(html.escape(f"@{rk}"))
        idx = len(cite_slots)
        cite_slots.append("(" + "; ".join(parts) + ")")
        return f"\x00CITE{idx}\x00"

    s = re.sub(r"\[(@[A-Za-z0-9_:-]+(?:\s*;\s*@[A-Za-z0-9_:-]+)*)\]", _save_cite, s)

    # Markdown links [label](url)
    link_slots: list[str] = []

    def _save_link(m: re.Match[str]) -> str:
        lbl_html = html.escape(m.group(1))
        url = html.escape(m.group(2), quote=True)
        idx = len(link_slots)
        link_slots.append(f'<a href="{url}">{lbl_html}</a>')
        return f"\x00LINK{idx}\x00"

    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", _save_link, s)

    # Escape remaining raw HTML, then apply bold / italic
    s = html.escape(s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", s)

    for idx, val in enumerate(link_slots):
        s = s.replace(f"\x00LINK{idx}\x00", val)
    for idx, val in enumerate(cite_slots):
        s = s.replace(f"\x00CITE{idx}\x00", val)
    for idx, val in enumerate(math_slots):
        s = s.replace(f"\x00MATH{idx}\x00", val)
    for idx, val in enumerate(code_slots):
        s = s.replace(f"\x00CODE{idx}\x00", val)
    return s


def _architecture_svg() -> str:
    """Clean vector SVG rendering of the Dual-Plane Hexagonal Architecture."""
    return """<figure class="academic-figure">
<svg viewBox="0 0 860 220" width="100%" xmlns="http://www.w3.org/2000/svg"
     style="font-family: 'STIX Academic', serif;">
  <defs>
    <marker id="arr" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">
      <polygon points="0 0, 8 3, 0 6" fill="#374151"/>
    </marker>
  </defs>
  <rect x="8" y="20" width="142" height="176" rx="5" fill="#F8FAFC" stroke="#94A3B8" stroke-width="1"/>
  <text x="79" y="38" text-anchor="middle" font-size="8.7" font-weight="700" fill="#1E3A5F">1. Pinned Anchors</text>
  <rect x="18" y="54" width="122" height="122" rx="4" fill="#FFFFFF" stroke="#0072B2" stroke-width="1"/>
  <text x="79" y="79" text-anchor="middle" font-size="8.6" font-weight="700" fill="#111827">US FTL Pack</text>
  <text x="79" y="96" text-anchor="middle" font-size="7.6" fill="#374151">FMCSA (2,500)</text>
  <text x="79" y="111" text-anchor="middle" font-size="7.6" fill="#374151">BTS FAF5.7.1 (2,500)</text>
  <text x="79" y="126" text-anchor="middle" font-size="7.6" fill="#374151">U.S. EIA Diesel</text>
  <text x="79" y="141" text-anchor="middle" font-size="7.6" fill="#374151">ATRI 2024 &amp; 49 CFR</text>
  <text x="79" y="160" text-anchor="middle" font-size="6.9" fill="#0072B2">SHA-256 Verified</text>

  <rect x="172" y="20" width="154" height="176" rx="5" fill="#F8FAFC" stroke="#94A3B8" stroke-width="1"/>
  <text x="249" y="38" text-anchor="middle" font-size="8.7" font-weight="700" fill="#1E3A5F">2. Seeded Streams</text>
  <rect x="182" y="50" width="134" height="38" rx="4" fill="#FFFFFF" stroke="#6B7280" stroke-width="0.9"/>
  <text x="249" y="67" text-anchor="middle" font-size="8.1" font-weight="700" fill="#111827">RateContractSnapshot</text>
  <text x="249" y="80" text-anchor="middle" font-size="7.2" fill="#4B5563">Frozen Exact Decimal</text>
  <rect x="182" y="98" width="134" height="38" rx="4" fill="#FFFFFF" stroke="#6B7280" stroke-width="0.9"/>
  <text x="249" y="115" text-anchor="middle" font-size="8.1" font-weight="700" fill="#111827">Bi-Temporal Telemetry</text>
  <text x="249" y="128" text-anchor="middle" font-size="7.2" fill="#4B5563">Dropouts · Skew · Late</text>
  <rect x="182" y="146" width="134" height="38" rx="4" fill="#FFFFFF" stroke="#6B7280" stroke-width="0.9"/>
  <text x="249" y="163" text-anchor="middle" font-size="8.1" font-weight="700" fill="#111827">Multi-Stage Claims</text>
  <text x="249" y="176" text-anchor="middle" font-size="7.2" fill="#4B5563">A–D · Supp. · -SUBDUP</text>

  <rect x="348" y="20" width="322" height="176" rx="5" fill="#EFF6FF" stroke="#0072B2" stroke-width="1.2"/>
  <text x="509" y="38" text-anchor="middle" font-size="8.8" font-weight="700" fill="#0072B2">3. fcdg-harness Core (Hexagonal Ports &amp; Adapters)</text>
  <rect x="360" y="50" width="142" height="58" rx="4" fill="#FFFFFF" stroke="#0072B2" stroke-width="0.9"/>
  <text x="431" y="70" text-anchor="middle" font-size="8.2" font-weight="700" fill="#111827">ShadowInvoiceBuilder</text>
  <text x="431" y="84" text-anchor="middle" font-size="7.2" fill="#374151">Facility-Scoped Dwell</text>
  <text x="431" y="96" text-anchor="middle" font-size="7.2" fill="#374151">ELD Fallback (32m buf)</text>

  <rect x="360" y="124" width="142" height="58" rx="4" fill="#FFFFFF" stroke="#0072B2" stroke-width="0.9"/>
  <text x="431" y="144" text-anchor="middle" font-size="8.2" font-weight="700" fill="#111827">Plane 1: 4-Way Matcher</text>
  <text x="431" y="158" text-anchor="middle" font-size="7.2" fill="#374151">Cumulative Vouchered $</text>
  <text x="431" y="170" text-anchor="middle" font-size="7.2" fill="#374151">SHORT_PAY_PENDING</text>

  <rect x="518" y="50" width="140" height="58" rx="4" fill="#FFFFFF" stroke="#009E73" stroke-width="1"/>
  <text x="588" y="70" text-anchor="middle" font-size="8.2" font-weight="700" fill="#111827">Double-Entry Ledger</text>
  <text x="588" y="84" text-anchor="middle" font-size="7.2" fill="#374151">5 Accounts · Balanced</text>
  <text x="588" y="96" text-anchor="middle" font-size="7.2" fill="#009E73">SHA-256 Hash Chained</text>

  <rect x="518" y="124" width="140" height="58" rx="4" fill="#FFFFFF" stroke="#D55E00" stroke-width="1"/>
  <text x="588" y="144" text-anchor="middle" font-size="8.2" font-weight="700" fill="#111827">Plane 2: MoM-EB</text>
  <text x="588" y="158" text-anchor="middle" font-size="7.2" fill="#374151">Causal Online SR e-BH</text>
  <text x="588" y="170" text-anchor="middle" font-size="7.2" fill="#D55E00">Peer Attribution · KL</text>

  <rect x="692" y="20" width="160" height="176" rx="5" fill="#F8FAFC" stroke="#94A3B8" stroke-width="1"/>
  <text x="772" y="38" text-anchor="middle" font-size="8.7" font-weight="700" fill="#1E3A5F">4. Evaluation Plane</text>
  <rect x="702" y="64" width="140" height="106" rx="4" fill="#FFFFFF" stroke="#6B7280" stroke-width="0.9"/>
  <text x="772" y="86" text-anchor="middle" font-size="8.2" font-weight="700" fill="#111827">7-System Benchmark</text>
  <text x="772" y="102" text-anchor="middle" font-size="7.3" fill="#374151">B1 · B2 · B2b · B2c · B3</text>
  <text x="772" y="116" text-anchor="middle" font-size="7.3" fill="#374151">SUT v1 vs. SUT v2</text>
  <text x="772" y="135" text-anchor="middle" font-size="7.2" fill="#4B5563">AP Voucher Var · Post-OCR</text>
  <text x="772" y="149" text-anchor="middle" font-size="7.2" fill="#4B5563">Dispute Admin ($35) · ADD</text>

  <line x1="140" y1="70" x2="181" y2="70" stroke="#374151" stroke-width="1.2" marker-end="url(#arr)"/>
  <line x1="316" y1="69" x2="359" y2="69" stroke="#374151" stroke-width="1.2" marker-end="url(#arr)"/>
  <line x1="316" y1="117" x2="359" y2="90" stroke="#374151" stroke-width="1.2" marker-end="url(#arr)"/>
  <line x1="316" y1="165" x2="359" y2="155" stroke="#374151" stroke-width="1.2" marker-end="url(#arr)"/>
  <line x1="431" y1="108" x2="431" y2="123" stroke="#374151" stroke-width="1.2" marker-end="url(#arr)"/>
  <line x1="502" y1="79" x2="517" y2="79" stroke="#374151" stroke-width="1.2" marker-end="url(#arr)"/>
  <line x1="502" y1="146" x2="517" y2="96" stroke="#374151" stroke-width="1.1" marker-end="url(#arr)"/>
  <line x1="502" y1="158" x2="517" y2="158" stroke="#374151" stroke-width="1.2" marker-end="url(#arr)"/>
  <line x1="658" y1="84" x2="701" y2="104" stroke="#374151" stroke-width="1.2" marker-end="url(#arr)"/>
  <line x1="658" y1="150" x2="701" y2="132" stroke="#374151" stroke-width="1.2" marker-end="url(#arr)"/>
</svg>
<figcaption><strong>Architecture Diagram.</strong> Dual-plane Hexagonal reference topology (<code class="id-code">fcdg-harness</code> v0.2.0) connecting SHA-256-pinned public federal anchors to frozen exact-<code class="id-code">Decimal</code> contracts, balanced five-account double-entry hash-chained clearing, causal online <code class="id-code">SR e-BH</code> cohort monitoring, and multi-baseline financial evaluation.</figcaption>
</figure>"""


def _build_stix_font_css() -> str:
    ttf_dir = Path(mpl.get_data_path()) / "fonts" / "ttf"
    mapping = [
        ("STIXGeneral.ttf", "normal", "normal"),
        ("STIXGeneralBol.ttf", "bold", "normal"),
        ("STIXGeneralItalic.ttf", "normal", "italic"),
        ("STIXGeneralBolIta.ttf", "bold", "italic"),
    ]
    rules: list[str] = []
    for fname, weight, style in mapping:
        p = ttf_dir / fname
        if p.is_file():
            rules.append(
                f"@font-face {{ font-family: 'STIX Academic'; src: url('{p.as_uri()}') "
                f"format('truetype'); font-weight: {weight}; font-style: {style}; }}"
            )
    return "\n".join(rules)


def _is_table_sep(line: str) -> list[str] | None:
    s = line.strip()
    if "|" not in s:
        return None
    parts = [p.strip() for p in s.strip("|").split("|")]
    if not parts or any(not re.fullmatch(r":?-{3,}:?", p) for p in parts):
        return None
    return [
        "center" if (p.startswith(":") and p.endswith(":")) else ("right" if p.endswith(":") else "left")
        for p in parts
    ]


def _parse_table_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def markdown_to_academic_html(
    md_text: str,
    figures_dir: Path,
    bib: dict[str, dict[str, str]],
    zenodo_doi: str,
    ssrn_id: str,
) -> str:
    pending_doi_pat = r"Zenodo DOI pending reservation \(`10\.5281/zenodo\.XXXXXXX`\)"
    if zenodo_doi:
        doi_url = f"https://doi.org/{zenodo_doi}"
        md_text = re.sub(
            pending_doi_pat,
            f"Zenodo DOI [`{zenodo_doi}`]({doi_url})",
            md_text,
        )
        footer_doi = f"Replication DOI: {zenodo_doi}"
    else:
        footer_doi = "Preprint Draft · Replication Bundle: freight-settlement-replication"

    if ssrn_id:
        footer_doi = f"SSRN Abstract ID {ssrn_id} · {footer_doi}"

    lines = md_text.splitlines()
    if lines and lines[0].strip() == "---":
        for idx in range(1, min(len(lines), 40)):
            if lines[idx].strip() == "---":
                lines = lines[idx + 1 :]
                break

    body_parts: list[str] = []
    n = len(lines)
    i = 0
    while i < n and not lines[i].strip():
        i += 1
    raw_title = "Bi-Temporal Shadow Settlement and Compliant Accessorial Creep"
    title_html = ""
    if i < n and lines[i].strip().startswith("# "):
        raw_title = lines[i].strip()[2:].strip()
        title_html = _inline_md_to_html(raw_title, bib)
        i += 1
    short_title = raw_title.split(":", 1)[0].strip()

    while i < n and not lines[i].strip():
        i += 1
    meta_fields: dict[str, str] = {}
    while i < n and lines[i].strip() and not re.fullmatch(r"[-*_]{3,}", lines[i].strip()):
        km = re.match(r"^\*\*([^*:]+):\*\*\s*(.*)$", lines[i].strip())
        if km:
            meta_fields[km.group(1).strip()] = km.group(2).strip()
        i += 1
    while i < n and (not lines[i].strip() or re.fullmatch(r"[-*_]{3,}", lines[i].strip())):
        i += 1

    abstract_html = ""
    if i < n and re.fullmatch(r"##\s+Abstract", lines[i].strip(), flags=re.I):
        i += 1
        while i < n and not lines[i].strip():
            i += 1
        abs_lines: list[str] = []
        while (
            i < n
            and lines[i].strip()
            and not lines[i].strip().startswith("#")
            and not re.fullmatch(r"[-*_]{3,}", lines[i].strip())
        ):
            abs_lines.append(lines[i].strip())
            i += 1
        abstract_html = _inline_md_to_html(" ".join(abs_lines), bib)
        while i < n and (not lines[i].strip() or re.fullmatch(r"[-*_]{3,}", lines[i].strip())):
            i += 1

    if title_html and abstract_html:
        author_raw = meta_fields.get("Author", "Shashi Nath Kumar, Independent Researcher")
        am = re.match(r"^([^,]+),\s*(.+)$", author_raw)
        name_h = _inline_md_to_html(am.group(1).strip(), bib) if am else _inline_md_to_html(author_raw, bib)
        affil_h = _inline_md_to_html(am.group(2).strip(), bib) if am else ""
        cover = [
            '<section class="title-page">',
            f'  <h1 class="paper-title">{title_html}</h1>',
            '  <div class="author-block">',
            f'    <div class="author-name">{name_h}</div>',
            f'    <div class="author-affil">{affil_h}</div>' if affil_h else "",
            f'    <div class="paper-date">{_inline_md_to_html(meta_fields.get("Date", ""), bib)}</div>',
            (
                '    <div class="paper-doi-line">'
                + _inline_md_to_html(meta_fields.get("Working Paper & Replication Archive", ""), bib)
                + "</div>"
            ),
            "  </div>",
            '  <div class="abstract-container">',
            '    <div class="abstract-title">Abstract</div>',
            f'    <p class="abstract-text">{abstract_html}</p>',
            '    <div class="front-meta">',
            f'      <p class="front-meta-row"><strong>Keywords:</strong> {_inline_md_to_html(meta_fields.get("Keywords", ""), bib)}</p>',
            f'      <p class="front-meta-row"><strong>Classifications:</strong> {_inline_md_to_html(meta_fields.get("JEL / Computing Classifications", ""), bib)}</p>',
            f'      <p class="front-meta-row ai-front-disclosure"><strong>Generative AI Disclosure:</strong> {_inline_md_to_html(meta_fields.get("Generative AI Disclosure", ""), bib)}</p>',
            "    </div>",
            "  </div>",
            "</section>",
        ]
        body_parts.append("\n".join(c for c in cover if c))

    fig_counter = 0
    while i < n:
        line = lines[i]
        s = line.strip()
        if not s or re.fullmatch(r"[-*_]{3,}", s):
            i += 1
            continue

        # Code / Mermaid fenced block
        if s.startswith("```"):
            lang = s[3:].strip().lower()
            i += 1
            code_lines: list[str] = []
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            if lang == "mermaid":
                body_parts.append(_architecture_svg())
            else:
                body_parts.append(
                    f'<pre class="code-block">{html.escape(chr(10).join(code_lines))}</pre>'
                )
            continue

        # Display equation $$...$$
        if s.startswith("$$"):
            if s.endswith("$$") and len(s) > 4:
                expr = s[2:-2]
                i += 1
            else:
                eq_lines = [s[2:]]
                i += 1
                while i < n and not lines[i].strip().endswith("$$"):
                    eq_lines.append(lines[i].strip())
                    i += 1
                if i < n:
                    eq_lines.append(lines[i].strip()[:-2])
                    i += 1
                expr = " ".join(eq_lines)
            body_parts.append(f'<div class="eq-display">{_latex_math_to_html(expr)}</div>')
            continue

        # Headings
        hm = re.match(r"^(#{2,4})\s+(.*)$", s)
        if hm:
            lvl = len(hm.group(1))
            body_parts.append(f"<h{lvl}>{_inline_md_to_html(hm.group(2).strip(), bib)}</h{lvl}>")
            i += 1
            continue

        # Image embed
        im = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", s)
        if im:
            fig_counter += 1
            alt_text, rel_path = im.group(1).strip(), im.group(2).strip()
            p_img = (figures_dir / Path(rel_path).name).resolve()
            if p_img.is_file():
                b64 = base64.b64encode(p_img.read_bytes()).decode("ascii")
                src = f"data:image/png;base64,{b64}"
            else:
                src = html.escape(rel_path, quote=True)
            body_parts.append(
                f'<figure class="academic-figure"><img src="{src}" alt="Figure {fig_counter}">'
                f'<figcaption><strong>Figure {fig_counter}.</strong> '
                f'{_inline_md_to_html(alt_text, bib)}</figcaption></figure>'
            )
            i += 1
            continue

        # Table caption line (*Table X. ...*)
        if re.match(r"^\*Table\s+[A-Z0-9]+\.", s) and s.endswith("*"):
            body_parts.append(
                f'<p class="table-caption">{_inline_md_to_html(s[1:-1], bib)}</p>'
            )
            i += 1
            continue

        # Markdown pipe table
        if "|" in s and i + 1 < n:
            aligns = _is_table_sep(lines[i + 1])
            if aligns is not None:
                headers = _parse_table_row(line)
                i += 2
                rows: list[list[str]] = []
                while i < n and lines[i].strip().startswith("|"):
                    rows.append(_parse_table_row(lines[i]))
                    i += 1
                ths = "".join(
                    f'<th style="text-align:{aligns[c] if c < len(aligns) else "left"}">'
                    f'{_inline_md_to_html(h_txt, bib)}</th>'
                    for c, h_txt in enumerate(headers)
                )
                trs: list[str] = []
                for row in rows:
                    tds = "".join(
                        f'<td style="text-align:{aligns[c] if c < len(aligns) else "left"}">'
                        f'{_inline_md_to_html(cell, bib)}</td>'
                        for c, cell in enumerate(row)
                    )
                    trs.append(f"<tr>{tds}</tr>")
                ncols = len(headers)
                t_cls = "academic-table compact-table" if ncols >= 10 else "academic-table"
                body_parts.append(
                    f'<div class="table-wrap"><table class="{t_cls}">'
                    f"<thead><tr>{ths}</tr></thead><tbody>{''.join(trs)}</tbody></table></div>"
                )
                continue

        # Bullet / numbered list (preserve explicit starting number like `3.`)
        m_list_head = re.match(r"^(?:([-*])|(\d+)\.)\s+", s)
        if m_list_head:
            ordered = m_list_head.group(2) is not None
            start_attr = (
                f' start="{m_list_head.group(2)}"'
                if ordered and m_list_head.group(2) != "1"
                else ""
            )
            tag = "ol" if ordered else "ul"
            items: list[str] = []
            while i < n:
                cs = lines[i].strip()
                lm = re.match(r"^(?:[-*]|\d+\.)\s+(.*)$", cs)
                if not lm:
                    break
                buf = [lm.group(1)]
                i += 1
                while i < n and lines[i].startswith("   ") and lines[i].strip():
                    nxt = lines[i].strip()
                    if nxt.startswith("$$"):
                        break
                    buf.append(nxt)
                    i += 1
                items.append(f"<li>{_inline_md_to_html(' '.join(buf), bib)}</li>")
            body_parts.append(f"<{tag}{start_attr}>{''.join(items)}</{tag}>")
            continue

        # Paragraph
        p_lines: list[str] = []
        while i < n:
            cur = lines[i].strip()
            if (
                not cur
                or cur.startswith(("#", "```", "$$", "!["))
                or re.fullmatch(r"[-*_]{3,}", cur)
                or re.match(r"^(?:[-*]|\d+\.)\s+", cur)
                or (re.match(r"^\*Table\s+[A-Z0-9]+\.", cur) and cur.endswith("*"))
                or ("|" in cur and i + 1 < n and _is_table_sep(lines[i + 1]) is not None)
            ):
                break
            p_lines.append(cur)
            i += 1
        body_parts.append(f"<p>{_inline_md_to_html(' '.join(p_lines), bib)}</p>")

    # Populate alphabetical bibliography directly from references.bib
    for key in sorted(bib.keys(), key=lambda k: bib[k]["_sort_key"]):
        body_parts.append(_format_ref_html(bib[key]))

    css = _build_stix_font_css() + f"""
    @page {{
      size: letter; margin: 0.78in 0.76in 0.78in 0.76in;
      @top-left {{ content: "{html.escape(short_title)}"; font-family: "STIX Academic", serif; font-style: italic; font-size: 7.9pt; color: #4B5563; }}
      @top-right {{ content: "S. N. Kumar · Working Paper"; font-family: "STIX Academic", serif; font-size: 7.9pt; color: #4B5563; }}
      @bottom-left {{ content: "{html.escape(footer_doi)}"; font-family: "STIX Academic", serif; font-size: 7.4pt; color: #555555; }}
      @bottom-right {{ content: counter(page); font-family: "STIX Academic", serif; font-size: 8.5pt; color: #111827; }}
    }}
    @page :first {{
      margin: 0.65in 0.80in 0.68in 0.80in;
      @top-left {{ content: none; }} @top-right {{ content: none; }}
      @bottom-left {{ content: none; }} @bottom-right {{ content: none; }}
      @bottom-center {{ content: "1"; font-family: "STIX Academic", serif; font-size: 8.5pt; }}
    }}
    * {{ box-sizing: border-box; }}
    body {{ font-family: "STIX Academic", "DejaVu Serif", serif; font-size: 10.0pt; line-height: 1.38; color: #111827; margin: 0; padding: 0; }}
    section.title-page {{ break-after: page; page-break-after: always; padding-top: 0.14in; }}
    h1.paper-title {{ font-size: 15.6pt; font-weight: 700; line-height: 1.24; text-align: center; margin: 0 auto 0.18in auto; }}
    .author-block {{ text-align: center; margin-bottom: 0.18in; }}
    .author-name {{ font-size: 12.0pt; font-weight: 700; margin-bottom: 0.04in; }}
    .author-affil {{ font-size: 9.4pt; font-style: italic; color: #374151; margin-bottom: 0.04in; }}
    .paper-date {{ font-size: 9.4pt; color: #111827; margin-bottom: 0.06in; }}
    .paper-doi-line {{ font-size: 8.3pt; color: #374151; line-height: 1.35; }}
    .abstract-container {{ border-top: 0.9pt solid #111827; border-bottom: 0.9pt solid #111827; padding: 0.14in 0.16in; margin-top: 0.10in; }}
    .abstract-title {{ font-size: 10.5pt; font-weight: 700; text-align: center; margin-bottom: 0.07in; }}
    p.abstract-text {{ font-size: 9.15pt; line-height: 1.35; text-align: justify; margin: 0 0 0.11in 0; }}
    .front-meta {{ border-top: 0.45pt solid #CBD5E1; padding-top: 0.08in; }}
    p.front-meta-row {{ font-size: 8.2pt; line-height: 1.34; text-align: justify; margin: 0 0 0.05in 0; }}
    p.front-meta-row.ai-front-disclosure {{ margin-top: 0.06in; padding-top: 0.06in; border-top: 0.35pt solid #E2E8F0; color: #374151; }}
    h2, h3, h4 {{ color: #000000; break-after: avoid; page-break-after: avoid; line-height: 1.24; }}
    h2 {{ font-size: 12.0pt; font-weight: 700; margin-top: 1.15em; margin-bottom: 0.34em; border-bottom: 0.45pt solid #D1D5DB; padding-bottom: 0.12em; }}
    h3 {{ font-size: 10.4pt; font-weight: 700; margin-top: 0.90em; margin-bottom: 0.25em; }}
    p {{ margin: 0 0 0.52em 0; text-align: justify; orphans: 3; widows: 3; }}
    p.table-caption {{ font-size: 8.8pt; font-weight: 700; text-align: left; margin: 0.95em 0 0.26em 0; break-after: avoid; color: #111827; }}
    div.eq-display {{ text-align: center; margin: 0.55em 0; font-size: 9.8pt; }}
    span.math-inline {{ font-family: "STIX Academic", serif; }}
    p.ref-entry {{ font-size: 8.2pt; line-height: 1.30; text-align: left; padding-left: 1.8em; text-indent: -1.8em; margin: 0 0 0.28em 0; }}
    a {{ color: #1E3A8A; text-decoration: none; }}
    code.id-code {{ font-family: "DejaVu Sans Mono", monospace; font-size: 0.78em; color: #111827; }}
    pre.code-block {{ background: #F8FAFC; border: 0.5pt solid #CBD5E1; padding: 0.45em; font-family: "DejaVu Sans Mono", monospace; font-size: 7.5pt; white-space: pre-wrap; }}
    .table-wrap {{ margin: 0.12em 0 0.85em 0; break-inside: avoid; }}
    table.academic-table {{ width: 100%; border-collapse: collapse; font-size: 7.5pt; line-height: 1.24; }}
    table.compact-table {{ font-size: 6.25pt; line-height: 1.20; }}
    table.academic-table thead tr {{ border-top: 1.2pt solid #111827; border-bottom: 0.65pt solid #111827; }}
    table.academic-table th {{ padding: 0.30em 0.24em; font-weight: 700; vertical-align: bottom; }}
    table.academic-table td {{ padding: 0.26em 0.24em; border-bottom: 0.35pt solid #E5E7EB; vertical-align: top; }}
    table.academic-table tbody tr:last-child td {{ border-bottom: 1.2pt solid #111827; }}
    figure.academic-figure {{ margin: 0.75em 0 0.85em 0; text-align: center; break-inside: avoid; }}
    figure.academic-figure img {{ max-width: 100%; height: auto; display: block; margin: 0 auto 0.32em auto; }}
    figure.academic-figure figcaption {{ font-size: 8.1pt; line-height: 1.30; text-align: justify; padding: 0 0.10in; color: #374151; }}
    ul, ol {{ margin: 0.22em 0 0.55em 0; padding-left: 1.40em; }}
    li {{ margin-bottom: 0.22em; text-align: justify; }}
    """
    return (
        f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        f"<style>{css}</style></head><body>{''.join(body_parts)}</body></html>"
    )


def _find_chrome_binary() -> str | None:
    patterns = [
        str(Path.home() / ".cache" / "puppeteer" / "**" / "chrome-headless-shell"),
        str(Path.home() / ".cache" / "puppeteer" / "**" / "chrome"),
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    ]
    for pat in patterns:
        hits = sorted(glob.glob(pat, recursive=True))
        if hits:
            return hits[-1]
    return None


def compile_pdf(
    md_path: Path,
    bib_path: Path,
    figures_dir: Path,
    out_pdf: Path,
    zenodo_doi: str,
    ssrn_id: str,
) -> None:
    chrome = _find_chrome_binary()
    if not chrome:
        raise FileNotFoundError("Headless Chromium / chrome not found on system.")
    bib = _parse_bibtex(bib_path)
    html_str = markdown_to_academic_html(
        md_path.read_text(encoding="utf-8"), figures_dir, bib, zenodo_doi, ssrn_id
    )

    body_only = re.sub(r"<style>.*?</style>", "", html_str, flags=re.S)
    body_no_code = re.sub(r"<code\b[^>]*>.*?</code>", "", body_only, flags=re.S)
    plain = re.sub(r"<[^>]+>", "", body_only)
    plain_no_code = re.sub(r"<[^>]+>", "", body_no_code)
    if "**" in plain or "```" in plain:
        raise ValueError("Detected raw Markdown syntax leakage in HTML compilation output.")
    latex_leaks = re.findall(r"\\(?:frac|text|lceil|rceil|hat|bar|tilde|sqrt|alpha|tau|sum)\b", plain_no_code)
    if latex_leaks:
        raise ValueError(f"Detected raw LaTeX command leakage: {latex_leaks[:5]}")
    raw_cites = re.findall(r"(?<![A-Za-z0-9_.])@[A-Za-z0-9_:-]+", plain_no_code)
    if raw_cites:
        raise ValueError(f"Detected unresolved @citekey leakage: {raw_cites[:5]}")

    with tempfile.NamedTemporaryFile("w", suffix=".html", encoding="utf-8", delete=False) as tf:
        tf.write(html_str)
        tmp_html = Path(tf.name)
    try:
        out_pdf.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            f"--print-to-pdf={out_pdf}",
            "--no-pdf-header-footer",
            tmp_html.as_uri(),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=90)
        if proc.returncode != 0 or not out_pdf.exists():
            raise RuntimeError(f"Chrome PDF build failed ({proc.returncode}): {proc.stderr[:240]}")
    finally:
        tmp_html.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build 300-DPI figures and SSRN Working Paper PDF.")
    parser.add_argument("--figures-only", action="store_true")
    parser.add_argument("--compile-pdf", action="store_true")
    parser.add_argument("--zenodo-doi", default="")
    parser.add_argument("--ssrn-id", default="")
    parser.add_argument("--out-pdf", default="")
    parser.add_argument("--results-dir", default="")
    parser.add_argument("--figures-dir", default="")
    parser.add_argument("--md-source", default="")
    parser.add_argument("--bib-source", default="")
    args = parser.parse_args()

    # Handle running from either repo root `scripts/` or exported `replication/scripts/`
    script_dir = Path(__file__).resolve().parent
    repo_root = script_dir.parent.parent if script_dir.parent.name == "replication" else script_dir.parent

    sweep_path, conf_path = _resolve_results_paths(repo_root, args.results_dir)
    sweep = json.loads(sweep_path.read_text(encoding="utf-8"))
    conf = json.loads(conf_path.read_text(encoding="utf-8"))

    paper_dir = repo_root / "paper"
    figures_dir = Path(args.figures_dir) if args.figures_dir else paper_dir / "figures"
    md_source = Path(args.md_source) if args.md_source else paper_dir / "manuscript.md"
    bib_source = Path(args.bib_source) if args.bib_source else paper_dir / "references.bib"

    _setup_pub_rc()
    figures_dir.mkdir(parents=True, exist_ok=True)
    build_figure_1(figures_dir / FIGURE_FILENAMES[0], sweep)
    build_figure_2(figures_dir / FIGURE_FILENAMES[1], conf)
    build_figure_3(figures_dir / FIGURE_FILENAMES[2], sweep)
    build_figure_4(figures_dir / FIGURE_FILENAMES[3], conf)
    for fn in FIGURE_FILENAMES:
        p = figures_dir / fn
        print(f"[OK] Generated 300-DPI figure ({p.stat().st_size:,} bytes): {p}")

    if args.figures_only or (
        not args.compile_pdf and not args.zenodo_doi and not args.ssrn_id and not args.out_pdf
    ):
        print("[READY] Figures generated; pass --compile-pdf or --zenodo-doi to build PDF.")
        return 0

    out_pdf = Path(args.out_pdf) if args.out_pdf else paper_dir / DEFAULT_PDF_NAME
    compile_pdf(
        md_source,
        bib_source,
        figures_dir,
        out_pdf,
        args.zenodo_doi.strip(),
        args.ssrn_id.strip(),
    )
    print(f"[OK] Compiled SSRN Working Paper PDF ({out_pdf.stat().st_size:,} bytes): {out_pdf}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
