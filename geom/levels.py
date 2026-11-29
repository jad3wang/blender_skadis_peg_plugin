"""Distance levels + bias for multi-object board sync."""

from __future__ import annotations

from typing import Dict, List, Sequence, Tuple

import bpy
from mathutils import Vector


MANAGED_PROP = "skadis_managed"
FACE_PROP = "skadis_face_index"
LEVEL_PROP = "skadis_level"
BIAS_PROP = "skadis_object_bias_mm"
AUTO_PICK_PROP = "skadis_auto_pick"


def is_managed(obj: bpy.types.Object) -> bool:
    return bool(obj.get(MANAGED_PROP))


def mark_managed(
    obj: bpy.types.Object,
    face_index: int,
    level: int = 0,
    *,
    auto_pick: bool = False,
) -> None:
    obj[MANAGED_PROP] = True
    obj[FACE_PROP] = int(face_index)
    obj[LEVEL_PROP] = int(level)
    obj[AUTO_PICK_PROP] = bool(auto_pick)
    if BIAS_PROP not in obj:
        obj[BIAS_PROP] = 0.0


def unmark_managed(obj: bpy.types.Object) -> None:
    for key in (MANAGED_PROP, FACE_PROP, LEVEL_PROP, AUTO_PICK_PROP):
        if key in obj:
            del obj[key]


def iter_managed_objects() -> List[bpy.types.Object]:
    return [o for o in bpy.data.objects if o.type == "MESH" and is_managed(o)]


def cluster_levels(
    gaps_mm: Sequence[Tuple[bpy.types.Object, float]],
    *,
    tolerance_mm: float = 15.0,
) -> Dict[str, int]:
    """Cluster objects by board-gap into level indices (0 = closest to board)."""
    if not gaps_mm:
        return {}
    ordered = sorted(gaps_mm, key=lambda t: t[1])
    levels: Dict[str, int] = {}
    clusters: List[List[Tuple[bpy.types.Object, float]]] = []
    for obj, gap in ordered:
        if not clusters or abs(gap - clusters[-1][0][1]) > tolerance_mm:
            clusters.append([(obj, gap)])
        else:
            clusters[-1].append((obj, gap))
    for li, cluster in enumerate(clusters):
        for obj, _gap in cluster:
            levels[obj.name] = li
    return levels


def rebuild_scene_levels(scene, gaps_mm: Sequence[Tuple[bpy.types.Object, float]]) -> None:
    """Refresh scene.skadis_pegs.levels from measured gaps, preserving biases by index."""
    props = scene.skadis_pegs
    old_biases = [item.bias_mm for item in props.levels]
    assignment = cluster_levels(gaps_mm, tolerance_mm=float(props.level_cluster_tol_mm))

    # Representative distance per level.
    level_gaps: Dict[int, List[float]] = {}
    for obj, gap in gaps_mm:
        li = assignment.get(obj.name, 0)
        level_gaps.setdefault(li, []).append(gap)
        mark_managed(
            obj,
            int(obj.get(FACE_PROP, 0)),
            li,
            auto_pick=bool(obj.get(AUTO_PICK_PROP)),
        )

    props.levels.clear()
    for li in sorted(level_gaps.keys()):
        item = props.levels.add()
        avg = sum(level_gaps[li]) / len(level_gaps[li])
        item.label = f"Level {li}"
        item.ref_distance_mm = avg
        item.bias_mm = old_biases[li] if li < len(old_biases) else 0.0
        item.object_count = len(level_gaps[li])


def desired_gap_for_object(obj: bpy.types.Object, props) -> float:
    level = int(obj.get(LEVEL_PROP, 0))
    level_bias = 0.0
    if 0 <= level < len(props.levels):
        level_bias = float(props.levels[level].bias_mm)
    object_bias = float(obj.get(BIAS_PROP, 0.0))
    return (
        float(props.base_extension_mm)
        + float(getattr(props, "base_thickness_mm", 3.0))
        + float(props.board_engage_mm)
        + level_bias
        + object_bias
    )


def sync_managed_objects_to_board(
    scene,
    board_point: Vector,
    *,
    rebuild_pegs_cb=None,
) -> int:
    """Move all managed objects so their mount gap matches extension + biases."""
    props = scene.skadis_pegs
    if not props.auto_sync_to_board:
        return 0

    from .face_pick import move_object_to_desired_gap

    moved = 0
    for obj in iter_managed_objects():
        face_index = int(obj.get(FACE_PROP, -1))
        if face_index < 0 or face_index >= len(obj.data.polygons):
            continue
        desired = desired_gap_for_object(obj, props)
        if move_object_to_desired_gap(
            obj,
            face_index,
            board_point,
            desired,
            props.rotation_offset_deg,
        ):
            moved += 1
        if rebuild_pegs_cb is not None:
            rebuild_pegs_cb(obj, face_index)
    return moved
