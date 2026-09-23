"""Orthogonal pipe routing with equipment-envelope clearance checks."""

from __future__ import annotations

from itertools import pairwise

import numpy as np

from .geometry import Port
from .primitives import BoundingBox, FloatArray


def segment_hits_box(start: FloatArray, end: FloatArray, bounds: BoundingBox, margin: float = 0.0) -> bool:
    low, high = bounds.minimum - margin, bounds.maximum + margin
    delta = end - start
    enter, leave = 0.0, 1.0
    for axis in range(3):
        if abs(delta[axis]) < 1e-12:
            if start[axis] <= low[axis] or start[axis] >= high[axis]:
                return False
        else:
            a, b = sorted(((low[axis] - start[axis]) / delta[axis], (high[axis] - start[axis]) / delta[axis]))
            enter, leave = max(enter, a), min(leave, b)
            if enter >= leave - 1e-10:
                return False
    return enter < leave - 1e-10


def _clean(points: list[FloatArray]) -> FloatArray:
    result = [points[0]]
    for point in points[1:]:
        if np.linalg.norm(point - result[-1]) > 1e-8:
            result.append(point)
    return np.asarray(result)


def _round_corners(path: FloatArray, radius: float) -> FloatArray:
    points = [path[0]]
    for a, b, c in zip(path, path[1:], path[2:], strict=False):
        before, after = b - a, c - b
        n1, n2 = float(np.linalg.norm(before)), float(np.linalg.norm(after))
        cut = min(radius, n1 * 0.3, n2 * 0.3)
        u, v = before / n1, after / n2
        if abs(np.dot(u, v)) > 0.999:
            points.append(b)
            continue
        first, last = b - u * cut, b + v * cut
        # A sampled bend preserves the exact nozzle endpoints and avoids sharp
        # mitres. Radius is a display/design assumption recorded in layout docs.
        points.extend((1 - t) ** 2 * first + 2 * (1 - t) * t * b + t * t * last for t in np.linspace(0.0, 1.0, 6))
    points.append(path[-1])
    return _clean(points)


def route_in_plant(
    source: Port, target: Port, obstacles: list[BoundingBox], stub_m: float, bore_m: float, *, gravity: bool = False
) -> FloatArray:
    start, end = source.position, target.position
    stub = max(stub_m, bore_m)
    a, b = start + source.direction * stub, end + target.direction * stub
    radius = min(0.6, max(0.12, bore_m * 1.5))
    margin = bore_m / 2 + 0.08
    candidates = []
    if gravity and a[2] >= b[2]:
        candidates.extend(
            [
                [start, a, np.array([b[0], a[1], a[2]]), np.array([b[0], b[1], a[2]]), b, end],
                [start, a, np.array([a[0], b[1], a[2]]), np.array([b[0], b[1], a[2]]), b, end],
            ]
        )
    else:
        base = max(float(a[2]), float(b[2]), 2.8) + radius + margin
        heights = sorted({base, *(max(base, float(box.maximum[2]) + radius + margin + 0.1) for box in obstacles)})
        # Try short elbows at the lowest clear level, then a service-corridor
        # detour. A higher tier is used only when a lower candidate intersects.
        for z in heights:
            az, bz = np.array([a[0], a[1], z]), np.array([b[0], b[1], z])
            candidates.extend(
                [
                    [start, a, az, np.array([b[0], a[1], z]), bz, b, end],
                    [start, a, az, np.array([a[0], b[1], z]), bz, b, end],
                    [start, a, az, np.array([a[0], -1.0, z]), np.array([b[0], -1.0, z]), bz, b, end],
                ]
            )
    best = None
    for points in candidates:
        path = _round_corners(_clean(points), radius)
        if gravity and np.any(np.diff(path[:, 2]) > 1e-8):
            continue
        if any(segment_hits_box(p, q, box, margin) for p, q in pairwise(path) for box in obstacles):
            continue
        length = float(np.linalg.norm(np.diff(path, axis=0), axis=1).sum())
        if best is None or length < best[0]:
            best = length, path
    if best is None:
        raise ValueError("no clear pipe route between nozzle stubs and equipment envelopes")
    return best[1]
