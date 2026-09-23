"""Parametric geometry, conceptual plant arrangement, and CAD export.

Component dimensions retain their source or an explicit ``assumed_`` basis.
The default arrangement groups equipment into process and service areas. Reactor
parts share their host vessel location. Drain equipment occupies a lower cell.
Open building cutaways provide spatial context and are included in exports.

Physical pipes join nozzle coordinates through orthogonal routes checked against
independent equipment envelopes. Functional and internal connections retain their
interface records without external pipe geometry. Full solid interference and
pipe-to-pipe checks are separate from this envelope routing check.

The viewer and dimensioned plan use the same assembly as the faceted STEP and STL
exporters. STEP references are validated before delivery. Shells and arrangement
envelopes are closed triangle surfaces. Nozzle penetrations require further solid
modeling. Legacy radial placement remains available through ``LayoutOptions``.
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
