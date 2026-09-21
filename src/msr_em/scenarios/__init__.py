"""The canonical scenario library, replacing three hardcoded ones.

See :mod:`msr_em.scenarios.registry` for why the three disagreed and how each disagreement is
resolved. This package deliberately does not import :mod:`msr_em.models`: ``models`` imports *it*
(lazily, inside :meth:`~msr_em.models.SimulationCaseConfig.validate_scenario_is_registered`), and
keeping the dependency one-directional means the validator cannot become a cycle later.
"""

from __future__ import annotations

from .registry import (
    CATEGORIES,
    ENGINES,
    FAMILIES,
    REGISTRY,
    Engine,
    ScenarioRegistry,
    ScenarioSpec,
    UnknownScenarioError,
)

__all__ = [
    "CATEGORIES",
    "ENGINES",
    "FAMILIES",
    "REGISTRY",
    "Engine",
    "ScenarioRegistry",
    "ScenarioSpec",
    "UnknownScenarioError",
]
