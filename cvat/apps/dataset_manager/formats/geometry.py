# Copyright (C) CVAT.ai Corporation
#
# SPDX-License-Identifier: MIT

import math
from collections.abc import Iterable, Sequence

import numpy as np
from shapely import box, get_parts, union_all

# Vertices used to approximate an ellipse in the formats that have no ellipses
_ELLIPSE_VERTICES = 72

# In pixels
_TOLERANCE = 1e-2

Ring = np.ndarray
"""An open sequence of (x, y) vertices, shaped (n, 2)"""


def rotate(points: np.ndarray, degrees: float, center: Sequence[float]) -> np.ndarray:
    """Rotate (n, 2) points clockwise in image coordinates, where the y axis points down"""
    angle = math.radians(degrees)
    matrix = np.array([[math.cos(angle), math.sin(angle)], [-math.sin(angle), math.cos(angle)]])
    return (np.asarray(points, dtype=float) - center) @ matrix + center


def rectangle_to_ring(points: Sequence[float], rotation: float = 0) -> Ring:
    x0, y0, x1, y1 = points
    ring = np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=float)
    return rotate(ring, rotation, ((x0 + x1) / 2, (y0 + y1) / 2)) if rotation else ring


def ellipse_to_ring(points: Sequence[float], rotation: float = 0) -> Ring:
    """Approximate an ellipse, defined by its unrotated bounding box, with a polygon"""
    x0, y0, x1, y1 = points
    center = ((x0 + x1) / 2, (y0 + y1) / 2)
    angles = np.linspace(0, 2 * math.pi, _ELLIPSE_VERTICES, endpoint=False)
    ring = np.stack(
        [
            center[0] + (x1 - x0) / 2 * np.cos(angles),
            center[1] + (y1 - y0) / 2 * np.sin(angles),
        ],
        axis=1,
    )
    return rotate(ring, rotation, center)


def ring_to_rotated_rectangle(ring: Ring) -> tuple[list[float], float]:
    """The inverse of rectangle_to_ring(). The ring must have 4 vertices."""
    center = ring.mean(axis=0)
    direction = ring[1] - ring[0]
    width = float(np.hypot(*direction))
    height = float(np.hypot(*(ring[2] - ring[1])))
    rotation = math.degrees(math.atan2(direction[1], direction[0])) % 360
    points = [
        center[0] - width / 2,
        center[1] - height / 2,
        center[0] + width / 2,
        center[1] + height / 2,
    ]
    return [float(v) for v in points], rotation


def ring_to_ellipse(ring: Ring) -> tuple[list[float], float] | None:
    """The inverse of ellipse_to_ring(). Returns None if the ring is not a result of it."""
    if len(ring) != _ELLIPSE_VERTICES:
        return None
    center = ring.mean(axis=0)
    axes = ring[0] - center, ring[_ELLIPSE_VERTICES // 4] - center
    rotation = math.degrees(math.atan2(axes[0][1], axes[0][0])) % 360
    radii = np.hypot(*axes[0]), np.hypot(*axes[1])
    points = [float(v) for v in (*(center - radii), *(center + radii))]
    if np.abs(ellipse_to_ring(points, rotation) - ring).max() > _TOLERANCE:
        return None
    return points, rotation


def is_rectangle(ring: Ring, tolerance: float = _TOLERANCE) -> bool:
    """Check that a ring is a rectangle, possibly rotated"""
    if len(ring) != 4:
        return False
    diagonals = np.hypot(*(ring[2] - ring[0])), np.hypot(*(ring[3] - ring[1]))
    middles = (ring[0] + ring[2]) / 2, (ring[1] + ring[3]) / 2
    return bool(
        abs(diagonals[0] - diagonals[1]) <= tolerance
        and np.abs(middles[0] - middles[1]).max() <= tolerance
        and min(np.hypot(*(ring[1] - ring[0])), np.hypot(*(ring[2] - ring[1]))) > tolerance
    )


def rings_to_mask(rings: Iterable[Ring], height: int, width: int) -> np.ndarray:
    """
    Rasterize rings with the even-odd rule, so the rings inside other rings are holes.
    A pixel is set if its center is inside.
    """
    # Each edge flips the pixels to the right of it. The sum of flips gives the parity.
    flips = np.zeros((height, width + 1), dtype=np.int32)
    for ring in rings:
        ring = np.asarray(ring, dtype=float)
        for (x0, y0), (x1, y1) in zip(ring, np.roll(ring, -1, axis=0)):
            if y0 == y1:
                continue
            first = max(math.ceil(min(y0, y1) - 0.5), 0)
            last = min(math.ceil(max(y0, y1) - 0.5), height)
            if first >= last:
                continue
            rows = np.arange(first, last)
            crossings = x0 + (rows + 0.5 - y0) * (x1 - x0) / (y1 - y0)
            columns = np.clip(np.ceil(crossings - 0.5), 0, width).astype(int)
            flips[rows, columns] += 1
    return (np.cumsum(flips[:, :width], axis=1) % 2).astype(bool)


def mask_to_polygons(mask: np.ndarray) -> list[list[Ring]]:
    """
    Trace the pixel borders of a mask exactly.
    Returns one list of rings per connected part: the outer border, then the holes.
    """
    rows, columns = np.nonzero(np.diff(mask.astype(np.int8), axis=1, prepend=0, append=0))
    if not len(rows):
        return []
    starts, stops = columns[::2], columns[1::2]
    region = union_all(box(starts, rows[::2], stops, rows[::2] + 1))
    return [
        [np.asarray(ring.coords)[:-1] for ring in (polygon.exterior, *polygon.interiors)]
        for polygon in get_parts(region.simplify(0))
    ]


def rings_extent(rings: Iterable[Ring]) -> tuple[int, int]:
    """The (height, width) of the smallest canvas that contains the rings"""
    corner = np.max([np.max(ring, axis=0) for ring in rings], axis=0)
    return max(math.ceil(corner[1]), 1), max(math.ceil(corner[0]), 1)
