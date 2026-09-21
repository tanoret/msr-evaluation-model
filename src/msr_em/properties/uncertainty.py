"""Uncertainty-bearing property values.

Every number that leaves :mod:`msr_em.properties` is wrapped in an :class:`UncertainValue`.
The type exists to make two failure modes impossible:

1. **Unsourced uncertainty.** A ``sigma`` without a ``source`` is a fabricated error bar.
   ``step3_engine._state_uncertainty_pcm`` reports ``keff_sigma_pcm = 1.1e5 / sqrt(N)`` --- a Monte
   Carlo statistical estimator --- for what is actually a deterministic branch-table interpolation.
   The validator below rejects that pattern at construction time: a non-``None`` ``sigma`` requires a
   non-empty ``source``.
2. **Silent extrapolation.** Correlations are fitted over a finite temperature window. Evaluating one
   outside its window is a modelling decision and must be visible, so
   :meth:`UncertainValue.check_range` emits :class:`PropertyRangeWarning` rather than returning a
   number as if nothing happened. ``pyproject.toml`` promotes that warning to an error under pytest.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass, replace


class PropertyRangeWarning(UserWarning):
    """Raised as a warning when a property correlation is evaluated outside its validity range.

    Promoted to an error in the test suite (see ``filterwarnings`` in ``pyproject.toml``) so that
    silent extrapolation cannot survive a test run. Tests that deliberately extrapolate use
    ``pytest.warns(PropertyRangeWarning)``.
    """


@dataclass(frozen=True, slots=True)
class UncertainValue:
    """A single property value with its unit, uncertainty, provenance and validity window.

    Parameters
    ----------
    value:
        The evaluated magnitude in ``unit``.
    unit:
        SI unit string, e.g. ``"kg/m3"`` or ``"W/(m K)"``.
    sigma:
        One-standard-deviation absolute uncertainty in ``unit``, or ``None`` when no uncertainty has
        been established. Supplying ``sigma`` obliges the caller to supply ``source``.
    source:
        A :mod:`msr_em.properties.citations` key, or a human-readable provenance string that names
        the document the number came from.
    T_range_k:
        ``(low, high)`` validity window in kelvin for the correlation that produced ``value``.
    method:
        How the number was obtained, e.g. ``"digitised_from_asme_iii_5_HBB_I_14_1"`` or
        ``"estimated_by_analogy"``. Present so that weakly-supported values are self-declaring.
    """

    value: float
    unit: str
    sigma: float | None = None
    source: str | None = None
    T_range_k: tuple[float, float] | None = None
    method: str | None = None

    def __post_init__(self) -> None:
        if self.sigma is not None:
            if not isinstance(self.sigma, float | int):
                raise ValueError("sigma must be a real number or None.")
            if self.sigma < 0.0:
                raise ValueError("sigma must be non-negative.")
            if self.source is None or not str(self.source).strip():
                raise ValueError(
                    "An UncertainValue with a sigma requires a non-empty source. "
                    "An uncertainty without provenance is a fabricated error bar."
                )
        if self.T_range_k is not None:
            low, high = self.T_range_k
            if not high > low:
                raise ValueError(f"T_range_k must be increasing, got {self.T_range_k!r}.")

    @property
    def relative_sigma(self) -> float | None:
        """``sigma / |value|``, or ``None`` when either sigma is absent or value is zero."""
        if self.sigma is None or self.value == 0.0:
            return None
        return float(self.sigma / abs(self.value))

    def in_range(self, temperature_k: float) -> bool:
        """True when ``temperature_k`` lies inside the declared validity window (or none is declared)."""
        if self.T_range_k is None:
            return True
        low, high = self.T_range_k
        return bool(low <= temperature_k <= high)

    def check_range(self, temperature_k: float, label: str = "property") -> UncertainValue:
        """Emit :class:`PropertyRangeWarning` when ``temperature_k`` is outside the validity window.

        Returns ``self`` so the call can be chained inside an evaluator.
        """
        if not self.in_range(temperature_k):
            assert self.T_range_k is not None  # in_range only returns False when a window exists
            low, high = self.T_range_k
            warnings.warn(
                f"{label}: evaluated at T = {temperature_k:.1f} K, outside the validity range "
                f"[{low:.1f}, {high:.1f}] K of source {self.source!r}. The value is an extrapolation.",
                PropertyRangeWarning,
                stacklevel=3,
            )
        return self

    def with_value(self, value: float, *, sigma: float | None = None) -> UncertainValue:
        """Return a copy carrying a new ``value`` (and optionally a new ``sigma``), keeping provenance."""
        return replace(self, value=float(value), sigma=self.sigma if sigma is None else float(sigma))

    def __str__(self) -> str:
        if self.sigma is None:
            return f"{self.value:.6g} {self.unit}"
        return f"{self.value:.6g} +/- {self.sigma:.3g} {self.unit}"


def combine_relative_sigma(*values: UncertainValue) -> float | None:
    """Root-sum-square of the relative sigmas of ``values``; ``None`` when none of them has one.

    Used for derived quantities (``nu = mu / rho``, ``Pr = cp mu / k``) where first-order propagation
    of independent relative errors is the honest thing to report.
    """
    total = 0.0
    seen = False
    for item in values:
        rel = item.relative_sigma
        if rel is None:
            continue
        seen = True
        total += rel * rel
    if not seen:
        return None
    return float(total**0.5)
