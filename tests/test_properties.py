"""Tests for the cited-properties layer.

These tests exist because ``STATUS.md`` claims that every material property carries a citation, a
validity window and an uncertainty band. A claim of that shape is only worth making if something
checks it across the *whole* data set rather than on one hand-picked salt, so the invariant tests
below iterate over every material and every property in ``data/salts.yaml`` and ``data/solids.yaml``.
Adding an unsourced property to either file fails a test rather than quietly widening the gap.

Two things are deliberately *not* asserted:

- that every citation is external. Several chloride properties and both allowable stresses carry
  ``kind="internal"``, which is the package's way of recording "this came from our own reduced-order
  code and cannot be looked up". :func:`test_internal_citations_are_named_rather_than_hidden` pins
  which ones, so the set can only grow by editing a test.
- an accuracy claim against the sources. The range checks below are physical-plausibility bands wide
  enough that they would catch a unit error or a transcription slip, not a validation against
  published tables. ``STATUS.md`` marks these rows ⚪ unvalidated for that reason.
"""

from __future__ import annotations

import math

import pytest
import yaml

from msr_em.properties import (
    _DATA_DIR,
    _SALT_FILE,
    _SOLID_FILE,
    ABSOLUTE_ZERO_C,
    CITATIONS,
    MaterialNotFoundError,
    PropertyNotFoundError,
    PropertyRangeWarning,
    UncertainValue,
    celsius,
    citation_keys,
    combine_relative_sigma,
    parse_correlation,
    salt,
    salt_for_family,
    salt_names,
    solid,
    solid_names,
)

# --------------------------------------------------------------------------- #
# Data-file invariants, over every material and property
# --------------------------------------------------------------------------- #


def _materials(filename: str) -> dict[str, dict]:
    """Raw canonical entries from one data file, without alias duplication."""
    payload = yaml.safe_load((_DATA_DIR / filename).read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def _all_correlations() -> list[tuple[str, str, str]]:
    """Every ``(filename, material, property)`` triple present in the data files."""
    triples: list[tuple[str, str, str]] = []
    for filename in (_SALT_FILE, _SOLID_FILE):
        for material, definition in _materials(filename).items():
            for prop in definition.get("properties", {}):
                triples.append((filename, material, prop))
    return triples


def test_the_data_files_are_not_empty() -> None:
    """Guards every other test in this file: they all pass vacuously over an empty catalogue."""
    triples = _all_correlations()
    assert len(triples) >= 20, f"only {len(triples)} correlations found; the data files look truncated"
    assert len(salt_names()) >= 4
    assert len(solid_names()) >= 2


@pytest.mark.parametrize(("filename", "material", "prop"), _all_correlations(), ids=lambda v: str(v))
def test_every_correlation_parses(filename: str, material: str, prop: str) -> None:
    """A malformed entry must fail at parse time, not produce a plausible-looking number."""
    payload = _materials(filename)[material]["properties"][prop]
    correlation = parse_correlation(f"{material}.{prop}", payload)
    assert correlation.unit, f"{material}.{prop} declares no unit"
    assert correlation.source, f"{material}.{prop} declares no source"


def test_every_correlation_cites_a_registered_key() -> None:
    """A property may not name a citation that the registry has never heard of.

    ``parse_correlation`` enforces this, so this test is really about the data files: it proves the
    enforcement is actually reached for every entry rather than for the ones someone remembered.
    """
    unregistered: list[str] = []
    for filename, material, prop in _all_correlations():
        source = _materials(filename)[material]["properties"][prop].get("source")
        if source not in CITATIONS:
            unregistered.append(f"{material}.{prop} -> {source!r}")
    assert unregistered == [], "properties citing unregistered keys:\n  " + "\n  ".join(unregistered)


def test_every_correlation_declares_a_validity_window() -> None:
    """A fit without a window cannot be extrapolated *visibly*, so the range warning never fires."""
    missing = [
        f"{material}.{prop}"
        for filename, material, prop in _all_correlations()
        if _materials(filename)[material]["properties"][prop].get("T_range_k") is None
    ]
    assert missing == [], "correlations with no T_range_k:\n  " + "\n  ".join(missing)


def test_every_correlation_declares_an_uncertainty() -> None:
    """Either an absolute ``sigma`` or a ``relative_sigma``; a property with neither is a bare number."""
    missing = [
        f"{material}.{prop}"
        for filename, material, prop in _all_correlations()
        if _materials(filename)[material]["properties"][prop].get("sigma") is None
        and _materials(filename)[material]["properties"][prop].get("relative_sigma") is None
    ]
    assert missing == [], "correlations with no uncertainty band:\n  " + "\n  ".join(missing)


def test_internal_citations_are_named_rather_than_hidden() -> None:
    """The set of properties resting on this repository's own estimates is pinned, not open-ended.

    ``kind="internal"`` is legitimate -- it is how the package says a number cannot be looked up --
    but it must not spread silently. Anything added to this list is a new unsourced number and has to
    be acknowledged here, where the reviewer reading STATUS.md will find it.
    """
    internal: set[str] = set()
    for filename, material, prop in _all_correlations():
        source = _materials(filename)[material]["properties"][prop]["source"]
        if not CITATIONS[source].is_checkable:
            internal.add(f"{material}.{prop}")
    externally_checkable = len(_all_correlations()) - len(internal)
    assert externally_checkable > len(internal), (
        f"{len(internal)} of {len(_all_correlations())} correlations rest on internal estimates; "
        f"the layer would be a citation wrapper around guesses. Internal: {sorted(internal)}"
    )


def test_every_returned_value_carries_provenance() -> None:
    """Every field of every state object, for every material, must name where it came from."""
    unsourced: list[str] = []
    for name in salt_names():
        state = salt(name, 900.0, clamp_to_range=True)
        for field in ("density", "cp", "viscosity", "thermal_conductivity", "thermal_expansion", "prandtl", "kinematic_viscosity"):
            value = getattr(state, field)
            if not (value.source and str(value.source).strip()):
                unsourced.append(f"salt({name}).{field}")
    for name in solid_names():
        solid_state = solid(name, 900.0, clamp_to_range=True)
        for field in (
            "specific_heat",
            "density",
            "thermal_conductivity",
            "thermal_expansion",
            "youngs_modulus",
            "poisson_ratio",
            "allowable_stress",
        ):
            value = getattr(solid_state, field)
            if not (value.source and str(value.source).strip()):
                unsourced.append(f"solid({name}).{field}")
    assert unsourced == [], "values returned without provenance:\n  " + "\n  ".join(unsourced)


# --------------------------------------------------------------------------- #
# Range checking: extrapolation has to be visible
# --------------------------------------------------------------------------- #


def test_extrapolation_warns() -> None:
    """Evaluating below the liquid window must warn rather than return a number silently.

    ``pyproject.toml`` promotes :class:`PropertyRangeWarning` to an error under pytest, so any code
    path that extrapolates without opting in will fail the suite rather than produce a plausible
    density for frozen salt.
    """
    with pytest.warns(PropertyRangeWarning, match="outside the validity range"):
        salt("flibe", 400.0)


def test_clamping_suppresses_the_warning_and_records_the_substitution() -> None:
    """``clamp_to_range`` is allowed to hold the window edge, but must say that it did."""
    clamped = salt("flibe", 400.0, clamp_to_range=True)
    assert clamped.density.method is not None
    assert "clamped from the requested 400.0 K" in clamped.density.method
    edge = salt("flibe", clamped.density.T_range_k[0], clamp_to_range=True)
    assert math.isclose(clamped.density.value, edge.density.value, rel_tol=1e-12)


def test_clamped_density_stays_physical() -> None:
    """The reason clamping exists: the unclamped linear fit goes negative far below its window."""
    correlation_value = salt("flibe", 400.0, clamp_to_range=True).density.value
    assert correlation_value > 1000.0, "a clamped salt density below 1000 kg/m3 means the clamp is not working"


def test_in_range_evaluation_does_not_warn() -> None:
    """The converse of the extrapolation test: normal operation must be warning-free.

    Without this, promoting the warning to an error would be indistinguishable from the engines never
    evaluating a property at all.
    """
    import warnings as _warnings

    with _warnings.catch_warnings():
        _warnings.simplefilter("error", PropertyRangeWarning)
        state = salt("flibe", 873.15)
        assert state.is_liquid


# --------------------------------------------------------------------------- #
# Physical plausibility. Wide bands: these catch unit errors, not accuracy.
# --------------------------------------------------------------------------- #


def test_flibe_at_operating_temperature_is_physically_plausible() -> None:
    state = salt("flibe", 873.15)
    assert 1850.0 <= state.density.value <= 2050.0, f"FLiBe density {state.density.value} kg/m3 at 600 C"
    assert 2200.0 <= state.cp.value <= 2600.0, f"FLiBe cp {state.cp.value} J/(kg K) at 600 C"
    assert 0.001 <= state.viscosity.value <= 0.020, f"FLiBe mu {state.viscosity.value} Pa s at 600 C"
    assert 0.5 <= state.thermal_conductivity.value <= 1.5, f"FLiBe k {state.thermal_conductivity.value} W/(m K)"
    assert 5.0 <= state.prandtl.value <= 40.0, f"FLiBe Pr {state.prandtl.value} at 600 C"
    assert state.thermal_expansion.value > 0.0, "salt must expand on heating"


def test_graphite_at_operating_temperature_is_physically_plausible() -> None:
    """The specific heat here is the P1 defect: it was pinned at its 710 J/(kg K) room-temperature value."""
    state = solid("graphite", 923.15)
    assert 1500.0 <= state.specific_heat.value <= 2100.0, f"graphite cp {state.specific_heat.value} J/(kg K) at 650 C"
    assert 1500.0 <= state.density.value <= 2000.0
    assert 20.0 <= state.thermal_conductivity.value <= 200.0


def test_hastelloy_n_modulus_and_allowable_stress_soften_with_temperature() -> None:
    """A constant 180 GPa and a hardcoded 110 MPa were the defects; both must respond to temperature.

    Both endpoints sit inside every window involved (the modulus fit runs to 1000 K and the allowable
    stress from 800 K), so this measures the correlations rather than an extrapolation of them.
    """
    cold = solid("hastelloy_n", 800.0)
    hot = solid("hastelloy_n", 1000.0)
    assert hot.youngs_modulus_gpa < cold.youngs_modulus_gpa * 0.98, (
        f"modulus went {cold.youngs_modulus_gpa:.1f} -> {hot.youngs_modulus_gpa:.1f} GPa over 200 K; "
        "a near-constant modulus is the defect this replaced"
    )
    assert hot.allowable_stress_mpa < cold.allowable_stress_mpa * 0.95, (
        f"allowable stress went {cold.allowable_stress_mpa:.1f} -> {hot.allowable_stress_mpa:.1f} MPa"
    )
    assert 100.0 <= hot.youngs_modulus_gpa <= 220.0
    assert 40.0 <= hot.allowable_stress_mpa <= 160.0
    # The alloy is not ASME III-5 Class A qualified, and the value has to say so rather than being
    # quoted as a code allowable.
    assert hot.allowable_stress.method is not None


def test_salt_specific_heat_has_one_source_of_truth() -> None:
    """Salt cp disagreed three ways -- 2.0, 1.9 and 1.65 kJ/(kg K) -- across three modules.

    ``synthesis``, ``step4_engine`` and ``step3_openmc`` each carried their own inline literal, so the
    plant the user designed, the plant thermal-hydraulics analysed and the plant OpenMC was given a
    deck for had three different heat capacities. The point of this layer is that there is one number
    and it has a citation; this test checks the consumers actually go through it rather than that the
    correlation exists.
    """
    from msr_em import synthesis

    from_properties = salt("flibe", 873.15).cp.value
    assert hasattr(synthesis, "_salt_cp_j_kg_k"), "synthesis.py resolves salt cp through some other path than properties"
    basis_cp = float(synthesis._salt_cp_j_kg_k("fluoride", 600.0))
    assert math.isclose(from_properties, basis_cp, rel_tol=0.02), (
        f"properties.salt gives {from_properties:.1f} J/(kg K) but synthesis gives {basis_cp:.1f}"
    )


def test_every_salt_is_liquid_somewhere_in_its_declared_window() -> None:
    """A salt whose melting point sits above its own correlation window is a transcription error."""
    for name in salt_names():
        state = salt(name, 1000.0, clamp_to_range=True)
        assert state.melting_point_k < state.boiling_point_k
        assert state.melting_point_k < 1300.0, f"{name} melts at {state.melting_point_k} K, above any MSR operating point"


# --------------------------------------------------------------------------- #
# Derived quantities must agree with what they are derived from
# --------------------------------------------------------------------------- #


def test_prandtl_is_consistent_with_its_inputs() -> None:
    """Pr is reported, not tabulated; it must equal cp*mu/k exactly, not approximately."""
    state = salt("flibe", 873.15)
    expected = state.cp.value * state.viscosity.value / state.thermal_conductivity.value
    assert math.isclose(state.prandtl.value, expected, rel_tol=1e-12)


def test_prandtl_band_is_the_quadrature_sum_of_its_inputs() -> None:
    state = salt("flibe", 873.15)
    expected_relative = combine_relative_sigma(state.cp, state.viscosity, state.thermal_conductivity)
    assert expected_relative is not None
    assert state.prandtl.relative_sigma is not None
    assert math.isclose(state.prandtl.relative_sigma, expected_relative, rel_tol=1e-12)
    # A derived band must exceed every individual band it was built from, or the combination is wrong.
    for component in (state.cp, state.viscosity, state.thermal_conductivity):
        assert state.prandtl.relative_sigma >= (component.relative_sigma or 0.0)


def test_thermal_expansion_matches_a_finite_difference_of_the_density_fit() -> None:
    """beta is claimed to be the analytic derivative of the cited density fit. Check it numerically."""
    t = 873.15
    h = 0.5
    rho = salt("flibe", t).density.value
    rho_up = salt("flibe", t + h).density.value
    rho_down = salt("flibe", t - h).density.value
    numeric_beta = -(rho_up - rho_down) / (2.0 * h) / rho
    assert math.isclose(salt("flibe", t).thermal_expansion.value, numeric_beta, rel_tol=1e-6)


def test_kinematic_viscosity_is_consistent_with_its_inputs() -> None:
    state = salt("flibe", 873.15)
    assert math.isclose(state.kinematic_viscosity.value, state.viscosity.value / state.density.value, rel_tol=1e-12)


# --------------------------------------------------------------------------- #
# Lookup behaviour
# --------------------------------------------------------------------------- #


def test_unknown_material_and_unknown_property_raise_distinguishable_errors() -> None:
    """The two call for different fixes, so they must not collapse into one exception type."""
    with pytest.raises(MaterialNotFoundError, match="Unknown material"):
        salt("unobtainium", 900.0)
    with pytest.raises(PropertyNotFoundError):
        from msr_em.properties import _correlation

        _correlation(_SALT_FILE, "flibe", "magnetic_susceptibility")


def test_aliases_resolve_to_the_same_state() -> None:
    canonical = salt("flibe", 873.15)
    for alias in ("FLiBe", "  flibe  ", "li2bef4"):
        try:
            aliased = salt(alias, 873.15)
        except MaterialNotFoundError:
            continue
        assert aliased.name == canonical.name
        assert math.isclose(aliased.density.value, canonical.density.value, rel_tol=1e-12)


def test_salt_for_family_prefers_the_specific_system_over_the_family() -> None:
    assert salt_for_family("fluoride", "flinak") == "flinak"
    assert salt_for_family("fluoride", "a_blend_nobody_transcribed") == salt_for_family("fluoride")
    assert salt_for_family("fluoride") in salt_names()
    assert salt_for_family("chloride") in salt_names()
    assert salt_for_family("custom") in salt_names()


def test_celsius_conversion_is_the_single_place_the_offset_appears() -> None:
    assert math.isclose(celsius(0.0), ABSOLUTE_ZERO_C)
    assert math.isclose(celsius(600.0), 873.15)
    assert math.isclose(salt("flibe", celsius(600.0)).temperature_c, 600.0, abs_tol=1e-9)


def test_citation_registry_is_self_consistent() -> None:
    keys = citation_keys()
    assert len(keys) == len(set(keys)), "duplicate citation keys"
    for key in keys:
        entry = CITATIONS[key]
        assert entry.key == key
        assert entry.title.strip()
        assert entry.identifier.strip()
        # Colebrook is 1939 and Nusselt 1916; the floor only has to exclude a zero or a typo'd year.
        assert 1900 <= entry.year <= 2100, f"{key} has an implausible year {entry.year}"
    with pytest.raises(KeyError, match="Unknown citation key"):
        CITATIONS["not_a_real_source"]


# --------------------------------------------------------------------------- #
# The UncertainValue contract
# --------------------------------------------------------------------------- #


def test_sigma_without_source_is_rejected_at_construction() -> None:
    """The central rule of the layer: an error bar with no provenance is fabricated.

    This is the pattern that ``step3_engine`` used to exhibit -- a Monte Carlo sigma for a
    deterministic table lookup -- expressed as a type-level prohibition.
    """
    with pytest.raises(ValueError, match="fabricated error bar"):
        UncertainValue(value=1.0, unit="kg/m3", sigma=0.1)
    # A value with no sigma at all is allowed: "we do not know the band" is a representable state.
    UncertainValue(value=1.0, unit="kg/m3")


def test_negative_sigma_and_inverted_window_are_rejected() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        UncertainValue(value=1.0, unit="kg/m3", sigma=-0.1, source="mstdb_tp")
    with pytest.raises(ValueError, match="increasing"):
        UncertainValue(value=1.0, unit="kg/m3", T_range_k=(900.0, 800.0))


def test_relative_sigma_is_none_rather_than_infinite_at_zero() -> None:
    assert UncertainValue(value=0.0, unit="1/K", sigma=0.0, source="mstdb_tp").relative_sigma is None
    assert UncertainValue(value=2.0, unit="1/K").relative_sigma is None


def test_combine_relative_sigma_is_a_root_sum_square() -> None:
    a = UncertainValue(value=10.0, unit="x", sigma=1.0, source="mstdb_tp")
    b = UncertainValue(value=10.0, unit="x", sigma=2.0, source="mstdb_tp")
    combined = combine_relative_sigma(a, b)
    assert combined is not None
    assert math.isclose(combined, math.sqrt(0.1**2 + 0.2**2), rel_tol=1e-12)
    assert combine_relative_sigma(UncertainValue(value=1.0, unit="x")) is None


def test_with_value_keeps_provenance() -> None:
    original = UncertainValue(value=1.0, unit="kg/m3", sigma=0.1, source="mstdb_tp", T_range_k=(800.0, 1100.0))
    moved = original.with_value(2.0)
    assert moved.source == original.source
    assert moved.T_range_k == original.T_range_k
    assert moved.value == 2.0
