"""Place / rebuild pegs on a mesh face."""

from __future__ import annotations

from typing import Optional, Tuple

import bpy

from ..geom.face import (
    build_face_frame,
    face_area_bu,
    get_selected_faces,
    local_mm_to_world_matrix,
)
from ..geom.placement import apply_placement_filter, point_in_polygon
from ..geom.units import scene_unit_warning
from ..peg_systems import registry
from ..props import (
    HOST_CUSTOM_PROP,
    PEG_COLLECTION_NAME,
    PEG_CUSTOM_PROP,
    PEG_MATERIAL_NAME,
)


# Prevent recursive rebuilds from property updates.
_REBUILDING = False
_TIMER_PENDING = False


class _PropsOverride:
    """Thin wrapper to override selected attributes without mutating scene props."""

    def __init__(self, base, **overrides):
        object.__setattr__(self, "_base", base)
        object.__setattr__(self, "_overrides", overrides)

    def __getattr__(self, name):
        overrides = object.__getattribute__(self, "_overrides")
        if name in overrides:
            return overrides[name]
        return getattr(object.__getattribute__(self, "_base"), name)


def clear_pegs_for_host(_context, host: bpy.types.Object | None = None) -> int:
    """Remove generated pegs. Always sweeps the SkadisPegs collection for orphans."""
    to_remove = []
    for ob in list(bpy.data.objects):
        tagged = PEG_CUSTOM_PROP in ob or HOST_CUSTOM_PROP in ob
        if host is None:
            if tagged or ob.name.startswith("SkadisPeg_"):
                to_remove.append(ob)
        elif (
            ob.get(PEG_CUSTOM_PROP) == host.name
            or ob.get(HOST_CUSTOM_PROP) == host.name
            or (ob.name.startswith(f"SkadisPeg_{host.name}_"))
        ):
            to_remove.append(ob)

    coll = bpy.data.collections.get(PEG_COLLECTION_NAME)
    if coll is not None:
        for ob in list(coll.objects):
            if ob in to_remove:
                continue
            if host is None or host.name in ob.name or PEG_CUSTOM_PROP in ob:
                to_remove.append(ob)

    count = 0
    seen = set()
    for ob in to_remove:
        if ob.name in seen:
            continue
        seen.add(ob.name)
        mesh = ob.data if ob.type == "MESH" else None
        bpy.data.objects.remove(ob, do_unlink=True)
        if mesh is not None and getattr(mesh, "users", 1) == 0:
            bpy.data.meshes.remove(mesh)
        count += 1
    return count


def ensure_peg_collection(context) -> bpy.types.Collection:
    coll = bpy.data.collections.get(PEG_COLLECTION_NAME)
    if coll is None:
        coll = bpy.data.collections.new(PEG_COLLECTION_NAME)
        context.scene.collection.children.link(coll)
    return coll


def ensure_peg_preview_material() -> bpy.types.Material:
    """Bright pink preview material so pegs are easy to spot."""
    mat = bpy.data.materials.get(PEG_MATERIAL_NAME)
    if mat is None:
        mat = bpy.data.materials.new(PEG_MATERIAL_NAME)
        mat.use_nodes = True
        # Viewport solid-mode color.
        mat.diffuse_color = (1.0, 0.1, 0.75, 1.0)

    # Keep node colors in sync if the material already existed.
    if mat.use_nodes and mat.node_tree:
        for node in mat.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                node.inputs["Base Color"].default_value = (1.0, 0.1, 0.75, 1.0)
                if "Emission Color" in node.inputs:
                    node.inputs["Emission Color"].default_value = (1.0, 0.1, 0.75, 1.0)
                    node.inputs["Emission Strength"].default_value = 0.35
                break
    else:
        mat.diffuse_color = (1.0, 0.1, 0.75, 1.0)

    return mat


def assign_peg_material(obj: bpy.types.Object) -> None:
    mat = ensure_peg_preview_material()
    if obj.data is None:
        return
    if obj.data.materials:
        obj.data.materials[0] = mat
    else:
        obj.data.materials.append(mat)


def rebuild_pegs(
    context,
    obj: bpy.types.Object,
    face_index: int,
    *,
    remember: bool = True,
) -> Tuple[bool, str, int]:
    """Rebuild pegs for obj/face. Returns (ok, message, count)."""
    global _REBUILDING
    if _REBUILDING:
        return False, "Rebuild already in progress", 0

    if obj is None or obj.type != "MESH":
        return False, "Host is not a mesh object", 0

    props = context.scene.skadis_pegs
    system = registry.get(props.active_peg_system)
    if system is None:
        return False, f"Unknown peg system: {props.active_peg_system}", 0

    if face_index < 0 or face_index >= len(obj.data.polygons):
        return False, "Stored face index is no longer valid", 0

    area_mm2 = face_area_bu(obj, face_index) * 1_000_000.0
    min_area = (props.stem_width_mm * props.stem_height_mm) * 2.0
    if area_mm2 < min_area:
        return False, "Selected face is too small for pegs", 0

    was_edit = obj.mode == "EDIT"
    _REBUILDING = True
    try:
        if was_edit:
            bpy.ops.object.mode_set(mode="OBJECT")

        # Ensure evaluated world matrix is current before placing children.
        context.view_layer.update()

        frame = build_face_frame(obj, face_index, props.rotation_offset_deg)
        if frame is None:
            return False, "Could not build a frame for the selected face", 0

        raw_points = list(system.grid_points_mm(props, frame.polygon_2d))
        points = apply_placement_filter(
            raw_points,
            frame.polygon_2d,
            props.placement_mode,
            float(props.outer_band_mm),
            int(props.max_pegs),
            pitch_mm=float(props.pitch_mm),
        )
        if not points:
            clear_pegs_for_host(context, obj)
            return (
                False,
                "No peg positions fit with the current placement settings. "
                "Try Full Grid, a wider outer band, or a lower inset.",
                0,
            )

        clear_pegs_for_host(context, obj)

        # Never place anti-rotation stubs during outer/corners layout — they read as
        # "random hanging squares". Only allow on full-grid when still on-face.
        allow_anti = bool(props.use_anti_rotation) and props.placement_mode == "ALL"
        anti_off = float(props.anti_rotation_offset_mm)
        point_set = {(round(x, 3), round(y, 3)) for x, y in points}
        # Use the full in-face lattice so anti stubs don't hang past the mesh.
        full_set = {(round(x, 3), round(y, 3)) for x, y in raw_points}
        collection = ensure_peg_collection(context)
        created = 0

        for i, (x_mm, y_mm) in enumerate(points):
            below = (x_mm, y_mm - anti_off)
            want_anti = (
                allow_anti
                and (round(below[0], 3), round(below[1], 3)) not in point_set
                and (round(below[0], 3), round(below[1], 3)) in full_set
                and point_in_polygon(below[0], below[1], frame.polygon_2d)
            )

            mesh = system.build_peg_mesh_data(
                _PropsOverride(props, use_anti_rotation=want_anti),
                f"SkadisPeg_{obj.name}_{i:03d}",
            )
            peg_obj = bpy.data.objects.new(mesh.name, mesh)
            peg_obj[PEG_CUSTOM_PROP] = obj.name
            peg_obj[HOST_CUSTOM_PROP] = obj.name
            assign_peg_material(peg_obj)
            collection.objects.link(peg_obj)

            world_mat = local_mm_to_world_matrix(frame, x_mm, y_mm)
            if props.parent_to_object:
                # Parent first, then assign world matrix so Blender keeps transform.
                peg_obj.parent = obj
                peg_obj.matrix_world = world_mat
            else:
                peg_obj.matrix_world = world_mat

            created += 1

        if remember:
            props.last_host_name = obj.name
            props.last_face_index = face_index
            props.has_live_session = True

        return True, f"Placed {created} {system.label} peg(s)", created
    finally:
        _REBUILDING = False


def resolve_live_host(context) -> Tuple[Optional[bpy.types.Object], int]:
    """Return (host, face_index) for the active live session, or (None, -1)."""
    props = context.scene.skadis_pegs
    if not props.has_live_session or props.last_face_index < 0:
        return None, -1

    host = bpy.data.objects.get(props.last_host_name)
    if host is None or host.type != "MESH":
        return None, -1
    if props.last_face_index >= len(host.data.polygons):
        return None, -1
    return host, props.last_face_index


def schedule_live_rebuild() -> None:
    """Debounced rebuild so dragging sliders doesn't thrash every pixel."""
    global _TIMER_PENDING
    if _TIMER_PENDING or _REBUILDING:
        return

    props = bpy.context.scene.skadis_pegs
    if not props.live_update or not props.has_live_session:
        return

    _TIMER_PENDING = True

    def _run():
        global _TIMER_PENDING
        _TIMER_PENDING = False
        context = bpy.context
        if context is None or context.scene is None:
            return None
        scene_props = context.scene.skadis_pegs
        if not scene_props.live_update or not scene_props.has_live_session:
            return None
        host, face_index = resolve_live_host(context)
        if host is None:
            return None
        rebuild_pegs(context, host, face_index, remember=True)
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
        return None

    bpy.app.timers.register(_run, first_interval=0.05)


def on_peg_prop_update(self, context) -> None:
    """Property update callback — refresh pegs while a live session is active."""
    if _REBUILDING:
        return
    if not getattr(self, "live_update", False):
        return
    if not getattr(self, "has_live_session", False):
        return
    schedule_live_rebuild()


class SKADIS_OT_place_pegs(bpy.types.Operator):
    bl_idname = "skadis.place_pegs"
    bl_label = "Place Pegs on Selected Face"
    bl_description = (
        "Generate printable pegs on the single selected mesh face, "
        "aligned to the active peg system's grid. With Live Update on, "
        "later parameter changes rebuild these pegs automatically."
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        obj = context.object
        if obj is None or obj.type != "MESH":
            self.report({"ERROR"}, "Select a mesh object")
            return {"CANCELLED"}

        warning = scene_unit_warning(context.scene)
        if warning:
            self.report({"WARNING"}, warning)

        was_edit = obj.mode == "EDIT"
        selected = get_selected_faces(obj)
        if len(selected) != 1:
            self.report(
                {"ERROR"},
                f"Select exactly one face (currently {len(selected)} selected)",
            )
            return {"CANCELLED"}

        ok, message, _count = rebuild_pegs(
            context, obj, selected[0], remember=True
        )
        if was_edit and obj.mode != "EDIT":
            try:
                bpy.ops.object.mode_set(mode="EDIT")
            except RuntimeError:
                pass

        self.report({"INFO"} if ok else {"ERROR"}, message)
        return {"FINISHED"} if ok else {"CANCELLED"}


CLASSES = (SKADIS_OT_place_pegs,)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister() -> None:
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
