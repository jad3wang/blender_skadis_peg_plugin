"""IKEA SKÅDIS peg / hook system.

Real-world reference:
- Slot 5 x 15 mm (vertical obround)
- 40 mm pitch with 20 mm stagger
- Board ~5 mm thick
"""

from __future__ import annotations

from typing import Iterable, List, Sequence, Tuple

from .base import PegSystem
from ..geom.mesh_build import build_skadis_hook_mesh


def _point_in_polygon(x: float, y: float, polygon: Sequence[Tuple[float, float]]) -> bool:
    """Ray-casting point-in-polygon test (inclusive edges via epsilon)."""
    inside = False
    n = len(polygon)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        intersects = ((yi > y) != (yj > y)) and (
            x < (xj - xi) * (y - yi) / ((yj - yi) + 1e-18) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def _inset_polygon(
    polygon: Sequence[Tuple[float, float]], inset_mm: float
) -> List[Tuple[float, float]]:
    """Simple uniform shrink toward centroid. Good enough for convex mount faces."""
    if inset_mm <= 0 or len(polygon) < 3:
        return list(polygon)
    cx = sum(p[0] for p in polygon) / len(polygon)
    cy = sum(p[1] for p in polygon) / len(polygon)
    result: List[Tuple[float, float]] = []
    for x, y in polygon:
        dx, dy = x - cx, y - cy
        length = (dx * dx + dy * dy) ** 0.5
        if length < 1e-9:
            result.append((x, y))
            continue
        scale = max(0.0, (length - inset_mm) / length)
        result.append((cx + dx * scale, cy + dy * scale))
    return result


def _bbox(polygon: Sequence[Tuple[float, float]]) -> Tuple[float, float, float, float]:
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    return min(xs), min(ys), max(xs), max(ys)


class SKADISSystem(PegSystem):
    id = "skadis"
    label = "SKÅDIS"

    def grid_points_mm(
        self,
        props,
        polygon_2d_mm: Sequence[Tuple[float, float]],
    ) -> Iterable[Tuple[float, float]]:
        pitch = float(props.pitch_mm)
        stagger = float(props.stagger_mm)
        inset = float(props.inset_margin_mm)
        ox = float(props.origin_offset_x_mm)
        oy = float(props.origin_offset_y_mm)
        use_stagger = bool(props.use_staggered_grid)

        if pitch <= 0:
            return

        poly = _inset_polygon(polygon_2d_mm, inset)
        if len(poly) < 3:
            return

        min_x, min_y, max_x, max_y = _bbox(poly)

        # Expand search a bit so offset grids near edges are considered.
        start_x = min_x - pitch
        start_y = min_y - pitch
        end_x = max_x + pitch
        end_y = max_y + pitch

        # Primary lattice (and optional staggered lattice).
        lattices = [(0.0, 0.0)]
        if use_stagger:
            lattices.append((stagger, stagger))

        for lx, ly in lattices:
            # Snap starting indices so grid passes near origin offsets.
            x = start_x - ((start_x - ox - lx) % pitch)
            while x <= end_x + 1e-6:
                y = start_y - ((start_y - oy - ly) % pitch)
                while y <= end_y + 1e-6:
                    if _point_in_polygon(x, y, poly):
                        yield (x, y)
                    y += pitch
                x += pitch

    def build_peg_mesh_data(self, props, name: str):
        return build_skadis_hook_mesh(props, name)

    def draw_props(self, layout, props) -> None:
        col = layout.column(align=True)
        col.label(text="Hole Source")
        col.prop(props, "hole_source")
        if props.hole_source == "BOARD_MESHES":
            col.prop(props, "board_name_prefix")
            col.prop(props, "board_plane_tol_mm")
            row = col.row(align=True)
            row.operator("skadis.preview_board_holes", icon="EMPTY_AXIS")
            row.operator("skadis.refresh_board_cache", text="", icon="FILE_REFRESH")

        col.separator()
        col.label(text="Placement")
        col.prop(props, "placement_mode")
        if props.placement_mode == "OUTER":
            col.prop(props, "outer_band_mm")
        col.prop(props, "max_pegs")
        if props.placement_mode == "ISLANDS":
            col.label(text="Max Pegs applies per circle/face", icon="INFO")

        col.separator()
        col.label(text="Grid")
        if props.hole_source == "THEORETICAL":
            col.prop(props, "pitch_mm")
            col.prop(props, "use_staggered_grid")
            if props.use_staggered_grid:
                col.prop(props, "stagger_mm")
            col.prop(props, "inset_margin_mm")
            col.prop(props, "origin_offset_x_mm")
            col.prop(props, "origin_offset_y_mm")
            col.prop(props, "rotation_offset_deg")
        else:
            col.prop(props, "pitch_mm")
            col.label(text="(Pitch used for outer-ring neighbor tests)", icon="INFO")
            col.prop(props, "rotation_offset_deg")

        col.separator()
        col.label(text="Standoff + Base")
        col.prop(props, "base_extension_mm")
        col.prop(props, "base_thickness_mm")
        col.prop(props, "base_width_mm")
        col.prop(props, "base_height_mm")
        if props.auto_sync_to_board:
            col.label(text="Objects move with standoff / base", icon="INFO")

        col.separator()
        col.label(text="Hook")
        col.prop(props, "stem_width_mm")
        col.prop(props, "stem_height_mm")
        col.prop(props, "stem_round_segments")
        col.prop(props, "board_thickness_mm")
        col.prop(props, "through_clearance_mm")
        col.prop(props, "lip_depth_mm")
        col.prop(props, "lip_height_mm")
        col.prop(props, "use_anti_rotation")
        if props.use_anti_rotation:
            col.prop(props, "anti_rotation_offset_mm")
            col.prop(props, "anti_rotation_length_mm")
