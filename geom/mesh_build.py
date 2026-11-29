"""Procedural printable SKÅDIS hook mesh builder."""

from __future__ import annotations

import math

import bmesh
import bpy
from mathutils import Vector

from .units import mm_to_bu


def build_skadis_hook_mesh(props, name: str) -> bpy.types.Mesh:
    """Build one printable hook at the origin as a single connected solid.

    Local axes (peg space):
    - +Z: out of the mount face, through the board
    - +Y: up along the board (slot long axis / world-up on the face)
    - +X: slot width

    Stack along +Z (object → board):
    1. Standoff depth peg (controls how far the object sits from the board)
    2. Base flange (what the SKÅDIS board face seats against)
    3. Rounded insert stem through the slot
    4. Simple rear lip (box catch behind the board)
    """
    stem_w = mm_to_bu(props.stem_width_mm)
    stem_h = mm_to_bu(props.stem_height_mm)
    board_t = mm_to_bu(props.board_thickness_mm)
    through = mm_to_bu(props.through_clearance_mm)
    lip_d = mm_to_bu(props.lip_depth_mm)
    lip_h = mm_to_bu(props.lip_height_mm)
    standoff = mm_to_bu(getattr(props, "base_extension_mm", 0.0))
    base_t = mm_to_bu(getattr(props, "base_thickness_mm", 3.0))
    base_w = mm_to_bu(getattr(props, "base_width_mm", props.stem_width_mm))
    base_h = mm_to_bu(getattr(props, "base_height_mm", props.stem_height_mm))
    use_anti = bool(props.use_anti_rotation)
    anti_off = mm_to_bu(props.anti_rotation_offset_mm)
    anti_len = mm_to_bu(props.anti_rotation_length_mm)
    segments = int(getattr(props, "stem_round_segments", 10))
    segments = max(4, min(32, segments))

    reach = board_t + through
    z0 = 0.0
    z_standoff_end = max(0.0, standoff)
    z_base_end = z_standoff_end + max(0.0, base_t)
    z_hook0 = z_base_end
    z_hook1 = z_hook0 + reach

    bm = bmesh.new()

    # --- Depth peg / standoff (object face → base) ---
    if standoff > 1e-9:
        stand_w = min(base_w, stem_w * 1.15)
        stand_h = min(base_h, stem_h * 1.05)
        _add_box(
            bm,
            size=Vector((stand_w, stand_h, standoff)),
            center=Vector((0.0, 0.0, standoff * 0.5)),
        )

    # --- Base flange (board seats against this) ---
    if base_t > 1e-9:
        _add_box(
            bm,
            size=Vector((base_w, base_h, base_t)),
            center=Vector((0.0, 0.0, z_standoff_end + base_t * 0.5)),
        )

    # --- Rounded insert stem through the slot ---
    xy = _obround_xy(stem_w, stem_h, segments)
    _extrude_along_z(bm, xy, z_hook0, z_hook1)

    # --- Rear lip: same stadium profile, extended downward so tip+lip
    # read as one taller rounded rectangle (not a grafted square block). ---
    if lip_h > 1e-9 and lip_d > 1e-9:
        total_h = stem_h + lip_h
        # Shift down so the top stays flush with the stem top.
        y_shift = -lip_h * 0.5
        lip_xy = [
            Vector((p.x, p.y + y_shift, 0.0))
            for p in _obround_xy(stem_w, total_h, segments)
        ]
        # Overlap slightly into the stem tip so remove_doubles welds them.
        z_lip0 = z_hook1 - lip_d
        _extrude_along_z(bm, lip_xy, z_lip0, z_hook1)

    if use_anti and anti_off > 0 and anti_len > 0:
        _add_box(
            bm,
            size=Vector((stem_w * 0.85, stem_w * 0.85, anti_len)),
            center=Vector((0.0, -anti_off, z0 + anti_len * 0.5)),
        )

    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return mesh


def _obround_xy(width: float, height: float, segments: int) -> list:
    """XY outline of a vertical stadium / capsule matching a SKÅDIS slot."""
    hx = width * 0.5
    hy = height * 0.5
    half_flat = max(0.0, hy - hx)
    cy_top = half_flat
    cy_bot = -half_flat

    pts = []
    for i in range(segments + 1):
        ang = math.pi * (i / segments)
        pts.append(Vector((hx * math.cos(ang), cy_top + hx * math.sin(ang), 0.0)))
    for i in range(segments + 1):
        ang = math.pi + math.pi * (i / segments)
        pts.append(Vector((hx * math.cos(ang), cy_bot + hx * math.sin(ang), 0.0)))
    return pts


def _extrude_along_z(
    bm: bmesh.types.BMesh, xy_points: list, z0: float, z1: float
) -> None:
    """Extrude a closed XY outline from z0 to z1 into a solid."""
    n = len(xy_points)
    if n < 3 or abs(z1 - z0) < 1e-12:
        return

    ring0 = [bm.verts.new(Vector((p.x, p.y, z0))) for p in xy_points]
    ring1 = [bm.verts.new(Vector((p.x, p.y, z1))) for p in xy_points]
    bm.verts.ensure_lookup_table()

    try:
        bm.faces.new(list(reversed(ring0)))
    except ValueError:
        pass
    try:
        bm.faces.new(ring1)
    except ValueError:
        pass

    for i in range(n):
        j = (i + 1) % n
        try:
            bm.faces.new([ring0[i], ring0[j], ring1[j], ring1[i]])
        except ValueError:
            pass


def _add_box(bm: bmesh.types.BMesh, size: Vector, center: Vector) -> None:
    hx, hy, hz = size.x * 0.5, size.y * 0.5, size.z * 0.5
    coords = [
        Vector((-hx, -hy, -hz)),
        Vector((hx, -hy, -hz)),
        Vector((hx, hy, -hz)),
        Vector((-hx, hy, -hz)),
        Vector((-hx, -hy, hz)),
        Vector((hx, -hy, hz)),
        Vector((hx, hy, hz)),
        Vector((-hx, hy, hz)),
    ]
    verts = [bm.verts.new(center + c) for c in coords]
    bm.verts.ensure_lookup_table()
    faces = [
        (0, 1, 2, 3),
        (4, 7, 6, 5),
        (0, 4, 5, 1),
        (1, 5, 6, 2),
        (2, 6, 7, 3),
        (3, 7, 4, 0),
    ]
    for idxs in faces:
        try:
            bm.faces.new([verts[i] for i in idxs])
        except ValueError:
            pass
