"""Scene properties for the SKÅDIS peg addon."""

from __future__ import annotations

import bpy
from bpy.props import (
    BoolProperty,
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
    placement_mode: EnumProperty(
        name="Placement",
        description="Which grid points to keep after the SKÅDIS lattice is generated",
        items=(
            ("ALL", "Full Grid", "Place a peg on every valid grid point inside the face"),
            (
                "OUTER",
                "Outer Edges",
                "Only pegs near the face boundary (still on the SKÅDIS grid)",
            ),
            (
                "CORNERS",
                "Corners Only",
                "One peg nearest each corner of the selected face",
            ),
        ),
        default="OUTER",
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
            "Limit peg count (0 = no limit). Corners first (top-left, clockwise), "
            "then fill remaining slots clockwise along the outer edge"
        ),
        default=4,
        min=0,
        soft_max=64,
        update=_live_update,
    )

    # --- Hook ---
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


CLASSES = (SkadisPegProperties,)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.skadis_pegs = bpy.props.PointerProperty(type=SkadisPegProperties)


def unregister() -> None:
    if hasattr(bpy.types.Scene, "skadis_pegs"):
        del bpy.types.Scene.skadis_pegs
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
