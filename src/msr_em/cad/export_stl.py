"""STL export and re-import for the meshes produced by :mod:`msr_em.cad`.

STL is the least expressive format this package writes: it is an unordered bag of independent
triangles with per-facet normals and *no* topology, units, assembly structure, materials, colours or
metadata of any kind. Nothing about which component a triangle belonged to survives. That is the
whole reason :mod:`msr_em.cad.export_step` exists alongside this module. STL is here because it is
what a mesher, a slicer or a viewer will actually accept without argument.

Two encodings are written:

``write_binary_stl``
    The 84-byte preamble plus 50 bytes per triangle layout that every tool in practice reads. The
    byte layout is asserted, not hoped for: :data:`BINARY_HEADER_BYTES`, :data:`BINARY_TRIANGLE_BYTES`
    and the little-endian dtype in :data:`_TRIANGLE_DTYPE` are the specification, and
    :func:`read_binary_stl` parses the file back with the same dtype so the round trip is checked by
    construction rather than by eye.

``write_ascii_stl``
    The human-auditable form. Strictly larger and slower, and float formatting loses digits, so it is
    not the default. It is what you open in a text editor when a viewer refuses a file and you need to
    know whether the geometry or the encoding is at fault.

Normals
-------
Both writers emit the **computed** facet normal ``(v1-v0) x (v2-v0)``, normalised. Writing zeros and
letting the consumer infer orientation from winding is legal and common, and it throws away the one
consistency check STL still admits: a file whose stored normals disagree with its winding is a file
that has been through a broken transform. :func:`normal_winding_disagreements` is that check, and it
is why the normals are computed rather than zeroed.

Honest limits
-------------
* Units are not expressible in STL. Everything this package emits is **metres**; a consumer that
  assumes millimetres will show a plant 1000x too large. :data:`UNIT_NOTE` is stamped into the binary
  header and the ASCII solid name because that is the only place the information can go.
* Vertices are written per-triangle, so a mesh with N welded vertices becomes 3M loose ones. A
  re-imported mesh is therefore topologically shredded: ``read_binary_stl(...).is_closed`` is False
  for a shape that was watertight on the way out. :func:`read_binary_stl` weld-deduplicates by exact
  coordinate to undo this, which recovers watertightness for meshes written from this package but
  will not repair a genuinely leaky mesh from elsewhere.
* Degenerate (zero-area) triangles are dropped by the writers rather than emitted with a NaN normal.
  The count is reported in :class:`StlWriteResult.dropped_degenerate_faces` instead of being silently
  swallowed.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np
import numpy.typing as npt

from .assembly import PlantAssembly
from .primitives import BoundingBox, FloatArray, Mesh

__all__ = [
    "BINARY_HEADER_BYTES",
    "BINARY_TRIANGLE_BYTES",
    "UNIT_NOTE",
    "StlFormatError",
    "StlWriteResult",
    "ascii_stl_text",
    "binary_stl_bytes",
    "bounds_of_binary_stl",
    "normal_winding_disagreements",
    "read_binary_stl",
    "write_ascii_stl",
    "write_assembly_stl",
    "write_binary_stl",
]

#: Size of the binary STL comment header, fixed by the format. Not a tunable.
BINARY_HEADER_BYTES: Final[int] = 80

#: Bytes per triangle record: 12 float32 (normal + three vertices) + one uint16 attribute count.
BINARY_TRIANGLE_BYTES: Final[int] = 50

#: Stamped into every file this module writes, because STL cannot declare its own unit.
UNIT_NOTE: Final[str] = "msr_em.cad STL units=metre"

#: Little-endian by specification, regardless of host byte order. ``<`` is load-bearing.
_TRIANGLE_DTYPE: Final[np.dtype[np.void]] = np.dtype(
    [
        ("normal", "<f4", (3,)),
        ("vertices", "<f4", (3, 3)),
        ("attributes", "<u2"),
    ]
)

_ASCII_FLOAT_FORMAT: Final[str] = "{: .6e}"


class StlFormatError(ValueError):
    """Raised when a byte stream cannot be a binary STL file.

    Separate from :class:`~msr_em.cad.primitives.MeshValidationError` because the two mean different
    things: a malformed STL is a broken *file*, whereas a failed mesh validation is a broken *solid*.
    """


@dataclass(frozen=True, slots=True)
class StlWriteResult:
    """What was actually written, so a caller can assert on it instead of trusting the writer.

    ``byte_count`` is exact for the binary encoding and is the encoded UTF-8 length for ASCII.
    ``dropped_degenerate_faces`` being non-zero is not automatically a fault -- a tessellated cone
    apex or a zero-radius frustum end legitimately produces slivers -- but it is something the caller
    should see rather than something the writer should hide.
    """

    path: Path
    triangle_count: int
    byte_count: int
    dropped_degenerate_faces: int
    is_binary: bool

    @property
    def expected_binary_byte_count(self) -> int:
        """Byte count the STL specification requires for ``triangle_count`` triangles."""
        return BINARY_HEADER_BYTES + 4 + BINARY_TRIANGLE_BYTES * self.triangle_count

    def __str__(self) -> str:
        encoding = "binary" if self.is_binary else "ascii"
        dropped = "" if self.dropped_degenerate_faces == 0 else f", {self.dropped_degenerate_faces} degenerate faces dropped"
        return f"{self.path.name}: {encoding} STL, {self.triangle_count} triangles, {self.byte_count} bytes{dropped}"


def _unit_normals(mesh: Mesh) -> tuple[FloatArray, npt.NDArray[np.bool_]]:
    """Per-face unit normals and the degenerate-face mask that goes with them.

    Returns the normals for *all* faces, with zero rows where the cross product vanished, alongside
    the boolean mask of faces worth writing. Callers filter with the mask rather than testing the
    normals for zero, so the definition of "degenerate" lives in one place.
    """
    cross = mesh.face_cross_products()
    lengths = np.linalg.norm(cross, axis=1)
    keep = lengths > 0.0
    normals = np.zeros_like(cross)
    normals[keep] = cross[keep] / lengths[keep, None]
    return normals, keep


def _triangle_records(mesh: Mesh) -> tuple[np.ndarray, int]:
    """Structured array in :data:`_TRIANGLE_DTYPE` layout, plus the count of faces dropped."""
    normals, keep = _unit_normals(mesh)
    triangles = mesh.triangles[keep]
    records = np.zeros(int(triangles.shape[0]), dtype=_TRIANGLE_DTYPE)
    records["normal"] = normals[keep].astype("<f4")
    records["vertices"] = triangles.astype("<f4")
    records["attributes"] = 0
    return records, int(keep.size - np.count_nonzero(keep))


def _header_bytes(comment: str) -> bytes:
    """Exactly :data:`BINARY_HEADER_BYTES` bytes, truncated or zero-padded.

    The header must never begin with ``solid``: several readers sniff the encoding from the first five
    bytes, and a binary file whose comment starts that way is read as ASCII and rejected. The prefix
    is therefore forced.
    """
    text = f"{UNIT_NOTE} {comment}".strip()
    raw = text.encode("utf-8", errors="replace")[:BINARY_HEADER_BYTES]
    if raw[:5].lower() == b"solid":
        raw = b"# " + raw[: BINARY_HEADER_BYTES - 2]
    return raw.ljust(BINARY_HEADER_BYTES, b"\x00")


def binary_stl_bytes(mesh: Mesh, *, comment: str = "") -> tuple[bytes, int]:
    """Serialise ``mesh`` to binary STL, returning ``(payload, dropped_degenerate_faces)``.

    Exposed separately from :func:`write_binary_stl` so that the byte layout can be asserted in a
    test without touching the filesystem, and so that a caller streaming to a network response does
    not have to write a temporary file first.
    """
    records, dropped = _triangle_records(mesh)
    payload = _header_bytes(comment) + struct.pack("<I", int(records.shape[0])) + records.tobytes()
    expected = BINARY_HEADER_BYTES + 4 + BINARY_TRIANGLE_BYTES * int(records.shape[0])
    if len(payload) != expected:
        raise StlFormatError(f"Encoded {len(payload)} bytes for {records.shape[0]} triangles; the specification requires {expected}.")
    return payload, dropped


def write_binary_stl(mesh: Mesh, path: str | Path, *, comment: str = "") -> StlWriteResult:
    """Write ``mesh`` as a binary STL file and report what was written."""
    target = Path(path)
    payload, dropped = binary_stl_bytes(mesh, comment=comment)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    triangles = (len(payload) - BINARY_HEADER_BYTES - 4) // BINARY_TRIANGLE_BYTES
    return StlWriteResult(
        path=target,
        triangle_count=triangles,
        byte_count=len(payload),
        dropped_degenerate_faces=dropped,
        is_binary=True,
    )


def ascii_stl_text(mesh: Mesh, *, name: str = "msr_em_cad") -> tuple[str, int]:
    """Serialise ``mesh`` to ASCII STL, returning ``(text, dropped_degenerate_faces)``.

    The solid name carries :data:`UNIT_NOTE` for the same reason the binary header does. Whitespace
    follows the conventional two-space nesting that the de-facto readers tolerate; the format has no
    normative grammar for indentation.
    """
    records, dropped = _triangle_records(mesh)
    fmt = _ASCII_FLOAT_FORMAT
    lines: list[str] = [f"solid {name} ({UNIT_NOTE})"]
    for record in records:
        nx, ny, nz = (fmt.format(float(value)) for value in record["normal"])
        lines.append(f"  facet normal {nx} {ny} {nz}")
        lines.append("    outer loop")
        for vertex in record["vertices"]:
            vx, vy, vz = (fmt.format(float(value)) for value in vertex)
            lines.append(f"      vertex {vx} {vy} {vz}")
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append(f"endsolid {name}")
    return "\n".join(lines) + "\n", dropped


def write_ascii_stl(mesh: Mesh, path: str | Path, *, name: str = "msr_em_cad") -> StlWriteResult:
    """Write ``mesh`` as an ASCII STL file and report what was written."""
    target = Path(path)
    text, dropped = ascii_stl_text(mesh, name=name)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    encoded = text.encode("utf-8")
    return StlWriteResult(
        path=target,
        triangle_count=int(text.count("facet normal")),
        byte_count=len(encoded),
        dropped_degenerate_faces=dropped,
        is_binary=False,
    )


def write_assembly_stl(assembly: PlantAssembly, path: str | Path, *, ascii_encoding: bool = False) -> StlWriteResult:
    """Write the whole plant as one STL solid.

    One file, one solid, all components fused, because STL cannot express an assembly. The component
    boundaries are genuinely lost; use :func:`msr_em.cad.export_step.write_assembly_step` when the
    consumer needs to know which triangles belong to the reactor vessel.
    """
    mesh = assembly.total_mesh()
    comment = f"variant {assembly.variant_id}, {assembly.component_count} components"
    if ascii_encoding:
        return write_ascii_stl(mesh, path, name=f"msr_em_{assembly.variant_id}")
    return write_binary_stl(mesh, path, comment=comment)


def read_binary_stl(path: str | Path, *, weld: bool = True) -> Mesh:
    """Parse a binary STL file back into a :class:`~msr_em.cad.primitives.Mesh`.

    A reader lives here so that the round trip can be tested end to end rather than asserted against
    the writer's own idea of what it wrote. It is deliberately strict: a truncated file, a declared
    count that disagrees with the payload length, or an ASCII file passed by mistake all raise
    :class:`StlFormatError` rather than returning a partial mesh.

    ``weld`` deduplicates vertices by exact float32 coordinate. STL stores every triangle's vertices
    independently, so without welding the result has three times the vertices and every edge appears
    once per face, making a watertight solid read back as a shell of disconnected triangles. Exact
    comparison is the right test here and only here: the coordinates came from the same float32
    rounding on both sides of the file, so vertices that were shared before writing are bit-identical
    after reading. Do not reach for a tolerance-based merge -- that would fuse genuinely distinct
    features on a fine mesh.
    """
    source = Path(path)
    raw = source.read_bytes()
    minimum = BINARY_HEADER_BYTES + 4
    if len(raw) < minimum:
        raise StlFormatError(f"{source}: {len(raw)} bytes is shorter than the {minimum}-byte binary STL preamble.")
    if raw[:5].lower() == b"solid" and b"facet normal" in raw[: min(len(raw), 2048)]:
        raise StlFormatError(f"{source}: looks like an ASCII STL file, not a binary one.")
    declared = int(struct.unpack_from("<I", raw, BINARY_HEADER_BYTES)[0])
    body = raw[minimum:]
    expected = BINARY_TRIANGLE_BYTES * declared
    if len(body) != expected:
        raise StlFormatError(f"{source}: header declares {declared} triangles ({expected} bytes) but the payload is {len(body)} bytes.")
    records = np.frombuffer(body, dtype=_TRIANGLE_DTYPE, count=declared)
    corners = np.asarray(records["vertices"], dtype=np.float64).reshape(-1, 3)
    if not weld:
        faces = np.arange(corners.shape[0], dtype=np.int64).reshape(-1, 3)
        return Mesh(vertices=corners, faces=faces)
    unique, inverse = np.unique(corners, axis=0, return_inverse=True)
    faces = np.asarray(inverse, dtype=np.int64).reshape(-1, 3)
    return Mesh(vertices=unique, faces=faces)


def normal_winding_disagreements(path: str | Path, *, tolerance: float = 1.0e-3) -> int:
    """Facets in a binary STL whose stored normal disagrees with their vertex winding.

    Returns the number of triangles for which the stored normal and the winding-derived normal point
    more than ``tolerance`` apart in the dot product. Zero is the only acceptable answer for a file
    this package wrote; a non-zero count means a transform was applied to the vertices without
    re-deriving the normals, which is exactly the bug that makes a solid render inside-out.

    Zero-area facets are skipped rather than counted, since their winding normal is undefined.
    """
    source = Path(path)
    raw = source.read_bytes()
    declared = int(struct.unpack_from("<I", raw, BINARY_HEADER_BYTES)[0])
    records = np.frombuffer(raw[BINARY_HEADER_BYTES + 4 :], dtype=_TRIANGLE_DTYPE, count=declared)
    stored = np.asarray(records["normal"], dtype=np.float64)
    corners = np.asarray(records["vertices"], dtype=np.float64)
    cross = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    lengths = np.linalg.norm(cross, axis=1)
    usable = lengths > 0.0
    if not np.any(usable):
        return 0
    derived = cross[usable] / lengths[usable, None]
    dot = np.einsum("ij,ij->i", stored[usable], derived)
    return int(np.count_nonzero(dot < 1.0 - tolerance))


def bounds_of_binary_stl(path: str | Path) -> BoundingBox:
    """Axis-aligned bounds of a binary STL file, read from the file rather than from the mesh.

    Used by the round-trip test to compare the extent of what landed on disk against the extent of
    what was handed to the writer. Comparing ``Mesh.bounds`` on both sides would only prove the
    writer is self-consistent.
    """
    mesh = read_binary_stl(path, weld=False)
    return mesh.bounds
