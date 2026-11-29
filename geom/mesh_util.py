"""Shared mesh helpers for heavy hosts (extruded / subdivided circle grids)."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Dict, Iterator, List, Optional, Sequence, Set, Tuple

import bpy
from mathutils import Vector

from .face import face_area_bu


NormalKey = Tuple[float, float, float]


@contextmanager
def temporary_disable_modifiers(
    objects: Sequence[bpy.types.Object],
    *,
    types: Optional[Set[str]] = None,
):
    """Disable viewport/render on heavy modifiers for the duration of an op.

    Defaults to Subdivision Surface / Multires / Remesh — the ones that explode
    evaluated mesh size and crash mass-place / export on dense grids.
    """
    if types is None:
        types = {"SUBSURF", "MULTIRES", "REMESH", "SOLIDIFY"}

    saved: List[Tuple[bpy.types.Modifier, bool, bool]] = []
    for obj in objects:
        if obj is None or obj.type != "MESH":
            continue
        for mod in obj.modifiers:
            if mod.type not in types:
                continue
            saved.append((mod, mod.show_viewport, mod.show_render))
            mod.show_viewport = False
            mod.show_render = False
    try:
        yield
    finally:
        for mod, show_v, show_r in saved:
            try:
                mod.show_viewport = show_v
                mod.show_render = show_r
            except ReferenceError:
                pass


def group_faces_by_world_normal(
    obj: bpy.types.Object,
) -> Dict[NormalKey, List[int]]:
    world = obj.matrix_world
    groups: Dict[NormalKey, List[int]] = {}
    for i, poly in enumerate(obj.data.polygons):
        n = (world.to_3x3() @ poly.normal).normalized()
        key = (round(n.x, 2), round(n.y, 2), round(n.z, 2))
        groups.setdefault(key, []).append(i)
    return groups


def best_board_facing_group(
    groups: Dict[NormalKey, List[int]],
    *,
    obj: bpy.types.Object,
    board_normal: Vector,
    board_point: Optional[Vector] = None,
    min_align: float = 0.55,
) -> Optional[NormalKey]:
    """Prefer board-aligned face groups over huge extruded side-wall groups."""
    world = obj.matrix_world
    mesh = obj.data
    scored = []
    for key, indices in groups.items():
        n = Vector(key).normalized()
        align = abs(n.dot(board_normal))
        if align < min_align:
            continue
        area = sum(face_area_bu(obj, i) for i in indices)
        if area < 1e-12:
            continue
        toward = 0.0
        if board_point is not None:
            center = sum((world @ mesh.polygons[i].center for i in indices), Vector()) / len(
                indices
            )
            to_board = board_point - center
            if to_board.length > 1e-8:
                toward = n.dot(to_board.normalized())
        score = align * 100.0 + len(indices) + area * 1000.0 + max(toward, 0.0) * 10.0
        scored.append((score, key))
    if not scored:
        if not groups:
            return None
        return max(groups.keys(), key=lambda k: len(groups[k]))
    scored.sort(key=lambda t: t[0], reverse=True)
    return scored[0][1]


def cluster_connected_faces(
    mesh,
    face_indices: Sequence[int],
) -> List[Set[int]]:
    """Connected components among a subset of faces (shared edges only)."""
    face_set = set(face_indices)
    if not face_set:
        return []

    edge_to_faces: Dict[Tuple[int, int], List[int]] = {}
    for fi in face_set:
        verts = list(mesh.polygons[fi].vertices)
        n = len(verts)
        for i in range(n):
            a, b = verts[i], verts[(i + 1) % n]
            key = (a, b) if a < b else (b, a)
            edge_to_faces.setdefault(key, []).append(fi)

    link: Dict[int, Set[int]] = {fi: set() for fi in face_set}
    for faces in edge_to_faces.values():
        subset = [f for f in faces if f in face_set]
        for i, fa in enumerate(subset):
            for fb in subset[i + 1 :]:
                link[fa].add(fb)
                link[fb].add(fa)

    comps: List[Set[int]] = []
    seen: Set[int] = set()
    for seed in face_indices:
        if seed in seen:
            continue
        stack = [seed]
        comp: Set[int] = set()
        seen.add(seed)
        while stack:
            cur = stack.pop()
            comp.add(cur)
            for nb in link.get(cur, ()):
                if nb not in seen:
                    seen.add(nb)
                    stack.append(nb)
        comps.append(comp)
    return comps


def connected_faces_from_seed(mesh, seed: int) -> Set[int]:
    """Flood-fill all faces reachable from seed through shared edges."""
    edge_to_faces: Dict[Tuple[int, int], List[int]] = {}
    for fi, poly in enumerate(mesh.polygons):
        verts = list(poly.vertices)
        n = len(verts)
        for i in range(n):
            a, b = verts[i], verts[(i + 1) % n]
            key = (a, b) if a < b else (b, a)
            edge_to_faces.setdefault(key, []).append(fi)

    link: Dict[int, Set[int]] = {}
    for faces in edge_to_faces.values():
        for i, fa in enumerate(faces):
            for fb in faces[i + 1 :]:
                link.setdefault(fa, set()).add(fb)
                link.setdefault(fb, set()).add(fa)

    seen = {seed}
    stack = [seed]
    while stack:
        cur = stack.pop()
        for nb in link.get(cur, ()):
            if nb not in seen:
                seen.add(nb)
                stack.append(nb)
    return seen


def iter_mount_pads(
    obj: bpy.types.Object,
    *,
    board_normal: Vector,
    board_point: Optional[Vector] = None,
    peg_direction: Optional[Vector] = None,
) -> Tuple[List[Set[int]], Vector]:
    """Return (list of mount-pad face-index sets, outward back normal).

    Pads are connected clusters within the board-facing coplanar group, so
    subdivided circle caps still count as one pad each.
    """
    groups = group_faces_by_world_normal(obj)
    if not groups:
        return [], Vector((0.0, 1.0, 0.0))

    prefer = peg_direction if peg_direction is not None else board_normal
    key = best_board_facing_group(
        groups, obj=obj, board_normal=prefer, board_point=board_point
    )
    if key is None:
        return [], Vector((0.0, 1.0, 0.0))

    back_n = prefer.normalized() if prefer.length > 1e-8 else Vector(key).normalized()
    pads = cluster_connected_faces(obj.data, groups[key])
    return pads, back_n
