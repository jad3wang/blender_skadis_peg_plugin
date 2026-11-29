"""Scene properties for the SKÅDIS peg addon."""

from __future__ import annotations

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    StringProperty,
)

from .peg_systems import registry


PEG_CUSTOM_PROP = "skadis_peg_id"
PEG_COLLECTION_NAME = "SkadisPegs"
HOST_CUSTOM_PROP = "skadis_peg_host"
PEG_MATERIAL_NAME = "SkadisPeg_PreviewPink"


def _peg_system_items(self, context):
    items = registry.items()
    if not items:
        return [("skadis", "SKÅDIS", "IKEA SKÅDIS")]
    return items


def _live_update(self, context):
    # Imported lazily to avoid circular import at module load.
    from .operators.place_pegs import on_peg_prop_update

    on_peg_prop_update(self, context)


def _level_bias_update(self, context):
    from .operators.place_pegs import on_peg_prop_update

    # Level items live under scene.skadis_pegs; forward to the same live path.
    if context is not None and hasattr(context.scene, "skadis_pegs"):
        on_peg_prop_update(context.scene.skadis_pegs, context)


class SkadisLevelItem(bpy.types.PropertyGroup):
    """One distance cluster of managed accessories."""

    label: StringProperty(name="Level", default="Level")
    ref_distance_mm: FloatProperty(
        name="Ref Distance (mm)",
        description="Average board-gap when this level was assigned",
        default=0.0,
    )
    object_count: IntProperty(name="Objects", default=0, min=0)
    bias_mm: FloatProperty(
        name="Bias (mm)",
        description=(
            "Extra offset for every object on this level. "
            "Positive pushes objects farther from the board"
        ),
        default=0.0,
        soft_min=-100.0,
        soft_max=200.0,
        update=_level_bias_update,
    )


class SkadisPegProperties(bpy.types.PropertyGroup):
    """All tweakable peg / grid settings (stored on the Scene)."""

    active_peg_system: EnumProperty(
        name="Peg System",
        description="Hanging mechanism definition (swap to change peg style later)",
        items=_peg_system_items,
        update=_live_update,
    )

    live_update: BoolProperty(
        name="Live Update",
        description=(
            "After placing pegs once, changing parameters rebuilds them automatically"
        ),
        default=True,
    )
    live_update_scope: EnumProperty(
        name="Live Scope",
        description=(
            "What Live Update rebuilds while dragging settings. "
            "Preview One is fast; use Apply to All when the preview looks right"
        ),
        items=(
            (
                "PREVIEW",
                "Preview One",
                "Only update the active managed object (or last live host)",
            ),
            (
                "ALL",
                "All Pegged",
                "Rebuild every managed object on each change (can lag)",
            ),
        ),
        default="PREVIEW",
    )

    # --- Grid ---
    pitch_mm: FloatProperty(
        name="Pitch (mm)",
        description="Center-to-center spacing of the primary grid",
        default=40.0,
        min=1.0,
        soft_max=100.0,
        update=_live_update,
    )
    use_staggered_grid: BoolProperty(
        name="Staggered Grid",
        description="Include the second SKÅDIS lattice offset by the stagger amount",
        default=True,
        update=_live_update,
    )
    stagger_mm: FloatProperty(
        name="Stagger (mm)",
        description="Offset of the second lattice (SKÅDIS default 20 mm)",
        default=20.0,
        min=0.0,
        soft_max=50.0,
        update=_live_update,
    )
    inset_margin_mm: FloatProperty(
        name="Inset Margin (mm)",
        description="Keep pegs this far inside the face boundary",
        default=8.0,
        min=0.0,
        soft_max=40.0,
        update=_live_update,
    )
    origin_offset_x_mm: FloatProperty(
        name="Origin Offset X (mm)",
        description="Shift the grid along the face X axis",
        default=0.0,
        soft_min=-100.0,
        soft_max=100.0,
        update=_live_update,
    )
    origin_offset_y_mm: FloatProperty(
        name="Origin Offset Y (mm)",
        description="Shift the grid along the face Y axis",
        default=0.0,
        soft_min=-100.0,
        soft_max=100.0,
        update=_live_update,
    )
    rotation_offset_deg: FloatProperty(
        name="Rotation Offset (°)",
        description="Rotate the grid in the face plane",
        default=0.0,
        soft_min=-180.0,
        soft_max=180.0,
        update=_live_update,
    )
    hole_source: EnumProperty(
        name="Hole Source",
        description="Where peg positions come from",
        items=(
            (
                "THEORETICAL",
                "Theoretical Grid",
                "Build a SKÅDIS lattice mathematically on the selected face",
            ),
            (
                "BOARD_MESHES",
                "Detect from Boards",
                "Snap to real hole centers detected on Skadis Board meshes in the scene",
            ),
        ),
        default="BOARD_MESHES",
        update=_live_update,
    )
    board_name_prefix: StringProperty(
        name="Board Name Prefix",
        description="Only scan mesh objects whose names start with this (e.g. 'Skadis Board')",
        default="Skadis Board",
        update=_live_update,
    )
    board_plane_tol_mm: FloatProperty(
        name="Board Plane Tol (mm)",
        description=(
            "Max distance along the face normal from a board hole. "
            "Raise this if the accessory is offset from the boards in the planner. "
            "Holes are still filtered to those that project inside the face"
        ),
        default=500.0,
        min=1.0,
        soft_max=2000.0,
        update=_live_update,
    )
    placement_mode: EnumProperty(
        name="Placement",
        description="Which candidate points to keep after holes are gathered",
        items=(
            ("ALL", "Full Grid", "Place a peg on every valid point inside the mount"),
            (
                "OUTER",
                "Outer Edges",
                "Only pegs near the outer boundary of the whole mount",
            ),
            (
                "CORNERS",
                "Corners Only",
                "One peg nearest each corner of the whole mount",
            ),
            (
                "ISLANDS",
                "Per Face / Circle",
                "Treat each coplanar face (e.g. each circle) separately and place pegs on each",
            ),
        ),
        default="ISLANDS",
        update=_live_update,
    )
    outer_band_mm: FloatProperty(
        name="Outer Band (mm)",
        description=(
            "How far from the face edge counts as 'outer'. "
            "Combined with grid-perimeter detection"
        ),
        default=30.0,
        min=1.0,
        soft_max=80.0,
        update=_live_update,
    )
    max_pegs: IntProperty(
        name="Max Pegs",
        description=(
            "Limit peg count (0 = no limit). "
            "In Per Face / Circle and Full Grid, pegs nearest the center are kept "
            "(better real-world obscuration). "
            "In Outer/Corners the limit still prefers the perimeter"
        ),
        default=1,
        min=0,
        soft_max=64,
        update=_live_update,
    )

    # --- Hook ---
    base_extension_mm: FloatProperty(
        name="Standoff Depth (mm)",
        description=(
            "Depth peg between the object and the base flange. "
            "Controls how far the object sits from the board"
        ),
        default=0.0,
        min=0.0,
        soft_max=40.0,
        update=_live_update,
    )
    base_thickness_mm: FloatProperty(
        name="Base Thickness (mm)",
        description=(
            "Flange thickness that seats against the front of the SKÅDIS board. "
            "The board hooks onto this base; standoff depth is separate"
        ),
        default=3.0,
        min=0.5,
        soft_max=12.0,
        update=_live_update,
    )
    base_width_mm: FloatProperty(
        name="Base Width (mm)",
        description="Width of the base flange (X). Often a bit wider than the stem",
        default=6.0,
        min=1.0,
        soft_max=20.0,
        update=_live_update,
    )
    base_height_mm: FloatProperty(
        name="Base Height (mm)",
        description="Height of the base flange (Y). Often a bit taller than the stem",
        default=14.0,
        min=1.0,
        soft_max=30.0,
        update=_live_update,
    )
    stem_width_mm: FloatProperty(
        name="Stem Width (mm)",
        description="Tab width across the slot (slot is ~5 mm; leave clearance)",
        default=4.5,
        min=1.0,
        soft_max=5.0,
        update=_live_update,
    )
    stem_height_mm: FloatProperty(
        name="Stem Height (mm)",
        description="Tab height along the slot (slot is ~15 mm)",
        default=12.0,
        min=2.0,
        soft_max=15.0,
        update=_live_update,
    )
    stem_round_segments: IntProperty(
        name="Stem Roundness",
        description=(
            "Segments per rounded end of the insert (obround). "
            "Higher = smoother match to the SKÅDIS slot tips"
        ),
        default=10,
        min=4,
        max=32,
        update=_live_update,
    )
    board_thickness_mm: FloatProperty(
        name="Board Thickness (mm)",
        description="SKÅDIS board thickness",
        default=5.0,
        min=1.0,
        soft_max=10.0,
        update=_live_update,
    )
    through_clearance_mm: FloatProperty(
        name="Through Clearance (mm)",
        description="Extra stem length past the board before the lip",
        default=0.4,
        min=0.0,
        soft_max=2.0,
        update=_live_update,
    )
    lip_depth_mm: FloatProperty(
        name="Lip Depth (mm)",
        description="How thick the rear lip is (along Z behind the board)",
        default=3.0,
        min=0.5,
        soft_max=8.0,
        update=_live_update,
    )
    lip_height_mm: FloatProperty(
        name="Lip Height (mm)",
        description="How far the rear lip hangs down behind the board",
        default=4.0,
        min=0.5,
        soft_max=10.0,
        update=_live_update,
    )
    use_anti_rotation: BoolProperty(
        name="Anti-Rotation Peg",
        description=(
            "Add a second stub one pitch below (Full Grid only). "
            "Leave off for Outer/Corners — stubs look like stray squares"
        ),
        default=False,
        update=_live_update,
    )
    anti_rotation_offset_mm: FloatProperty(
        name="Anti-Rotation Offset (mm)",
        description="Distance below the main hook for the anti-rotation stub",
        default=40.0,
        min=5.0,
        soft_max=80.0,
        update=_live_update,
    )
    anti_rotation_length_mm: FloatProperty(
        name="Anti-Rotation Length (mm)",
        description="How far the anti-rotation stub sticks into the board slot",
        default=4.0,
        min=1.0,
        soft_max=10.0,
        update=_live_update,
    )

    # --- Placement options ---
    parent_to_object: BoolProperty(
        name="Parent to Object",
        description="Parent generated pegs to the host mesh object",
        default=True,
        update=_live_update,
    )
    auto_sync_to_board: BoolProperty(
        name="Auto Sync to Board",
        description=(
            "When standoff/base thickness or level bias changes, move managed "
            "objects so pegs still meet the boards"
        ),
        default=True,
    )
    board_engage_mm: FloatProperty(
        name="Engage Depth (mm)",
        description=(
            "Extra face→board gap beyond standoff + base (e.g. small air gap). "
            "Used when syncing object positions"
        ),
        default=0.0,
        soft_min=-20.0,
        soft_max=40.0,
        update=_live_update,
    )
    level_cluster_tol_mm: FloatProperty(
        name="Level Cluster Tol (mm)",
        description="Gaps within this range are treated as the same level",
        default=15.0,
        min=1.0,
        soft_max=80.0,
    )
    levels: CollectionProperty(type=SkadisLevelItem)

    # --- Markers ---
    marker_mode: EnumProperty(
        name="Marker Mode",
        description="Where to place sequential back-side numbers",
        items=(
            (
                "ISLAND",
                "Per Face / Circle",
                "Number each coplanar face/circle left→right, top→bottom",
            ),
            (
                "OBJECT",
                "Per Object",
                "One number per pegged object, ordered left→right, top→bottom",
            ),
        ),
        default="ISLAND",
    )
    marker_size_mm: FloatProperty(
        name="Marker Size (mm)",
        description="Height of the number text",
        default=8.0,
        min=2.0,
        soft_max=30.0,
    )
    marker_depth_mm: FloatProperty(
        name="Marker Depth (mm)",
        description="How far the number is raised from the back",
        default=1.2,
        min=0.2,
        soft_max=5.0,
    )
    marker_start_index: IntProperty(
        name="Start Number",
        description="First marker number in the sequence",
        default=1,
        min=1,
    )

    # --- Export ---
    export_mode: EnumProperty(
        name="Export Mode",
        description="How batch STL export splits files",
        items=(
            (
                "ISLAND",
                "Per Face / Circle",
                "Each pad/circle island (with its pegs + markers) becomes its own STL",
            ),
            (
                "OBJECT",
                "Per Object",
                "One STL per Blender object (whole mesh joined with all pegs)",
            ),
        ),
        default="ISLAND",
    )
    export_directory: StringProperty(
        name="Export Folder",
        description="Last folder used for batch STL export",
        default="",
        subtype="DIR_PATH",
    )

    last_host_name: StringProperty(
        name="Last Host",
        description="Name of the last object pegs were placed on",
        default="",
    )
    last_face_index: IntProperty(
        name="Last Face Index",
        description="Face index used for the active live peg session",
        default=-1,
        min=-1,
    )
    has_live_session: BoolProperty(
        name="Has Live Session",
        description="True after a successful Place; enables live parameter rebuilds",
        default=False,
    )


CLASSES = (
    SkadisLevelItem,
    SkadisPegProperties,
)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.skadis_pegs = bpy.props.PointerProperty(type=SkadisPegProperties)


def unregister() -> None:
    if hasattr(bpy.types.Scene, "skadis_pegs"):
        del bpy.types.Scene.skadis_pegs
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
