"""ISO 10303-21 exchange-file writer for the STEP AP242 faceted B-rep of a plant assembly.

What this writes
----------------
A single-file ISO-10303-21 exchange structure (``ISO-10303-21;`` / ``HEADER;`` / ``DATA;`` /
``ENDSEC;`` / ``END-ISO-10303-21;``) declaring the schema
``AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF``, carrying one ``PRODUCT`` /
``PRODUCT_DEFINITION`` per named solid, each shaped by a ``MANIFOLD_SOLID_BREP`` over a
``CLOSED_SHELL`` of planar ``ADVANCED_FACE`` instances. Components are assembled into one top-level
product through ``NEXT_ASSEMBLY_USAGE_OCCURRENCE`` and
``CONTEXT_DEPENDENT_SHAPE_REPRESENTATION``, so an importer sees a structured assembly tree with the
component tags intact rather than the single fused triangle soup that STL forces.

What this is not
----------------
**The surfaces are planar facets, not analytic geometry.** Every ``ADVANCED_FACE`` is bounded by a
``FACE_OUTER_BOUND`` over a ``POLY_LOOP`` and lies on a ``PLANE``. A cylindrical vessel wall therefore
arrives as a 64-sided prism, not as a ``CYLINDRICAL_SURFACE``; a dished head arrives as a triangulated
approximation, not as a ``SPHERICAL_SURFACE`` or a ``B_SPLINE_SURFACE``. Consequences a reader should
price in before using the output:

* Re-deriving exact dimensions from the file recovers the tessellation, not the design intent. The
  design intent is in :class:`~msr_em.cad.geometry.ComponentGeometry.dimensions`, and
  :func:`assembly_dimension_report` emits it as text alongside the geometry.
* Curvature-dependent downstream work -- fillets, offsets, draft analysis, meshing that wants to
  respect analytic faces -- will behave as though the plant were genuinely polyhedral.
* Volume and area are low by the usual tessellation deficit. Raise ``segments`` on the assembly to
  narrow that; :func:`msr_em.cad.primitives.cylinder` converges as O(segments^-2).

Writing a true analytic B-rep means emitting trimmed ``CYLINDRICAL_SURFACE`` / ``TOROIDAL_SURFACE``
patches with ``EDGE_CURVE`` topology and consistent ``VERTEX_POINT`` sharing across faces, which needs
a real topological kernel (OpenCascade or equivalent). This package does not have one and does not
pretend to. ``POLY_LOOP`` is used rather than ``EDGE_LOOP``/``ORIENTED_EDGE``/``EDGE_CURVE`` for the
same reason: it is the honest encoding of "these are polygons", it is what faceted-B-rep exchange in
practice uses, and it is accepted by AP242 readers -- but note that strict ``advanced_face``
conformance in the AP242 recommended practices expects ``EDGE_LOOP``, so a rigorous conformance
checker will flag the loop type. That deviation is stated here rather than discovered by the reader.

Referential integrity
---------------------
Entity ids come from a single monotonically increasing counter (:class:`_EntityTable`), and every
reference written is the id of an entity that has already been appended. :func:`validate_step_text`
re-parses the emitted text and proves it: every ``#n`` that appears on the right-hand side of an
assignment must be defined somewhere, ids must be unique, and the header/footer keywords must be
present in order. That function is what the test suite asserts on, so "the file is closed" is a
checked property of the output rather than a claim about the writer.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

import numpy as np

from msr_em.properties.citations import CITATIONS

from .assembly import PlantAssembly
from .primitives import FloatArray, Mesh

__all__ = [
    "SCHEMA_NAME",
    "STEP_CITATION",
    "StepValidationError",
    "StepValidationReport",
    "StepWriteResult",
    "assembly_dimension_report",
    "assembly_step_text",
    "mesh_step_text",
    "validate_step_text",
    "write_assembly_step",
]

#: Citation key in :mod:`msr_em.properties.citations` for the standard this module implements.
STEP_CITATION: Final[str] = "iso_10303_242"

#: FILE_SCHEMA value. The ``_MIM_LF`` suffix is the long-form modular schema name AP242 exchange files
#: actually carry; the bare ``AP242_MANAGED_MODEL_BASED_3D_ENGINEERING`` is the part title, not the
#: schema identifier, and some readers reject it.
SCHEMA_NAME: Final[str] = "AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF"

#: Linear tolerance asserted in the geometric-representation context, in metres. One micrometre is
#: far below anything this package's sizing resolves; it exists because the context requires a value.
_LINEAR_TOLERANCE_M: Final[float] = 1.0e-6

#: Number of significant digits for coordinates. float64 round-trips at 17; STEP files conventionally
#: carry fewer. 12 keeps the files readable while staying well inside the tolerance above.
_COORDINATE_DIGITS: Final[int] = 12

_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"#(\d+)")
_ASSIGNMENT_PATTERN: Final[re.Pattern[str]] = re.compile(r"^#(\d+)\s*=\s*(.+?);$", re.DOTALL)
_STRING_LITERAL_PATTERN: Final[re.Pattern[str]] = re.compile(r"'(?:[^']|'')*'")


class StepValidationError(ValueError):
    """Raised when emitted or supplied STEP text fails structural validation."""


def _quote(text: str) -> str:
    """Render ``text`` as an ISO 10303-21 string literal.

    Single quotes double, per the standard. Characters outside printable ASCII are replaced rather
    than escaped: the ``\\X2\\`` unicode escape mechanism is legal but adds a failure mode for no
    benefit here, since every string this writer emits is a tag, a kind or a fixed phrase.
    """
    cleaned = "".join(char if 32 <= ord(char) < 127 else "?" for char in str(text))
    return "'" + cleaned.replace("'", "''") + "'"


def _number(value: float) -> str:
    """Render a float as a STEP REAL literal.

    STEP requires a decimal point in every REAL, so ``0`` must be written ``0.`` and an integral value
    must not be emitted bare. ``repr`` on a numpy scalar can produce ``np.float64(1.0)``, hence the
    explicit ``float`` coercion first.
    """
    number = float(value)
    if not np.isfinite(number):
        raise StepValidationError(f"Cannot write non-finite coordinate {value!r} to a STEP file.")
    text = f"{number:.{_COORDINATE_DIGITS}g}"
    if "E" in text or "e" in text:
        mantissa, _, exponent = text.replace("E", "e").partition("e")
        if "." not in mantissa:
            mantissa = f"{mantissa}."
        return f"{mantissa}E{int(exponent)}"
    if "." not in text:
        text = f"{text}."
    return text


@dataclass(slots=True)
class _EntityTable:
    """Append-only ``#id = KEYWORD(...)`` table with a monotonic counter.

    The counter is the whole point. Every helper in this module obtains an id only by appending the
    entity, so a reference can never name an entity that does not exist yet, and there is no path by
    which two entities receive the same id. That makes referential closure structural rather than
    something the writer has to remember.
    """

    lines: list[str] = field(default_factory=list)
    _next_id: int = 1

    def add(self, body: str) -> int:
        """Append ``body`` (the text after ``=``, without the trailing semicolon) and return its id."""
        identifier = self._next_id
        self._next_id += 1
        self.lines.append(f"#{identifier} = {body};")
        return identifier

    @property
    def entity_count(self) -> int:
        return len(self.lines)

    def text(self) -> str:
        return "\n".join(self.lines)


def _reference_list(ids: list[int] | tuple[int, ...]) -> str:
    """Render a STEP aggregate of entity references, e.g. ``(#3,#4,#5)``."""
    return "(" + ",".join(f"#{identifier}" for identifier in ids) + ")"


def _cartesian_point(table: _EntityTable, point: FloatArray, *, name: str = "") -> int:
    x, y, z = (_number(component) for component in point)
    return table.add(f"CARTESIAN_POINT({_quote(name)},({x},{y},{z}))")


def _direction(table: _EntityTable, vector: FloatArray, *, name: str = "") -> int:
    x, y, z = (_number(component) for component in vector)
    return table.add(f"DIRECTION({_quote(name)},({x},{y},{z}))")


def _axis_placement(table: _EntityTable, origin: FloatArray, axis: FloatArray, reference: FloatArray, *, name: str = "") -> int:
    """An ``AXIS2_PLACEMENT_3D``: a location plus a local z axis and an x-axis reference direction."""
    location = _cartesian_point(table, origin, name=name)
    axis_id = _direction(table, axis, name="")
    ref_id = _direction(table, reference, name="")
    return table.add(f"AXIS2_PLACEMENT_3D({_quote(name)},#{location},#{axis_id},#{ref_id})")


def _orthogonal_reference(axis: FloatArray) -> FloatArray:
    """Any unit vector orthogonal to ``axis``, chosen to avoid the near-parallel degeneracy.

    ``AXIS2_PLACEMENT_3D`` requires ``ref_direction`` not be parallel to ``axis``; a reader computes
    the local x axis by projecting the reference out of the axis, and a parallel pair makes that zero.
    Picking the world axis in which ``axis`` has the *smallest* component guarantees the projection
    keeps a usable magnitude for any input.
    """
    seed = np.zeros(3, dtype=np.float64)
    seed[int(np.argmin(np.abs(axis)))] = 1.0
    reference = seed - float(np.dot(seed, axis)) * axis
    norm = float(np.linalg.norm(reference))
    if norm <= 0.0:  # pragma: no cover - unreachable for a unit axis, kept so the failure is loud
        raise StepValidationError(f"Could not build a reference direction orthogonal to {axis!r}.")
    return reference / norm


def _header_text(*, filename: str, description: str, organisation: str, authoring_tool: str) -> str:
    """The ``HEADER;`` section.

    ``FILE_NAME`` timestamps in UTC with an explicit ``+00:00`` offset. A local timestamp with no
    offset is the usual choice and makes two runs on machines in different zones produce files that
    appear to disagree about when they were written.
    """
    stamp = datetime.now(UTC).replace(microsecond=0).isoformat()
    citation = CITATIONS[STEP_CITATION]
    return "\n".join(
        [
            "HEADER;",
            f"FILE_DESCRIPTION(({_quote(description)},{_quote('faceted planar B-rep; see module docstring for limits')}),{_quote('2;1')});",
            f"FILE_NAME({_quote(filename)},{_quote(stamp)},({_quote('msr_em.cad')}),({_quote(organisation)}),"
            f"{_quote(authoring_tool)},{_quote(authoring_tool)},{_quote(str(citation))});",
            f"FILE_SCHEMA(({_quote(SCHEMA_NAME)}));",
            "ENDSEC;",
        ]
    )


def _mesh_shell(table: _EntityTable, mesh: Mesh, *, name: str) -> int:
    """Emit ``mesh`` as a ``CLOSED_SHELL`` of planar ``ADVANCED_FACE`` instances; return its id.

    Vertices are written once and shared by every face that uses them, so the file is roughly a third
    the size of the naive per-face encoding and an importer can recover the welded topology. Degenerate
    faces are skipped: a zero-area triangle has no plane normal, and emitting one produces a ``PLANE``
    with a zero axis that readers reject outright.
    """
    points = [_cartesian_point(table, vertex) for vertex in mesh.vertices]
    cross = mesh.face_cross_products()
    lengths = np.linalg.norm(cross, axis=1)
    faces: list[int] = []
    for index, face in enumerate(mesh.faces):
        magnitude = float(lengths[index])
        if magnitude <= 0.0:
            continue
        normal = cross[index] / magnitude
        loop = table.add(f"POLY_LOOP({_quote('')},{_reference_list([points[int(vertex)] for vertex in face])})")
        bound = table.add(f"FACE_OUTER_BOUND({_quote('')},#{loop},.T.)")
        # The plane is placed at the first corner with its z axis along the facet normal, so the
        # surface orientation and the loop winding agree and the ``.T.`` same_sense flag is truthful.
        placement = _axis_placement(table, mesh.vertices[int(face[0])], normal, _orthogonal_reference(normal))
        plane = table.add(f"PLANE({_quote('')},#{placement})")
        faces.append(table.add(f"ADVANCED_FACE({_quote('')},({f'#{bound}'}),#{plane},.T.)"))
    if not faces:
        raise StepValidationError(f"Solid {name!r} has no non-degenerate faces, so it cannot be written as a CLOSED_SHELL.")
    return table.add(f"CLOSED_SHELL({_quote(name)},{_reference_list(faces)})")


@dataclass(frozen=True, slots=True)
class _Context:
    """The ids of the shared context entities every product definition in the file refers to."""

    application_context: int
    application_protocol: int
    product_context: int
    product_definition_context: int
    geometric_context: int
    origin_placement: int


def _units(table: _EntityTable) -> int:
    """Emit the unit and tolerance block and return the ``GEOMETRIC_REPRESENTATION_CONTEXT`` id.

    The length unit is the **metre**, declared explicitly, which is the one piece of information STL
    cannot carry and the main reason this format is worth the extra code. Angle is radian and solid
    angle steradian; both are unused by faceted geometry but the context requires the triple.
    """
    length = table.add("( NAMED_UNIT(*) SI_UNIT(.NONE.,.METRE.) LENGTH_UNIT() )")
    angle = table.add("( NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.) )")
    solid_angle = table.add("( NAMED_UNIT(*) SI_UNIT($,.STERADIAN.) SOLID_ANGLE_UNIT() )")
    tolerance_value = table.add(f"LENGTH_MEASURE_WITH_UNIT(LENGTH_MEASURE({_number(_LINEAR_TOLERANCE_M)}),#{length})")
    tolerance = table.add(
        f"UNCERTAINTY_MEASURE_WITH_UNIT(#{tolerance_value},#{length},{_quote('distance_accuracy_value')},"
        f"{_quote('linear tolerance asserted by msr_em.cad, metres')})"
    )
    return table.add(
        "( GEOMETRIC_REPRESENTATION_CONTEXT(3) "
        f"GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{tolerance})) "
        f"GLOBAL_UNIT_ASSIGNED_CONTEXT((#{length},#{angle},#{solid_angle})) "
        f"REPRESENTATION_CONTEXT({_quote('msr_em_plant')},{_quote('3D')}) )"
    )


def _context(table: _EntityTable) -> _Context:
    """Emit the file-wide context entities once and hand back their ids."""
    application_context = table.add(f"APPLICATION_CONTEXT({_quote('managed model based 3d engineering')})")
    application_protocol = table.add(
        f"APPLICATION_PROTOCOL_DEFINITION({_quote('international standard')},"
        f"{_quote('managed_model_based_3d_engineering_mim_lf')},2020,#{application_context})"
    )
    product_context = table.add(f"PRODUCT_CONTEXT({_quote('')},#{application_context},{_quote('mechanical')})")
    definition_context = table.add(f"PRODUCT_DEFINITION_CONTEXT({_quote('design')},#{application_context},{_quote('design')})")
    geometric_context = _units(table)
    origin = _axis_placement(
        table,
        np.zeros(3, dtype=np.float64),
        np.array([0.0, 0.0, 1.0]),
        np.array([1.0, 0.0, 0.0]),
        name="plant_origin",
    )
    return _Context(
        application_context=application_context,
        application_protocol=application_protocol,
        product_context=product_context,
        product_definition_context=definition_context,
        geometric_context=geometric_context,
        origin_placement=origin,
    )


@dataclass(frozen=True, slots=True)
class _ProductIds:
    """The ids produced for one product: its definition, and the shape representation it owns."""

    product_definition: int
    shape_representation: int
    product_definition_shape: int


def _product(table: _EntityTable, context: _Context, *, tag: str, description: str, shell_ids: tuple[int, ...]) -> _ProductIds:
    """Emit one ``PRODUCT`` / ``PRODUCT_DEFINITION`` and the shape representation carrying its solids.

    ``shell_ids`` may be empty, which is how the top-level assembly product is written: it has
    structure but no geometry of its own. An ``ADVANCED_BREP_SHAPE_REPRESENTATION`` is used when there
    is geometry (it is the AP242 representation type that declares "this shape is an advanced B-rep")
    and a plain ``SHAPE_REPRESENTATION`` when there is not, because the former requires at least one
    solid item.
    """
    product = table.add(f"PRODUCT({_quote(tag)},{_quote(tag)},{_quote(description)},(#{context.product_context}))")
    formation = table.add(f"PRODUCT_DEFINITION_FORMATION({_quote('1')},{_quote('')},#{product})")
    definition = table.add(
        f"PRODUCT_DEFINITION({_quote('design')},{_quote(description)},#{formation},#{context.product_definition_context})"
    )
    shape = table.add(f"PRODUCT_DEFINITION_SHAPE({_quote('')},{_quote('')},#{definition})")
    solids = [table.add(f"MANIFOLD_SOLID_BREP({_quote(tag)},#{shell})") for shell in shell_ids]
    items = [*solids, context.origin_placement]
    keyword = "ADVANCED_BREP_SHAPE_REPRESENTATION" if solids else "SHAPE_REPRESENTATION"
    representation = table.add(f"{keyword}({_quote(tag)},{_reference_list(items)},#{context.geometric_context})")
    table.add(f"SHAPE_DEFINITION_REPRESENTATION(#{shape},#{representation})")
    return _ProductIds(product_definition=definition, shape_representation=representation, product_definition_shape=shape)


def _assembly_link(table: _EntityTable, context: _Context, *, parent: _ProductIds, child: _ProductIds, tag: str) -> None:
    """Attach ``child`` to ``parent`` as an assembly occurrence at the plant origin.

    The transform is identity because every component mesh is already written in plant coordinates:
    :meth:`msr_em.cad.geometry.ComponentGeometry.placed` bakes the position and yaw into the vertices.
    That is a deliberate trade. A reader gets correct geometry and correct assembly *structure*, but
    the placement transforms are not recoverable from the file, so it cannot be re-laid-out by editing
    the occurrence transforms. Carrying the transforms instead would mean writing every component mesh
    in its own local frame, which the pipe routing -- computed in plant coordinates -- would then
    disagree with.
    """
    occurrence = table.add(
        f"NEXT_ASSEMBLY_USAGE_OCCURRENCE({_quote(tag)},{_quote('')},{_quote('')},"
        f"#{parent.product_definition},#{child.product_definition},$)"
    )
    transform = table.add(
        f"ITEM_DEFINED_TRANSFORMATION({_quote('')},{_quote('identity')},#{context.origin_placement},#{context.origin_placement})"
    )
    # A complex (multiply-inherited) instance: the three supertypes are listed in one parenthesised
    # group, which is how ISO 10303-21 encodes an entity that is simultaneously a representation
    # relationship, a transformed one, and a shape-representation relationship.
    mapped = table.add(
        f"( REPRESENTATION_RELATIONSHIP({_quote('')},{_quote('')},"
        f"#{child.shape_representation},#{parent.shape_representation}) "
        f"REPRESENTATION_RELATIONSHIP_WITH_TRANSFORMATION(#{transform}) "
        "SHAPE_REPRESENTATION_RELATIONSHIP() )"
    )
    product_shape = table.add(f"PRODUCT_DEFINITION_SHAPE({_quote('')},{_quote('')},#{occurrence})")
    table.add(f"CONTEXT_DEPENDENT_SHAPE_REPRESENTATION(#{mapped},#{product_shape})")


@dataclass(frozen=True, slots=True)
class StepWriteResult:
    """What a STEP write produced, so the caller can assert rather than trust."""

    path: Path
    entity_count: int
    solid_count: int
    triangle_count: int
    byte_count: int
    validation: StepValidationReport

    def __str__(self) -> str:
        return (
            f"{self.path.name}: {self.solid_count} solids, {self.triangle_count} facets, "
            f"{self.entity_count} STEP entities, {self.byte_count} bytes, {self.validation}"
        )


def mesh_step_text(mesh: Mesh, *, name: str = "solid", description: str = "") -> str:
    """A complete, self-contained STEP file for a single mesh.

    Useful for exporting one component or one primitive without constructing a whole assembly, and it
    is the smallest input that exercises the entire entity graph, which makes it the right thing for a
    test to validate first.
    """
    table = _EntityTable()
    context = _context(table)
    shell = _mesh_shell(table, mesh, name=name)
    _product(table, context, tag=name, description=description or name, shell_ids=(shell,))
    header = _header_text(
        filename=f"{name}.stp",
        description=description or f"faceted B-rep of {name}",
        organisation="msr_em_platform",
        authoring_tool="msr_em.cad.export_step",
    )
    return "\n".join(["ISO-10303-21;", header, "DATA;", table.text(), "ENDSEC;", "END-ISO-10303-21;", ""])


def assembly_step_text(assembly: PlantAssembly, *, organisation: str = "msr_em_platform") -> tuple[str, int, int]:
    """Serialise a whole :class:`~msr_em.cad.assembly.PlantAssembly`.

    Returns ``(text, entity_count, solid_count)``. Every named solid from
    :meth:`~msr_em.cad.assembly.PlantAssembly.iter_solids` becomes its own product under one
    top-level assembly product, so the component tags and the interface tags of the routed pipe runs
    are both preserved as product names in the file.
    """
    table = _EntityTable()
    context = _context(table)
    root = _product(
        table,
        context,
        tag=f"MSR_PLANT_{assembly.variant_id}",
        description=f"MSR plant variant {assembly.variant_id}, {assembly.component_count} components, faceted B-rep",
        shell_ids=(),
    )
    solids = assembly.iter_solids()
    for name, description, mesh in solids:
        shell = _mesh_shell(table, mesh, name=name)
        child = _product(table, context, tag=name, description=description, shell_ids=(shell,))
        _assembly_link(table, context, parent=root, child=child, tag=name)
    header = _header_text(
        filename=f"msr_plant_{assembly.variant_id}.stp",
        description=f"MSR plant variant {assembly.variant_id} faceted B-rep at {assembly.segments} segments per revolution",
        organisation=organisation,
        authoring_tool="msr_em.cad.export_step",
    )
    text = "\n".join(["ISO-10303-21;", header, "DATA;", table.text(), "ENDSEC;", "END-ISO-10303-21;", ""])
    return text, table.entity_count, len(solids)


def write_assembly_step(assembly: PlantAssembly, path: str | Path, *, organisation: str = "msr_em_platform") -> StepWriteResult:
    """Write ``assembly`` to ``path`` as a STEP AP242 file, validating before returning.

    Validation runs on the text that is about to be written, and a failure raises rather than leaving
    a broken file on disk to be discovered by whichever tool imports it next.
    """
    target = Path(path)
    text, entity_count, solid_count = assembly_step_text(assembly, organisation=organisation)
    report = validate_step_text(text)
    if not report.is_valid:
        raise StepValidationError(f"Refusing to write {target}: {report.failure_summary()}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    triangles = sum(int(mesh.face_count) for _, _, mesh in assembly.iter_solids())
    return StepWriteResult(
        path=target,
        entity_count=entity_count,
        solid_count=solid_count,
        triangle_count=triangles,
        byte_count=len(text.encode("utf-8")),
        validation=report,
    )


def assembly_dimension_report(assembly: PlantAssembly) -> str:
    """The dimensions and their provenance, as text, to accompany the geometry.

    The STEP file carries tessellated facets; it does not carry "this shell is 1.688 m inside diameter
    because 4000 kg/s of FLiBe at 1938 kg/m3 for a 4 s residence time needs 6.92 m3". That reasoning is
    the part a reviewer actually needs, and it has nowhere to live in a B-rep. Write this next to the
    ``.stp`` file. Lines whose basis begins ``assumed_`` are the acknowledged gaps, and they are
    counted at the top so nobody has to grep for them.
    """
    lines = [
        f"Dimension provenance for MSR plant variant {assembly.variant_id}",
        f"Geometry tessellated at {assembly.segments} segments per revolution; STEP export is faceted planar B-rep.",
        f"Standard: {CITATIONS[STEP_CITATION]}",
        f"{assembly.assumed_dimension_count()} of {assembly.dimension_count()} dimensions are assumptions, not derivations.",
        "",
    ]
    for placed in assembly.components:
        geometry = placed.geometry
        loop = " [primary loop]" if placed.on_primary_loop else ""
        lines.append(f"{geometry.tag} ({geometry.kind}, {geometry.system_id}){loop}")
        for key in sorted(geometry.dimensions):
            basis = geometry.dimension_basis.get(key, "(no basis recorded)")
            lines.append(f"    {key} = {geometry.dimensions[key]:.6g}  <- {basis}")
        lines.append("")
    if assembly.unrouted_interfaces:
        lines.append("Interfaces that could not be routed as pipe:")
        lines.extend(f"    {item}" for item in assembly.unrouted_interfaces)
        lines.append("")
    return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class StepValidationReport:
    """The outcome of structurally checking a STEP exchange file.

    Deliberately a report rather than a bare bool: when a 40 MB file fails closure you want the
    offending ids, and when it passes you want the counts to assert on.
    """

    entity_count: int
    reference_count: int
    dangling_references: tuple[int, ...]
    duplicate_ids: tuple[int, ...]
    missing_keywords: tuple[str, ...]
    unreferenced_ids: tuple[int, ...]

    @property
    def is_valid(self) -> bool:
        """True when every reference resolves, ids are unique, and the envelope keywords are present.

        ``unreferenced_ids`` is reported but does *not* invalidate the file: root entities such as the
        top-level ``APPLICATION_PROTOCOL_DEFINITION`` and each ``SHAPE_DEFINITION_REPRESENTATION`` are
        legitimately referenced by nobody. Treating them as errors would make a correct file fail.
        """
        return not self.dangling_references and not self.duplicate_ids and not self.missing_keywords

    def failure_summary(self) -> str:
        if self.is_valid:
            return "structurally valid"
        parts: list[str] = []
        if self.missing_keywords:
            parts.append(f"missing envelope keywords {', '.join(self.missing_keywords)}")
        if self.duplicate_ids:
            parts.append(f"duplicate entity ids {self.duplicate_ids[:10]}")
        if self.dangling_references:
            parts.append(f"{len(self.dangling_references)} dangling references, first {self.dangling_references[:10]}")
        return "; ".join(parts)

    def __str__(self) -> str:
        if self.is_valid:
            return f"valid ({self.entity_count} entities, {self.reference_count} references, all resolved)"
        return f"invalid ({self.failure_summary()})"


#: Envelope keywords an ISO 10303-21 file must contain, in this order.
_REQUIRED_KEYWORDS: Final[tuple[str, ...]] = (
    "ISO-10303-21;",
    "HEADER;",
    "FILE_DESCRIPTION(",
    "FILE_NAME(",
    "FILE_SCHEMA(",
    "DATA;",
    "ENDSEC;",
    "END-ISO-10303-21;",
)


def validate_step_text(text: str) -> StepValidationReport:
    """Structurally validate ISO 10303-21 text: referential closure, unique ids, envelope keywords.

    This is a *structural* check, not a schema conformance check. It proves the entity graph is closed
    and the file envelope is well formed. It does not prove the attribute lists match the AP242 EXPRESS
    schema, that the geometry is manifold, or that a given vendor's importer will accept the file --
    only a real schema validator and a real importer can say those things, and this module does not
    claim otherwise.

    String literals are stripped before scanning for ``#n`` so that a ``#`` inside a quoted name or a
    filename cannot be mistaken for a reference. That is not hypothetical: component descriptions come
    from user-authored scope text.
    """
    missing = tuple(keyword for keyword in _REQUIRED_KEYWORDS if keyword not in text)
    order_ok = True
    position = 0
    for keyword in _REQUIRED_KEYWORDS:
        found = text.find(keyword, position)
        if found < 0:
            order_ok = False
            break
        position = found + len(keyword)
    if not order_ok and not missing:
        missing = ("(envelope keywords out of order)",)

    data_start = text.find("DATA;")
    body = text[data_start + len("DATA;") :] if data_start >= 0 else ""
    end = body.rfind("ENDSEC;")
    if end >= 0:
        body = body[:end]

    defined: Counter[int] = Counter()
    referenced: set[int] = set()
    for raw in _split_instances(body):
        match = _ASSIGNMENT_PATTERN.match(raw)
        if match is None:
            continue
        defined[int(match.group(1))] += 1
        attributes = _STRING_LITERAL_PATTERN.sub("''", match.group(2))
        referenced.update(int(found) for found in _ID_PATTERN.findall(attributes))

    duplicates = tuple(sorted(identifier for identifier, count in defined.items() if count > 1))
    dangling = tuple(sorted(referenced - set(defined)))
    unreferenced = tuple(sorted(set(defined) - referenced))
    return StepValidationReport(
        entity_count=sum(defined.values()),
        reference_count=len(referenced),
        dangling_references=dangling,
        duplicate_ids=duplicates,
        missing_keywords=missing,
        unreferenced_ids=unreferenced,
    )


def _split_instances(body: str) -> list[str]:
    """Split a DATA section into ``#id = ...;`` instances, ignoring semicolons inside string literals.

    A naive ``body.split(";")`` breaks on any name containing a semicolon. Nothing this writer emits
    does, but :func:`validate_step_text` is also the tool for checking a file that arrived from
    somewhere else, and quietly mis-parsing such a file would make it appear to have dangling
    references that it does not have.
    """
    instances: list[str] = []
    current: list[str] = []
    in_string = False
    index = 0
    while index < len(body):
        char = body[index]
        if in_string:
            if char == "'":
                if index + 1 < len(body) and body[index + 1] == "'":
                    current.append("''")
                    index += 2
                    continue
                in_string = False
            current.append(char)
        elif char == "'":
            in_string = True
            current.append(char)
        elif char == ";":
            current.append(char)
            candidate = "".join(current).strip()
            if candidate:
                instances.append(candidate)
            current = []
        else:
            current.append(char)
        index += 1
    tail = "".join(current).strip()
    if tail:
        instances.append(tail)
    return instances
