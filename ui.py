"""3D Viewport sidebar panel."""

from __future__ import annotations

import bpy

from .peg_systems import registry


class VIEW3D_PT_skadis_pegs(bpy.types.Panel):
    bl_label = "SKÅDIS Pegs"
    bl_idname = "VIEW3D_PT_skadis_pegs"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "SKÅDIS"

    def draw(self, context):
        layout = self.layout
        props = context.scene.skadis_pegs

        layout.prop(props, "active_peg_system")
        layout.prop(props, "live_update")
        if props.live_update and props.has_live_session:
            layout.label(text=f"Live: {props.last_host_name} face {props.last_face_index}", icon="CHECKMARK")
        elif props.live_update:
            layout.label(text="Place pegs once to start live editing", icon="INFO")

        system = registry.get(props.active_peg_system)
        if system is not None:
            box = layout.box()
            system.draw_props(box, props)

        layout.separator()
        layout.prop(props, "parent_to_object")

        col = layout.column(align=True)
        col.operator("skadis.place_pegs", icon="ADD")
        col.operator("skadis.clear_pegs", icon="X")
        col.operator("skadis.boolean_union", icon="MOD_BOOLEAN")

        obj = context.object
        if obj is None or obj.type != "MESH":
            layout.label(text="Select a mesh object", icon="INFO")
        elif obj.mode == "EDIT":
            layout.label(text="Select exactly one face", icon="INFO")


CLASSES = (VIEW3D_PT_skadis_pegs,)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister() -> None:
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
