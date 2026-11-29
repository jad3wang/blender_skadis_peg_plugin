"""Filter grid points to outer rings / corners and enforce peg-count limits.

Ordering convention (face-local mm, Y = world-up on the face):
- Top-left first, then clockwise around the perimeter
- Corners are always preferred when limiting count
"""

from __future__ import annotations

import math
from typing import List, Sequence, Set, Tuple

Point = Tuple[float, float]


def _key(p: Point, ndigits: int = 3) -> Tuple[float, float]:
    return (round(p[0], ndigits), round(p[1], ndigits))


def dist_point_to_segment(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    abx, aby = bx - ax, by - ay
    apx, apy = px - ax, py - ay
    denom = abx * abx + aby * aby
    if denom < 1e-18:
        return math.hypot(apx, apy)
    t = max(0.0, min(1.0, (apx * abx + apy * aby) / denom))
    qx, qy = ax + t * abx, ay + t * aby
    return math.hypot(px - qx, py - qy)


def dist_to_polygon_boundary(x: float, y: float, polygon: Sequence[Point]) -> float:
    n = len(polygon)
    if n < 2:
        return float("inf")
    best = float("inf")
    for i in range(n):
        ax, ay = polygon[i]
        bx, by = polygon[(i + 1) % n]
        best = min(best, dist_point_to_segment(x, y, ax, ay, bx, by))
    return best


def point_in_polygon(x: float, y: float, polygon: Sequence[Point]) -> bool:
    inside = False
    n = len(polygon)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        intersects = ((yi > y) != (yj > y)) and (
            x < (xj - xi) * (y - yi) / ((yj - yi) + 1e-18) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def order_clockwise_from_top_left(points: Sequence[Point]) -> List[Point]:
    """Sort points clockwise starting at top-left (max Y, then min X)."""
    pts = list(points)
    if len(pts) <= 1:
        return pts

    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)

    # Top-left reference angle: direction toward (-1, +1) from center.
    start = math.atan2(1.0, -1.0)  # ~135°

    def sort_key(p: Point):
        a = math.atan2(p[1] - cy, p[0] - cx)
        # Clockwise delta from top-left.
        rel = (start - a) % (2.0 * math.pi)
        # Tie-break: prefer higher, then lefter (stable top-left bias).
        return (rel, -p[1], p[0])

    return sorted(pts, key=sort_key)


def pick_corner_points(
    points: Sequence[Point],
    polygon: Sequence[Point],
) -> List[Point]:
    """Closest grid point to each polygon corner, ordered clockwise from top-left."""
    if not points or not polygon:
        return []

    chosen: List[Point] = []
    used: Set[Tuple[float, float]] = set()
    # Visit polygon corners in clockwise-from-top-left order.
    for cx, cy in order_clockwise_from_top_left(list(polygon)):
        best = None
        best_d = float("inf")
        for p in points:
            k = _key(p)
            if k in used:
                continue
            d = math.hypot(p[0] - cx, p[1] - cy)
            if d < best_d:
                best_d = d
                best = p
        if best is not None:
            used.add(_key(best))
            chosen.append(best)
    return chosen


def filter_by_boundary_band(
    points: Sequence[Point],
    polygon: Sequence[Point],
    band_mm: float,
) -> List[Point]:
    if band_mm <= 0:
        return list(points)
    return [
        (x, y)
        for x, y in points
        if dist_to_polygon_boundary(x, y, polygon) <= band_mm + 1e-6
    ]


def filter_grid_perimeter(
    points: Sequence[Point],
    pitch_mm: float,
) -> List[Point]:
    """Keep points that are missing at least one cardinal grid neighbor."""
    if pitch_mm <= 0 or len(points) < 2:
        return list(points)

    tol = pitch_mm * 0.3

    def has_neighbor(x: float, y: float, dx: float, dy: float) -> bool:
        tx, ty = x + dx, y + dy
        for px, py in points:
            if abs(px - tx) <= tol and abs(py - ty) <= tol:
                return True
        return False

    out: List[Point] = []
    for x, y in points:
        neighbors = 0
        for dx, dy in (
            (pitch_mm, 0.0),
            (-pitch_mm, 0.0),
            (0.0, pitch_mm),
            (0.0, -pitch_mm),
            (pitch_mm * 0.5, pitch_mm * 0.5),
            (pitch_mm * 0.5, -pitch_mm * 0.5),
            (-pitch_mm * 0.5, pitch_mm * 0.5),
            (-pitch_mm * 0.5, -pitch_mm * 0.5),
        ):
            if has_neighbor(x, y, dx, dy):
                neighbors += 1
        # Interior points are surrounded; perimeter is not.
        if neighbors < 6:
            out.append((x, y))
    return out


def _evenly_pick(ordered: Sequence[Point], count: int) -> List[Point]:
    if count <= 0 or not ordered:
        return []
    if count >= len(ordered):
        return list(ordered)
    if count == 1:
        return [ordered[0]]
    n = len(ordered)
    picks: List[Point] = []
    used: Set[int] = set()
    for i in range(count):
        idx = int(round(i * (n - 1) / (count - 1)))
        idx = max(0, min(n - 1, idx))
        if idx in used:
            for delta in range(1, n):
                found = False
                for cand in (idx + delta, idx - delta):
                    if 0 <= cand < n and cand not in used:
                        idx = cand
                        found = True
                        break
                if found:
                    break
        used.add(idx)
        picks.append(ordered[idx])
    return picks


def polygon_centroid(polygon: Sequence[Point]) -> Point:
    if not polygon:
        return (0.0, 0.0)
    return (
        sum(p[0] for p in polygon) / len(polygon),
        sum(p[1] for p in polygon) / len(polygon),
    )


def pick_nearest_to_center(
    points: Sequence[Point],
    count: int,
    center: Point | None = None,
) -> List[Point]:
    """Keep the N holes closest to center (object/face centroid)."""
    pts = list(points)
    if count <= 0 or not pts:
        return []
    if center is None:
        center = (
            sum(p[0] for p in pts) / len(pts),
            sum(p[1] for p in pts) / len(pts),
        )
    ordered = sorted(
        pts,
        key=lambda p: (p[0] - center[0]) ** 2 + (p[1] - center[1]) ** 2,
    )
    return ordered[:count]


def apply_placement_filter(
    points: Sequence[Point],
    polygon: Sequence[Point],
    mode: str,
    outer_band_mm: float,
    max_pegs: int,
    pitch_mm: float = 40.0,
) -> List[Point]:
    """Return placement points.

    ALL / island limits prefer holes nearest the face center (better
    real-world obscuration). OUTER / CORNERS still prioritize the perimeter.
    """
    mode = (mode or "ALL").upper()
    all_pts = list(points)
    if not all_pts:
        return []

    center = polygon_centroid(polygon) if polygon else None

    if mode == "CORNERS":
        selected = pick_corner_points(all_pts, polygon)
        if max_pegs > 0:
            selected = selected[:max_pegs]
        return order_clockwise_from_top_left(selected)

    if mode == "OUTER":
        # Prefer discrete perimeter of the filled grid, then band as fallback.
        perimeter = filter_grid_perimeter(all_pts, pitch_mm)
        banded = filter_by_boundary_band(all_pts, polygon, outer_band_mm)
        # Intersection keeps true outer-ring points near the face edge.
        band_keys = {_key(p) for p in banded}
        outer = [p for p in perimeter if _key(p) in band_keys]
        if not outer:
            outer = perimeter if perimeter else banded
        if not outer:
            outer = all_pts

        corners = pick_corner_points(all_pts, polygon)
        # Keep corners that are reasonably near the outer set / face.
        corner_keys = {_key(c) for c in corners}
        # Ensure corners are included even if band was tight.
        for c in corners:
            if _key(c) not in {_key(p) for p in outer}:
                outer.append(c)

        if max_pegs <= 0:
            return order_clockwise_from_top_left(outer)

        # Always take corners first (clockwise from TL), then edge fillers.
        corners_ordered = order_clockwise_from_top_left(corners)
        if max_pegs <= len(corners_ordered):
            return corners_ordered[:max_pegs]

        edge_ordered = [
            p
            for p in order_clockwise_from_top_left(outer)
            if _key(p) not in corner_keys
        ]
        extras = _evenly_pick(edge_ordered, max_pegs - len(corners_ordered))
        selected = corners_ordered + extras
        return order_clockwise_from_top_left(selected)

    # Full grid / per-island: prefer nearest-to-center for obscuration.
    if max_pegs <= 0:
        return order_clockwise_from_top_left(all_pts)
    return pick_nearest_to_center(all_pts, max_pegs, center)
