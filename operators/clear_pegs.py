"""Clear generated pegs and boolean-union them into the host."""

from __future__ import annotations

import bpy

from ..props import HOST_CUSTOM_PROP, PEG_CUSTOM_PROP


def _iter_pegs_for_host(host_name: str):
    for ob in list(bpy.data.objects):
        if ob.type != "MESH":
            continue
        if ob.get(PEG_CUSTOM_PROP) == host_name or ob.get(HOST_CUSTOM_PROP) == host_name:
            yield ob


class SKADIS_OT_clear_pegs(bpy.types.Operator):
    bl_idname = "skadis.clear_pegs"
    bl_label = "Clear Pegs"
    bl_description = "Remove addon-generated pegs for the active object (or last host)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        props = context.scene.skadis_pegs
        host = context.object
        host_name = None
        if host is not None and host.type == "MESH":
            host_name = host.name
        elif props.last_host_name:
            host_name = props.last_host_name

        if not host_name:
            self.report({"ERROR"}, "No host object to clear pegs from")
            return {"CANCELLED"}

        removed = 0
        for peg in list(_iter_pegs_for_host(host_name)):
            mesh = peg.data
            bpy.data.objects.remove(peg, do_unlink=True)
            if mesh is not None and mesh.users == 0:
                bpy.data.meshes.remove(mesh)
            removed += 1

        # Stop live rebuilds until the user places again.
        props.has_live_session = False
        props.last_face_index = -1

        if removed == 0:
            self.report({"WARNING"}, f"No pegs found for '{host_name}'")
        else:
            self.report({"INFO"}, f"Removed {removed} peg(s)")
        return {"FINISHED"}


class SKADIS_OT_boolean_union(bpy.types.Operator):
    bl_idname = "skadis.boolean_union"
    bl_label = "Boolean Union into Object"
    bl_description = (
        "Boolean-union all generated pegs into the host mesh, "
        "then remove the separate peg objects"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        host = context.object
        if host is None or host.type != "MESH":
            self.report({"ERROR"}, "Select the host mesh object")
            return {"CANCELLED"}

        if host.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        pegs = list(_iter_pegs_for_host(host.name))
        if not pegs:
            self.report({"ERROR"}, "No generated pegs found for this object")
            return {"CANCELLED"}

        from ..geom.mesh_util import temporary_disable_modifiers

        # Keep Subsurf/etc off while booleaning — evaluating them with EXACT
        # bools on dense hosts is a common crash path.
        with temporary_disable_modifiers([host]):
            for i, peg in enumerate(pegs):
                # Pegs must be visible / in a scene collection for boolean targets.
                mod = host.modifiers.new(name=f"SkadisBool_{i:03d}", type="BOOLEAN")
                mod.operation = "UNION"
                mod.solver = "EXACT"
                mod.object = peg

            # Select host and apply modifiers in order.
            view_layer = context.view_layer
            for ob in view_layer.objects:
                ob.select_set(False)
            host.select_set(True)
            view_layer.objects.active = host

            for mod in list(host.modifiers):
                if not mod.name.startswith("SkadisBool_"):
                    continue
                try:
                    bpy.ops.object.modifier_apply(modifier=mod.name)
                except RuntimeError as exc:
                    self.report({"ERROR"}, f"Boolean apply failed: {exc}")
                    return {"CANCELLED"}

        # Remove peg objects after successful union.
        for peg in pegs:
            mesh = peg.data
            bpy.data.objects.remove(peg, do_unlink=True)
            if mesh is not None and mesh.users == 0:
                bpy.data.meshes.remove(mesh)

        props = context.scene.skadis_pegs
        props.has_live_session = False
        props.last_face_index = -1

        self.report({"INFO"}, f"Unioned {len(pegs)} peg(s) into '{host.name}'")
        return {"FINISHED"}


CLASSES = (
    SKADIS_OT_clear_pegs,
    SKADIS_OT_boolean_union,
)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister() -> None:
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
