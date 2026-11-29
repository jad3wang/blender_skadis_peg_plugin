"""Pick the best mount face / planar region on an object for SKÅDIS pegs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import bpy
from mathutils import Matrix, Vector

from .board_holes import BoardHole, project_holes_to_face_mm
from .face import build_face_frame, face_area_bu
from .units import bu_to_mm, deg_to_rad, mm_to_bu
from ..peg_systems.base import FaceFrame


@dataclass
class FacePickResult:
    face_index: int
    score: float
    hole_count: int
    facing: float
    gap_mm: float
    area_mm2: float
    frame: FaceFrame
    auto_compound: bool = False


def average_board_frame(
    holes: Sequence[BoardHole],
) -> Tuple[Optional[Vector], Optional[Vector]]:
    """Return (plane_point, plane_normal) from detected holes."""
    if not holes:
        return None, None
    center = sum((h.world_center for h in holes), Vector()) / len(holes)
    normal = sum((h.board_normal for h in holes), Vector())
    if normal.length < 1e-8:
        return center, Vector((0.0, 1.0, 0.0))
    return center, normal.normalized()


def build_oriented_frame(
    origin: Vector,
    z_axis: Vector,
    polygon_world: Sequence[Vector],
    rotation_offset_deg: float = 0.0,
) -> Optional[FaceFrame]:
    """Build a FaceFrame with Z forced to z_axis and polygon from world verts."""
    z_axis = z_axis.normalized()
    if z_axis.length < 1e-8:
        return None

    world_up = Vector((0.0, 0.0, 1.0))
    y_axis = world_up - z_axis * world_up.dot(z_axis)
    if y_axis.length < 1e-6:
        y_axis = z_axis.orthogonal()
    y_axis = y_axis.normalized()
    x_axis = y_axis.cross(z_axis).normalized()
    y_axis = z_axis.cross(x_axis).normalized()

    if abs(rotation_offset_deg) > 1e-9:
        rot = Matrix.Rotation(deg_to_rad(rotation_offset_deg), 3, z_axis)
        x_axis = (rot @ x_axis).normalized()
        y_axis = (rot @ y_axis).normalized()

    polygon_2d = []
    for v in polygon_world:
        delta = v - origin
        polygon_2d.append((bu_to_mm(delta.dot(x_axis)), bu_to_mm(delta.dot(y_axis))))

    if len(polygon_2d) < 3:
        return None

    # Convex hull keeps compound circle-grids as one mount region.
    hull = _convex_hull_2d(polygon_2d)
    if len(hull) < 3:
        hull = polygon_2d

    return FaceFrame(
        origin=origin,
        x_axis=x_axis,
        y_axis=y_axis,
        z_axis=z_axis,
        polygon_2d=tuple(hull),
    )


def pick_best_mount_face(
    obj: bpy.types.Object,
    holes: Sequence[BoardHole],
    *,
    min_area_mm2: float,
    plane_tol_mm: float,
    rotation_offset_deg: float = 0.0,
) -> Optional[FacePickResult]:
    """Choose the best mount region facing the boards.

    Handles:
    - diagonal / skewed objects
    - thin / open meshes whose face normals point away from the board (auto-flip)
    - grids of coplanar faces (e.g. circle pads) as one compound mount surface
    """
    if obj is None or obj.type != "MESH" or not holes:
        return None

    board_point, board_normal = average_board_frame(holes)
    if board_point is None or board_normal is None:
        return None

    # Prefer compound planar groups when the object is a coplanar face grid.
    compound = _pick_compound_planar_mount(
        obj,
        holes,
        board_point,
        board_normal,
        min_area_mm2=min_area_mm2,
        plane_tol_mm=plane_tol_mm,
        rotation_offset_deg=rotation_offset_deg,
    )
    # Dense hosts (applied Subsurf circle grids) make per-face scoring
    # catastrophic — trust the compound pick when it succeeds.
    if compound is not None and len(obj.data.polygons) > 2048:
        return compound

    single = _pick_single_face_mount(
        obj,
        holes,
        board_point,
        board_normal,
        min_area_mm2=min_area_mm2,
        plane_tol_mm=plane_tol_mm,
        rotation_offset_deg=rotation_offset_deg,
    )

    candidates = [c for c in (compound, single) if c is not None]
    if not candidates:
        return None
    return max(candidates, key=lambda c: c.score)


def signed_gap_mm_from_frame(frame: FaceFrame, board_point: Vector) -> float:
    return bu_to_mm((board_point - frame.origin).dot(frame.z_axis))


def signed_gap_mm(
    obj: bpy.types.Object,
    face_index: int,
    board_point: Vector,
    rotation_offset_deg: float = 0.0,
) -> Optional[float]:
    frame = build_face_frame(obj, face_index, rotation_offset_deg)
    if frame is None:
        return None
    return signed_gap_mm_from_frame(frame, board_point)


def move_object_to_desired_gap(
    obj: bpy.types.Object,
    face_index: int,
    board_point: Vector,
    desired_gap_mm: float,
    rotation_offset_deg: float = 0.0,
    frame: Optional[FaceFrame] = None,
) -> bool:
    """Translate object so mount-face → board distance along peg axis matches."""
    if frame is None:
        frame = build_face_frame(obj, face_index, rotation_offset_deg)
    if frame is None:
        return False
    current = (board_point - frame.origin).dot(frame.z_axis)
    desired = mm_to_bu(desired_gap_mm)
    delta = desired - current
    if abs(delta) < 1e-9:
        return False
    obj.matrix_world.translation -= frame.z_axis * delta
    return True


def _pick_single_face_mount(
    obj: bpy.types.Object,
    holes: Sequence[BoardHole],
    board_point: Vector,
    board_normal: Vector,
    *,
    min_area_mm2: float,
    plane_tol_mm: float,
    rotation_offset_deg: float,
) -> Optional[FacePickResult]:
    from .mesh_util import best_board_facing_group, group_faces_by_world_normal

    best: Optional[FacePickResult] = None
    mesh = obj.data
    world = obj.matrix_world

    # Only score board-facing faces — skip extruded side walls entirely.
    groups = group_faces_by_world_normal(obj)
    key = best_board_facing_group(
        groups, obj=obj, board_normal=board_normal, board_point=board_point
    )
    candidates = groups.get(key, []) if key is not None else []
    if len(candidates) > 1024:
        step = max(1, len(candidates) // 1024)
        candidates = candidates[::step]

    for face_index in candidates:
        poly = mesh.polygons[face_index]
        area_mm2 = face_area_bu(obj, face_index) * 1_000_000.0
        if area_mm2 < min_area_mm2:
            continue

        base = build_face_frame(obj, face_index, rotation_offset_deg)
        if base is None:
            continue

        verts_world = [world @ mesh.vertices[i].co.copy() for i in poly.vertices]
        for z_axis in (base.z_axis, -base.z_axis):
            frame = build_oriented_frame(
                base.origin, z_axis, verts_world, rotation_offset_deg
            )
            cand = _score_frame(
                frame,
                face_index,
                holes,
                board_point,
                board_normal,
                area_mm2,
                plane_tol_mm,
                auto_compound=False,
            )
            if cand is not None and (best is None or cand.score > best.score):
                best = cand
    return best


def _pick_compound_planar_mount(
    obj: bpy.types.Object,
    holes: Sequence[BoardHole],
    board_point: Vector,
    board_normal: Vector,
    *,
    min_area_mm2: float,
    plane_tol_mm: float,
    rotation_offset_deg: float,
) -> Optional[FacePickResult]:
    from .mesh_util import group_faces_by_world_normal

    mesh = obj.data
    world = obj.matrix_world
    groups = group_faces_by_world_normal(obj)

    # Need a real grid / multi-face plane (circle grids, panels made of islands).
    # Skip wall groups from extrusions (normals nearly perpendicular to the board).
    # Cap how many faces we sample into the hull on heavily subdivided meshes.
    best: Optional[FacePickResult] = None
    for key, indices in groups.items():
        if len(indices) < 2:
            continue

        n = Vector(key).normalized()
        if abs(n.dot(board_normal)) < 0.55:
            continue

        area_mm2 = sum(face_area_bu(obj, i) * 1_000_000.0 for i in indices)
        if area_mm2 < min_area_mm2:
            continue

        # Sample evenly if the group is huge (applied subsurf).
        sample = indices
        if len(indices) > 512:
            step = max(1, len(indices) // 512)
            sample = indices[::step]

        verts_world: List[Vector] = []
        centers: List[Vector] = []
        largest_i = indices[0]
        largest_a = -1.0
        for i in sample:
            poly = mesh.polygons[i]
            a = face_area_bu(obj, i)
            if a > largest_a:
                largest_a = a
                largest_i = i
            centers.append(world @ poly.center)
            for vi in poly.vertices:
                verts_world.append(world @ mesh.vertices[vi].co.copy())

        origin = sum(centers, Vector()) / len(centers)
        for z_axis in (n, -n):
            frame = build_oriented_frame(
                origin, z_axis, verts_world, rotation_offset_deg
            )
            cand = _score_frame(
                frame,
                largest_i,
                holes,
                board_point,
                board_normal,
                area_mm2,
                plane_tol_mm,
                auto_compound=True,
            )
            if cand is not None and (best is None or cand.score > best.score):
                best = cand
    return best


def _score_frame(
    frame: Optional[FaceFrame],
    face_index: int,
    holes: Sequence[BoardHole],
    board_point: Vector,
    board_normal: Vector,
    area_mm2: float,
    plane_tol_mm: float,
    *,
    auto_compound: bool,
) -> Optional[FacePickResult]:
    if frame is None:
        return None

    to_board = board_point - frame.origin
    if to_board.length < 1e-8:
        return None
    facing = frame.z_axis.dot(to_board.normalized())
    facing_n = frame.z_axis.dot(board_normal)
    # Accept either "points at board centroid" or "aligned with board normal".
    facing_score = max(facing, facing_n)
    if facing_score < 0.2:
        return None

    projected = project_holes_to_face_mm(
        holes,
        frame.origin,
        frame.x_axis,
        frame.y_axis,
        frame.z_axis,
        frame.polygon_2d,
        plane_tolerance_mm=plane_tol_mm,
        require_facing=False,  # frame already oriented toward boards
    )
    if not projected:
        return None

    gap_mm = bu_to_mm((board_point - frame.origin).dot(frame.z_axis))
    score = (
        len(projected) * 10.0
        + facing_score * 5.0
        + min(area_mm2 / 1000.0, 30.0)
        + (20.0 if auto_compound else 0.0)
        - abs(gap_mm) * 0.01
    )
    return FacePickResult(
        face_index=face_index,
        score=score,
        hole_count=len(projected),
        facing=facing_score,
        gap_mm=gap_mm,
        area_mm2=area_mm2,
        frame=frame,
        auto_compound=auto_compound,
    )


def gather_points_per_face_island(
    obj: bpy.types.Object,
    holes: Sequence[BoardHole],
    *,
    plane_tol_mm: float,
    rotation_offset_deg: float,
    placement_mode: str,
    outer_band_mm: float,
    max_pegs: int,
    pitch_mm: float,
    mount_z_axis: Optional[Vector] = None,
) -> Tuple[Optional[FaceFrame], List[Tuple[float, float]]]:
    """Place pegs on each coplanar face island (e.g. each circle), then combine.

    Returns (shared_frame, points_in_shared_frame_mm).
    """
    from .placement import apply_placement_filter

    board_point, board_normal = average_board_frame(holes)
    if board_point is None or board_normal is None:
        return None, []

    mesh = obj.data
    world = obj.matrix_world

    from .mesh_util import (
        best_board_facing_group,
        cluster_connected_faces,
        group_faces_by_world_normal,
    )

    groups = group_faces_by_world_normal(obj)
    if not groups:
        return None, []

    # Prefer board-aligned faces; ignore extruded side walls.
    best_key = best_board_facing_group(
        groups, obj=obj, board_normal=board_normal, board_point=board_point
    )
    if best_key is None:
        return None, []
    indices = groups[best_key]
    n = Vector(best_key).normalized()

    # Orient toward boards.
    z_axis = mount_z_axis.normalized() if mount_z_axis is not None else n
    if board_normal.dot(z_axis) < 0 and mount_z_axis is None:
        to_board = board_point - (world @ mesh.polygons[indices[0]].center)
        if to_board.length > 1e-8 and z_axis.dot(to_board.normalized()) < 0:
            z_axis = -z_axis
        elif board_normal.dot(z_axis) < 0:
            z_axis = -z_axis

    # Cluster subdivided/extruded coplanar faces into pads (one circle each).
    pads = cluster_connected_faces(mesh, indices)
    if not pads:
        return None, []

    pad_centers = []
    pad_vert_sets = []
    for pad in pads:
        centers = [world @ mesh.polygons[i].center for i in pad]
        pad_centers.append(sum(centers, Vector()) / len(centers))
        verts = []
        for i in pad:
            for vi in mesh.polygons[i].vertices:
                verts.append(world @ mesh.vertices[vi].co.copy())
        pad_vert_sets.append(verts)

    origin = sum(pad_centers, Vector()) / len(pad_centers)
    all_verts = [v for verts in pad_vert_sets for v in verts]
    shared = build_oriented_frame(origin, z_axis, all_verts, rotation_offset_deg)
    if shared is None:
        return None, []

    combined: List[Tuple[float, float]] = []
    seen = set()
    for face_origin, verts in zip(pad_centers, pad_vert_sets):
        face_frame = build_oriented_frame(
            face_origin, z_axis, verts, rotation_offset_deg
        )
        if face_frame is None:
            continue
        island_pts = project_holes_to_face_mm(
            holes,
            face_frame.origin,
            face_frame.x_axis,
            face_frame.y_axis,
            face_frame.z_axis,
            face_frame.polygon_2d,
            plane_tolerance_mm=plane_tol_mm,
            require_facing=False,
        )
        filtered = apply_placement_filter(
            island_pts,
            face_frame.polygon_2d,
            "ALL" if placement_mode == "ISLANDS" else placement_mode,
            outer_band_mm,
            max_pegs,
            pitch_mm=pitch_mm,
        )
        if not filtered and holes:
            nearest = min(
                holes,
                key=lambda h: (h.world_center - face_origin).length_squared,
            )
            delta = nearest.world_center - shared.origin
            filtered = [
                (
                    bu_to_mm(delta.dot(shared.x_axis)),
                    bu_to_mm(delta.dot(shared.y_axis)),
                )
            ]
            if max_pegs == 0 or max_pegs >= 1:
                filtered = filtered[:1]
            else:
                filtered = []

        for x_mm, y_mm in filtered:
            world_pos = (
                face_frame.origin
                + face_frame.x_axis * (x_mm * 0.001)
                + face_frame.y_axis * (y_mm * 0.001)
            )
            delta = world_pos - shared.origin
            sx = bu_to_mm(delta.dot(shared.x_axis))
            sy = bu_to_mm(delta.dot(shared.y_axis))
            key = (round(sx, 2), round(sy, 2))
            if key in seen:
                continue
            seen.add(key)
            combined.append((sx, sy))

    return shared, combined


def _convex_hull_2d(points: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
    pts = sorted(set((round(p[0], 5), round(p[1], 5)) for p in points))
    if len(pts) <= 2:
        return list(pts)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]
