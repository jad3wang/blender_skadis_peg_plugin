"""Detect SKÅDIS slot centers from real board meshes in the scene.

Works on solid STEP/CAD imports where holes are through-tunnels (no boundary
edges). Finds rim loops between front/back faces and slot walls, filters to
~5×15 mm obrounds, and dedupes front/back copies.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import bmesh
import bpy
from mathutils import Vector

from .units import bu_to_mm


@dataclass(frozen=True)
class BoardHole:
    """One unique SKÅDIS slot in world space."""

    world_center: Vector
    board_normal: Vector  # outward-ish board normal (world)
    board_name: str
    size_mm: Tuple[float, float]  # (short, long) ≈ (5, 15)


# Cache: (object_name, mesh_name, vert_count) -> list[BoardHole]
_CACHE: Dict[Tuple[str, str, int], List[BoardHole]] = {}


def clear_hole_cache() -> None:
    _CACHE.clear()


def find_board_objects(name_prefix: str = "Skadis Board") -> List[bpy.types.Object]:
    prefix = (name_prefix or "").strip()
    objs = [
        o
        for o in bpy.data.objects
        if o.type == "MESH" and (not prefix or o.name.startswith(prefix))
    ]
    return sorted(objs, key=lambda o: o.name)


def detect_holes_on_object(
    obj: bpy.types.Object,
    *,
    use_cache: bool = True,
) -> List[BoardHole]:
    """Return unique hole centers for one board mesh."""
    if obj is None or obj.type != "MESH" or obj.data is None:
        return []

    mesh = obj.data
    cache_key = (obj.name, mesh.name, len(mesh.vertices))
    if use_cache and cache_key in _CACHE:
        return list(_CACHE[cache_key])

    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.faces.ensure_lookup_table()
    bm.edges.ensure_lookup_table()

    board_n_local = _dominant_normal(bm)
    if board_n_local.length < 1e-8:
        bm.free()
        return []

    # Plane axes in local space for size measurement / dedupe.
    tmp = Vector((1.0, 0.0, 0.0)) if abs(board_n_local.x) < 0.9 else Vector((0.0, 1.0, 0.0))
    x_axis = board_n_local.cross(tmp).normalized()
    y_axis = board_n_local.cross(x_axis).normalized()

    rim_edges = _rim_edges(bm, board_n_local)
    rim_set = set(rim_edges)
    visited = set()
    raw_centers: List[Tuple[Vector, Tuple[float, float], Tuple[float, float]]] = []

    for e0 in rim_edges:
        if e0.index in visited:
            continue
        loop = _walk_loop(e0, rim_set, visited)
        if len(loop) < 6:
            continue

        mids = [(e.verts[0].co + e.verts[1].co) * 0.5 for e in loop]
        center = sum(mids, Vector()) / len(mids)
        us = [(p - center).dot(x_axis) for p in mids]
        vs = [(p - center).dot(y_axis) for p in mids]
        w_mm = (max(us) - min(us)) * 1000.0
        h_mm = (max(vs) - min(vs)) * 1000.0
        short_mm, long_mm = sorted((w_mm, h_mm))
        if not (3.5 <= short_mm <= 7.0 and 12.0 <= long_mm <= 18.0):
            continue
        plane_key = (round(center.dot(x_axis), 3), round(center.dot(y_axis), 3))
        raw_centers.append((center, (short_mm, long_mm), plane_key))

    bm.free()

    # Dedupe front/back rims of the same slot.
    uniq: Dict[Tuple[float, float], Tuple[Vector, Tuple[float, float]]] = {}
    for center, size_mm, plane_key in raw_centers:
        if plane_key not in uniq:
            uniq[plane_key] = (center, size_mm)

    mw = obj.matrix_world
    normal_world = (mw.to_3x3() @ board_n_local).normalized()
    holes: List[BoardHole] = []
    for center_local, size_mm in uniq.values():
        holes.append(
            BoardHole(
                world_center=mw @ center_local,
                board_normal=normal_world,
                board_name=obj.name,
                size_mm=(round(size_mm[0], 2), round(size_mm[1], 2)),
            )
        )

    if use_cache:
        _CACHE[cache_key] = list(holes)
    return holes


def detect_all_board_holes(
    name_prefix: str = "Skadis Board",
    *,
    use_cache: bool = True,
) -> List[BoardHole]:
    holes: List[BoardHole] = []
    for obj in find_board_objects(name_prefix):
        holes.extend(detect_holes_on_object(obj, use_cache=use_cache))
    return holes


def project_holes_to_face_mm(
    holes: Sequence[BoardHole],
    face_origin: Vector,
    face_x: Vector,
    face_y: Vector,
    face_z: Vector,
    polygon_2d_mm: Sequence[Tuple[float, float]],
    *,
    plane_tolerance_mm: float = 500.0,
    require_facing: bool = True,
) -> List[Tuple[float, float]]:
    """Orthographically project world holes onto a face; keep in-polygon hits.

    Depth along the face normal is ignored for placement (so an accessory can
    sit offset from the boards in a planner file). Optionally require the board
    normal to face roughly the same axis as the mount face.
    """
    from .placement import point_in_polygon

    tol_bu = max(0.0, plane_tolerance_mm) * 0.001
    points: List[Tuple[float, float]] = []
    seen = set()
    for hole in holes:
        # Skip boards that don't face this mount (e.g. perpendicular walls).
        if require_facing:
            align = abs(hole.board_normal.dot(face_z))
            if align < 0.75:
                continue

        delta = hole.world_center - face_origin
        depth = abs(delta.dot(face_z))
        # Soft depth gate — set Board Plane Tol very high to effectively disable.
        if tol_bu > 0.0 and depth > tol_bu:
            continue

        x_mm = bu_to_mm(delta.dot(face_x))
        y_mm = bu_to_mm(delta.dot(face_y))
        if not point_in_polygon(x_mm, y_mm, polygon_2d_mm):
            continue
        key = (round(x_mm, 2), round(y_mm, 2))
        if key in seen:
            continue
        seen.add(key)
        points.append((x_mm, y_mm))
    return points


def _dominant_normal(bm: bmesh.types.BMesh) -> Vector:
    areas: Dict[Tuple[float, float, float], float] = {}
    for f in bm.faces:
        n = f.normal.normalized()
        key = (round(n.x, 2), round(n.y, 2), round(n.z, 2))
        areas[key] = areas.get(key, 0.0) + f.calc_area()
    if not areas:
        return Vector((0.0, 0.0, 1.0))
    best = max(areas.items(), key=lambda kv: kv[1])[0]
    return Vector(best).normalized()


def _rim_edges(bm: bmesh.types.BMesh, board_n: Vector) -> List[bmesh.types.BMEdge]:
    rim: List[bmesh.types.BMEdge] = []
    for e in bm.edges:
        if len(e.link_faces) != 2:
            continue
        n0 = e.link_faces[0].normal.normalized()
        n1 = e.link_faces[1].normal.normalized()
        d0 = abs(n0.dot(board_n))
        d1 = abs(n1.dot(board_n))
        if (d0 > 0.85 and d1 < 0.35) or (d1 > 0.85 and d0 < 0.35):
            rim.append(e)
    return rim


def _walk_loop(e0, rim_set, visited: set) -> List:
    loop = []
    e = e0
    v_prev = e.verts[0]
    guard = 0
    while e is not None and e.index not in visited and guard < 500:
        visited.add(e.index)
        loop.append(e)
        v_next = e.other_vert(v_prev)
        nxt = None
        for e2 in v_next.link_edges:
            if e2 in rim_set and e2.index not in visited:
                nxt = e2
                break
        v_prev = v_next
        e = nxt
        guard += 1
    return loop
