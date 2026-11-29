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
        if props.live_update:
            layout.prop(props, "live_update_scope", text="Scope")
        layout.prop(props, "auto_sync_to_board")
        if props.live_update and props.has_live_session:
            preview_name = props.last_host_name
            obj = context.object
            if obj is not None and obj.type == "MESH" and obj.get("skadis_managed"):
                preview_name = obj.name
            if props.live_update_scope == "PREVIEW":
                layout.label(text=f"Previewing: {preview_name}", icon="HIDE_OFF")
            else:
                layout.label(
                    text=f"Live: all pegged · last {preview_name}",
                    icon="CHECKMARK",
                )
        elif props.live_update:
            layout.label(text="Place pegs once to start live editing", icon="INFO")

        system = registry.get(props.active_peg_system)
        if system is not None:
            box = layout.box()
            system.draw_props(box, props)

        layout.separator()
        layout.prop(props, "parent_to_object")
        layout.prop(props, "board_engage_mm")

        col = layout.column(align=True)
        col.operator("skadis.mass_place", icon="OUTLINER_OB_GROUP_INSTANCE")
        col.operator("skadis.place_pegs", icon="ADD")
        col.operator("skadis.apply_to_all", icon="CHECKMARK")
        col.operator("skadis.sync_to_board", icon="CON_LOCLIKE")
        col.operator("skadis.clear_pegs", icon="X")
        col.operator("skadis.boolean_union", icon="MOD_BOOLEAN")

        box = layout.box()
        box.label(text="Back Markers")
        box.prop(props, "marker_mode")
        box.prop(props, "marker_size_mm")
        box.prop(props, "marker_depth_mm")
        box.prop(props, "marker_start_index")
        row = box.row(align=True)
        row.operator("skadis.add_markers", icon="FONT_DATA")
        row.operator("skadis.clear_markers", text="", icon="X")

        box = layout.box()
        box.label(text="Export")
        box.prop(props, "export_mode")
        box.prop(props, "export_directory")
        box.operator("skadis.export_stl_batch", icon="EXPORT")

        if props.levels:
            box = layout.box()
            box.label(text="Levels (distance clusters)")
            box.prop(props, "level_cluster_tol_mm")
            for item in props.levels:
                row = box.row(align=True)
                row.label(text=f"{item.label} · {item.object_count} obj · ~{item.ref_distance_mm:.1f}mm")
                row.prop(item, "bias_mm", text="Bias")

        if props.hole_source == "BOARD_MESHES":
            layout.label(
                text="Select accessories → Mass Place (boards/pegs skipped)",
                icon="INFO",
            )
            layout.label(
                text="Circle grids / thin meshes auto-flip toward boards",
                icon="INFO",
            )

        obj = context.object
        if obj is None or obj.type != "MESH":
            layout.label(text="Select mesh object(s)", icon="INFO")
        elif obj.mode == "EDIT":
            layout.label(text="Or Edit Mode: select one face → Place Pegs", icon="INFO")


CLASSES = (VIEW3D_PT_skadis_pegs,)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister() -> None:
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
