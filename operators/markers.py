"""Operators for sequential back-side placement markers."""

from __future__ import annotations

import bpy

from ..geom.face_pick import pick_best_mount_face
from ..geom.board_holes import detect_all_board_holes
from ..geom.levels import iter_managed_objects
from ..geom.markers import (
    clear_markers_for_hosts,
    collect_marker_targets,
    create_number_markers,
)
from ..props import HOST_CUSTOM_PROP, PEG_CUSTOM_PROP


def _hosts_from_context(context) -> list:
    props = context.scene.skadis_pegs
    managed = iter_managed_objects()
    if managed:
        return managed

    selected = [
        o
        for o in context.selected_objects
        if o.type == "MESH"
        and not o.name.startswith(props.board_name_prefix)
        and not o.name.startswith("SkadisPeg_")
        and not o.name.startswith("SkadisMarker_")
    ]
    return selected


class SKADIS_OT_add_markers(bpy.types.Operator):
    bl_idname = "skadis.add_markers"
    bl_label = "Add Back Markers"
    bl_description = (
        "Add sequential number markers on the back of pegged objects "
        "(or selected meshes), ordered right→left, top→bottom so it reads L→R when flipped"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        props = context.scene.skadis_pegs
        hosts = _hosts_from_context(context)
        if not hosts:
            self.report({"ERROR"}, "No managed/selected objects to mark")
            return {"CANCELLED"}

        peg_dir = None
        # Prefer the actual peg +Z if pegs already exist on the first host.
        for peg in bpy.data.objects:
            if peg.get(PEG_CUSTOM_PROP) == hosts[0].name and peg.type == "MESH":
                from mathutils import Vector

                peg_dir = (peg.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
                break
        if peg_dir is None and props.hole_source == "BOARD_MESHES":
            holes = detect_all_board_holes(props.board_name_prefix, use_cache=True)
            if holes:
                pick = pick_best_mount_face(
                    hosts[0],
                    holes,
                    min_area_mm2=1.0,
                    plane_tol_mm=float(props.board_plane_tol_mm),
                    rotation_offset_deg=float(props.rotation_offset_deg),
                )
                if pick is not None:
                    peg_dir = pick.frame.z_axis

        from ..geom.mesh_util import temporary_disable_modifiers

        with temporary_disable_modifiers(hosts):
            clear_markers_for_hosts(hosts)
            targets = collect_marker_targets(
                hosts,
                mode=props.marker_mode,
                peg_direction=peg_dir,
            )
            if not targets:
                self.report({"ERROR"}, "No marker targets found")
                return {"CANCELLED"}

            # Clearance ≈ half stem + marker so digits don't sit on pegs.
            avoid_mm = max(
                float(props.marker_size_mm) * 0.75,
                float(props.stem_width_mm) * 0.5 + float(props.stem_height_mm) * 0.35 + 2.0,
            )
            created = create_number_markers(
                context,
                targets,
                size_mm=float(props.marker_size_mm),
                depth_mm=float(props.marker_depth_mm),
                start_index=int(props.marker_start_index),
                avoid_radius_mm=avoid_mm,
            )
        self.report(
            {"INFO"},
            f"Added {len(created)} marker(s) "
            f"({props.marker_mode.lower()}, "
            f"{props.marker_start_index}–{props.marker_start_index + len(created) - 1})",
        )
        return {"FINISHED"}


class SKADIS_OT_clear_markers(bpy.types.Operator):
    bl_idname = "skadis.clear_markers"
    bl_label = "Clear Markers"
    bl_description = "Remove addon-generated placement number markers"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        hosts = _hosts_from_context(context)
        removed = clear_markers_for_hosts(hosts if hosts else None)
        self.report({"INFO"}, f"Removed {removed} marker(s)")
        return {"FINISHED"}


CLASSES = (
    SKADIS_OT_add_markers,
    SKADIS_OT_clear_markers,
)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister() -> None:
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
