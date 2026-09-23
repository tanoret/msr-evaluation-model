"""Triangle-mesh solid primitives with a controllable tessellation density.

Why this module exists
---------------------
``msr_em.cad_viz`` builds its 3D view out of ``plotly.graph_objects.Mesh3d`` traces whose cylinder
tessellation is the literal ``resolution: int = 24`` in ``_add_cylinder``. Three consequences
followed from that, and all three are what this module removes:

1. **The tessellation could not be refined.** 24 segments was the only available fidelity, so there
   was no way to ask "is this shape converged?" and therefore no way to tell a genuine solid model
   from a decorative hull. Every generator here takes ``segments`` as an argument and
   :func:`Mesh.volume` converges on the analytic volume as ``segments`` grows — that convergence is
   asserted in ``tests/test_cad_geometry.py`` and is the only honest proof that the geometry is
   parametric rather than a fixed picture.
2. **The meshes were not solids.** A Plotly trace is a display object; it has no volume, no
   watertightness guarantee, and no orientation convention, so nothing downstream could compute a
   material volume or write a CAD file. Every generator here emits a closed, vertex-welded,
   outward-oriented mesh, which makes :meth:`Mesh.volume` meaningful and makes STL/STEP export
   possible at all.
3. **Vessels were solid slugs.** There was no notion of a wall, so a reactor vessel and a billet of
   the same size were indistinguishable. :func:`annular_cylinder` is the primitive that fixes that,
   and ``geometry.py`` uses it to build shells.

Conventions, because mixed conventions are the usual source of upside-down geometry
---------------------------------------------------------------------------------
* Units are **metres** throughout. Nothing in this module carries a unit tag; the caller must not
  mix.
* Every primitive except :func:`elliptical_head` is **centred on the origin**: a cylinder of height
  ``h`` spans ``z in [-h/2, +h/2]``. :func:`elliptical_head` is the deliberate exception — its base
  plane is at ``z = 0`` and its apex at ``z = +height``, because a vessel head is defined relative
  to the shell flange it sits on, not to its own centroid.
* Faces are wound **counter-clockwise seen from outside**, so face normals point out of the
  material and :meth:`Mesh.volume` is positive.
* Vertices are **shared** between adjacent faces (welded). This is what makes
  :attr:`Mesh.euler_characteristic` and :attr:`Mesh.is_closed` mean anything.

Known gaps, stated rather than implied
--------------------------------------
* There are **no boolean operations**. A shelled vessel with heads is a *concatenation* of three
  closed shells, not a single boolean union. :meth:`Mesh.merge` therefore raises the Euler
  characteristic additively and :meth:`Mesh.shell_count` reports more than one. Where two solids
  interpenetrate, the material in the overlap is counted twice by :meth:`Mesh.volume`. Nothing here
  claims otherwise.
* Surfaces are **faceted**, never analytic. A cylinder is a prism with many sides. Exported STEP
  faces are planar (see :mod:`msr_em.cad.export_step`), so a downstream CAD tool receives a
  polyhedral approximation, not a NURBS or analytic surface.
* Nothing checks for **interference** between solids. Two components can occupy the same space.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Final

import numpy as np
import numpy.typing as npt
from scipy.sparse import coo_array
from scipy.sparse.csgraph import connected_components

__all__ = [
    "DEFAULT_SEGMENTS",
    "MIN_SEGMENTS",
    "BoundingBox",
    "FloatArray",
    "IndexArray",
    "Mesh",
    "MeshValidationError",
    "annular_cylinder",
    "box",
    "cone",
    "cylinder",
    "elliptical_head",
    "frustum",
    "pipe_along_path",
    "rotation_matrix",
    "sphere",
    "torus",
]

FloatArray = npt.NDArray[np.float64]
IndexArray = npt.NDArray[np.int64]

#: Fewer than three segments cannot close a revolved surface, so it is an error rather than a
#: silently degenerate mesh.
MIN_SEGMENTS: Final[int] = 3

#: Default tessellation. Chosen only so that the default is *stated somewhere* rather than buried in
#: a signature the way ``cad_viz._add_cylinder``'s 24 was; it carries no engineering meaning and any
#: caller that cares about accuracy should pass its own value and check convergence.
DEFAULT_SEGMENTS: Final[int] = 32

_DEGENERACY_RELATIVE_TOLERANCE: Final[float] = 1.0e-12


class MeshValidationError(ValueError):
    """Raised by :meth:`Mesh.validate` when a mesh cannot be used as a solid."""


def rotation_matrix(axis: Sequence[float] | FloatArray, angle_rad: float) -> FloatArray:
    """Right-handed rotation matrix about ``axis`` by ``angle_rad`` (Rodrigues' formula).

    ``axis`` need not be normalised. A zero-length axis is an error rather than an identity, because
    silently ignoring a rotation request has produced upside-down assemblies before.
    """
    vector = np.asarray(axis, dtype=np.float64).reshape(3)
    norm = float(np.linalg.norm(vector))
    if norm == 0.0:
        raise ValueError("rotation axis has zero length, so the rotation plane is undefined")
    unit = vector / norm
    cross = np.array(
        [
            [0.0, -unit[2], unit[1]],
            [unit[2], 0.0, -unit[0]],
            [-unit[1], unit[0], 0.0],
        ],
        dtype=np.float64,
    )
    sin_a = float(np.sin(angle_rad))
    cos_a = float(np.cos(angle_rad))
    return np.eye(3, dtype=np.float64) + sin_a * cross + (1.0 - cos_a) * (cross @ cross)


@dataclass(frozen=True, slots=True, eq=False)
class BoundingBox:
    """Axis-aligned extent of a mesh or an assembly.

    Separate from :class:`Mesh` because the plant layout in ``assembly.py`` needs to reason about
    extents before it has a merged mesh, and because "empty" has to be representable (a package with
    no components has no extent, which is different from an extent of zero at the origin).
    """

    minimum: FloatArray = field(default_factory=lambda: np.full(3, np.inf, dtype=np.float64))
    maximum: FloatArray = field(default_factory=lambda: np.full(3, -np.inf, dtype=np.float64))

    def __post_init__(self) -> None:
        object.__setattr__(self, "minimum", np.asarray(self.minimum, dtype=np.float64).reshape(3))
        object.__setattr__(self, "maximum", np.asarray(self.maximum, dtype=np.float64).reshape(3))

    @classmethod
    def of_points(cls, points: FloatArray) -> BoundingBox:
        array = np.asarray(points, dtype=np.float64).reshape(-1, 3)
        if array.size == 0:
            return cls()
        return cls(minimum=array.min(axis=0), maximum=array.max(axis=0))

    @property
    def is_empty(self) -> bool:
        return bool(np.any(self.minimum > self.maximum))

    @property
    def size(self) -> FloatArray:
        if self.is_empty:
            return np.zeros(3, dtype=np.float64)
        return self.maximum - self.minimum

    @property
    def center(self) -> FloatArray:
        if self.is_empty:
            return np.zeros(3, dtype=np.float64)
        return 0.5 * (self.minimum + self.maximum)

    @property
    def diagonal(self) -> float:
        return float(np.linalg.norm(self.size))

    @property
    def volume(self) -> float:
        """Volume of the box itself, not of the enclosed solid."""
        return float(np.prod(self.size))

    def merge(self, other: BoundingBox) -> BoundingBox:
        if self.is_empty:
            return other
        if other.is_empty:
            return self
        return BoundingBox(minimum=np.minimum(self.minimum, other.minimum), maximum=np.maximum(self.maximum, other.maximum))

    def clearance_to(self, other: BoundingBox) -> float:
        """Shortest distance between two axis-aligned envelopes, in metres.

        A zero result means the envelopes touch or intersect. Empty boxes have
        no physical clearance, so they are rejected instead of giving a number.
        """
        if self.is_empty or other.is_empty:
            raise ValueError("clearance requires two nonempty bounding boxes")
        gaps = np.maximum(np.maximum(other.minimum - self.maximum, self.minimum - other.maximum), 0.0)
        return float(np.linalg.norm(gaps))

    def intersects(self, other: BoundingBox) -> bool:
        """Whether two closed envelopes touch or intersect on every axis."""
        if self.is_empty or other.is_empty:
            return False
        return bool(np.all(self.maximum >= other.minimum) and np.all(other.maximum >= self.minimum))

    @classmethod
    def union(cls, boxes: Iterable[BoundingBox]) -> BoundingBox:
        result = cls()
        for item in boxes:
            result = result.merge(item)
        return result

    def __str__(self) -> str:
        if self.is_empty:
            return "BoundingBox(empty)"
        low = ", ".join(f"{value:.3f}" for value in self.minimum)
        high = ", ".join(f"{value:.3f}" for value in self.maximum)
        return f"BoundingBox(min=({low}), max=({high}))"


@dataclass(frozen=True, slots=True, eq=False)
class Mesh:
    """A triangle soup that is meant to be a closed, outward-oriented solid boundary.

    ``eq=False`` because the dataclass-generated ``__eq__`` would compare numpy arrays and return an
    array, whose truth value is ambiguous — a silent ``ValueError`` at the first ``mesh_a == mesh_b``.
    Compare :meth:`volume`, :attr:`bounds` or the arrays explicitly instead.

    Construction coerces to C-contiguous ``float64`` vertices and ``int64`` faces so that the STL and
    STEP writers do not have to defend against ``int32`` indices or ``float32`` coordinates.
    Construction does **not** validate; call :meth:`validate` when the mesh came from outside this
    module (an STL read, for example).
    """

    vertices: FloatArray
    faces: IndexArray

    def __post_init__(self) -> None:
        vertices = np.ascontiguousarray(np.asarray(self.vertices, dtype=np.float64)).reshape(-1, 3)
        faces = np.ascontiguousarray(np.asarray(self.faces, dtype=np.int64)).reshape(-1, 3)
        object.__setattr__(self, "vertices", vertices)
        object.__setattr__(self, "faces", faces)

    # -- basic counts ------------------------------------------------------ #

    @property
    def vertex_count(self) -> int:
        return int(self.vertices.shape[0])

    @property
    def face_count(self) -> int:
        return int(self.faces.shape[0])

    @property
    def triangles(self) -> FloatArray:
        """``(face_count, 3, 3)`` array of triangle corner coordinates."""
        return self.vertices[self.faces]

    # -- differential quantities ------------------------------------------ #

    def face_cross_products(self) -> FloatArray:
        """``(v1 - v0) x (v2 - v0)`` per face. Length is twice the triangle area."""
        corners = self.triangles
        return np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])

    def face_areas(self) -> FloatArray:
        return np.asarray(0.5 * np.linalg.norm(self.face_cross_products(), axis=1), dtype=np.float64)

    def face_normals(self) -> FloatArray:
        """Unit outward normals. A degenerate face gets ``(0, 0, 0)``, which the STL spec permits."""
        crossed = self.face_cross_products()
        lengths = np.linalg.norm(crossed, axis=1)
        safe = np.where(lengths > 0.0, lengths, 1.0)
        normals = crossed / safe[:, None]
        normals[lengths == 0.0] = 0.0
        return normals

    def area(self) -> float:
        return float(np.sum(self.face_areas()))

    def volume(self) -> float:
        """Signed volume by the divergence theorem, as a sum of origin tetrahedra.

        ``V = (1/6) * sum over faces of v0 . (v1 x v2)``. Positive for a closed outward-oriented
        mesh, so a negative result is a diagnostic: the winding is inverted. This is only a volume
        if the mesh is closed — :meth:`is_closed` is the precondition and is not checked here,
        because the value is still useful as a convergence diagnostic during development.
        """
        corners = self.triangles
        triple = np.einsum("ij,ij->i", corners[:, 0], np.cross(corners[:, 1], corners[:, 2]))
        return float(np.sum(triple) / 6.0)

    @property
    def bounds(self) -> BoundingBox:
        return BoundingBox.of_points(self.vertices)

    @property
    def centroid(self) -> FloatArray:
        """Area-weighted centroid of the boundary surface, not the centre of mass of the solid."""
        if self.face_count == 0:
            return np.zeros(3, dtype=np.float64)
        areas = self.face_areas()
        total = float(np.sum(areas))
        if total == 0.0:
            return np.zeros(3, dtype=np.float64)
        centres = self.triangles.mean(axis=1)
        return np.asarray((centres * areas[:, None]).sum(axis=0) / total, dtype=np.float64)

    # -- topology ---------------------------------------------------------- #

    def _undirected_edges(self) -> tuple[IndexArray, IndexArray]:
        """Unique undirected edges and how many faces each is incident to."""
        pairs = np.vstack(
            [
                self.faces[:, [0, 1]],
                self.faces[:, [1, 2]],
                self.faces[:, [2, 0]],
            ]
        )
        ordered = np.sort(pairs, axis=1)
        unique, counts = np.unique(ordered, axis=0, return_counts=True)
        return unique.astype(np.int64), counts.astype(np.int64)

    @property
    def edge_count(self) -> int:
        unique, _ = self._undirected_edges()
        return int(unique.shape[0])

    @property
    def boundary_edge_count(self) -> int:
        """Edges incident to exactly one face. Zero for a watertight mesh."""
        _, counts = self._undirected_edges()
        return int(np.count_nonzero(counts == 1))

    @property
    def non_manifold_edge_count(self) -> int:
        """Edges incident to three or more faces. A solid boundary has none."""
        _, counts = self._undirected_edges()
        return int(np.count_nonzero(counts > 2))

    @property
    def is_closed(self) -> bool:
        """Every edge shared by exactly two faces.

        This is the watertightness test that survives :meth:`merge`: concatenating two closed shells
        keeps it true, whereas :attr:`euler_characteristic` becomes the *sum* of the two.
        """
        _, counts = self._undirected_edges()
        return bool(np.all(counts == 2))

    @property
    def euler_characteristic(self) -> int:
        """``V - E + F`` over vertices actually referenced by a face.

        For one closed genus-0 shell this is 2; for a genus-1 shell (a tube, a torus) it is 0; for
        ``n`` concatenated genus-0 shells it is ``2n``. Unreferenced vertices are excluded so that a
        mesh carrying stray points still reports the topology of its surface.
        """
        referenced = int(np.unique(self.faces).size)
        return referenced - self.edge_count + self.face_count

    def shell_count(self) -> int:
        """Number of connected surface components (vertex connectivity through shared edges)."""
        if self.face_count == 0:
            return 0
        used = np.unique(self.faces)
        remap = np.full(int(self.vertices.shape[0]), -1, dtype=np.int64)
        remap[used] = np.arange(used.size, dtype=np.int64)
        edges, _ = self._undirected_edges()
        rows = remap[edges[:, 0]]
        cols = remap[edges[:, 1]]
        data = np.ones(rows.size, dtype=np.int8)
        graph = coo_array((data, (rows, cols)), shape=(used.size, used.size))
        count, _ = connected_components(graph, directed=False)
        return int(count)

    # -- validation -------------------------------------------------------- #

    def problems(self) -> list[str]:
        """Human-readable reasons this mesh is not usable as a solid. Empty means it is fine."""
        found: list[str] = []
        if self.vertices.ndim != 2 or self.vertices.shape[1] != 3:
            found.append(f"vertices must have shape (N, 3), got {self.vertices.shape}")
        if self.faces.ndim != 2 or self.faces.shape[1] != 3:
            found.append(f"faces must have shape (M, 3), got {self.faces.shape}")
        if found:
            return found

        if not np.all(np.isfinite(self.vertices)):
            bad = int(np.count_nonzero(~np.isfinite(self.vertices)))
            found.append(f"{bad} vertex coordinate(s) are not finite")
        if self.face_count == 0:
            found.append("mesh has no faces, so it bounds nothing")
            return found
        if self.vertex_count == 0:
            found.append("mesh has faces but no vertices")
            return found

        low = int(self.faces.min())
        high = int(self.faces.max())
        if low < 0 or high >= self.vertex_count:
            found.append(f"face indices span [{low}, {high}] but only {self.vertex_count} vertices exist")
            return found

        repeated = np.count_nonzero(
            (self.faces[:, 0] == self.faces[:, 1]) | (self.faces[:, 1] == self.faces[:, 2]) | (self.faces[:, 2] == self.faces[:, 0])
        )
        if repeated:
            found.append(f"{int(repeated)} face(s) repeat a vertex index and so are degenerate")

        scale = max(self.bounds.diagonal, 1.0)
        tiny = _DEGENERACY_RELATIVE_TOLERANCE * scale * scale
        collapsed = np.count_nonzero(self.face_areas() <= tiny)
        if collapsed:
            found.append(f"{int(collapsed)} face(s) have area <= {tiny:.3e} m2 and so have no well-defined normal")
        return found

    def validate(self) -> None:
        """Raise :class:`MeshValidationError` listing every problem, or return silently."""
        found = self.problems()
        if found:
            joined = "\n  - ".join(found)
            raise MeshValidationError(f"mesh is not a usable solid ({len(found)} problem(s)):\n  - {joined}")

    # -- transforms -------------------------------------------------------- #

    def translate(self, offset: Sequence[float] | FloatArray) -> Mesh:
        shift = np.asarray(offset, dtype=np.float64).reshape(3)
        return Mesh(vertices=self.vertices + shift, faces=self.faces)

    def rotate(
        self,
        axis: Sequence[float] | FloatArray,
        angle_rad: float,
        about: Sequence[float] | FloatArray | None = None,
    ) -> Mesh:
        """Rotate about ``axis`` through the point ``about`` (the origin by default).

        A rotation is orientation-preserving, so the winding — and therefore the sign of
        :meth:`volume` — is unchanged. That is why flipping a vessel head uses a pi rotation rather
        than a mirror.
        """
        pivot = np.zeros(3, dtype=np.float64) if about is None else np.asarray(about, dtype=np.float64).reshape(3)
        matrix = rotation_matrix(axis, angle_rad)
        moved = (self.vertices - pivot) @ matrix.T + pivot
        return Mesh(vertices=moved, faces=self.faces)

    def scale(self, factors: float | Sequence[float] | FloatArray) -> Mesh:
        """Scale about the origin. A negative factor inverts the winding, so it is rejected."""
        array = np.asarray(factors, dtype=np.float64)
        vector = np.full(3, float(array), dtype=np.float64) if array.ndim == 0 else array.reshape(3)
        if np.any(vector <= 0.0):
            raise ValueError(f"scale factors must be positive; {vector.tolist()} would invert or collapse the winding")
        return Mesh(vertices=self.vertices * vector, faces=self.faces)

    def flipped(self) -> Mesh:
        """Reverse every face winding, inverting the normals and the sign of :meth:`volume`."""
        return Mesh(vertices=self.vertices, faces=self.faces[:, ::-1])

    # -- combination ------------------------------------------------------- #

    def merge(self, *others: Mesh) -> Mesh:
        """Concatenate meshes, reindexing faces. **Not** a boolean union — see the module docstring."""
        return Mesh.concatenate([self, *others])

    @staticmethod
    def concatenate(meshes: Iterable[Mesh]) -> Mesh:
        collected = list(meshes)
        if not collected:
            return Mesh(vertices=np.zeros((0, 3), dtype=np.float64), faces=np.zeros((0, 3), dtype=np.int64))
        vertex_blocks: list[FloatArray] = []
        face_blocks: list[IndexArray] = []
        offset = 0
        for item in collected:
            vertex_blocks.append(item.vertices)
            face_blocks.append(item.faces + offset)
            offset += item.vertex_count
        return Mesh(vertices=np.vstack(vertex_blocks), faces=np.vstack(face_blocks))

    def __str__(self) -> str:
        return f"Mesh({self.vertex_count} vertices, {self.face_count} faces, closed={self.is_closed})"


# --------------------------------------------------------------------------- #
# Internal face-generation helpers
#
# Winding is derived once here and reused, because getting it wrong produces a mesh whose volume is
# negative and whose STL normals point into the material — a failure that renders perfectly.
# --------------------------------------------------------------------------- #


def _require_segments(segments: int, name: str = "segments") -> int:
    value = int(segments)
    if value < MIN_SEGMENTS:
        raise ValueError(f"{name}={segments} cannot close a revolved surface; at least {MIN_SEGMENTS} are needed")
    return value


def _require_positive(value: float, name: str) -> float:
    number = float(value)
    if not np.isfinite(number) or number <= 0.0:
        raise ValueError(f"{name} must be a finite positive length, got {value!r}")
    return number


def _ring(radius: float, height_z: float, segments: int) -> FloatArray:
    theta = np.linspace(0.0, 2.0 * np.pi, segments, endpoint=False)
    return np.column_stack([radius * np.cos(theta), radius * np.sin(theta), np.full(segments, float(height_z))])


def _side_faces(lower_start: int, upper_start: int, segments: int, *, outward: bool = True) -> IndexArray:
    """Quad band between two equally indexed rings, split into triangles.

    ``lower_start`` indexes the ring at the smaller coordinate along the sweep axis. With both rings
    ordered counter-clockwise about ``+axis``, the winding below puts the normal on the outside;
    ``outward=False`` reverses it, which is what an inner bore needs.
    """
    index = np.arange(segments, dtype=np.int64)
    following = (index + 1) % segments
    a_i = lower_start + index
    a_j = lower_start + following
    b_i = upper_start + index
    b_j = upper_start + following
    faces = np.vstack([np.column_stack([a_i, a_j, b_j]), np.column_stack([a_i, b_j, b_i])])
    if not outward:
        faces = faces[:, ::-1]
    return np.ascontiguousarray(faces, dtype=np.int64)


def _cap_faces(center_index: int, ring_start: int, segments: int, *, upward: bool) -> IndexArray:
    """Triangle fan from a centre vertex to a ring. ``upward`` puts the normal along ``+axis``."""
    index = np.arange(segments, dtype=np.int64)
    following = (index + 1) % segments
    centre = np.full(segments, center_index, dtype=np.int64)
    if upward:
        faces = np.column_stack([centre, ring_start + index, ring_start + following])
    else:
        faces = np.column_stack([centre, ring_start + following, ring_start + index])
    return np.ascontiguousarray(faces, dtype=np.int64)


def _annulus_faces(inner_start: int, outer_start: int, segments: int, *, upward: bool) -> IndexArray:
    """Flat ring between a concentric inner and outer ring at the same height."""
    index = np.arange(segments, dtype=np.int64)
    following = (index + 1) % segments
    n_i = inner_start + index
    n_j = inner_start + following
    o_i = outer_start + index
    o_j = outer_start + following
    faces = np.vstack([np.column_stack([o_i, n_i, n_j]), np.column_stack([o_i, n_j, o_j])])
    if upward:
        faces = faces[:, ::-1]
    return np.ascontiguousarray(faces, dtype=np.int64)


# --------------------------------------------------------------------------- #
# Generators
# --------------------------------------------------------------------------- #


def cylinder(radius: float, height: float, segments: int = DEFAULT_SEGMENTS) -> Mesh:
    """Closed right circular cylinder on the z axis, centred on the origin.

    Tessellated volume is ``0.5 * segments * sin(2 pi / segments) * r^2 * h``, which under-reports
    ``pi r^2 h`` by ``O(segments^-2)``. That error is the convergence signal the tests use.
    """
    radius = _require_positive(radius, "radius")
    height = _require_positive(height, "height")
    segments = _require_segments(segments)

    bottom = _ring(radius, -height / 2.0, segments)
    top = _ring(radius, height / 2.0, segments)
    centres = np.array([[0.0, 0.0, -height / 2.0], [0.0, 0.0, height / 2.0]], dtype=np.float64)
    vertices = np.vstack([bottom, top, centres])

    bottom_centre = 2 * segments
    top_centre = bottom_centre + 1
    faces = np.vstack(
        [
            _side_faces(0, segments, segments),
            _cap_faces(bottom_centre, 0, segments, upward=False),
            _cap_faces(top_centre, segments, segments, upward=True),
        ]
    )
    return Mesh(vertices=vertices, faces=faces)


def annular_cylinder(r_inner: float, r_outer: float, height: float, segments: int = DEFAULT_SEGMENTS) -> Mesh:
    """Closed tube on the z axis, centred on the origin: the primitive for a real wall thickness.

    This is what makes a vessel a shell instead of a slug, and what makes a pipe a pipe instead of a
    rod. Topologically a torus, so :attr:`Mesh.euler_characteristic` is 0, not 2 — that is correct
    and the tests assert it.

    Analytic volume is ``pi (r_outer^2 - r_inner^2) h``.
    """
    r_inner = _require_positive(r_inner, "r_inner")
    r_outer = _require_positive(r_outer, "r_outer")
    height = _require_positive(height, "height")
    segments = _require_segments(segments)
    if r_inner >= r_outer:
        raise ValueError(f"r_inner={r_inner} must be smaller than r_outer={r_outer}; a wall cannot have zero or negative thickness")

    low = -height / 2.0
    high = height / 2.0
    vertices = np.vstack(
        [
            _ring(r_inner, low, segments),
            _ring(r_outer, low, segments),
            _ring(r_inner, high, segments),
            _ring(r_outer, high, segments),
        ]
    )
    inner_bottom = 0
    outer_bottom = segments
    inner_top = 2 * segments
    outer_top = 3 * segments
    faces = np.vstack(
        [
            _side_faces(outer_bottom, outer_top, segments, outward=True),
            _side_faces(inner_bottom, inner_top, segments, outward=False),
            _annulus_faces(inner_bottom, outer_bottom, segments, upward=False),
            _annulus_faces(inner_top, outer_top, segments, upward=True),
        ]
    )
    return Mesh(vertices=vertices, faces=faces)


def box(length: float, width: float, height: float) -> Mesh:
    """Closed axis-aligned rectangular solid centred on the origin. Volume is exact.

    No ``segments`` argument: a box has no curvature to refine, so offering one would imply a
    fidelity knob that does nothing.
    """
    length = _require_positive(length, "length")
    width = _require_positive(width, "width")
    height = _require_positive(height, "height")
    x = length / 2.0
    y = width / 2.0
    z = height / 2.0
    vertices = np.array(
        [
            [-x, -y, -z],
            [x, -y, -z],
            [x, y, -z],
            [-x, y, -z],
            [-x, -y, z],
            [x, -y, z],
            [x, y, z],
            [-x, y, z],
        ],
        dtype=np.float64,
    )
    faces = np.array(
        [
            [0, 2, 1],
            [0, 3, 2],  # bottom, normal -z
            [4, 5, 6],
            [4, 6, 7],  # top, normal +z
            [0, 1, 5],
            [0, 5, 4],  # -y
            [1, 2, 6],
            [1, 6, 5],  # +x
            [2, 3, 7],
            [2, 7, 6],  # +y
            [3, 0, 4],
            [3, 4, 7],  # -x
        ],
        dtype=np.int64,
    )
    return Mesh(vertices=vertices, faces=faces)


def sphere(radius: float, segments: int = DEFAULT_SEGMENTS, stacks: int | None = None) -> Mesh:
    """Closed UV sphere centred on the origin.

    ``stacks`` is the number of latitude bands and defaults to ``max(3, segments // 2)``, which keeps
    facets roughly square. Analytic volume is ``4/3 pi r^3``.
    """
    radius = _require_positive(radius, "radius")
    segments = _require_segments(segments)
    bands = max(3, segments // 2) if stacks is None else int(stacks)
    if bands < 3:
        raise ValueError(f"stacks={stacks} is too few to close a sphere; at least 3 are needed")

    blocks: list[FloatArray] = [np.array([[0.0, 0.0, radius]], dtype=np.float64)]
    for index in range(1, bands):
        phi = np.pi * index / bands
        blocks.append(_ring(radius * float(np.sin(phi)), radius * float(np.cos(phi)), segments))
    blocks.append(np.array([[0.0, 0.0, -radius]], dtype=np.float64))
    vertices = np.vstack(blocks)

    north = 0
    first_ring = 1
    south = 1 + (bands - 1) * segments
    faces = [_cap_faces(north, first_ring, segments, upward=True)]
    for index in range(bands - 2):
        upper = first_ring + index * segments
        lower = upper + segments
        faces.append(_side_faces(lower, upper, segments, outward=True))
    last_ring = first_ring + (bands - 2) * segments
    faces.append(_cap_faces(south, last_ring, segments, upward=False))
    return Mesh(vertices=vertices, faces=np.vstack(faces))


def frustum(r_bottom: float, r_top: float, height: float, segments: int = DEFAULT_SEGMENTS) -> Mesh:
    """Closed truncated cone on the z axis, centred on the origin.

    Either radius may be zero, in which case that end collapses to a single apex vertex rather than
    a ring of coincident points — a ring of coincident points would be a band of zero-area triangles
    that :meth:`Mesh.validate` would reject and that no CAD reader can normalise.

    Analytic volume is ``pi h (r_b^2 + r_b r_t + r_t^2) / 3``.
    """
    height = _require_positive(height, "height")
    segments = _require_segments(segments)
    bottom_radius = float(r_bottom)
    top_radius = float(r_top)
    if bottom_radius < 0.0 or top_radius < 0.0:
        raise ValueError(f"radii must be non-negative, got r_bottom={r_bottom}, r_top={r_top}")
    if bottom_radius == 0.0 and top_radius == 0.0:
        raise ValueError("r_bottom and r_top cannot both be zero; that is a line segment, not a solid")

    low = -height / 2.0
    high = height / 2.0

    if top_radius == 0.0:
        ring = _ring(bottom_radius, low, segments)
        extra = np.array([[0.0, 0.0, low], [0.0, 0.0, high]], dtype=np.float64)
        vertices = np.vstack([ring, extra])
        centre = segments
        apex = segments + 1
        index = np.arange(segments, dtype=np.int64)
        following = (index + 1) % segments
        side = np.column_stack([index, following, np.full(segments, apex, dtype=np.int64)])
        faces = np.vstack([side, _cap_faces(centre, 0, segments, upward=False)])
        return Mesh(vertices=vertices, faces=faces)

    if bottom_radius == 0.0:
        ring = _ring(top_radius, high, segments)
        extra = np.array([[0.0, 0.0, high], [0.0, 0.0, low]], dtype=np.float64)
        vertices = np.vstack([ring, extra])
        centre = segments
        apex = segments + 1
        index = np.arange(segments, dtype=np.int64)
        following = (index + 1) % segments
        side = np.column_stack([np.full(segments, apex, dtype=np.int64), following, index])
        faces = np.vstack([side, _cap_faces(centre, 0, segments, upward=True)])
        return Mesh(vertices=vertices, faces=faces)

    vertices = np.vstack(
        [
            _ring(bottom_radius, low, segments),
            _ring(top_radius, high, segments),
            np.array([[0.0, 0.0, low], [0.0, 0.0, high]], dtype=np.float64),
        ]
    )
    bottom_centre = 2 * segments
    top_centre = bottom_centre + 1
    faces = np.vstack(
        [
            _side_faces(0, segments, segments),
            _cap_faces(bottom_centre, 0, segments, upward=False),
            _cap_faces(top_centre, segments, segments, upward=True),
        ]
    )
    return Mesh(vertices=vertices, faces=faces)


def cone(radius: float, height: float, segments: int = DEFAULT_SEGMENTS) -> Mesh:
    """Closed right circular cone, apex at ``+height/2``. Volume is ``pi r^2 h / 3``."""
    return frustum(_require_positive(radius, "radius"), 0.0, height, segments)


def torus(
    major_radius: float,
    minor_radius: float,
    segments_major: int = DEFAULT_SEGMENTS,
    segments_minor: int | None = None,
) -> Mesh:
    """Closed torus in the x-y plane: the primitive for a piping bend.

    A real loop is not made of straight legs meeting at a point, and a bend is where most of a salt
    loop's pressure drop and thermal expansion accommodation lives, so it gets its own primitive
    rather than being approximated by two cylinders.

    Genus 1, so :attr:`Mesh.euler_characteristic` is 0. Analytic volume is
    ``2 pi^2 R r^2``.
    """
    major_radius = _require_positive(major_radius, "major_radius")
    minor_radius = _require_positive(minor_radius, "minor_radius")
    segments_major = _require_segments(segments_major, "segments_major")
    minor = _require_segments(segments_major if segments_minor is None else segments_minor, "segments_minor")
    if minor_radius >= major_radius:
        raise ValueError(f"minor_radius={minor_radius} must be smaller than major_radius={major_radius} or the tube self-intersects")

    u = np.linspace(0.0, 2.0 * np.pi, segments_major, endpoint=False)
    v = np.linspace(0.0, 2.0 * np.pi, minor, endpoint=False)
    grid_u, grid_v = np.meshgrid(u, v, indexing="ij")
    rho = major_radius + minor_radius * np.cos(grid_v)
    vertices = np.column_stack(
        [
            (rho * np.cos(grid_u)).ravel(),
            (rho * np.sin(grid_u)).ravel(),
            (minor_radius * np.sin(grid_v)).ravel(),
        ]
    )

    iu = np.arange(segments_major, dtype=np.int64)
    iv = np.arange(minor, dtype=np.int64)
    grid_iu, grid_iv = np.meshgrid(iu, iv, indexing="ij")
    next_u = (grid_iu + 1) % segments_major
    next_v = (grid_iv + 1) % minor
    a = (grid_iu * minor + grid_iv).ravel()
    b = (next_u * minor + grid_iv).ravel()
    c = (next_u * minor + next_v).ravel()
    d = (grid_iu * minor + next_v).ravel()
    faces = np.vstack([np.column_stack([a, b, c]), np.column_stack([a, c, d])])
    return Mesh(vertices=vertices, faces=faces)


def elliptical_head(radius: float, height: float, segments: int = DEFAULT_SEGMENTS, stacks: int | None = None) -> Mesh:
    """Closed half-ellipsoid dome with a flat base disc, base plane at ``z = 0``, apex at ``z = height``.

    Real pressure vessels do not have flat tops. A 2:1 semi-elliptical head, the usual choice for a
    salt vessel, has ``height = radius / 2``; passing ``height = radius`` gives a hemispherical head.
    The flat base disc exists so the primitive is a closed solid on its own, which is what STL and
    STEP need; it is *not* a physical plate and it coincides with the shell end it is placed against.

    Analytic volume is ``2/3 pi r^2 h``.
    """
    radius = _require_positive(radius, "radius")
    height = _require_positive(height, "height")
    segments = _require_segments(segments)
    bands = max(2, segments // 4) if stacks is None else int(stacks)
    if bands < 2:
        raise ValueError(f"stacks={stacks} is too few for a dome; at least 2 are needed")

    blocks: list[FloatArray] = [np.array([[0.0, 0.0, height]], dtype=np.float64)]
    for index in range(1, bands + 1):
        phi = (np.pi / 2.0) * index / bands
        blocks.append(_ring(radius * float(np.sin(phi)), height * float(np.cos(phi)), segments))
    blocks.append(np.array([[0.0, 0.0, 0.0]], dtype=np.float64))
    vertices = np.vstack(blocks)

    apex = 0
    first_ring = 1
    base_centre = 1 + bands * segments
    faces = [_cap_faces(apex, first_ring, segments, upward=True)]
    for index in range(bands - 1):
        upper = first_ring + index * segments
        lower = upper + segments
        faces.append(_side_faces(lower, upper, segments, outward=True))
    base_ring = first_ring + (bands - 1) * segments
    faces.append(_cap_faces(base_centre, base_ring, segments, upward=False))
    return Mesh(vertices=vertices, faces=np.vstack(faces))


def _clean_path(points: FloatArray, tolerance: float) -> FloatArray:
    """Drop consecutive points closer than ``tolerance``, which would give a zero-length segment."""
    kept: list[FloatArray] = [points[0]]
    for candidate in points[1:]:
        if float(np.linalg.norm(candidate - kept[-1])) > tolerance:
            kept.append(candidate)
    return np.asarray(np.vstack(kept), dtype=np.float64)


def _transport_frames(path: FloatArray) -> tuple[FloatArray, FloatArray]:
    """Rotation-minimising normal/binormal frames along a polyline.

    Parallel transport rather than a fixed up-vector, because a fixed up-vector degenerates whenever
    the path turns vertical — which every riser in a plant layout does.
    """
    count = path.shape[0]
    tangents = np.zeros((count, 3), dtype=np.float64)
    segments = path[1:] - path[:-1]
    lengths = np.linalg.norm(segments, axis=1)
    directions = segments / lengths[:, None]
    tangents[0] = directions[0]
    tangents[-1] = directions[-1]
    for index in range(1, count - 1):
        combined = directions[index - 1] + directions[index]
        norm = float(np.linalg.norm(combined))
        # A 180 degree reversal makes the averaged tangent vanish; keep the incoming direction so the
        # sweep degrades to a doubled-back tube instead of producing NaN coordinates.
        tangents[index] = directions[index - 1] if norm == 0.0 else combined / norm

    normals = np.zeros((count, 3), dtype=np.float64)
    seed = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    if abs(float(np.dot(seed, tangents[0]))) > 0.9:
        seed = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    first = seed - float(np.dot(seed, tangents[0])) * tangents[0]
    normals[0] = first / float(np.linalg.norm(first))
    for index in range(1, count):
        projected = normals[index - 1] - float(np.dot(normals[index - 1], tangents[index])) * tangents[index]
        norm = float(np.linalg.norm(projected))
        if norm < 1.0e-12:
            fallback = np.array([0.0, 0.0, 1.0], dtype=np.float64)
            if abs(float(np.dot(fallback, tangents[index]))) > 0.9:
                fallback = np.array([1.0, 0.0, 0.0], dtype=np.float64)
            projected = fallback - float(np.dot(fallback, tangents[index])) * tangents[index]
            norm = float(np.linalg.norm(projected))
        normals[index] = projected / norm
    binormals = np.cross(tangents, normals)
    return normals, binormals


def pipe_along_path(
    points: Sequence[Sequence[float]] | FloatArray,
    radius: float,
    segments: int = DEFAULT_SEGMENTS,
    *,
    tolerance: float = 1.0e-9,
) -> Mesh:
    """Sweep a circular section of ``radius`` along the polyline ``points``, capped at both ends.

    This is how routed piping is built in :mod:`msr_em.cad.assembly`: the router produces a polyline
    from a source nozzle to a target nozzle and this turns it into a closed solid whose end cap
    centres sit exactly on the two nozzle positions. That exactness is what the port-connection test
    asserts, and it is the difference between a pipe and the ``Scatter3d`` line ``cad_viz`` draws.

    For a straight path the volume is ``pi r^2 L`` up to tessellation error. For a path with corners
    it is not analytic: the sweep miters the joint by averaging the adjacent tangents, which slightly
    under-fills the outside of a sharp bend. Use :func:`torus` where a true bend radius matters.
    """
    array = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    if array.shape[0] < 2:
        raise ValueError(f"a swept path needs at least two points, got {array.shape[0]}")
    radius = _require_positive(radius, "radius")
    segments = _require_segments(segments)
    path = _clean_path(array, float(tolerance))
    if path.shape[0] < 2:
        raise ValueError("every point on the path collapsed onto its predecessor, so the run has zero length")

    normals, binormals = _transport_frames(path)
    theta = np.linspace(0.0, 2.0 * np.pi, segments, endpoint=False)
    circle_cos = np.cos(theta)[:, None]
    circle_sin = np.sin(theta)[:, None]

    rings = [
        centre + radius * (circle_cos * normal + circle_sin * binormal)
        for centre, normal, binormal in zip(path, normals, binormals, strict=True)
    ]
    vertices = np.vstack([*rings, path[0][None, :], path[-1][None, :]])

    count = path.shape[0]
    start_centre = count * segments
    end_centre = start_centre + 1
    faces = [
        _cap_faces(start_centre, 0, segments, upward=False),
        _cap_faces(end_centre, (count - 1) * segments, segments, upward=True),
    ]
    for index in range(count - 1):
        faces.append(_side_faces(index * segments, (index + 1) * segments, segments, outward=True))
    return Mesh(vertices=vertices, faces=np.vstack(faces))
