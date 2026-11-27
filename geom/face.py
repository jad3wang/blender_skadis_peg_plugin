"""Selected-face frame and 2D projection helpers."""

from __future__ import annotations

from typing import List, Optional, Tuple

import bmesh
import bpy
from mathutils import Matrix, Vector

from .units import bu_to_mm, deg_to_rad
from ..peg_systems.base import FaceFrame


def get_selected_faces(obj: bpy.types.Object) -> List[int]:
    """Return selected face indices. Works in Edit or Object mode."""
    if obj is None or obj.type != "MESH":
        return []

    if obj.mode == "EDIT":
        bm = bmesh.from_edit_mesh(obj.data)
        return [f.index for f in bm.faces if f.select]

    bm = bmesh.new()
    bm.from_mesh(obj.data)
    selected = [f.index for f in bm.faces if f.select]
    bm.free()
    return selected


def build_face_frame(
    obj: bpy.types.Object,
    face_index: int,
    rotation_offset_deg: float = 0.0,
) -> Optional[FaceFrame]:
    """Build a world-space frame on the given face.

    Z = outward face normal.
    Y = world up projected onto the face (so "top-left" is meaningful).
    X = Y × Z (right-handed).
    """
    if obj is None or obj.type != "MESH":
        return None

    mesh = obj.data
    if face_index < 0 or face_index >= len(mesh.polygons):
        return None

    poly = mesh.polygons[face_index]
    world = obj.matrix_world

    verts_world: List[Vector] = [world @ mesh.vertices[i].co.copy() for i in poly.vertices]
    if len(verts_world) < 3:
        return None

    origin = sum(verts_world, Vector((0.0, 0.0, 0.0))) / len(verts_world)

    normal_local = poly.normal.copy()
    z_axis = (world.to_3x3() @ normal_local).normalized()
    if z_axis.length < 1e-8:
        return None

    world_up = Vector((0.0, 0.0, 1.0))
    y_axis = (world_up - z_axis * world_up.dot(z_axis))
    if y_axis.length < 1e-6:
        # Face is horizontal — fall back to longest edge as X, derive Y.
        x_fallback = _longest_edge_direction(verts_world)
        x_fallback = (x_fallback - z_axis * x_fallback.dot(z_axis)).normalized()
        if x_fallback.length < 1e-8:
            x_fallback = z_axis.orthogonal().normalized()
        y_axis = z_axis.cross(x_fallback).normalized()
        x_axis = y_axis.cross(z_axis).normalized()
    else:
        y_axis = y_axis.normalized()
        x_axis = y_axis.cross(z_axis).normalized()
        y_axis = z_axis.cross(x_axis).normalized()

    if abs(rotation_offset_deg) > 1e-9:
        rot = Matrix.Rotation(deg_to_rad(rotation_offset_deg), 3, z_axis)
        x_axis = (rot @ x_axis).normalized()
        y_axis = (rot @ y_axis).normalized()

    polygon_2d: List[Tuple[float, float]] = []
    for v in verts_world:
        delta = v - origin
        polygon_2d.append((bu_to_mm(delta.dot(x_axis)), bu_to_mm(delta.dot(y_axis))))

    return FaceFrame(
        origin=origin,
        x_axis=x_axis,
        y_axis=y_axis,
        z_axis=z_axis,
        polygon_2d=tuple(polygon_2d),
    )


def _longest_edge_direction(verts_world: List[Vector]) -> Vector:
    best = Vector((1.0, 0.0, 0.0))
    best_len = -1.0
    n = len(verts_world)
    for i in range(n):
        a = verts_world[i]
        b = verts_world[(i + 1) % n]
        edge = b - a
        length = edge.length
        if length > best_len:
            best_len = length
            best = edge.normalized()
    return best


def local_mm_to_world_matrix(frame: FaceFrame, x_mm: float, y_mm: float) -> Matrix:
    """Matrix placing a peg at face-local (x_mm, y_mm) with Z along the face normal."""
    from .units import mm_to_bu

    offset = frame.x_axis * mm_to_bu(x_mm) + frame.y_axis * mm_to_bu(y_mm)
    location = frame.origin + offset
    return Matrix(
        (
            (frame.x_axis.x, frame.y_axis.x, frame.z_axis.x, location.x),
            (frame.x_axis.y, frame.y_axis.y, frame.z_axis.y, location.y),
            (frame.x_axis.z, frame.y_axis.z, frame.z_axis.z, location.z),
            (0.0, 0.0, 0.0, 1.0),
        )
    )


def face_area_bu(obj: bpy.types.Object, face_index: int) -> float:
    if obj is None or obj.type != "MESH":
        return 0.0
    mesh = obj.data
    if face_index < 0 or face_index >= len(mesh.polygons):
        return 0.0
    scale = obj.matrix_world.to_scale()
    avg = (abs(scale.x) + abs(scale.y) + abs(scale.z)) / 3.0
    return float(mesh.polygons[face_index].area) * (avg * avg)
