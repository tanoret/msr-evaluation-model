"""Parametric solid geometry and CAD export for a synthesised MSR plant design.

What this package replaces
--------------------------
:mod:`msr_em.cad_viz` draws a plant with ``go.Mesh3d`` primitives tessellated at a hardcoded 24
segments (``_add_cylinder(..., resolution: int = 24, ...)``), positions components from a table of
literal coordinates per system zone, and sizes every one of them from two constants:
``radius = 2.0 if comp.kind == "reactor_vessel" else 1.1`` and
``height = 10.0 if comp.kind == "reactor_vessel" else 5.0``. Interfaces are drawn as
``go.Scatter3d`` lines between component centroids. The result is a picture. It is not a model: the
numbers in it do not come from the design, nothing is watertight, nothing has a wall, and nothing can
be exported.

This package produces solids instead:

:mod:`~msr_em.cad.primitives`
    Watertight, outward-oriented triangle meshes with a ``segments`` parameter that actually refines.
    :meth:`~msr_em.cad.primitives.Mesh.volume` on a cylinder converges on ``pi r^2 h`` as O(segments^-2),
    and :attr:`~msr_em.cad.primitives.Mesh.is_closed` /
    :attr:`~msr_em.cad.primitives.Mesh.euler_characteristic` make watertightness a checkable property
    rather than an assumption.

:mod:`~msr_em.cad.geometry`
    :class:`~msr_em.cad.geometry.ComponentGeometry` sizes a solid from the
    :class:`~msr_em.models.ComponentSpec` that describes it: bore from ``nominal_flow_kg_s`` and the
    salt density out of :mod:`msr_em.properties`, internal volume from flow and residence time, wall
    thickness from ``design_pressure_bar_g``. Every dimension carries a string in
    :attr:`~msr_em.cad.geometry.ComponentGeometry.dimension_basis` saying where it came from, and
    anything not derived from the design is prefixed ``assumed_``, following the ``method:`` convention
    in ``properties/data/salts.yaml``. Vessels are shells with a real wall, not solid slugs.

:mod:`~msr_em.cad.assembly`
    :class:`~msr_em.cad.assembly.PlantAssembly` lays the components out using
    :meth:`~msr_em.topology.PlantTopology.primary_loop_flow_order`, so the loop is physically
    sequential, and routes pipe between the actual nozzle positions with
    :func:`~msr_em.cad.primitives.pipe_along_path` -- every run starts exactly on its source port and
    ends exactly on its target port, which a centroid-to-centroid line cannot claim.

:mod:`~msr_em.cad.export_stl` and :mod:`~msr_em.cad.export_step`
    Binary/ASCII STL, and an ISO 10303-21 exchange file declaring the AP242 schema with one product per
    named solid under a top-level assembly product.

What this package still is not
------------------------------
* **No boolean modeller.** Shells are built by merging an inverted inner surface inside an outer one,
  which gives the right volume and stays watertight but cannot cut a nozzle penetration through a wall.
  Nozzles are *ports* -- positions, directions and bores -- not holes in the geometry.
* **Faceted, not analytic.** The STEP output is planar ``ADVANCED_FACE`` over ``POLY_LOOP``, so a
  cylindrical shell exports as an n-sided prism, not a ``CYLINDRICAL_SURFACE``. See
  :mod:`msr_em.cad.export_step` for the full statement of what that costs.
* **No clash detection.** The layout spaces equipment on rings with clearances; it does not prove that
  two solids fail to intersect, and it does not route pipe around obstructions.
* **Most dimensions are still assumptions.** The default package yields roughly three quarters of its
  dimensions prefixed ``assumed_``. :func:`~msr_em.cad.export_step.assembly_dimension_report` prints
  that ratio at the top of the report precisely so the number is never in doubt.
"""

from __future__ import annotations

from .assembly import LayoutOptions, PipeRun, PlacedComponent, PlantAssembly, PlantAssemblyBuilder, UnroutedInterface
from .export_step import (
    SCHEMA_NAME,
    STEP_CITATION,
    StepValidationError,
    StepValidationReport,
    StepWriteResult,
    assembly_dimension_report,
    assembly_step_text,
    mesh_step_text,
    validate_step_text,
    write_assembly_step,
)
from .export_stl import (
    BINARY_HEADER_BYTES,
    BINARY_TRIANGLE_BYTES,
    UNIT_NOTE,
    StlFormatError,
    StlWriteResult,
    ascii_stl_text,
    binary_stl_bytes,
    bounds_of_binary_stl,
    normal_winding_disagreements,
    read_binary_stl,
    write_ascii_stl,
    write_assembly_stl,
    write_binary_stl,
)
from .geometry import (
    WALL_THICKNESS_CITATION,
    ComponentGeometry,
    ComponentGeometryBuilder,
    NamedSolid,
    Port,
    PortRole,
    SizingAssumptions,
    build_component_geometry,
    citation_for_wall_thickness,
)
from .primitives import (
    DEFAULT_SEGMENTS,
    MIN_SEGMENTS,
    BoundingBox,
    FloatArray,
    IndexArray,
    Mesh,
    MeshValidationError,
    annular_cylinder,
    box,
    cone,
    cylinder,
    elliptical_head,
    frustum,
    pipe_along_path,
    rotation_matrix,
    sphere,
    torus,
)

__all__ = [
    "BINARY_HEADER_BYTES",
    "BINARY_TRIANGLE_BYTES",
    "DEFAULT_SEGMENTS",
    "MIN_SEGMENTS",
    "SCHEMA_NAME",
    "STEP_CITATION",
    "UNIT_NOTE",
    "WALL_THICKNESS_CITATION",
    "BoundingBox",
    "ComponentGeometry",
    "ComponentGeometryBuilder",
    "FloatArray",
    "IndexArray",
    "LayoutOptions",
    "Mesh",
    "MeshValidationError",
    "NamedSolid",
    "PipeRun",
    "PlacedComponent",
    "PlantAssembly",
    "PlantAssemblyBuilder",
    "Port",
    "PortRole",
    "SizingAssumptions",
    "StepValidationError",
    "StepValidationReport",
    "StepWriteResult",
    "StlFormatError",
    "StlWriteResult",
    "UnroutedInterface",
    "annular_cylinder",
    "ascii_stl_text",
    "assembly_dimension_report",
    "assembly_step_text",
    "binary_stl_bytes",
    "bounds_of_binary_stl",
    "box",
    "build_component_geometry",
    "citation_for_wall_thickness",
    "cone",
    "cylinder",
    "elliptical_head",
    "frustum",
    "mesh_step_text",
    "normal_winding_disagreements",
    "pipe_along_path",
    "read_binary_stl",
    "rotation_matrix",
    "sphere",
    "torus",
    "validate_step_text",
    "write_ascii_stl",
    "write_assembly_step",
    "write_assembly_stl",
    "write_binary_stl",
]
