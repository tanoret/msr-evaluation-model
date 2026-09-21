"""
Variance-based sensitivity analysis for MSR EM reduced-order models.

Uses Latin Hypercube Sampling (LHS) with normalized squared Standardized
Regression Coefficients (SRC²) as a first-order Sobol proxy.  For the
quasi-linear reduced-order models in this platform, SRC² is a reliable
approximation of first-order Sobol indices and is guaranteed to sum to 1,
making it ideal for stacked-area "sensitivity budget" plots over time.

Reference: Saltelli et al. (2008) "Global Sensitivity Analysis: The Primer".
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from .plot_config import COLOR_SCALE_CATEGORICAL, _hex_to_rgba

# ── Data types ────────────────────────────────────────────────────────────────


@dataclass
class UncertainParam:
    name: str
    label: str
    nominal: float
    lower: float
    upper: float
    description: str = ""
    units: str = ""


# ── Sampling & statistics ─────────────────────────────────────────────────────


def _lhs(n: int, k: int, rng: np.random.Generator) -> np.ndarray:
    """Latin Hypercube samples, unit hypercube [0,1]^k, shape (n, k)."""
    samples = np.empty((n, k))
    for j in range(k):
        perm = rng.permutation(n)
        samples[:, j] = (perm + rng.uniform(size=n)) / n
    return samples


def _scale(unit: np.ndarray, params: list[UncertainParam]) -> np.ndarray:
    out = np.empty_like(unit)
    for j, p in enumerate(params):
        out[:, j] = p.lower + unit[:, j] * (p.upper - p.lower)
    return out


def _rolling_mean(arr: np.ndarray, w: int) -> np.ndarray:
    """Edge-padded uniform rolling mean, pure numpy."""
    if w <= 1 or len(arr) < w:
        return arr
    cumsum = np.cumsum(np.concatenate(([0.0], arr)))
    out = (cumsum[w:] - cumsum[:-w]) / w
    pad_l = (len(arr) - len(out)) // 2
    pad_r = len(arr) - len(out) - pad_l
    return np.pad(out, (pad_l, pad_r), mode="edge")


def _src2_row(X: np.ndarray, y: np.ndarray) -> np.ndarray:
    """
    Normalized SRC² for a single scalar output y.
    Returns array of length k summing to 1.
    """
    Xs = (X - X.mean(0)) / np.clip(X.std(0), 1e-12, None)
    ys = y - y.mean()
    var_y = ys.var()
    if var_y < 1e-14:
        return np.full(X.shape[1], 1.0 / X.shape[1])
    ys /= np.sqrt(var_y)
    beta, *_ = np.linalg.lstsq(Xs, ys, rcond=None)
    b2 = beta**2
    total = b2.sum()
    if total < 1e-12:
        return np.full(X.shape[1], 1.0 / X.shape[1])
    return b2 / total


def compute_sensitivity(
    X_phys: np.ndarray,
    Y: np.ndarray,
    param_names: list[str],
    times: np.ndarray,
    smooth_window: int = 20,
) -> pd.DataFrame:
    """
    Compute normalized SRC² at every time step.

    Parameters
    ----------
    X_phys : (n_samples, k) physical parameter matrix
    Y      : (n_samples, T) output time series matrix
    param_names : length-k list of column names
    times  : length-T time vector
    smooth_window : rolling-mean window applied after SRC² computation

    Returns
    -------
    DataFrame with columns = param_names + ["time_s"]
    """
    T = Y.shape[1]
    k = len(param_names)
    mat = np.zeros((T, k))
    for t in range(T):
        mat[t] = _src2_row(X_phys, Y[:, t])

    if smooth_window > 1:
        for j in range(k):
            mat[:, j] = _rolling_mean(mat[:, j], smooth_window)
        # Re-normalise after smoothing (ensure row sums == 1)
        row_sum = mat.sum(axis=1, keepdims=True).clip(min=1e-12)
        mat /= row_sum

    df = pd.DataFrame(mat, columns=param_names)
    df["time_s"] = times
    return df


# ── Uncertain parameter definitions ──────────────────────────────────────────


def simulation_uncertain_params(package: Any) -> list[UncertainParam]:
    """Uncertain physical parameters for the Simulation Lab reduced-order model."""
    d = package.simulation_defaults
    return [
        UncertainParam(
            "nominal_power_mwth",
            "Nominal thermal power",
            d.nominal_power_mwth,
            d.nominal_power_mwth * 0.93,
            d.nominal_power_mwth * 1.07,
            "Rated thermal output uncertainty",
            "MWth",
        ),
        UncertainParam(
            "negative_temp_feedback_pcm_per_c",
            "Temp. feedback coefficient",
            d.negative_temp_feedback_pcm_per_c,
            d.negative_temp_feedback_pcm_per_c * 0.80,
            d.negative_temp_feedback_pcm_per_c * 1.20,
            "Doppler + density feedback magnitude uncertainty",
            "pcm/°C",
        ),
        UncertainParam(
            "primary_heat_transfer_mw_per_c",
            "Primary HX transfer coeff.",
            d.primary_heat_transfer_mw_per_c,
            d.primary_heat_transfer_mw_per_c * 0.80,
            d.primary_heat_transfer_mw_per_c * 1.20,
            "Primary heat-exchanger UA uncertainty",
            "MW/°C",
        ),
        UncertainParam(
            "sink_heat_transfer_mw_per_c",
            "Sink HX transfer coeff.",
            d.sink_heat_transfer_mw_per_c,
            d.sink_heat_transfer_mw_per_c * 0.80,
            d.sink_heat_transfer_mw_per_c * 1.20,
            "Secondary / ultimate-sink heat-exchanger UA uncertainty",
            "MW/°C",
        ),
        UncertainParam(
            "nominal_primary_flow_kg_s",
            "Primary loop flow",
            d.nominal_primary_flow_kg_s,
            d.nominal_primary_flow_kg_s * 0.92,
            d.nominal_primary_flow_kg_s * 1.08,
            "Nominal primary salt mass-flow rate uncertainty",
            "kg/s",
        ),
        UncertainParam(
            "fuel_thermal_capacity_mj_per_c",
            "Fuel thermal capacity",
            d.fuel_thermal_capacity_mj_per_c,
            d.fuel_thermal_capacity_mj_per_c * 0.85,
            d.fuel_thermal_capacity_mj_per_c * 1.15,
            "Primary-loop salt + structure heat capacity uncertainty",
            "MJ/°C",
        ),
    ]


def step3_uncertain_params(bundle: Any) -> list[UncertainParam]:
    """Uncertain config parameters for Step 3 neutronics / kinetics sensitivity."""
    cfg = bundle.config
    tc, ch, ki = cfg.transient, cfg.chemistry, cfg.kinetics
    return [
        UncertainParam(
            "reactivity_step_pcm",
            "Reactivity insertion magnitude",
            tc.reactivity_step_pcm,
            tc.reactivity_step_pcm * 0.70,
            tc.reactivity_step_pcm * 1.30,
            "Uncertain magnitude of initiating reactivity event",
            "pcm",
        ),
        UncertainParam(
            "load_follow_target_frac",
            "Load-follow demand target",
            tc.load_follow_target_frac,
            tc.load_follow_target_frac * 0.85,
            tc.load_follow_target_frac * 1.15,
            "Uncertain final demand set-point",
            "pu",
        ),
        UncertainParam(
            "offgas_stripping_factor",
            "Off-gas stripping efficiency",
            ch.offgas_stripping_factor,
            max(0.1, ch.offgas_stripping_factor * 0.60),
            ch.offgas_stripping_factor * 1.40,
            "Noble-gas removal efficiency (covers sparger / cover-gas uncertainty)",
            "",
        ),
        UncertainParam(
            "holdup_volume_m3",
            "Off-gas holdup volume",
            ch.holdup_volume_m3,
            max(0.5, ch.holdup_volume_m3 * 0.60),
            ch.holdup_volume_m3 * 1.40,
            "Cover-gas / holdup-vessel design volume uncertainty",
            "m³",
        ),
        UncertainParam(
            "cleanup_factor",
            "Salt cleanup factor",
            ch.cleanup_factor,
            max(0.1, ch.cleanup_factor * 0.70),
            ch.cleanup_factor * 1.30,
            "Online processing / cleanup efficiency uncertainty",
            "",
        ),
        UncertainParam(
            "branch_refresh_threshold_pcm",
            "Branch refresh threshold",
            ki.branch_refresh_threshold_pcm,
            ki.branch_refresh_threshold_pcm * 0.50,
            ki.branch_refresh_threshold_pcm * 2.00,
            "Feedback interpolation refresh threshold (numerical model fidelity)",
            "pcm",
        ),
    ]


def step4_uncertain_params(bundle: Any) -> list[UncertainParam]:
    """Uncertain config parameters for Step 4 thermal-hydraulics sensitivity."""
    cfg = bundle.config
    h, t, m = cfg.hydraulics, cfg.thermal, cfg.mechanics
    return [
        UncertainParam(
            "friction_multiplier",
            "Pipe friction multiplier",
            h.friction_multiplier,
            max(0.30, h.friction_multiplier * 0.70),
            h.friction_multiplier * 1.50,
            "Darcy friction-factor / form-loss uncertainty",
            "",
        ),
        UncertainParam(
            "fouling_fraction",
            "HX fouling fraction",
            max(0.01, h.fouling_fraction),
            0.0,
            min(0.60, h.fouling_fraction + 0.10),
            "Heat-exchanger fouling build-up uncertainty",
            "",
        ),
        UncertainParam(
            "pump_coastdown_time_s",
            "Pump coastdown time",
            h.pump_coastdown_time_s,
            h.pump_coastdown_time_s * 0.75,
            h.pump_coastdown_time_s * 1.25,
            "Pump inertia / motor rundown time-constant uncertainty",
            "s",
        ),
        UncertainParam(
            "decay_heat_multiplier",
            "Decay heat multiplier",
            t.decay_heat_multiplier,
            t.decay_heat_multiplier * 0.88,
            t.decay_heat_multiplier * 1.12,
            "ANS-5.1 / fission-product decay-heat curve multiplier",
            "",
        ),
        UncertainParam(
            "fatigue_damage_scale",
            "Fatigue damage scale",
            m.fatigue_damage_scale,
            m.fatigue_damage_scale * 0.60,
            m.fatigue_damage_scale * 1.60,
            "Thermal-fatigue damage accumulation rate uncertainty",
            "",
        ),
        UncertainParam(
            "roughness_multiplier",
            "Surface roughness multiplier",
            h.roughness_multiplier,
            max(0.30, h.roughness_multiplier * 0.70),
            h.roughness_multiplier * 1.50,
            "Equivalent sand roughness / surface finish uncertainty",
            "",
        ),
    ]


# ── Model runners ─────────────────────────────────────────────────────────────


def run_simulation_sensitivity(
    package: Any,
    config: Any,
    params: list[UncertainParam],
    qoi_col: str,
    n_samples: int = 60,
    seed: int = 42,
    smooth_window: int = 20,
    progress_cb: Any | None = None,
) -> pd.DataFrame | None:
    """Run Simulation Lab sensitivity: perturb SimulationDefaults, re-run ODE."""
    from .simulation import simulate_case

    rng = np.random.default_rng(seed)
    X_unit = _lhs(n_samples, len(params), rng)
    X_phys = _scale(X_unit, params)

    rows: list[np.ndarray] = []
    for i in range(n_samples):
        if progress_cb is not None:
            progress_cb((i + 1) / n_samples)
        updates = {p.name: float(X_phys[i, j]) for j, p in enumerate(params)}
        try:
            pert_def = package.simulation_defaults.model_copy(update=updates)
            pert_pkg = package.model_copy(update={"simulation_defaults": pert_def})
            frame, _, _ = simulate_case(pert_pkg, config)
            if qoi_col not in frame.columns:
                return None
            rows.append(frame[["time_s", qoi_col]].values)
        except Exception:
            continue

    if len(rows) < max(len(params) + 2, 10):
        return None

    times = rows[0][:, 0]
    Y = np.stack([r[:, 1] for r in rows])
    return compute_sensitivity(X_phys, Y, [p.name for p in params], times, smooth_window)


def run_step3_sensitivity(
    scope: Any,
    package: Any,
    base_cfg: Any,
    params: list[UncertainParam],
    qoi_col: str,
    n_samples: int = 40,
    seed: int = 42,
    smooth_window: int = 15,
    bundle: Any | None = None,
    progress_cb: Any | None = None,
) -> pd.DataFrame | None:
    """Run Step 3 sensitivity: perturb transient/chemistry/kinetics config, re-run transient only.

    When *bundle* is provided (the already-computed Step 3 result), the expensive
    synthesis / branch-library / state-point / depletion / OpenMC steps are skipped
    entirely.  Only ``run_transient_case`` is called per sample, giving ~10× speedup.
    """
    from .step3_engine import run_transient_case
    from .step3_models import Step3Config

    _STEP3_MAPPING: dict[str, tuple[str, str]] = {
        "reactivity_step_pcm": ("transient", "reactivity_step_pcm"),
        "load_follow_target_frac": ("transient", "load_follow_target_frac"),
        "offgas_stripping_factor": ("chemistry", "offgas_stripping_factor"),
        "holdup_volume_m3": ("chemistry", "holdup_volume_m3"),
        "cleanup_factor": ("chemistry", "cleanup_factor"),
        "branch_refresh_threshold_pcm": ("kinetics", "branch_refresh_threshold_pcm"),
    }

    rng = np.random.default_rng(seed)
    X_unit = _lhs(n_samples, len(params), rng)
    X_phys = _scale(X_unit, params)

    # Force fast surrogate mode for sensitivity sweeps
    fast_cfg_dict = base_cfg.model_dump()
    fast_cfg_dict["mode"] = "exploratory"
    fast_cfg_dict["monte_carlo"]["engine"] = "surrogate"

    # Pre-compute basis and control worth once — reused across all samples
    if bundle is not None:
        _basis = bundle.basis
        _control_worth = float(bundle.state_point.control_worth_pcm)
        _use_fast_path = True
    else:
        from .step3_engine import run_step3_analysis

        _basis = None
        _control_worth = 0.0
        _use_fast_path = False

    rows: list[np.ndarray] = []
    for i in range(n_samples):
        if progress_cb is not None:
            progress_cb((i + 1) / n_samples)
        cfg_dict = {k: (v.copy() if isinstance(v, dict) else v) for k, v in fast_cfg_dict.items()}
        for j, p in enumerate(params):
            if p.name in _STEP3_MAPPING:
                section, key = _STEP3_MAPPING[p.name]
                cfg_dict[section][key] = float(X_phys[i, j])
        try:
            cfg = Step3Config(**cfg_dict)
            if _use_fast_path:
                frame, *_ = run_transient_case(_basis, cfg, _control_worth)
            else:
                bnd = run_step3_analysis(scope, package, cfg)
                frame = bnd.transient_history
            if qoi_col not in frame.columns:
                return None
            rows.append(frame[["time_s", qoi_col]].values)
        except Exception:
            continue

    if len(rows) < max(len(params) + 2, 10):
        return None

    times = rows[0][:, 0]
    Y = np.stack([r[:, 1] for r in rows])
    return compute_sensitivity(X_phys, Y, [p.name for p in params], times, smooth_window)


def run_step4_sensitivity(
    scope: Any,
    package: Any,
    base_cfg: Any,
    params: list[UncertainParam],
    qoi_col: str,
    n_samples: int = 40,
    seed: int = 42,
    smooth_window: int = 15,
    step3_bundle: Any = None,
    _basis: Any | None = None,
    progress_cb: Any | None = None,
) -> pd.DataFrame | None:
    """Run Step 4 sensitivity: perturb hydraulics/thermal/mechanics config, re-run ODE.

    When *_basis* is provided (from the already-computed Step 4 bundle's ``.basis``),
    ``synthesize_step4_basis`` is skipped for every sample, giving a 2–3× speedup.
    """
    from .step4_engine import run_step4_analysis
    from .step4_models import Step4Config

    _STEP4_MAPPING: dict[str, tuple[str, str]] = {
        "friction_multiplier": ("hydraulics", "friction_multiplier"),
        "fouling_fraction": ("hydraulics", "fouling_fraction"),
        "pump_coastdown_time_s": ("hydraulics", "pump_coastdown_time_s"),
        "roughness_multiplier": ("hydraulics", "roughness_multiplier"),
        "decay_heat_multiplier": ("thermal", "decay_heat_multiplier"),
        "fatigue_damage_scale": ("mechanics", "fatigue_damage_scale"),
    }

    rng = np.random.default_rng(seed)
    X_unit = _lhs(n_samples, len(params), rng)
    X_phys = _scale(X_unit, params)

    fast_cfg_dict = base_cfg.model_dump()
    fast_cfg_dict["mode"] = "exploratory"

    rows: list[np.ndarray] = []
    for i in range(n_samples):
        if progress_cb is not None:
            progress_cb((i + 1) / n_samples)
        cfg_dict = {k: (v.copy() if isinstance(v, dict) else v) for k, v in fast_cfg_dict.items()}
        for j, p in enumerate(params):
            if p.name in _STEP4_MAPPING:
                section, key = _STEP4_MAPPING[p.name]
                cfg_dict[section][key] = float(X_phys[i, j])
        try:
            cfg = Step4Config(**cfg_dict)
            bnd = run_step4_analysis(scope, package, cfg, step3_bundle=step3_bundle, _basis=_basis)
            frame = bnd.thermal_history
            if qoi_col not in frame.columns:
                return None
            rows.append(frame[["time_s", qoi_col]].values)
        except Exception:
            continue

    if len(rows) < max(len(params) + 2, 10):
        return None

    times = rows[0][:, 0]
    Y = np.stack([r[:, 1] for r in rows])
    return compute_sensitivity(X_phys, Y, [p.name for p in params], times, smooth_window)


# ── Plotting ──────────────────────────────────────────────────────────────────


def plot_sensitivity_stack(
    sens_df: pd.DataFrame,
    params: list[UncertainParam],
    title: str,
    qoi_label: str,
) -> go.Figure:
    """
    Stacked-area sensitivity-budget chart.
    Each band shows the fraction of output variance attributed to one parameter.
    All bands sum to 1 at every time point.
    """
    fig = go.Figure()
    active = [p for p in params if p.name in sens_df.columns]
    for i, p in enumerate(active):
        hex_col = COLOR_SCALE_CATEGORICAL[i % len(COLOR_SCALE_CATEGORICAL)]
        fig.add_trace(
            go.Scatter(
                x=sens_df["time_s"],
                y=sens_df[p.name],
                name=p.label,
                stackgroup="one",
                mode="lines",
                line={"width": 0.8, "color": hex_col},
                fillcolor=_hex_to_rgba(hex_col, 0.70),
                hovertemplate=(f"<b>{p.label}</b><br>Time: %{{x:.1f}} s<br>Sensitivity: %{{y:.3f}}<extra></extra>"),
            )
        )
    fig.update_layout(
        title=f"{title}<br><sup>QoI: {qoi_label}  |  normalized SRC² (Sobol proxy, sums to 1)</sup>",
        template="plotly_white",
        height=460,
        margin={"l": 65, "r": 25, "t": 90, "b": 140},
        xaxis_title="Time (s)",
        yaxis={"title": "Sensitivity index", "range": [0, 1], "tickformat": ".0%"},
        legend={"orientation": "h", "yanchor": "top", "y": -0.22, "xanchor": "center", "x": 0.5},
        hovermode="x unified",
    )
    return fig


def plot_sensitivity_bar(
    sens_df: pd.DataFrame,
    params: list[UncertainParam],
    title: str,
    qoi_label: str,
) -> go.Figure:
    """
    Horizontal bar chart of time-averaged sensitivity indices.
    Complements the stacked-area chart with a single-number ranking view.
    """
    active = [p for p in params if p.name in sens_df.columns]
    means = [sens_df[p.name].mean() for p in active]
    total = sum(means) or 1.0
    fracs = [m / total for m in means]

    colors = [COLOR_SCALE_CATEGORICAL[i % len(COLOR_SCALE_CATEGORICAL)] for i in range(len(active))]
    fig = go.Figure(
        go.Bar(
            x=fracs,
            y=[p.label for p in active],
            orientation="h",
            marker_color=colors,
            text=[f"{f:.1%}" for f in fracs],
            textposition="outside",
            hovertemplate="%{y}: %{x:.3f}<extra></extra>",
        )
    )
    fig.update_layout(
        title=f"Time-averaged sensitivity ranking — {qoi_label}",
        template="plotly_white",
        height=60 + 45 * len(active),
        margin={"l": 65, "r": 80, "t": 65, "b": 50},
        xaxis={"title": "Mean sensitivity index", "tickformat": ".0%", "range": [0, max(fracs) * 1.25]},
        yaxis={"autorange": "reversed"},
    )
    return fig
