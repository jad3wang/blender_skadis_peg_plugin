"""Procedural printable SKÅDIS hook mesh builder."""

from __future__ import annotations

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

    The hook is an L in the YZ plane: stem through the board + rear lip down.
    Anti-rotation stubs are optional and only added when explicitly enabled.
    """
    stem_w = mm_to_bu(props.stem_width_mm)
    stem_h = mm_to_bu(props.stem_height_mm)
    board_t = mm_to_bu(props.board_thickness_mm)
    through = mm_to_bu(props.through_clearance_mm)
    lip_d = mm_to_bu(props.lip_depth_mm)
    lip_h = mm_to_bu(props.lip_height_mm)
    use_anti = bool(props.use_anti_rotation)
    anti_off = mm_to_bu(props.anti_rotation_offset_mm)
    anti_len = mm_to_bu(props.anti_rotation_length_mm)

    reach = board_t + through

    bm = bmesh.new()

    # Connected L-profile in YZ, extruded along X.
    # Stem: y in [-stem_h/2, +stem_h/2], z in [0, reach]
    # Lip:  y in [-stem_h/2 - lip_h, -stem_h/2], z in [reach - lip_d, reach]
    # Sharing the corner so it's one solid, not two floating boxes.
    y0 = -stem_h * 0.5
    y1 = stem_h * 0.5
    y_lip = y0 - lip_h
    z0 = 0.0
    z1 = reach
    z_lip = reach - lip_d

    # 6-point L outline (YZ), counterclockwise.
    profile = [
        Vector((0.0, y0, z0)),
        Vector((0.0, y1, z0)),
        Vector((0.0, y1, z1)),
        Vector((0.0, y_lip, z1)),
        Vector((0.0, y_lip, z_lip)),
        Vector((0.0, y0, z_lip)),
    ]
    _extrude_profile_x(bm, profile, stem_w)

    if use_anti and anti_off > 0 and anti_len > 0:
        # Kept optional; off by default. Only used when still on-face.
        _add_box(
            bm,
            size=Vector((stem_w * 0.85, stem_w * 0.85, anti_len)),
            center=Vector((0.0, -anti_off, anti_len * 0.5)),
        )

    # Weld / cleanup to avoid tiny disconnected shards from boolean-ish overlaps.
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return mesh


def _extrude_profile_x(bm: bmesh.types.BMesh, profile_yz: list, width: float) -> None:
    """Extrude a YZ profile symmetrically along X into a solid."""
    hx = width * 0.5
    n = len(profile_yz)
    # Two rings of verts.
    ring0 = [bm.verts.new(Vector((-hx, p.y, p.z))) for p in profile_yz]
    ring1 = [bm.verts.new(Vector((hx, p.y, p.z))) for p in profile_yz]
    bm.verts.ensure_lookup_table()

    # Cap at -X (reverse winding) and +X.
    bm.faces.new(list(reversed(ring0)))
    bm.faces.new(ring1)

    # Side quads.
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new([ring0[i], ring0[j], ring1[j], ring1[i]])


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
