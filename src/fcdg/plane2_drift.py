"""Plane 2 Asynchronous Sequential Multi-Cohort Drift Governance Engine (v2.2).

Monitors approved/matched settlement streams stratified by `Carrier x Facility`
cohorts, supporting eight statistical detector modes:
1. `normal_z`: Legacy one-sided normal-approximation z-score (exposes `np_0 < 5` skew).
2. `exact_binomial_bonferroni`: Exact upper-tail binomial test with dynamic Bonferroni
   FWER = alpha / M_eligible (rolling fixed-window comparator).
3. `e_bonferroni`: Anytime-valid polynomial-restarting Shiryaev-Roberts Binomial e-Process
   with e-Bonferroni FWER <= alpha under continuous sequential peeking (Ville's inequality).
4. `e_bh`: Polynomial-restarting Shiryaev-Roberts Binomial e-Process with causal online
   or horizon-stopped e-Benjamini-Hochberg (Wang & Ramdas 2022; Shin et al. 2024;
   Dandapanthula & Ramdas 2026).
5. `cusum`: Naive Ville-barrier Page (1954) multi-branch Binomial LLR CUSUM (`h = ln(M/alpha)`),
   illustrating why non-supermartingale resetting CUSUM inflates FWER without horizon scaling.
6. `cusum_calibrated`: Horizon- and 3-branch-calibrated Page (1954) Binomial LLR CUSUM
   (`h = ln(3 * M * N_h / alpha)`), providing an FWER-matched classical SPC comparator.
7. `ewma_chart`: Unadjusted per-stream Roberts (1959) Bernoulli EWMA (`L = 3.0`), illustrating
   rare-Bernoulli step-1 skew and `M`-stream multiplicity collapse.
8. `ewma_calibrated`: Multiplicity- and burn-in-calibrated Roberts (1959) asymptotic-variance
   Bernoulli EWMA comparator (`L_Bonf` scaled to `M * N_h`, `burn_in >= 5` loads).

Also performs post-warmup **Shipper Facility Congestion vs. Carrier Moral Hazard** root-cause
attribution by decomposing cohort uplift against peer-carrier incidence at the same facility,
and tracks exact causal `first_triggered_utc` for Average Detection Delay (`ADD`) evaluation.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import NormalDist
from typing import Literal

from fcdg.schemas import (
    CarrierInvoiceClaim,
    ChargeCode,
    DriftAlert,
    EvidenceEventType,
    PhysicalEvidenceEvent,
    quantize_cents,
)

FOUR_DP = Decimal("0.0001")
SIX_DP = Decimal("0.000001")
_STD_NORM = NormalDist(0.0, 1.0)

DetectorMode = Literal[
    "auto",
    "normal_z",
    "exact_binomial_bonferroni",
    "e_bonferroni",
    "e_bh",
    "cusum",
    "cusum_calibrated",
    "ewma_chart",
    "ewma_calibrated",
]
BaselineMode = Literal["global", "facility_stratified"]
HorizonMode = Literal["online_anytime", "fixed_horizon"]
DriftAttribution = Literal["carrier_moral_hazard", "facility_congestion", "mixed"]


def _build_alternative_grid(p0: float) -> list[float]:
    """Construct exact 3-branch upward-drift grid spanning dry-van (4%) to reefer (22%)."""
    p0_c = max(0.005, min(0.85, p0))
    candidates = [
        min(0.92, p0_c + max(0.06, 0.50 * p0_c)),
        min(0.92, p0_c + max(0.10, 1.00 * p0_c)),
        min(0.92, p0_c + max(0.18, 1.75 * p0_c)),
    ]
    return [
        round(p1 if p1 > p0_c + 0.005 else min(0.95, p0_c + 0.05), 6)
        for p1 in candidates
    ]


def _build_multiplier_grid(p0: float, multipliers: Sequence[float]) -> list[float]:
    """Construct fixed-cardinality upward-drift grid for explicit multiplier lists."""
    p0_c = max(0.005, min(0.85, p0))
    out: list[float] = []
    for mult in multipliers:
        cand = min(0.92, p0_c * mult)
        if cand <= p0_c + 0.005:
            cand = min(0.95, p0_c + 0.05)
        out.append(round(cand, 6))
    return out if out else [round(min(0.95, p0_c + 0.05), 6)]


def _wilson_upper_bound(p_hat: float, n_eff: float, z: float) -> float:
    """Compute finite-sample Wilson score upper bound for warmup rate uncertainty."""
    if n_eff <= 0.0 or z <= 0.0:
        return p_hat
    p_c = max(0.0, min(1.0, p_hat))
    z2 = z * z
    denom = 1.0 + z2 / n_eff
    center = p_c + z2 / (2.0 * n_eff)
    rad = z * math.sqrt(max(0.0, p_c * (1.0 - p_c) / n_eff + z2 / (4.0 * n_eff * n_eff)))
    return (center + rad) / denom


def _compute_sr_trace_core(
    outcomes_with_p0: Sequence[tuple[bool, float]],
    multipliers: Sequence[float] | None,
    horizon_mode: HorizonMode = "online_anytime",
) -> list[float]:
    """Shared Shiryaev-Roberts recursion across constant or facility-varying baselines.

    Note: Under `horizon_mode="online_anytime"`, uses the summable polynomial changepoint
    prior `w_k = eps * b^eps / (k + b)^(1 + eps)` (`b=5.0, eps=0.90`, `sum_{k>=1} w_k ~ 0.916 < 1`),
    yielding a bounded-expectation nonnegative supermartingale (`e-process`)
    `M_t = e_t + sum_{k>t} w_k` with `M_0 < 1` (distinct from constant-weight
    `R_t = Lambda_t(1 + R_{t-1})` EOP `e-detectors`).
    """
    n_total = len(outcomes_with_p0)
    if n_total == 0:
        return []

    num_branches = max(1, len(multipliers)) if multipliers is not None else 3
    rs = [0.0 for _ in range(num_branches)]
    trace: list[float] = []
    grid_cache: dict[float, list[float]] = {}

    prior_b = 5.0
    prior_eps = 0.90
    prior_norm = prior_eps * (prior_b ** prior_eps)
    inv_t = 1.0 / float(n_total)

    for step_k, (has_event, raw_p0) in enumerate(outcomes_with_p0, start=1):
        p0_clamped = max(0.005, min(0.85, raw_p0))
        p1_grid = grid_cache.get(p0_clamped)
        if p1_grid is None:
            p1_grid = (
                _build_multiplier_grid(p0_clamped, multipliers)
                if multipliers is not None
                else _build_alternative_grid(p0_clamped)
            )
            grid_cache[p0_clamped] = p1_grid

        restart_weight = (
            prior_norm / ((float(step_k) + prior_b) ** (1.0 + prior_eps))
            if horizon_mode == "online_anytime"
            else 1.0
        )
        for idx in range(num_branches):
            p1 = p1_grid[idx]
            ratio = (p1 / p0_clamped) if has_event else ((1.0 - p1) / (1.0 - p0_clamped))
            rs[idx] = min(1e15, ratio * (restart_weight + rs[idx]))
        val = sum(rs) / float(num_branches)
        if horizon_mode == "fixed_horizon":
            val *= inv_t
        trace.append(val)
    return trace


def compute_heterogeneous_binomial_e_process_trace(
    outcomes_with_p0: Sequence[tuple[bool, float]],
    multipliers: Sequence[float] | None = None,
    horizon_mode: HorizonMode = "online_anytime",
) -> list[float]:
    """Compute anytime-valid facility-normalized polynomial-SR e-process trace."""
    return _compute_sr_trace_core(
        outcomes_with_p0,
        multipliers=multipliers,
        horizon_mode=horizon_mode,
    )


def compute_binomial_e_process_trace(
    outcomes: Sequence[bool],
    p0: float,
    multipliers: Sequence[float] | None = None,
    horizon_mode: HorizonMode = "online_anytime",
) -> list[float]:
    """Compute anytime-valid polynomial-restarting Shiryaev-Roberts binomial e-process trace."""
    return _compute_sr_trace_core(
        [(x, p0) for x in outcomes],
        multipliers=multipliers,
        horizon_mode=horizon_mode,
    )


def compute_rollup_herfindahl_z_scale(
    fac_counts: Mapping[str, int],
    *,
    is_homogeneous_collapse: bool,
) -> float:
    """Compute Herfindahl z_scale for vendor-rollup Wilson EB bounds (1.0 when tau_sq == 0)."""
    n_facs = len(fac_counts)
    n_sparse = sum(fac_counts.values())
    if is_homogeneous_collapse or n_facs <= 1 or n_sparse <= 0:
        return 1.0
    hhi = sum((cnt / n_sparse) ** 2 for cnt in fac_counts.values())
    f_eff = (1.0 / hhi) if hhi > 0.0 else 1.0
    return max(0.45, 1.0 / math.sqrt(f_eff))


def _q4(val: float) -> Decimal:
    capped = max(-999_999.9999, min(999_999_999.9999, val))
    return Decimal(f"{capped:.6f}").quantize(FOUR_DP, rounding=ROUND_HALF_UP)


def _q6(val: float) -> Decimal:
    capped = max(0.0, min(999_999_999.999999, val))
    return Decimal(f"{capped:.8f}").quantize(SIX_DP, rounding=ROUND_HALF_UP)


def _estimate_excess_exposure(
    post_obs: Sequence[tuple[datetime, bool, Decimal]],
    p0: float,
) -> Decimal:
    """Estimate incremental excess detention exposure in exact USD cents."""
    n_post = len(post_obs)
    k_post = sum(1 for row in post_obs if row[1])
    if k_post <= 0 or n_post <= 0:
        return Decimal("0.00")
    total_det_usd = sum((row[2] for row in post_obs if row[1]), Decimal("0.00"))
    mean_det = total_det_usd / Decimal(k_post)
    excess_loads = max(0.0, k_post - p0 * n_post)
    return quantize_cents(Decimal(f"{excess_loads:.4f}") * mean_det)


def _classify_drift_attribution(
    p0_base: float,
    obs_rate: float,
    peer_counts: tuple[int, int] | None,
) -> tuple[DriftAttribution, Decimal | None]:
    """Decompose excess detention uplift into carrier moral hazard vs. shipper dock congestion."""
    if peer_counts is None or peer_counts[0] < 8:
        return "carrier_moral_hazard", None
    peer_n, peer_k = peer_counts
    peer_rate = peer_k / peer_n
    peer_dec = _q4(peer_rate)
    carrier_uplift = max(0.0, obs_rate - p0_base)
    peer_uplift = max(0.0, peer_rate - p0_base)
    if carrier_uplift <= 1e-6:
        return "carrier_moral_hazard", peer_dec
    shared_ratio = peer_uplift / carrier_uplift
    if shared_ratio >= 0.65 and peer_uplift >= 0.03:
        return "facility_congestion", peer_dec
    if shared_ratio >= 0.35 and peer_uplift >= 0.02:
        return "mixed", peer_dec
    return "carrier_moral_hazard", peer_dec


def exact_binomial_upper_tail(k: int, n: int, p: float) -> float:
    """Compute exact upper-tail probability P(Binomial(n, p) >= k) via log-gamma."""
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    total = 0.0
    for i in range(k, n + 1):
        log_pmf = (
            math.lgamma(n + 1)
            - math.lgamma(i + 1)
            - math.lgamma(n - i + 1)
            + i * math.log(p)
            + (n - i) * math.log(1.0 - p)
        )
        total += math.exp(log_pmf)
    return min(1.0, total)


def bernoulli_kl_divergence(p1: float, p0: float) -> float:
    """Compute exact Bernoulli Kullback-Leibler divergence D_KL(p1 || p0) in nats/load."""
    if not (0.0 < p0 < 1.0 and 0.0 < p1 < 1.0):
        raise ValueError("Both p0 and p1 must lie strictly in (0, 1).")
    return p1 * math.log(p1 / p0) + (1.0 - p1) * math.log((1.0 - p1) / (1.0 - p0))


def compute_kl_min_cohort_loads(
    p0: float,
    p1: float,
    m_cohorts: int,
    alpha: float = 0.10,
    expected_drifting_k: int = 1,
) -> int:
    """Compute Wald/Lorden step-change information-theoretic lower bound N_min^KL."""
    if p1 <= p0:
        raise ValueError("Target drifted rate p1 must strictly exceed baseline rate p0.")
    if m_cohorts < 1 or expected_drifting_k < 1 or not (0.0 < alpha < 1.0):
        raise ValueError("Invalid m_cohorts, expected_drifting_k, or alpha.")
    eff_k = min(m_cohorts, expected_drifting_k)
    log_barrier = max(0.0, math.log(m_cohorts / (eff_k * alpha)))
    kl = bernoulli_kl_divergence(p1, p0)
    return max(1, math.ceil(log_barrier / kl))


def apply_e_bh(
    e_values_by_cohort: Mapping[tuple[str, str], float],
    alpha: float,
) -> tuple[set[tuple[str, str]], float]:
    """Apply e-Benjamini-Hochberg (Wang & Ramdas 2022) at target FDR level `alpha`."""
    m = len(e_values_by_cohort)
    if m == 0:
        return set(), float("inf")
    ranked = sorted(e_values_by_cohort.items(), key=lambda kv: kv[1], reverse=True)
    k_star = 0
    for rank_k, (_key, e_val) in enumerate(ranked, start=1):
        if e_val >= m / (rank_k * alpha):
            k_star = rank_k
    if k_star == 0:
        return set(), m / alpha
    eff_threshold = m / (k_star * alpha)
    return {key for key, _ev in ranked[:k_star]}, eff_threshold


class Plane2DriftEngine:
    """Sequential & rolling-window Carrier x Facility cohort drift governance engine."""

    def __init__(
        self,
        window_days: int = 60,
        min_cohort_shipments: int = 20,
        ewma_alpha: float | None = None,
        z_threshold: float = 2.5,
        min_relative_uplift: float = 1.75,
        warmup_days: int = 30,
        use_exact_binomial_bonferroni: bool = True,
        family_wise_alpha: float = 0.05,
        exact_p_threshold: float | None = None,
        detector_mode: DetectorMode = "auto",
        baseline_mode: BaselineMode = "global",
        eb_prior_strength: float = 10.0,
        hierarchical_vendor_rollup: bool = False,
        rollup_kl_multiplier: float = 1.0,
        rollup_kl_target_uplift: float = 0.115,
        horizon_mode: HorizonMode = "online_anytime",
        eb_uncertainty_z: float = 1.25,
        expected_post_loads_per_cohort: int = 90,
    ) -> None:
        if family_wise_alpha <= 0.0 or family_wise_alpha >= 1.0:
            raise ValueError("family_wise_alpha must be strictly between 0 and 1.")
        if exact_p_threshold is not None and (
            exact_p_threshold <= 0.0 or exact_p_threshold >= 1.0
        ):
            raise ValueError("exact_p_threshold must be strictly between 0 and 1.")
        if rollup_kl_multiplier <= 0.0:
            raise ValueError("rollup_kl_multiplier must be strictly positive.")
        if rollup_kl_target_uplift <= 0.0:
            raise ValueError("rollup_kl_target_uplift must be strictly positive.")
        if eb_uncertainty_z < 0.0:
            raise ValueError("eb_uncertainty_z must be non-negative.")
        if expected_post_loads_per_cohort < 1:
            raise ValueError("expected_post_loads_per_cohort must be >= 1.")
        resolved_ewma_alpha = (
            ewma_alpha
            if ewma_alpha is not None
            else (
                0.08
                if detector_mode in {"ewma_chart", "ewma_calibrated"}
                else 0.25
            )
        )
        if resolved_ewma_alpha <= 0.0 or resolved_ewma_alpha > 1.0:
            raise ValueError("ewma_alpha must be in (0, 1].")
        self.window_days = window_days
        self.min_cohort_shipments = min_cohort_shipments
        self.ewma_alpha: float = resolved_ewma_alpha
        self.z_threshold = z_threshold
        self.min_relative_uplift = min_relative_uplift
        self.warmup_days = warmup_days
        self.use_exact_binomial_bonferroni = use_exact_binomial_bonferroni
        self.family_wise_alpha = family_wise_alpha
        self.exact_p_threshold = exact_p_threshold
        self.detector_mode = detector_mode
        self.baseline_mode = baseline_mode
        self.eb_prior_strength = eb_prior_strength
        self.hierarchical_vendor_rollup = hierarchical_vendor_rollup
        self.rollup_kl_multiplier = rollup_kl_multiplier
        self.rollup_kl_target_uplift = rollup_kl_target_uplift
        self.horizon_mode = horizon_mode
        self.eb_uncertainty_z = eb_uncertainty_z
        self.expected_post_loads_per_cohort = expected_post_loads_per_cohort

    def resolved_detector_mode(self) -> Literal[
        "normal_z",
        "exact_binomial_bonferroni",
        "e_bonferroni",
        "e_bh",
        "cusum",
        "cusum_calibrated",
        "ewma_chart",
        "ewma_calibrated",
    ]:
        """Resolve effective detector mode while keeping v1 boolean flag backward-compatible."""
        if self.detector_mode != "auto":
            return self.detector_mode
        return "exact_binomial_bonferroni" if self.use_exact_binomial_bonferroni else "normal_z"

    def evaluate_stream(
        self,
        approved_claims: Sequence[CarrierInvoiceClaim],
        events_by_shipment: Mapping[str, Sequence[PhysicalEvidenceEvent]],
    ) -> list[DriftAlert]:
        """Evaluate approved settlement stream for Class C Carrier x Facility accessorial creep."""
        if not approved_claims:
            return []

        # Aggregate by shipment_id keeping earliest physical execution (pod_ts) and latest
        # causal receipt time (receipt_ts = max(pod_or_last, submitted_at, max_ingested)).
        by_shipment: dict[str, tuple[datetime, datetime, str, str, Decimal]] = {}
        for claim in approved_claims:
            evs = events_by_shipment.get(claim.shipment_id, ())
            if not evs:
                continue
            facility_id = evs[0].facility_id
            pod_or_last = max(
                (
                    ev.event_timestamp_utc
                    for ev in evs
                    if ev.event_type
                    in {EvidenceEventType.POD_SIGNED, EvidenceEventType.DOCK_OUT}
                ),
                default=evs[-1].event_timestamp_utc,
            )
            max_ingested = max(ev.ingested_timestamp_utc for ev in evs)
            receipt_ts = max(pod_or_last, claim.submitted_at_utc, max_ingested)
            det_usd = sum(
                (
                    item.amount_usd
                    for item in claim.line_items
                    if item.charge_code == ChargeCode.DETENTION
                ),
                Decimal("0.00"),
            )
            prev = by_shipment.get(claim.shipment_id)
            if prev is None:
                by_shipment[claim.shipment_id] = (
                    pod_or_last,
                    receipt_ts,
                    claim.carrier_scac,
                    facility_id,
                    det_usd,
                )
            else:
                by_shipment[claim.shipment_id] = (
                    min(prev[0], pod_or_last),
                    max(prev[1], receipt_ts),
                    prev[2],
                    prev[3],
                    prev[4] + det_usd,
                )

        shipment_rows: list[tuple[datetime, datetime, str, str, bool, Decimal]] = [
            (pod_ts, rts, scac, fac, det_usd > Decimal("0.00"), det_usd)
            for pod_ts, rts, scac, fac, det_usd in by_shipment.values()
        ]
        if not shipment_rows:
            return []

        observations: list[tuple[datetime, str, str, bool, Decimal]] = sorted(
            (
                (rts, scac, fac, has_det, det_usd)
                for _pod, rts, scac, fac, has_det, det_usd in shipment_rows
            ),
            key=lambda obs: obs[0],
        )
        t0_pod = min(row[0] for row in shipment_rows)

        # Causal warmup cutoff: use pre-committed `self.warmup_days` directly without peeking
        # at future `max_pod` (falling back only if an entire mini-test stream < warmup_days).
        effective_warmup = self.warmup_days
        warmup_exec_cutoff = t0_pod + timedelta(days=effective_warmup)
        if not any(row[0] > warmup_exec_cutoff for row in shipment_rows):
            max_pod = max(row[0] for row in shipment_rows)
            span_days = max(1.0, (max_pod - t0_pod).total_seconds() / 86_400.0)
            effective_warmup = min(self.warmup_days, max(1, int(span_days / 3.2)))
            warmup_exec_cutoff = t0_pod + timedelta(days=effective_warmup)

        t_init_receipt = observations[0][0] + timedelta(days=effective_warmup)
        early_lags = sorted(
            (rts - pod_ts).total_seconds() / 86_400.0
            for pod_ts, rts, _scac, _fac, _hd, _usd in shipment_rows
            if rts <= t_init_receipt
        )
        p90_lag = early_lags[int(0.90 * len(early_lags))] if early_lags else 7.0
        mat_buffer_days = min(28.0, max(2.0, p90_lag))
        warmup_freeze_utc = warmup_exec_cutoff + timedelta(days=mat_buffer_days)

        warmup_obs = [
            (rts, scac, fac, has_det, det_usd)
            for pod_ts, rts, scac, fac, has_det, det_usd in shipment_rows
            if pod_ts <= warmup_exec_cutoff and rts <= warmup_freeze_utc
        ]
        if not warmup_obs:
            fallback_n = max(1, len(observations) // 5)
            warmup_obs = observations[:fallback_n]
            warmup_exec_cutoff = warmup_obs[-1][0]
            warmup_freeze_utc = warmup_exec_cutoff

        if warmup_obs:
            pooled_baseline = sum(1 for obs in warmup_obs if obs[3]) / len(warmup_obs)
        else:
            pooled_baseline = 0.04
        global_p0 = max(0.02, min(0.50, pooled_baseline))

        facility_eb_params: dict[str, tuple[float, float]] = {}
        n_warmup_total = max(1, len(warmup_obs))
        is_homogeneous_collapse = True
        if self.baseline_mode == "facility_stratified" and warmup_obs:
            # Method-of-Moments Beta-Binomial Empirical Bayes with normal-approximated
            # chi-square dispersion guard and Morris effective sample size n_f / max(0.25, w_f).
            fac_warmup: dict[str, list[bool]] = {}
            for _ts, _scac, fac, has_det, _usd in warmup_obs:
                fac_warmup.setdefault(fac, []).append(has_det)
            valid_facs = {f: flags for f, flags in fac_warmup.items() if len(flags) >= 5}
            if len(valid_facs) >= 2:
                fac_rates = [
                    sum(1 for flag in flags if flag) / len(flags)
                    for flags in valid_facs.values()
                ]
                mean_r = sum(fac_rates) / len(fac_rates)
                obs_var = sum((r - mean_r) ** 2 for r in fac_rates) / (len(fac_rates) - 1)
                noise_vars: list[float] = []
                for flags in valid_facs.values():
                    n_f = len(flags)
                    k_f = sum(1 for flag in flags if flag)
                    sp_f = (k_f + 2.0 * global_p0) / (n_f + 2.0)
                    noise_vars.append(sp_f * (1.0 - sp_f) / n_f)
                binom_noise_var = sum(noise_vars) / len(valid_facs)
                tau_sq = max(0.0, obs_var - binom_noise_var)
                chi_dispersion_floor = (
                    2.0 * math.sqrt(2.0 / max(1, len(valid_facs) - 1)) * binom_noise_var
                )
                if tau_sq < chi_dispersion_floor:
                    tau_sq = 0.0
                is_homogeneous_collapse = tau_sq <= 1e-6
                for fac, flags in fac_warmup.items():
                    n_f = len(flags)
                    k_f = sum(1 for flag in flags if flag)
                    raw_p = k_f / n_f
                    if is_homogeneous_collapse:
                        facility_eb_params[fac] = (global_p0, float(n_warmup_total))
                    else:
                        sp_f = (k_f + 2.0 * global_p0) / (n_f + 2.0)
                        fac_var_f = sp_f * (1.0 - sp_f) / n_f
                        weight_f = tau_sq / (tau_sq + fac_var_f)
                        eb_p = weight_f * raw_p + (1.0 - weight_f) * global_p0
                        n_eff_morris = float(n_f) / max(0.25, weight_f)
                        facility_eb_params[fac] = (eb_p, n_eff_morris)
            else:
                is_homogeneous_collapse = False
                kappa = self.eb_prior_strength
                for fac, flags in fac_warmup.items():
                    k_f = sum(1 for flag in flags if flag)
                    n_f = len(flags)
                    shrunk = (k_f + kappa * global_p0) / (n_f + kappa)
                    facility_eb_params[fac] = (shrunk, float(n_f) + kappa)

        by_cohort: dict[tuple[str, str], list[tuple[datetime, bool, Decimal]]] = {}
        for ts, scac, fac, has_det, det_usd in observations:
            by_cohort.setdefault((scac, fac), []).append((ts, has_det, det_usd))

        post_by_cohort: dict[tuple[str, str], list[tuple[datetime, bool, Decimal]]] = {}
        post_fac_counts: dict[str, tuple[int, int]] = {}
        post_cohort_counts: dict[tuple[str, str], tuple[int, int]] = {}
        for pod_ts, rts, scac, fac, has_det, det_usd in sorted(shipment_rows, key=lambda r: r[1]):
            if pod_ts > warmup_exec_cutoff:
                post_by_cohort.setdefault((scac, fac), []).append((rts, has_det, det_usd))
                fn_prev, fk_prev = post_fac_counts.get(fac, (0, 0))
                post_fac_counts[fac] = (fn_prev + 1, fk_prev + (1 if has_det else 0))
                cn_prev, ck_prev = post_cohort_counts.get((scac, fac), (0, 0))
                post_cohort_counts[(scac, fac)] = (cn_prev + 1, ck_prev + (1 if has_det else 0))

        eligible_cohorts = [
            (key, obs_list)
            for key, obs_list in sorted(by_cohort.items())
            if len(obs_list) >= self.min_cohort_shipments
        ]
        m_eligible = max(1, len(eligible_cohorts))
        mode = self.resolved_detector_mode()

        if mode == "e_bonferroni" or mode == "e_bh":
            if self.hierarchical_vendor_rollup:
                return self._evaluate_hierarchical_e_process_mode(
                    mode=mode,
                    by_cohort=by_cohort,
                    post_by_cohort=post_by_cohort,
                    m_fine_candidates=m_eligible,
                    warmup_freeze_utc=warmup_freeze_utc,
                    global_p0=global_p0,
                    n_warmup_total=n_warmup_total,
                    facility_eb_params=facility_eb_params,
                    is_homogeneous_collapse=is_homogeneous_collapse,
                    post_fac_counts=post_fac_counts,
                    post_cohort_counts=post_cohort_counts,
                )
            return self._evaluate_e_process_mode(
                mode=mode,
                by_cohort=by_cohort,
                eligible_cohorts=eligible_cohorts,
                post_by_cohort=post_by_cohort,
                warmup_freeze_utc=warmup_freeze_utc,
                global_p0=global_p0,
                n_warmup_total=n_warmup_total,
                facility_eb_params=facility_eb_params,
                post_fac_counts=post_fac_counts,
                post_cohort_counts=post_cohort_counts,
            )

        if (
            mode == "cusum"
            or mode == "cusum_calibrated"
            or mode == "ewma_chart"
            or mode == "ewma_calibrated"
        ):
            return self._evaluate_spc_mode(
                mode=mode,
                eligible_cohorts=eligible_cohorts,
                post_by_cohort=post_by_cohort,
                m_eligible=m_eligible,
                warmup_freeze_utc=warmup_freeze_utc,
                global_p0=global_p0,
                n_warmup_total=n_warmup_total,
                facility_eb_params=facility_eb_params,
                post_fac_counts=post_fac_counts,
                post_cohort_counts=post_cohort_counts,
            )

        return self._evaluate_rolling_window_mode(
            mode=mode,
            eligible_cohorts=eligible_cohorts,
            m_eligible=m_eligible,
            global_p0=global_p0,
            n_warmup_total=n_warmup_total,
            facility_eb_params=facility_eb_params,
            post_fac_counts=post_fac_counts,
            post_cohort_counts=post_cohort_counts,
        )

    def _peer_counts_for_alert(
        self,
        scac: str,
        fac: str,
        scope: Literal["carrier_facility", "vendor_rollup"],
        vendor_facs: Sequence[str],
        post_fac_counts: Mapping[str, tuple[int, int]],
        post_cohort_counts: Mapping[tuple[str, str], tuple[int, int]],
    ) -> tuple[int, int] | None:
        if scope == "vendor_rollup":
            peer_n = 0
            peer_k = 0
            for vf in vendor_facs:
                fn, fk = post_fac_counts.get(vf, (0, 0))
                cn, ck = post_cohort_counts.get((scac, vf), (0, 0))
                peer_n += max(0, fn - cn)
                peer_k += max(0, fk - ck)
            return (peer_n, peer_k) if peer_n > 0 else None
        fn, fk = post_fac_counts.get(fac, (0, 0))
        cn, ck = post_cohort_counts.get((scac, fac), (0, 0))
        peer_n = max(0, fn - cn)
        peer_k = max(0, fk - ck)
        return (peer_n, peer_k) if peer_n > 0 else None

    def _cohort_baseline(
        self,
        facility_id: str,
        global_p0: float,
        n_warmup_total: int,
        facility_eb_params: Mapping[str, tuple[float, float]],
        z_scale: float = 1.0,
    ) -> float:
        if self.baseline_mode == "facility_stratified":
            eb_p, n_eff = facility_eb_params.get(
                facility_id, (global_p0, float(max(1, n_warmup_total)))
            )
            adj_p = _wilson_upper_bound(eb_p, n_eff, self.eb_uncertainty_z * z_scale)
            return max(0.02, min(0.50, adj_p))
        return min(0.25, global_p0)

    def _evaluate_rolling_window_mode(
        self,
        mode: Literal["normal_z", "exact_binomial_bonferroni"],
        eligible_cohorts: Sequence[tuple[tuple[str, str], list[tuple[datetime, bool, Decimal]]]],
        m_eligible: int,
        global_p0: float,
        n_warmup_total: int,
        facility_eb_params: Mapping[str, tuple[float, float]],
        post_fac_counts: Mapping[str, tuple[int, int]],
        post_cohort_counts: Mapping[tuple[str, str], tuple[int, int]],
    ) -> list[DriftAlert]:
        eff_alpha: float | None = None
        if mode == "exact_binomial_bonferroni":
            eff_alpha = (
                self.exact_p_threshold
                if self.exact_p_threshold is not None
                else (self.family_wise_alpha / m_eligible)
            )

        alerts: list[DriftAlert] = []
        alert_seq = 0

        for (scac, fac), cohort_obs in eligible_cohorts:
            p0 = self._cohort_baseline(fac, global_p0, n_warmup_total, facility_eb_params)
            ewma_se = math.sqrt(p0 * (1.0 - p0) * (self.ewma_alpha / (2.0 - self.ewma_alpha)))
            ewma_ucl = p0 + 2.0 * ewma_se
            ewma = p0

            first_triggered_ts: datetime | None = None
            best_trigger: (
                tuple[float, float, float, float, int, datetime, datetime, Decimal] | None
            ) = None

            for idx, (cur_ts, has_det, _det_usd) in enumerate(cohort_obs):
                x_t = 1.0 if has_det else 0.0
                ewma = self.ewma_alpha * x_t + (1.0 - self.ewma_alpha) * ewma

                win_start = cur_ts - timedelta(days=self.window_days)
                win_slice = [row for row in cohort_obs[: idx + 1] if row[0] >= win_start]
                n_win = len(win_slice)
                if n_win < self.min_cohort_shipments:
                    continue

                k_win = sum(1 for row in win_slice if row[1])
                obs_rate = k_win / n_win
                se = math.sqrt(p0 * (1.0 - p0) / n_win)
                z_val = (obs_rate - p0) / se if se > 0.0 else 0.0
                exact_p = exact_binomial_upper_tail(k_win, n_win, p0)

                passes_stat_gate = (
                    (exact_p <= eff_alpha)
                    if (mode == "exact_binomial_bonferroni" and eff_alpha is not None)
                    else (z_val >= self.z_threshold)
                )

                if (
                    passes_stat_gate
                    and ewma >= ewma_ucl
                    and obs_rate >= p0 * self.min_relative_uplift
                ):
                    if first_triggered_ts is None:
                        first_triggered_ts = cur_ts
                    total_det_usd = sum((row[2] for row in win_slice if row[1]), Decimal("0.00"))
                    mean_det = (
                        total_det_usd / Decimal(k_win) if k_win > 0 else Decimal("0.00")
                    )
                    excess_loads = max(0.0, k_win - p0 * n_win)
                    exposure = quantize_cents(Decimal(f"{excess_loads:.4f}") * mean_det)
                    if best_trigger is None or z_val > best_trigger[0]:
                        best_trigger = (
                            z_val,
                            exact_p,
                            obs_rate,
                            ewma,
                            n_win,
                            win_slice[0][0],
                            cur_ts,
                            exposure,
                        )

            if best_trigger is not None:
                z_val, exact_p, obs_rate, ewma_peak, n_win, w_start, w_end, exposure = best_trigger
                alert_seq += 1
                peer_cnt = self._peer_counts_for_alert(
                    scac, fac, "carrier_facility", (fac,), post_fac_counts, post_cohort_counts
                )
                attrib, peer_dec = _classify_drift_attribution(p0, obs_rate, peer_cnt)
                gate_desc = (
                    f"exact_p={exact_p:.6f} <= bonferroni_alpha={eff_alpha:.6f} (M={m_eligible})"
                    if eff_alpha is not None
                    else f"normal_z={z_val:.2f} >= {self.z_threshold:.2f}"
                )
                explanation = (
                    f"Cohort {scac} @ {fac}: DET incidence drifted from baseline "
                    f"{p0 * 100:.1f}% to {obs_rate * 100:.1f}% across {n_win} approved loads "
                    f"in trailing {self.window_days}d window (EWMA={ewma_peak:.3f}, "
                    f"z={z_val:.2f}, {gate_desc}, attribution={attrib}, "
                    f"est. incremental exposure=${exposure})."
                )
                alerts.append(
                    DriftAlert(
                        alert_id=f"DRIFT-{alert_seq:04d}",
                        carrier_scac=scac,
                        facility_id=fac,
                        charge_code=ChargeCode.DETENTION,
                        window_days=self.window_days,
                        window_start_utc=w_start,
                        window_end_utc=w_end,
                        first_triggered_utc=first_triggered_ts,
                        n_shipments=n_win,
                        baseline_rate=_q4(p0),
                        observed_rate=_q4(obs_rate),
                        ewma_value=_q4(ewma_peak),
                        z_score=_q4(z_val),
                        exact_binomial_p=_q6(exact_p),
                        bonferroni_alpha=_q6(eff_alpha) if eff_alpha is not None else None,
                        e_value=None,
                        detector_mode=mode,
                        attribution=attrib,
                        facility_peer_rate=peer_dec,
                        estimated_exposure_usd=exposure,
                        explanation=explanation,
                    )
                )

        return alerts

    def _causal_ebh_online_decisions(
        self,
        cohort_traces: Mapping[
            tuple[str, str],
            tuple[
                float,
                list[tuple[datetime, bool, Decimal]],
                list[float],
                float,
                Literal["carrier_facility", "vendor_rollup"],
                int,
                tuple[str, ...],
            ],
        ],
        warmup_counts: Mapping[tuple[str, str], int],
        warmup_freeze_utc: datetime,
    ) -> dict[tuple[str, str], tuple[datetime, float, float]]:
        """Run strictly causal online e-BH across receipt-ordered arrivals without lookahead.

        At each arrival timestamp `cur_ts >= warmup_freeze_utc`, the hypothesis universe `M_t`
        consists strictly of cohorts that have reached `min_cohort_shipments` cumulative loads
        and `min_cohort_shipments` post-warmup loads *as of `cur_ts`*, with causal downward
        clamping (`e_t` clamped to `<= 1.0` whenever running `obs_rate_t <= p0`). Both
        rejection membership and `first_triggered_utc` derive from this single causal rule.
        """
        events: list[tuple[datetime, tuple[str, str], bool, float]] = []
        for key, (_p0, post_obs, trace, _sv, _sc, _nf, _vfacs) in cohort_traces.items():
            for (cur_ts, has_det, _usd), e_t in zip(post_obs, trace, strict=True):
                events.append((cur_ts, key, has_det, e_t))
        events.sort(key=lambda item: item[0])

        post_n: dict[tuple[str, str], int] = {k: 0 for k in cohort_traces}
        post_k: dict[tuple[str, str], int] = {k: 0 for k in cohort_traces}
        active_e: dict[tuple[str, str], float] = {}
        first_triggered: dict[tuple[str, str], tuple[datetime, float, float]] = {}
        min_possible_thr = 1.0 / self.family_wise_alpha

        for cur_ts, key, has_det, e_t in events:
            post_n[key] += 1
            if has_det:
                post_k[key] += 1
            p0 = cohort_traces[key][0]
            n_cur = post_n[key]
            tot_cur = warmup_counts.get(key, 0) + n_cur
            if n_cur < self.min_cohort_shipments or tot_cur < self.min_cohort_shipments:
                continue
            obs_rate_cur = post_k[key] / n_cur
            clamped_e = e_t if obs_rate_cur > p0 else min(1.0, e_t)
            active_e[key] = clamped_e

            if cur_ts < warmup_freeze_utc:
                continue
            if clamped_e < min_possible_thr and not any(
                v >= min_possible_thr for v in active_e.values()
            ):
                continue

            rejected_now, eff_thr = apply_e_bh(active_e, self.family_wise_alpha)
            for r_key in rejected_now:
                if r_key not in first_triggered:
                    r_p0 = cohort_traces[r_key][0]
                    r_rate = post_k[r_key] / max(1, post_n[r_key])
                    if r_rate > r_p0:
                        first_triggered[r_key] = (cur_ts, active_e[r_key], eff_thr)

        return first_triggered

    def _emit_e_process_alerts(
        self,
        mode: Literal["e_bonferroni", "e_bh"],
        detector_label: str,
        cohort_traces: Mapping[
            tuple[str, str],
            tuple[
                float,
                list[tuple[datetime, bool, Decimal]],
                list[float],
                float,
                Literal["carrier_facility", "vendor_rollup"],
                int,
                tuple[str, ...],
            ],
        ],
        e_score_by_hypothesis: Mapping[tuple[str, str], float],
        warmup_counts: Mapping[tuple[str, str], int],
        warmup_freeze_utc: datetime,
        post_fac_counts: Mapping[str, tuple[int, int]],
        post_cohort_counts: Mapping[tuple[str, str], tuple[int, int]],
    ) -> list[DriftAlert]:
        """Apply e-Bonferroni or aligned e-BH multiplicity control and emit DriftAlerts."""
        m_total = max(1, len(e_score_by_hypothesis))
        online_ebh_info: dict[tuple[str, str], tuple[datetime, float, float]] = {}

        if mode == "e_bonferroni":
            eff_e_threshold = m_total / self.family_wise_alpha
            rejected = {k for k, v in e_score_by_hypothesis.items() if v >= eff_e_threshold}
        elif self.horizon_mode == "online_anytime":
            online_ebh_info = self._causal_ebh_online_decisions(
                cohort_traces=cohort_traces,
                warmup_counts=warmup_counts,
                warmup_freeze_utc=warmup_freeze_utc,
            )
            rejected = set(online_ebh_info.keys())
            eff_e_threshold = m_total / (max(1, len(rejected)) * self.family_wise_alpha)
        else:
            rejected, eff_e_threshold = apply_e_bh(
                e_score_by_hypothesis, self.family_wise_alpha
            )

        alerts: list[DriftAlert] = []
        alert_seq = 0
        for key in sorted(rejected):
            scac, fac = key
            p0, post_obs, trace, stat_val, scope, n_facs, vendor_facs = cohort_traces[key]
            n_post = len(post_obs)
            k_post = sum(1 for row in post_obs if row[1])
            obs_rate = k_post / n_post

            if mode == "e_bh" and self.horizon_mode == "online_anytime":
                raw_trigger_ts, trig_e, key_thr = online_ebh_info[key]
                reported_e = max(stat_val, trig_e)
            elif mode == "e_bh":
                if obs_rate <= p0:
                    continue
                raw_trigger_ts = post_obs[-1][0]
                reported_e = stat_val
                key_thr = eff_e_threshold
            else:
                if obs_rate <= p0:
                    continue
                key_thr = eff_e_threshold
                reported_e = stat_val
                raw_trigger_ts = post_obs[-1][0]
                for (cur_ts, _has_det, _usd), e_t in zip(post_obs, trace, strict=True):
                    if e_t >= key_thr:
                        raw_trigger_ts = cur_ts
                        break

            first_triggered_ts = min(post_obs[-1][0], max(raw_trigger_ts, warmup_freeze_utc))

            ewma = p0
            for _ts, has_det, _usd in post_obs:
                ewma = self.ewma_alpha * (1.0 if has_det else 0.0) + (1.0 - self.ewma_alpha) * ewma

            se = math.sqrt(p0 * (1.0 - p0) / n_post)
            z_val = (obs_rate - p0) / se if se > 0.0 else 0.0
            exact_p = exact_binomial_upper_tail(k_post, n_post, p0)
            exposure = _estimate_excess_exposure(post_obs, p0)
            peer_cnt = self._peer_counts_for_alert(
                scac, fac, scope, vendor_facs, post_fac_counts, post_cohort_counts
            )
            attrib, peer_dec = _classify_drift_attribution(p0, obs_rate, peer_cnt)

            alert_seq += 1
            eff_alpha_equiv = min(1.0, 1.0 / key_thr) if key_thr > 0 else 0.0
            scope_label = (
                f"Vendor Rollup ({scac}, {n_facs} sparse facilities < N_min^KL)"
                if scope == "vendor_rollup"
                else f"Cohort {scac} @ {fac}"
            )
            explanation = (
                f"{scope_label}: DET incidence drifted from baseline "
                f"{p0 * 100:.1f}% to {obs_rate * 100:.1f}% across {n_post} post-warmup loads "
                f"(polynomial-SR {detector_label}: e={reported_e:.1f} >= thr={key_thr:.1f}, "
                f"M={m_total}, z={z_val:.2f}, attribution={attrib}, "
                f"est. incremental exposure=${exposure})."
            )
            alerts.append(
                DriftAlert(
                    alert_id=f"DRIFT-{alert_seq:04d}",
                    carrier_scac=scac,
                    facility_id=fac,
                    charge_code=ChargeCode.DETENTION,
                    window_days=max(1, (post_obs[-1][0] - post_obs[0][0]).days),
                    window_start_utc=post_obs[0][0],
                    window_end_utc=post_obs[-1][0],
                    first_triggered_utc=first_triggered_ts,
                    n_shipments=n_post,
                    baseline_rate=_q4(p0),
                    observed_rate=_q4(obs_rate),
                    ewma_value=_q4(ewma),
                    z_score=_q4(z_val),
                    exact_binomial_p=_q6(exact_p),
                    bonferroni_alpha=_q6(eff_alpha_equiv),
                    e_value=_q4(reported_e),
                    detector_mode=detector_label,
                    cohort_scope=scope,
                    attribution=attrib,
                    facility_peer_rate=peer_dec,
                    estimated_exposure_usd=exposure,
                    explanation=explanation,
                )
            )
        return alerts

    def _evaluate_e_process_mode(
        self,
        mode: Literal["e_bonferroni", "e_bh"],
        by_cohort: Mapping[tuple[str, str], list[tuple[datetime, bool, Decimal]]],
        eligible_cohorts: Sequence[tuple[tuple[str, str], list[tuple[datetime, bool, Decimal]]]],
        post_by_cohort: Mapping[tuple[str, str], list[tuple[datetime, bool, Decimal]]],
        warmup_freeze_utc: datetime,
        global_p0: float,
        n_warmup_total: int,
        facility_eb_params: Mapping[str, tuple[float, float]],
        post_fac_counts: Mapping[str, tuple[int, int]],
        post_cohort_counts: Mapping[tuple[str, str], tuple[int, int]],
    ) -> list[DriftAlert]:
        """Polynomial-restarting Shiryaev-Roberts Binomial e-Process with e-Bonferroni or e-BH."""
        cohort_traces: dict[
            tuple[str, str],
            tuple[
                float,
                list[tuple[datetime, bool, Decimal]],
                list[float],
                float,
                Literal["carrier_facility", "vendor_rollup"],
                int,
                tuple[str, ...],
            ],
        ] = {}
        e_score_by_cohort: dict[tuple[str, str], float] = {}
        warmup_counts: dict[tuple[str, str], int] = {}

        for key, cohort_obs in eligible_cohorts:
            _scac, fac = key
            p0 = self._cohort_baseline(fac, global_p0, n_warmup_total, facility_eb_params)
            post_obs = post_by_cohort.get(key, [])
            if len(post_obs) < self.min_cohort_shipments:
                continue
            warmup_counts[key] = max(0, len(by_cohort.get(key, cohort_obs)) - len(post_obs))
            outcomes = [row[1] for row in post_obs]
            trace = compute_binomial_e_process_trace(
                outcomes, p0, horizon_mode=self.horizon_mode
            )
            if not trace:
                continue
            stat_val = max(trace) if mode == "e_bonferroni" else trace[-1]
            obs_rate = sum(1 for row in post_obs if row[1]) / len(post_obs)
            cohort_traces[key] = (
                p0,
                post_obs,
                trace,
                stat_val,
                "carrier_facility",
                1,
                (fac,),
            )
            e_score_by_cohort[key] = stat_val if obs_rate > p0 else min(1.0, stat_val)

        return self._emit_e_process_alerts(
            mode=mode,
            detector_label=mode,
            cohort_traces=cohort_traces,
            e_score_by_hypothesis=e_score_by_cohort,
            warmup_counts=warmup_counts,
            warmup_freeze_utc=warmup_freeze_utc,
            post_fac_counts=post_fac_counts,
            post_cohort_counts=post_cohort_counts,
        )

    def _evaluate_hierarchical_e_process_mode(
        self,
        mode: Literal["e_bonferroni", "e_bh"],
        by_cohort: Mapping[tuple[str, str], list[tuple[datetime, bool, Decimal]]],
        post_by_cohort: Mapping[tuple[str, str], list[tuple[datetime, bool, Decimal]]],
        m_fine_candidates: int,
        warmup_freeze_utc: datetime,
        global_p0: float,
        n_warmup_total: int,
        facility_eb_params: Mapping[str, tuple[float, float]],
        is_homogeneous_collapse: bool,
        post_fac_counts: Mapping[str, tuple[int, int]],
        post_cohort_counts: Mapping[tuple[str, str], tuple[int, int]],
    ) -> list[DriftAlert]:
        """Two-tier KL-routed SR e-process: fine cohorts >= N_min^KL + vendor rollup < N_min^KL."""
        cohort_traces: dict[
            tuple[str, str],
            tuple[
                float,
                list[tuple[datetime, bool, Decimal]],
                list[float],
                float,
                Literal["carrier_facility", "vendor_rollup"],
                int,
                tuple[str, ...],
            ],
        ] = {}
        e_score_by_hypothesis: dict[tuple[str, str], float] = {}
        warmup_counts: dict[tuple[str, str], int] = {}

        m_cur = max(1, m_fine_candidates)
        for _pass in range(5):
            cohort_traces = {}
            e_score_by_hypothesis = {}
            warmup_counts = {}
            sparse_by_vendor: dict[str, list[tuple[datetime, str, bool, Decimal]]] = {}
            sparse_warmup_by_vendor: dict[str, int] = {}

            for (scac, fac), cohort_obs in sorted(by_cohort.items()):
                p0_fac = self._cohort_baseline(
                    fac, global_p0, n_warmup_total, facility_eb_params
                )
                p1_target = min(
                    0.85,
                    max(p0_fac * self.min_relative_uplift, p0_fac + self.rollup_kl_target_uplift),
                )
                n_kl = compute_kl_min_cohort_loads(
                    p0=p0_fac,
                    p1=p1_target,
                    m_cohorts=m_cur,
                    alpha=self.family_wise_alpha,
                    expected_drifting_k=1,
                )
                fine_floor = max(
                    self.min_cohort_shipments,
                    math.ceil(n_kl * self.rollup_kl_multiplier),
                )
                post_obs = post_by_cohort.get((scac, fac), [])
                w_cnt = max(0, len(cohort_obs) - len(post_obs))
                if len(cohort_obs) >= self.min_cohort_shipments and len(post_obs) >= fine_floor:
                    outcomes = [row[1] for row in post_obs]
                    trace = compute_binomial_e_process_trace(
                        outcomes, p0_fac, horizon_mode=self.horizon_mode
                    )
                    if not trace:
                        continue
                    stat_val = max(trace) if mode == "e_bonferroni" else trace[-1]
                    obs_rate = sum(1 for row in post_obs if row[1]) / len(post_obs)
                    key = (scac, fac)
                    warmup_counts[key] = w_cnt
                    cohort_traces[key] = (
                        p0_fac,
                        post_obs,
                        trace,
                        stat_val,
                        "carrier_facility",
                        1,
                        (fac,),
                    )
                    e_score_by_hypothesis[key] = (
                        stat_val if obs_rate > p0_fac else min(1.0, stat_val)
                    )
                else:
                    sparse_warmup_by_vendor[scac] = sparse_warmup_by_vendor.get(scac, 0) + w_cnt
                    bucket = sparse_by_vendor.setdefault(scac, [])
                    for ts, has_det, det_usd in post_obs:
                        bucket.append((ts, fac, has_det, det_usd))

            for scac, post_sparse in sorted(sparse_by_vendor.items()):
                post_sparse.sort(key=lambda r: r[0])
                if len(post_sparse) < self.min_cohort_shipments:
                    continue
                fac_counts: dict[str, int] = {}
                for _ts, fac, _hd, _usd in post_sparse:
                    fac_counts[fac] = fac_counts.get(fac, 0) + 1
                n_facs = len(fac_counts)
                z_scale = compute_rollup_herfindahl_z_scale(
                    fac_counts,
                    is_homogeneous_collapse=is_homogeneous_collapse,
                )

                outcomes_with_p0 = [
                    (
                        has_det,
                        self._cohort_baseline(
                            fac,
                            global_p0,
                            n_warmup_total,
                            facility_eb_params,
                            z_scale=z_scale,
                        ),
                    )
                    for _ts, fac, has_det, _usd in post_sparse
                ]
                trace = compute_heterogeneous_binomial_e_process_trace(
                    outcomes_with_p0, horizon_mode=self.horizon_mode
                )
                if not trace:
                    continue
                avg_p0 = sum(p0_i for _hd, p0_i in outcomes_with_p0) / len(outcomes_with_p0)
                obs_rate = sum(1 for _ts, _fac, hd, _usd in post_sparse if hd) / len(post_sparse)
                stat_val = max(trace) if mode == "e_bonferroni" else trace[-1]
                v_obs = [(ts, has_det, usd) for ts, _fac, has_det, usd in post_sparse]
                v_facs_tuple = tuple(sorted(fac_counts.keys()))
                if n_facs == 1:
                    only_fac = next(iter(fac_counts))
                    v_key = (scac, only_fac)
                    scope: Literal["carrier_facility", "vendor_rollup"] = "carrier_facility"
                else:
                    v_key = (scac, "VENDOR_ROLLUP")
                    scope = "vendor_rollup"
                warmup_counts[v_key] = sparse_warmup_by_vendor.get(scac, 0)
                cohort_traces[v_key] = (
                    avg_p0,
                    v_obs,
                    trace,
                    stat_val,
                    scope,
                    n_facs,
                    v_facs_tuple,
                )
                e_score_by_hypothesis[v_key] = (
                    stat_val if obs_rate > avg_p0 else min(1.0, stat_val)
                )

            m_next = max(1, len(e_score_by_hypothesis))
            if m_next == m_cur:
                break
            m_cur = m_next

        return self._emit_e_process_alerts(
            mode=mode,
            detector_label=f"hierarchical_{mode}",
            cohort_traces=cohort_traces,
            e_score_by_hypothesis=e_score_by_hypothesis,
            warmup_counts=warmup_counts,
            warmup_freeze_utc=warmup_freeze_utc,
            post_fac_counts=post_fac_counts,
            post_cohort_counts=post_cohort_counts,
        )

    def _run_binomial_cusum(
        self,
        post_obs: Sequence[tuple[datetime, bool, Decimal]],
        p0_null: float,
        m_eligible: int,
        warmup_freeze_utc: datetime,
        *,
        calibrated_horizon: bool = False,
    ) -> tuple[bool, datetime | None, float, float, float]:
        """Run Page (1954) multi-branch Binomial LLR CUSUM over post-warmup outcomes."""
        p1_grid = _build_alternative_grid(p0_null)
        n_branches = max(1, len(p1_grid))
        s_branches = [0.0] * n_branches
        if calibrated_horizon:
            # Horizon- and branch-union-calibrated Siegmund/Lorden log barrier:
            # accounts for zero-reset opportunities across expected_post_loads_per_cohort
            # and union across `n_branches` alternatives.
            n_h = max(20, self.expected_post_loads_per_cohort)
            h = math.log(float(n_branches * m_eligible * n_h) / self.family_wise_alpha)
        else:
            h = math.log(float(m_eligible) / self.family_wise_alpha)
        max_s = 0.0
        first_raw_ts: datetime | None = None
        first_post_freeze_ts: datetime | None = None
        ewma = p0_null

        for ts, has_det, _usd in post_obs:
            ewma = self.ewma_alpha * (1.0 if has_det else 0.0) + (1.0 - self.ewma_alpha) * ewma
            for j, p1 in enumerate(p1_grid):
                llr = (
                    math.log(p1 / p0_null)
                    if has_det
                    else math.log((1.0 - p1) / (1.0 - p0_null))
                )
                s_branches[j] = max(0.0, s_branches[j] + llr)
            s_t = max(s_branches)
            if s_t > max_s:
                max_s = s_t
            if s_t >= h:
                if first_raw_ts is None:
                    first_raw_ts = ts
                if first_post_freeze_ts is None and ts > warmup_freeze_utc:
                    first_post_freeze_ts = ts

        if max_s < h:
            return False, None, max_s, h, ewma
        assert first_raw_ts is not None
        first_triggered = (
            first_post_freeze_ts
            if first_post_freeze_ts is not None
            else min(post_obs[-1][0], max(first_raw_ts, warmup_freeze_utc))
        )
        return True, first_triggered, max_s, h, ewma

    def _run_bernoulli_ewma_chart(
        self,
        post_obs: Sequence[tuple[datetime, bool, Decimal]],
        p0_null: float,
        m_eligible: int,
        warmup_freeze_utc: datetime,
        *,
        calibrated_multiplicity: bool = False,
    ) -> tuple[bool, datetime | None, float, float, float]:
        """Run Roberts (1959) Bernoulli EWMA control chart (unadjusted or Bonferroni-calibrated)."""
        lam = self.ewma_alpha
        if calibrated_multiplicity:
            n_h = max(20, self.expected_post_loads_per_cohort)
            per_step_alpha = min(
                0.25,
                max(1e-12, self.family_wise_alpha / float(m_eligible * n_h)),
            )
            # Skewness-corrected Cornish-Fisher upper quantile for rare-Bernoulli EWMA
            z_norm = _STD_NORM.inv_cdf(1.0 - per_step_alpha)
            skew_ewma = (
                (1.0 - 2.0 * p0_null)
                / max(1e-6, math.sqrt(p0_null * (1.0 - p0_null)))
                * math.sqrt(lam * (2.0 - lam) / max(1e-6, 3.0 - 3.0 * lam + lam * lam))
            )
            limit_l = z_norm + (skew_ewma / 6.0) * (z_norm * z_norm - 1.0)
            burn_in = 5
        else:
            limit_l = self.z_threshold
            burn_in = 1

        z_ewma = p0_null
        triggered = False
        max_z_std = float("-inf")
        first_raw_ts: datetime | None = None
        first_post_freeze_ts: datetime | None = None
        asymp_var = p0_null * (1.0 - p0_null) * (lam / max(1e-9, 2.0 - lam))

        for step_t, (ts, has_det, _usd) in enumerate(post_obs, start=1):
            z_ewma = lam * (1.0 if has_det else 0.0) + (1.0 - lam) * z_ewma
            if calibrated_multiplicity:
                # Asymptotic steady-state variance + burn-in prevents step-1 rare-event false alarms
                var_t = asymp_var
            else:
                var_t = asymp_var * (1.0 - (1.0 - lam) ** (2 * step_t))
            std_t = math.sqrt(max(1e-12, var_t))
            if step_t < burn_in:
                continue
            ucl_t = p0_null + limit_l * std_t
            z_std = (z_ewma - p0_null) / std_t
            if z_std > max_z_std:
                max_z_std = z_std
            if z_ewma >= ucl_t:
                triggered = True
                if first_raw_ts is None:
                    first_raw_ts = ts
                if first_post_freeze_ts is None and ts > warmup_freeze_utc:
                    first_post_freeze_ts = ts

        if not triggered:
            return False, None, z_ewma, max(0.0, max_z_std), limit_l
        assert first_raw_ts is not None
        first_triggered = (
            first_post_freeze_ts
            if first_post_freeze_ts is not None
            else min(post_obs[-1][0], max(first_raw_ts, warmup_freeze_utc))
        )
        return True, first_triggered, z_ewma, max_z_std, limit_l

    def _evaluate_spc_mode(
        self,
        mode: Literal["cusum", "cusum_calibrated", "ewma_chart", "ewma_calibrated"],
        eligible_cohorts: Sequence[tuple[tuple[str, str], list[tuple[datetime, bool, Decimal]]]],
        post_by_cohort: Mapping[tuple[str, str], list[tuple[datetime, bool, Decimal]]],
        m_eligible: int,
        warmup_freeze_utc: datetime,
        global_p0: float,
        n_warmup_total: int,
        facility_eb_params: Mapping[str, tuple[float, float]],
        post_fac_counts: Mapping[str, tuple[int, int]],
        post_cohort_counts: Mapping[tuple[str, str], tuple[int, int]],
    ) -> list[DriftAlert]:
        """Evaluate sequential SPC comparators (naive & horizon/multiplicity-calibrated)."""
        alerts: list[DriftAlert] = []
        alert_seq = 0

        for (scac, fac), _cohort_obs in eligible_cohorts:
            post_obs = post_by_cohort.get((scac, fac), [])
            if len(post_obs) < self.min_cohort_shipments:
                continue
            p0_null = (
                self._cohort_baseline(fac, global_p0, n_warmup_total, facility_eb_params)
                if self.baseline_mode == "facility_stratified"
                else global_p0
            )
            n_post = len(post_obs)
            k_post = sum(1 for row in post_obs if row[1])
            obs_rate = k_post / n_post
            exact_p = exact_binomial_upper_tail(k_post, n_post, p0_null)
            exposure = _estimate_excess_exposure(post_obs, p0_null)

            bonf_alpha: Decimal | None = None
            if mode in {"cusum", "cusum_calibrated"}:
                is_cal = mode == "cusum_calibrated"
                triggered, first_triggered_ts, max_s, h, ewma_val = self._run_binomial_cusum(
                    post_obs=post_obs,
                    p0_null=p0_null,
                    m_eligible=m_eligible,
                    warmup_freeze_utc=warmup_freeze_utc,
                    calibrated_horizon=is_cal,
                )
                if not triggered:
                    continue
                se = math.sqrt(p0_null * (1.0 - p0_null) / n_post)
                z_score_val = (obs_rate - p0_null) / se if se > 0.0 else 0.0
                bonf_alpha = _q6(math.exp(-h))
                stat_desc = (
                    f"{mode} S_max={max_s:.2f} >= h={h:.2f}, M={m_eligible}, z={z_score_val:.2f}"
                )
            else:
                is_cal = mode == "ewma_calibrated"
                triggered, first_triggered_ts, ewma_val, z_score_val, eff_l = (
                    self._run_bernoulli_ewma_chart(
                        post_obs=post_obs,
                        p0_null=p0_null,
                        m_eligible=m_eligible,
                        warmup_freeze_utc=warmup_freeze_utc,
                        calibrated_multiplicity=is_cal,
                    )
                )
                if not triggered:
                    continue
                stat_desc = (
                    f"{mode} EWMA={ewma_val:.3f}, max_z={z_score_val:.2f} >= "
                    f"L={eff_l:.2f}, lam={self.ewma_alpha:.2f}"
                )

            peer_cnt = self._peer_counts_for_alert(
                scac, fac, "carrier_facility", (fac,), post_fac_counts, post_cohort_counts
            )
            attrib, peer_dec = _classify_drift_attribution(p0_null, obs_rate, peer_cnt)

            alert_seq += 1
            explanation = (
                f"Cohort {scac} @ {fac}: DET incidence drifted from baseline "
                f"{p0_null * 100:.1f}% to {obs_rate * 100:.1f}% across {n_post} post-warmup loads "
                f"({stat_desc}, attribution={attrib}, est. incremental exposure=${exposure})."
            )
            alerts.append(
                DriftAlert(
                    alert_id=f"DRIFT-{alert_seq:04d}",
                    carrier_scac=scac,
                    facility_id=fac,
                    charge_code=ChargeCode.DETENTION,
                    window_days=max(1, (post_obs[-1][0] - post_obs[0][0]).days),
                    window_start_utc=post_obs[0][0],
                    window_end_utc=post_obs[-1][0],
                    first_triggered_utc=first_triggered_ts,
                    n_shipments=n_post,
                    baseline_rate=_q4(p0_null),
                    observed_rate=_q4(obs_rate),
                    ewma_value=_q4(ewma_val),
                    z_score=_q4(z_score_val),
                    exact_binomial_p=_q6(exact_p),
                    bonferroni_alpha=bonf_alpha,
                    e_value=None,  # M-6 Fix: CUSUM/EWMA statistics are not valid e-values
                    detector_mode=mode,
                    attribution=attrib,
                    facility_peer_rate=peer_dec,
                    estimated_exposure_usd=exposure,
                    explanation=explanation,
                )
            )

        return alerts
