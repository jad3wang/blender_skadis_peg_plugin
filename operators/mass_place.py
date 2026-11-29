"""Mass-apply pegs to multiple selected objects."""

from __future__ import annotations

import bpy

from ..geom.board_holes import detect_all_board_holes, find_board_objects
from ..geom.face_pick import (
    average_board_frame,
    move_object_to_desired_gap,
    pick_best_mount_face,
)
from ..geom.levels import (
    AUTO_PICK_PROP,
    FACE_PROP,
    desired_gap_for_object,
    mark_managed,
    rebuild_scene_levels,
)
from ..geom.units import scene_unit_warning
from .place_pegs import rebuild_pegs


def _is_skippable(obj: bpy.types.Object, board_prefix: str) -> bool:
    if obj.type != "MESH":
        return True
    if obj.name.startswith(board_prefix):
        return True
    if obj.name.startswith("SkadisPeg_"):
        return True
    if obj.name.startswith("SkadisHole_"):
        return True
    return False


class SKADIS_OT_mass_place(bpy.types.Operator):
    bl_idname = "skadis.mass_place"
    bl_label = "Mass Place on Selection"
    bl_description = (
        "For each selected mesh, find the closest/best face that faces the "
        "Skadis boards and can fit pegs (works with diagonal/skewed objects), "
        "place pegs snapped to detected holes, assign distance levels, and "
        "optionally sync object positions to the boards"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        props = context.scene.skadis_pegs
        warning = scene_unit_warning(context.scene)
        if warning:
            self.report({"WARNING"}, warning)

        if props.hole_source != "BOARD_MESHES":
            self.report(
                {"ERROR"},
                "Mass Place requires Hole Source = Detect from Boards",
            )
            return {"CANCELLED"}

        boards = find_board_objects(props.board_name_prefix)
        if not boards:
            self.report(
                {"ERROR"},
                f"No board meshes found starting with '{props.board_name_prefix}'",
            )
            return {"CANCELLED"}

        holes = detect_all_board_holes(props.board_name_prefix, use_cache=True)
        if not holes:
            self.report({"ERROR"}, "No SKÅDIS holes detected on board meshes")
            return {"CANCELLED"}

        board_point, _board_n = average_board_frame(holes)
        if board_point is None:
            self.report({"ERROR"}, "Could not build board plane")
            return {"CANCELLED"}

        selected = [
            o
            for o in context.selected_objects
            if not _is_skippable(o, props.board_name_prefix)
        ]
        if not selected:
            self.report(
                {"ERROR"},
                "Select one or more accessory mesh objects (boards/pegs are skipped)",
            )
            return {"CANCELLED"}

        # Leave edit mode for clean object transforms.
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        from ..geom.mesh_util import temporary_disable_modifiers

        min_area = float(props.stem_width_mm * props.stem_height_mm) * 2.0
        placed = 0
        failed = []
        gaps = []

        # Keep Subsurf/etc off for the whole mass-place pass (face pick + rebuild).
        with temporary_disable_modifiers(selected):
            for obj in selected:
                pick = pick_best_mount_face(
                    obj,
                    holes,
                    min_area_mm2=min_area,
                    plane_tol_mm=float(props.board_plane_tol_mm),
                    rotation_offset_deg=float(props.rotation_offset_deg),
                )
                if pick is None:
                    failed.append(obj.name)
                    continue

                mark_managed(obj, pick.face_index, 0, auto_pick=True)
                ok, _msg, count = rebuild_pegs(
                    context,
                    obj,
                    pick.face_index,
                    remember=True,
                    frame_override=pick.frame,
                    auto_pick=True,
                )
                if not ok or count <= 0:
                    failed.append(f"{obj.name} ({_msg})")
                    continue

                from ..geom.face_pick import signed_gap_mm_from_frame

                gaps.append((obj, signed_gap_mm_from_frame(pick.frame, board_point)))
                placed += 1

            if gaps:
                rebuild_scene_levels(context.scene, gaps)

            # Sync positions so base extension / level bias match board distance.
            if props.auto_sync_to_board:
                for obj in selected:
                    if any(obj.name == f or f.startswith(obj.name + " ") for f in failed):
                        continue
                    face_index = int(obj.get(FACE_PROP, -1))
                    if face_index < 0:
                        continue
                    desired = desired_gap_for_object(obj, props)
                    # Re-pick after/before move so flipped compound frames stay valid.
                    pick = pick_best_mount_face(
                        obj,
                        holes,
                        min_area_mm2=min_area,
                        plane_tol_mm=float(props.board_plane_tol_mm),
                        rotation_offset_deg=float(props.rotation_offset_deg),
                    )
                    frame = pick.frame if pick is not None else None
                    move_object_to_desired_gap(
                        obj,
                        face_index,
                        board_point,
                        desired,
                        props.rotation_offset_deg,
                        frame=frame,
                    )
                    rebuild_pegs(
                        context,
                        obj,
                        face_index,
                        remember=True,
                        auto_pick=True,
                    )

        props.has_live_session = placed > 0
        if placed:
            props.last_host_name = selected[0].name
            props.last_face_index = int(selected[0].get(FACE_PROP, -1))

        msg = f"Placed pegs on {placed}/{len(selected)} object(s), {len(props.levels)} level(s)"
        if failed:
            msg += f". Skipped: {', '.join(failed[:6])}"
            if len(failed) > 6:
                msg += "…"
        self.report({"INFO"} if placed else {"ERROR"}, msg)
        return {"FINISHED"} if placed else {"CANCELLED"}


class SKADIS_OT_sync_to_board(bpy.types.Operator):
    bl_idname = "skadis.sync_to_board"
    bl_label = "Sync Objects to Board"
    bl_description = (
        "Move all managed objects so their mount gap matches "
        "Base Extension + level bias + engage depth"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        props = context.scene.skadis_pegs
        holes = detect_all_board_holes(props.board_name_prefix, use_cache=True)
        board_point, _ = average_board_frame(holes)
        if board_point is None:
            self.report({"ERROR"}, "No board holes to sync against")
            return {"CANCELLED"}

        from ..geom.levels import iter_managed_objects

        from ..geom.mesh_util import temporary_disable_modifiers

        managed = list(iter_managed_objects())
        moved = 0
        with temporary_disable_modifiers(managed):
            for obj in managed:
                face_index = int(obj.get(FACE_PROP, -1))
                if face_index < 0:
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
                rebuild_pegs(context, obj, face_index, remember=True)

        self.report({"INFO"}, f"Synced {moved} object(s) to board")
        return {"FINISHED"}


CLASSES = (
    SKADIS_OT_mass_place,
    SKADIS_OT_sync_to_board,
)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister() -> None:
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
