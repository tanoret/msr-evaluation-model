"""Single source of truth for material properties.

This package existed before this module did, which meant nothing could import it. The data files,
the citation registry and the correlation parser were all present and correct, and
``from msr_em.properties import salt`` raised ``ImportError`` because there was no ``__init__.py``.
Every engine therefore kept its own inline constants, which is how the same salt specific heat came
to appear as 1.9, 1.8 and 1.65 kJ/(kg K) in three different modules, and how nuclear graphite came
to be modelled at its room-temperature specific heat while operating near 950 K.

The two public entry points are :func:`salt` and :func:`solid`. Both take **kelvin**. The legacy
engines work in Celsius; :func:`celsius` converts at the boundary so that the ambiguity lives in
exactly one place.

Every number returned is an :class:`~msr_em.properties.uncertainty.UncertainValue` carrying its unit,
its 1-sigma band, the citation it came from, and the temperature window over which that citation is
valid. A caller that wants a bare float must reach through ``.value``, which makes discarding the
provenance a visible act rather than the default one.

Derived quantities
------------------
Two properties are computed rather than tabulated, and both are marked with internal citations so
that they cannot be mistaken for measurements:

``thermal_expansion`` (salts)
    ``beta = -(1/rho) drho/dT``, evaluated from the same density coefficients cited for that salt.
    Tabulating beta independently would allow it to drift out of agreement with rho.

``prandtl``
    ``Pr = cp mu / k``, with the relative uncertainties of the three inputs combined in quadrature.
    Pr is where the property uncertainties actually bite: FLiNaK conductivity is uncertain by a
    factor approaching two, so a Pr quoted without a band is not a usable number.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Final

import yaml

from .citations import CITATIONS, Citation, CitationKind, CitationRegistry, citation, citation_keys, describe
from .correlations import Correlation, CorrelationError, parse_correlation
from .uncertainty import PropertyRangeWarning, UncertainValue, combine_relative_sigma

__all__ = [
    "ABSOLUTE_ZERO_C",
    "CITATIONS",
    "Citation",
    "CitationKind",
    "CitationRegistry",
    "Correlation",
    "CorrelationError",
    "MaterialNotFoundError",
    "PropertyNotFoundError",
    "PropertyRangeWarning",
    "SaltState",
    "SolidState",
    "UncertainValue",
    "celsius",
    "citation",
    "citation_keys",
    "combine_relative_sigma",
    "describe",
    "material_names",
    "parse_correlation",
    "salt",
    "salt_for_family",
    "salt_names",
    "solid",
    "solid_names",
]

#: Offset between the Celsius and kelvin scales, as a named constant so that no module has to
#: carry a bare ``273.15`` and no reader has to wonder whether ``273`` was intended.
ABSOLUTE_ZERO_C: Final[float] = 273.15

_DATA_DIR: Final[Path] = Path(__file__).parent / "data"
_SALT_FILE: Final[str] = "salts.yaml"
_SOLID_FILE: Final[str] = "solids.yaml"


class MaterialNotFoundError(KeyError):
    """Raised when a material name matches neither a key nor an alias in the data files."""


class PropertyNotFoundError(KeyError):
    """Raised when a material exists but does not tabulate the requested property.

    Distinct from :class:`MaterialNotFoundError` because the two call for different fixes: a missing
    material is a typo or an unsupported salt, whereas a missing property is a gap in the data file
    that someone has to go and transcribe.
    """


def celsius(temperature_c: float) -> float:
    """Convert Celsius to kelvin.

    Present so that the conversion appears once in the codebase. ``step4_engine`` works in Celsius
    and ``step3_openmc`` assumes kelvin; a scattered ``+ 273.15`` is how a 273-unit error gets in.
    """
    return float(temperature_c) + ABSOLUTE_ZERO_C


def _load(filename: str) -> dict[str, Any]:
    path = _DATA_DIR / filename
    if not path.is_file():
        raise FileNotFoundError(f"Property data file {path} is missing.")
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise CorrelationError(f"{path}: expected a mapping of material name to definition.")
    return payload


@cache
def _catalogue(filename: str) -> dict[str, dict[str, Any]]:
    """Materials from ``filename``, keyed by canonical name *and* by every declared alias.

    Aliases are resolved at load time rather than at lookup time so that a duplicate alias is a
    load-time error. Two materials silently claiming the same alias would make the property a
    function of dictionary ordering.
    """
    raw = _load(filename)
    resolved: dict[str, dict[str, Any]] = {}
    for name, definition in raw.items():
        if not isinstance(definition, dict):
            raise CorrelationError(f"{filename}: material {name!r} must be a mapping.")
        entry = dict(definition)
        entry["canonical_name"] = name
        keys = [str(name), *(str(alias) for alias in entry.get("aliases", ()))]
        for key in keys:
            normalised = key.strip().lower()
            if normalised in resolved and resolved[normalised]["canonical_name"] != name:
                other = resolved[normalised]["canonical_name"]
                raise CorrelationError(f"{filename}: {normalised!r} is claimed by both {other!r} and {name!r}.")
            resolved[normalised] = entry
    return resolved


def _lookup(filename: str, name: str) -> dict[str, Any]:
    catalogue = _catalogue(filename)
    key = str(name).strip().lower()
    try:
        return catalogue[key]
    except KeyError:
        canonical = sorted({entry["canonical_name"] for entry in catalogue.values()})
        raise MaterialNotFoundError(f"Unknown material {name!r} in {filename}. Known materials: {', '.join(canonical)}") from None


@cache
def _correlation(filename: str, material: str, prop: str) -> Correlation:
    entry = _lookup(filename, material)
    properties = entry.get("properties")
    if not isinstance(properties, dict) or prop not in properties:
        available = sorted(properties) if isinstance(properties, dict) else []
        raise PropertyNotFoundError(
            f"{entry['canonical_name']} does not tabulate {prop!r} in {filename}. Available: {', '.join(available)}"
        )
    return parse_correlation(f"{entry['canonical_name']}.{prop}", properties[prop])


def _evaluate(filename: str, material: str, prop: str, temperature_k: float, *, clamp_to_range: bool) -> UncertainValue:
    correlation = _correlation(filename, material, prop)
    target = temperature_k
    if clamp_to_range and correlation.T_range_k is not None:
        low, high = correlation.T_range_k
        target = min(max(temperature_k, low), high)
    value = correlation.evaluate(target)
    if target != temperature_k:
        # Record the substitution rather than hiding it. A transient that drains to ambient will ask
        # for salt properties at 400 K, far below any liquid-salt fit; evaluating the fit there would
        # return a nonsense (possibly negative) density. Holding the value at the window edge is a
        # defensible modelling choice, but only if it is stated.
        note = f"evaluated at {target:.1f} K, clamped from the requested {temperature_k:.1f} K to stay inside the cited validity window"
        method = note if value.method is None else f"{value.method}; {note}"
        value = UncertainValue(
            value=value.value,
            unit=value.unit,
            sigma=value.sigma,
            source=value.source,
            T_range_k=value.T_range_k,
            method=method,
        )
    return value


@dataclass(frozen=True, slots=True)
class SaltState:
    """Thermophysical state of one salt at one temperature, with provenance on every field."""

    name: str
    label: str
    temperature_k: float
    density: UncertainValue
    cp: UncertainValue
    viscosity: UncertainValue
    thermal_conductivity: UncertainValue
    thermal_expansion: UncertainValue
    prandtl: UncertainValue
    kinematic_viscosity: UncertainValue
    melting_point_k: float
    boiling_point_k: float
    confidence: str

    @property
    def temperature_c(self) -> float:
        """Evaluation temperature in Celsius, for the legacy engines."""
        return self.temperature_k - ABSOLUTE_ZERO_C

    @property
    def is_liquid(self) -> bool:
        """True when the evaluation temperature lies between the melting and boiling points."""
        return self.melting_point_k <= self.temperature_k <= self.boiling_point_k

    @property
    def margin_to_freezing_k(self) -> float:
        """Kelvin above the melting point. Negative means the salt is modelled as frozen."""
        return self.temperature_k - self.melting_point_k

    @property
    def margin_to_boiling_k(self) -> float:
        """Kelvin below the boiling point."""
        return self.boiling_point_k - self.temperature_k


@dataclass(frozen=True, slots=True)
class SolidState:
    """Thermophysical and mechanical state of one structural solid at one temperature.

    ``allowable_stress`` deserves specific caution: for Hastelloy N there is no ASME Section III
    Division 5 Class A allowable, because the alloy is not code-qualified for that service. The
    ``method`` field on the returned value says so. Read it before using the number in a margin
    statement.
    """

    name: str
    label: str
    temperature_k: float
    specific_heat: UncertainValue
    density: UncertainValue
    thermal_conductivity: UncertainValue
    thermal_expansion: UncertainValue
    youngs_modulus: UncertainValue
    poisson_ratio: UncertainValue
    allowable_stress: UncertainValue
    confidence: str

    @property
    def temperature_c(self) -> float:
        """Evaluation temperature in Celsius, for the legacy engines."""
        return self.temperature_k - ABSOLUTE_ZERO_C

    @property
    def youngs_modulus_gpa(self) -> float:
        """Young's modulus in GPa, the unit ``StructureNodeSpec`` uses."""
        return self.youngs_modulus.value / 1.0e9

    @property
    def allowable_stress_mpa(self) -> float:
        """Allowable stress in MPa, the unit ``StructureNodeSpec`` uses."""
        return self.allowable_stress.value / 1.0e6


def _thermal_expansion_from_density(
    material: str, temperature_k: float, density: UncertainValue, *, clamp_to_range: bool
) -> UncertainValue:
    """Volumetric thermal expansion ``beta = -(1/rho) drho/dT`` from the cited density fit."""
    correlation = _correlation(_SALT_FILE, material, "density")
    target = temperature_k
    if clamp_to_range and correlation.T_range_k is not None:
        low, high = correlation.T_range_k
        target = min(max(temperature_k, low), high)
    slope = correlation.derivative(target)
    beta = -slope / density.value if density.value != 0.0 else 0.0
    # beta inherits the density band. The derivative of a linear fit is a single coefficient whose
    # own uncertainty the sources do not quote, so propagating the density relative band is the
    # least-wrong available choice and is recorded as derived, not measured.
    relative = density.relative_sigma
    return UncertainValue(
        value=float(beta),
        unit="1/K",
        sigma=None if relative is None else abs(beta) * relative,
        source=str(CITATIONS["derived_from_density_correlation"]),
        T_range_k=correlation.T_range_k,
        method="analytic_derivative_of_the_cited_density_correlation",
    )


def salt(name: str, temperature_k: float, *, clamp_to_range: bool = False) -> SaltState:
    """Thermophysical state of ``name`` at ``temperature_k`` kelvin.

    Parameters
    ----------
    name:
        A canonical salt key or alias from ``data/salts.yaml``: ``flibe``, ``flinak``,
        ``nacl_mgcl2``, ``kcl_zrcl4`` and their aliases.
    temperature_k:
        Evaluation temperature in **kelvin**. Use :func:`celsius` to convert.
    clamp_to_range:
        When ``True``, hold each correlation at the edge of its cited validity window instead of
        extrapolating past it, and record that substitution in the returned ``method``. Transient
        engines want this: a drain-down passes through temperatures where a liquid-salt density fit
        would return a negative number. Steady-state callers should leave it ``False`` so that an
        out-of-range request raises :class:`PropertyRangeWarning` and gets noticed.
    """
    entry = _lookup(_SALT_FILE, name)
    canonical = str(entry["canonical_name"])
    density = _evaluate(_SALT_FILE, canonical, "density", temperature_k, clamp_to_range=clamp_to_range)
    cp = _evaluate(_SALT_FILE, canonical, "specific_heat", temperature_k, clamp_to_range=clamp_to_range)
    viscosity = _evaluate(_SALT_FILE, canonical, "viscosity", temperature_k, clamp_to_range=clamp_to_range)
    conductivity = _evaluate(_SALT_FILE, canonical, "thermal_conductivity", temperature_k, clamp_to_range=clamp_to_range)
    expansion = _thermal_expansion_from_density(canonical, temperature_k, density, clamp_to_range=clamp_to_range)

    prandtl_value = cp.value * viscosity.value / conductivity.value
    prandtl_relative = combine_relative_sigma(cp, viscosity, conductivity)
    prandtl = UncertainValue(
        value=float(prandtl_value),
        unit="dimensionless",
        sigma=None if prandtl_relative is None else abs(prandtl_value) * prandtl_relative,
        source="derived: Pr = cp*mu/k from the three cited correlations for this salt",
        T_range_k=cp.T_range_k,
        method="product_of_cited_correlations_with_relative_bands_combined_in_quadrature",
    )
    nu_value = viscosity.value / density.value
    nu_relative = combine_relative_sigma(viscosity, density)
    kinematic = UncertainValue(
        value=float(nu_value),
        unit="m2/s",
        sigma=None if nu_relative is None else abs(nu_value) * nu_relative,
        source="derived: nu = mu/rho from the two cited correlations for this salt",
        T_range_k=viscosity.T_range_k,
        method="quotient_of_cited_correlations_with_relative_bands_combined_in_quadrature",
    )
    return SaltState(
        name=canonical,
        label=str(entry.get("label", canonical)),
        temperature_k=float(temperature_k),
        density=density,
        cp=cp,
        viscosity=viscosity,
        thermal_conductivity=conductivity,
        thermal_expansion=expansion,
        prandtl=prandtl,
        kinematic_viscosity=kinematic,
        melting_point_k=float(entry["melting_point_k"]),
        boiling_point_k=float(entry["boiling_point_k"]),
        confidence=str(entry.get("confidence", "unspecified")),
    )


def solid(name: str, temperature_k: float, *, clamp_to_range: bool = False) -> SolidState:
    """Thermophysical and mechanical state of structural solid ``name`` at ``temperature_k`` kelvin.

    ``name`` is a key or alias from ``data/solids.yaml``: ``graphite``, ``hastelloy_n``.
    See :func:`salt` for the meaning of ``clamp_to_range``.
    """
    entry = _lookup(_SOLID_FILE, name)
    canonical = str(entry["canonical_name"])

    def field(prop: str) -> UncertainValue:
        return _evaluate(_SOLID_FILE, canonical, prop, temperature_k, clamp_to_range=clamp_to_range)

    return SolidState(
        name=canonical,
        label=str(entry.get("label", canonical)),
        temperature_k=float(temperature_k),
        specific_heat=field("specific_heat"),
        density=field("density"),
        thermal_conductivity=field("thermal_conductivity"),
        thermal_expansion=field("thermal_expansion"),
        youngs_modulus=field("youngs_modulus"),
        poisson_ratio=field("poisson_ratio"),
        allowable_stress=field("allowable_stress"),
        confidence=str(entry.get("confidence", "unspecified")),
    )


#: Representative salt for each ``msr_scope_v1`` salt *family*, used when the scope names a family
#: but not a specific system. The chloride entry points at NaCl-MgCl2 because that is the chloride
#: this repository has data for; both chloride entries in ``salts.yaml`` currently carry internal
#: provenance, so a chloride result is a scoping number in a way a FLiBe result is not.
_FAMILY_REPRESENTATIVE: Final[dict[str, str]] = {
    "fluoride": "flibe",
    "chloride": "nacl_mgcl2",
    "custom": "flibe",
}


def salt_for_family(salt_family: str, salt_system: str | None = None) -> str:
    """Resolve a scope's ``salt_family``/``salt_system`` pair to a canonical ``salts.yaml`` key.

    ``salt_system`` wins when it names a material this package has data for, because it is the more
    specific statement. It falls back to the family representative when the scope says ``custom`` or
    names a blend that has not been transcribed, so that a custom salt yields a clearly-labelled
    stand-in rather than an exception in the middle of a transient.
    """
    if salt_system is not None:
        key = str(salt_system).strip().lower()
        if key in _catalogue(_SALT_FILE):
            return str(_catalogue(_SALT_FILE)[key]["canonical_name"])
    family = str(salt_family).strip().lower()
    return _FAMILY_REPRESENTATIVE.get(family, "flibe")


def material_names(filename: str) -> tuple[str, ...]:
    """Sorted canonical material names defined in ``filename``."""
    return tuple(sorted({str(entry["canonical_name"]) for entry in _catalogue(filename).values()}))


def salt_names() -> tuple[str, ...]:
    """Sorted canonical salt names."""
    return material_names(_SALT_FILE)


def solid_names() -> tuple[str, ...]:
    """Sorted canonical structural-solid names."""
    return material_names(_SOLID_FILE)
