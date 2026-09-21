"""Evaluation of the tabulated property correlations in ``properties/data/*.yaml``.

The data files describe each property as a *named functional form* plus coefficients rather than as
Python expressions, for three reasons:

* a YAML change is reviewable as a diff, and a reviewer can check a coefficient against the cited
  table without reading Python;
* a form name is checkable, so a typo becomes a load-time error instead of a wrong number;
* the coefficients sit next to the ``source``, ``sigma``, ``T_range_k`` and ``method`` that qualify
  them, which is what stops the three-way disagreement recorded in ``CHANGELOG.md`` (the same salt
  cp appearing as 1.9, 1.8 and 1.65 kJ/kg-K in three modules) from recurring.

**Temperature is kelvin everywhere in this package.** The legacy engines work in Celsius and mix the
two (``step4_engine._salt_properties`` takes Celsius, ``step3_openmc`` assumes Kelvin), which is the
kind of ambiguity that produces a 273-unit error. Conversion happens once, at the boundary, in
:func:`msr_em.properties.salt`.

Three forms cover every correlation shipped here:

``power_series``
    ``scale * sum(c_i * T**p_i)``. Exponents may be negative or non-integer. Covers constants
    (``p = 0``), linear fits, and the Butland-Maddison graphite heat-capacity evaluation, which needs
    ``p`` from 1 down to -4.

``arrhenius``
    ``prefactor * exp(activation_k / T)``. The standard form for molten-salt dynamic viscosity.

``exponential``
    ``prefactor * exp(rate_per_k * T)``. Not a physically motivated form for viscosity, and present
    for one reason: the pre-P1 chloride viscosity fit had this shape, and transcribing it exactly is
    strictly better than refitting it onto an Arrhenius form. Refitting was tried and introduced
    55 % error at the low end of the validity window — a conversion artefact indistinguishable, to a
    later reader, from a real disagreement about the salt. An exact transcription of a poorly founded
    number keeps the poor foundation visible and adds no new error of its own.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import exp, isfinite
from typing import Any

from .citations import CITATIONS
from .uncertainty import UncertainValue

__all__ = ["Correlation", "CorrelationError", "parse_correlation"]


class CorrelationError(ValueError):
    """Raised when a YAML property entry is malformed or names an unknown form or citation."""


@dataclass(frozen=True, slots=True)
class Correlation:
    """One property of one material as a function of temperature.

    Attributes
    ----------
    form:
        ``"power_series"`` or ``"arrhenius"``.
    coefficients:
        For ``power_series``, the ``(c, p)`` pairs. For ``arrhenius``, ``((prefactor, 0.0),)`` with
        the activation temperature held in :attr:`activation_k`.
    activation_k:
        Arrhenius activation temperature in kelvin, for ``form="arrhenius"``.
    rate_per_k:
        Exponential rate in 1/K, for ``form="exponential"``.
    scale:
        Multiplier applied after summation, so that a source's own dimensionless fit can be
        transcribed verbatim and converted separately. Butland-Maddison is published in cal/g-K and
        carries ``scale: 4184.0``.
    unit, sigma, source, T_range_k, method:
        Passed straight through to :class:`~msr_em.properties.uncertainty.UncertainValue`.
    relative_sigma:
        When the source quotes a percentage rather than an absolute band, it is recorded here and
        converted to an absolute ``sigma`` at each evaluation temperature. This matters because a
        relative band on a quantity that varies with temperature is not a constant absolute band.
    """

    name: str
    form: str
    coefficients: tuple[tuple[float, float], ...]
    unit: str
    source: str
    scale: float = 1.0
    activation_k: float | None = None
    rate_per_k: float | None = None
    sigma: float | None = None
    relative_sigma: float | None = None
    T_range_k: tuple[float, float] | None = None
    method: str | None = None

    def __post_init__(self) -> None:
        if self.form not in {"power_series", "arrhenius", "exponential"}:
            raise CorrelationError(f"{self.name}: unknown correlation form {self.form!r}.")
        if self.form == "arrhenius" and self.activation_k is None:
            raise CorrelationError(f"{self.name}: the arrhenius form requires 'activation_k'.")
        if self.form == "exponential" and self.rate_per_k is None:
            raise CorrelationError(f"{self.name}: the exponential form requires 'rate_per_k'.")
        if not self.coefficients:
            raise CorrelationError(f"{self.name}: no coefficients.")
        if self.sigma is not None and self.relative_sigma is not None:
            raise CorrelationError(f"{self.name}: give either 'sigma' or 'relative_sigma', not both.")
        if self.relative_sigma is not None and self.relative_sigma < 0.0:
            raise CorrelationError(f"{self.name}: relative_sigma must be non-negative.")

    def _magnitude(self, temperature_k: float) -> float:
        if temperature_k <= 0.0:
            raise CorrelationError(f"{self.name}: temperature must be positive kelvin, got {temperature_k!r}.")
        if self.form == "arrhenius":
            assert self.activation_k is not None  # guaranteed by __post_init__
            prefactor = self.coefficients[0][0]
            return float(self.scale * prefactor * exp(self.activation_k / temperature_k))
        if self.form == "exponential":
            assert self.rate_per_k is not None  # guaranteed by __post_init__
            prefactor = self.coefficients[0][0]
            return float(self.scale * prefactor * exp(self.rate_per_k * temperature_k))
        total = 0.0
        for coefficient, power in self.coefficients:
            total += coefficient * temperature_k**power
        return float(self.scale * total)

    def derivative(self, temperature_k: float) -> float:
        """Analytic ``d(value)/dT`` at ``temperature_k``, in ``unit`` per kelvin.

        Differentiating analytically rather than by finite difference exists for one consumer:
        volumetric thermal expansion, ``beta = -(1/rho) drho/dT``. Deriving beta from the same
        coefficients that produce rho makes it impossible for the two to disagree, which is the
        failure the ``derived_from_density_correlation`` citation records. A finite difference would
        work numerically but would introduce a step-size choice that a reviewer would then have to
        audit.
        """
        if temperature_k <= 0.0:
            raise CorrelationError(f"{self.name}: temperature must be positive kelvin, got {temperature_k!r}.")
        if self.form == "arrhenius":
            assert self.activation_k is not None  # guaranteed by __post_init__
            return float(self._magnitude(temperature_k) * (-self.activation_k / temperature_k**2))
        if self.form == "exponential":
            assert self.rate_per_k is not None  # guaranteed by __post_init__
            return float(self._magnitude(temperature_k) * self.rate_per_k)
        total = 0.0
        for coefficient, power in self.coefficients:
            if power == 0.0:
                continue
            total += coefficient * power * temperature_k ** (power - 1.0)
        return float(self.scale * total)

    def evaluate(self, temperature_k: float) -> UncertainValue:
        """Evaluate at ``temperature_k``, warning if that is outside the declared validity window.

        The range check runs *after* construction so that the warning names the source, and the
        value is still returned: refusing to return a number would make the caller's error handling
        harder than the warning it is meant to prompt. ``pyproject.toml`` promotes
        :class:`~msr_em.properties.uncertainty.PropertyRangeWarning` to an error under pytest, so an
        extrapolation cannot pass CI unnoticed.
        """
        magnitude = self._magnitude(temperature_k)
        if not isfinite(magnitude):
            raise CorrelationError(f"{self.name}: evaluated to a non-finite value at T = {temperature_k} K.")
        sigma = self.sigma
        if self.relative_sigma is not None:
            sigma = abs(magnitude) * self.relative_sigma
        value = UncertainValue(
            value=magnitude,
            unit=self.unit,
            sigma=sigma,
            source=self.source,
            T_range_k=self.T_range_k,
            method=self.method,
        )
        return value.check_range(temperature_k, label=self.name)


def _coefficient_pairs(name: str, raw: Any) -> tuple[tuple[float, float], ...]:
    if not isinstance(raw, Sequence) or isinstance(raw, str | bytes):
        raise CorrelationError(f"{name}: 'terms' must be a list of [coefficient, power] pairs.")
    pairs: list[tuple[float, float]] = []
    for entry in raw:
        if not isinstance(entry, Sequence) or isinstance(entry, str | bytes) or len(entry) != 2:
            raise CorrelationError(f"{name}: each term must be a [coefficient, power] pair, got {entry!r}.")
        pairs.append((float(entry[0]), float(entry[1])))
    return tuple(pairs)


def parse_correlation(name: str, payload: Mapping[str, Any]) -> Correlation:
    """Build a :class:`Correlation` from one YAML property entry, validating as much as possible.

    ``source`` must be a key in :data:`msr_em.properties.citations.CITATIONS`. Resolving it here
    rather than at use time means an unciteable property cannot load at all, which is the
    load-bearing check: it is what prevents a number being added without provenance.
    """
    missing = [key for key in ("form", "unit", "source") if key not in payload]
    if missing:
        raise CorrelationError(f"{name}: missing required key(s) {missing}.")
    source_key = str(payload["source"])
    if source_key not in CITATIONS:
        raise CorrelationError(
            f"{name}: source {source_key!r} is not a registered citation key. "
            f"Add it to properties/citations.py first. Known: {', '.join(CITATIONS.keys_tuple())}"
        )
    form = str(payload["form"])
    coefficients: tuple[tuple[float, float], ...]
    if form == "arrhenius":
        if "prefactor" not in payload or "activation_k" not in payload:
            raise CorrelationError(f"{name}: the arrhenius form requires 'prefactor' and 'activation_k'.")
        coefficients = ((float(payload["prefactor"]), 0.0),)
    elif form == "exponential":
        if "prefactor" not in payload or "rate_per_k" not in payload:
            raise CorrelationError(f"{name}: the exponential form requires 'prefactor' and 'rate_per_k'.")
        coefficients = ((float(payload["prefactor"]), 0.0),)
    else:
        if "terms" not in payload:
            raise CorrelationError(f"{name}: the power_series form requires 'terms'.")
        coefficients = _coefficient_pairs(name, payload["terms"])

    window = payload.get("T_range_k")
    t_range: tuple[float, float] | None = None
    if window is not None:
        if not isinstance(window, Sequence) or len(window) != 2:
            raise CorrelationError(f"{name}: 'T_range_k' must be a [low, high] pair in kelvin.")
        t_range = (float(window[0]), float(window[1]))

    activation = payload.get("activation_k")
    rate = payload.get("rate_per_k")
    return Correlation(
        name=name,
        form=form,
        coefficients=coefficients,
        unit=str(payload["unit"]),
        source=str(CITATIONS[source_key]),
        scale=float(payload.get("scale", 1.0)),
        activation_k=None if activation is None else float(activation),
        rate_per_k=None if rate is None else float(rate),
        sigma=None if payload.get("sigma") is None else float(payload["sigma"]),
        relative_sigma=None if payload.get("relative_sigma") is None else float(payload["relative_sigma"]),
        T_range_k=t_range,
        method=None if payload.get("method") is None else str(payload["method"]),
    )
