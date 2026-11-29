"""Batch-export pegged islands / objects (with pegs + markers) to STL."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Set, Tuple

import bpy
from mathutils import Vector

from ..geom.board_holes import detect_all_board_holes
from ..geom.face_pick import average_board_frame
from ..geom.levels import iter_managed_objects
from ..geom.markers import MARKER_INDEX_PROP, MARKER_PROP, _plane_axes
from ..geom.units import mm_to_bu
from ..props import HOST_CUSTOM_PROP, PEG_CUSTOM_PROP


def _safe_name(name: str) -> str:
    return re.sub(r"[^\w\-]+", "_", name).strip("_") or "object"


def _hosts_to_export(context) -> List[bpy.types.Object]:
    props = context.scene.skadis_pegs
    managed = iter_managed_objects()
    if managed:
        return managed
    return [
        o
        for o in context.selected_objects
        if o.type == "MESH"
        and not o.name.startswith(props.board_name_prefix)
        and not o.name.startswith("SkadisPeg_")
        and not o.name.startswith("SkadisMarker_")
    ]


def _children_pegs_and_markers(host: bpy.types.Object) -> Tuple[List[bpy.types.Object], List[bpy.types.Object]]:
    pegs: List[bpy.types.Object] = []
    markers: List[bpy.types.Object] = []
    for ob in bpy.data.objects:
        if ob.type != "MESH":
            continue
        if ob.get(PEG_CUSTOM_PROP) == host.name or ob.get(HOST_CUSTOM_PROP) == host.name:
            pegs.append(ob)
        elif ob.get(MARKER_PROP) == host.name:
            markers.append(ob)
    return pegs, markers


@dataclass
class ExportIsland:
    host: bpy.types.Object
    face_indices: Set[int]
    world_center: Vector
    back_normal: Vector
    pegs: List[bpy.types.Object]
    markers: List[bpy.types.Object]
    sort_key: Tuple[float, float, int]
    label: str
    index: int


def _faces_near_mount(
    host: bpy.types.Object,
    mount_face: int,
    radius: float,
) -> Set[int]:
    """Fallback when the whole mesh is one connected component."""
    world = host.matrix_world
    mesh = host.data
    origin = world @ mesh.polygons[mount_face].center
    out = set()
    for fi, poly in enumerate(mesh.polygons):
        c = world @ poly.center
        if (c - origin).length <= radius:
            out.add(fi)
    if not out:
        out.add(mount_face)
    return out


def collect_export_islands(
    context,
    hosts: Sequence[bpy.types.Object],
    *,
    peg_direction: Optional[Vector] = None,
) -> List[ExportIsland]:
    """One export unit per mount pad / circle island."""
    from ..geom.mesh_util import connected_faces_from_seed, iter_mount_pads

    islands: List[ExportIsland] = []

    for host in hosts:
        if host is None or host.type != "MESH":
            continue
        pegs, markers = _children_pegs_and_markers(host)
        prefer = (
            peg_direction.normalized()
            if peg_direction is not None and peg_direction.length > 1e-8
            else Vector((0.0, 1.0, 0.0))
        )
        pads, back_n = iter_mount_pads(
            host, board_normal=prefer, peg_direction=peg_direction
        )
        if not pads:
            # Whole object fallback.
            center = sum((host.matrix_world @ Vector(c) for c in host.bound_box), Vector()) / 8.0
            islands.append(
                ExportIsland(
                    host=host,
                    face_indices=set(range(len(host.data.polygons))),
                    world_center=center,
                    back_normal=back_n,
                    pegs=list(pegs),
                    markers=list(markers),
                    sort_key=(0.0, 0.0, 0),
                    label=host.name,
                    index=0,
                )
            )
            continue

        world = host.matrix_world
        mesh = host.data
        used_pegs: Set[str] = set()
        used_markers: Set[str] = set()
        mount_faces = {fi for pad in pads for fi in pad}

        for mi, mount_cluster in enumerate(pads):
            center = (
                sum((world @ mesh.polygons[fi].center for fi in mount_cluster), Vector())
                / len(mount_cluster)
            )
            # Grow from the mount cluster through side walls to capture thickness.
            seed = next(iter(mount_cluster))
            faces = connected_faces_from_seed(mesh, seed)
            # If connectivity swallowed many pads (welded grid), fall back to radius.
            other_mount = sum(1 for fi in mount_faces if fi in faces and fi not in mount_cluster)
            if other_mount > max(2, len(mount_cluster)):
                radius = 0.0
                for fi in mount_cluster:
                    for vi in mesh.polygons[fi].vertices:
                        radius = max(
                            radius, (world @ mesh.vertices[vi].co - center).length
                        )
                radius = max(radius * 1.35, radius + mm_to_bu(3.0))
                faces = _faces_near_mount(host, seed, radius)
                # Ensure all mount-cluster faces are included.
                faces.update(mount_cluster)

            pad_r = 0.0
            for fi in mount_cluster:
                for vi in mesh.polygons[fi].vertices:
                    pad_r = max(
                        pad_r, (world @ mesh.vertices[vi].co - center).length
                    )

            island_pegs = []
            if pegs:
                candidates = [p for p in pegs if p.name not in used_pegs]
                if candidates:
                    best = min(
                        candidates,
                        key=lambda p: (p.matrix_world.translation - center).length_squared,
                    )
                    dist = (best.matrix_world.translation - center).length
                    if dist <= max(pad_r * 1.5, mm_to_bu(25.0)):
                        island_pegs = [best]
                        used_pegs.add(best.name)

            island_markers = []
            if markers:
                candidates = [m for m in markers if m.name not in used_markers]
                if candidates:
                    best = min(
                        candidates,
                        key=lambda m: (m.matrix_world.translation - center).length_squared,
                    )
                    dist = (best.matrix_world.translation - center).length
                    if dist <= mm_to_bu(40.0):
                        island_markers = [best]
                        used_markers.add(best.name)

            idx = (
                int(island_markers[0].get(MARKER_INDEX_PROP, mi + 1))
                if island_markers
                else mi + 1
            )
            islands.append(
                ExportIsland(
                    host=host,
                    face_indices=faces,
                    world_center=center,
                    back_normal=back_n,
                    pegs=island_pegs,
                    markers=island_markers,
                    sort_key=(0.0, 0.0, idx),
                    label=f"{host.name}_{idx:03d}",
                    index=idx,
                )
            )

    if not islands:
        return []

    # Order right→left, top→bottom like markers (L→R when flipped).
    avg_n = sum((isl.back_normal for isl in islands), Vector())
    if avg_n.length < 1e-8:
        avg_n = Vector((0.0, 1.0, 0.0))
    avg_n.normalize()
    x_axis, y_axis = _plane_axes(avg_n)
    origin = sum((isl.world_center for isl in islands), Vector()) / len(islands)
    ordered: List[ExportIsland] = []
    for isl in islands:
        delta = isl.world_center - origin
        x = delta.dot(x_axis)
        y = delta.dot(y_axis)
        ordered.append(
            ExportIsland(
                host=isl.host,
                face_indices=isl.face_indices,
                world_center=isl.world_center,
                back_normal=isl.back_normal,
                pegs=isl.pegs,
                markers=isl.markers,
                sort_key=(-y, -x, isl.index),
                label=isl.label,
                index=isl.index,
            )
        )
    ordered.sort(key=lambda t: t.sort_key)
    # Re-number sequentially for filenames when markers missing.
    for i, isl in enumerate(ordered):
        if not isl.markers:
            isl.index = i + 1
            isl.label = f"{isl.host.name}_{isl.index:03d}"
    return ordered


def _extract_island_object(
    context,
    island: ExportIsland,
) -> bpy.types.Object:
    """Build a temporary mesh with only this island's faces (no full-mesh clone).

    Important: never bmesh.from_mesh() the whole host then delete — after a
    subdiv-apply the host can be 80k+ verts, and doing that per island crashes.
    """
    host = island.host
    mesh = host.data
    keep = island.face_indices
    if not keep:
        raise ValueError(f"Island {island.label} has no faces")

    # Remap only the vertices referenced by kept faces.
    used: Dict[int, int] = {}
    new_verts: List[Vector] = []
    new_faces: List[List[int]] = []
    for fi in keep:
        if fi < 0 or fi >= len(mesh.polygons):
            continue
        poly = mesh.polygons[fi]
        face = []
        for vi in poly.vertices:
            if vi not in used:
                used[vi] = len(new_verts)
                new_verts.append(mesh.vertices[vi].co.copy())
            face.append(used[vi])
        if len(face) >= 3:
            new_faces.append(face)

    if not new_faces:
        raise ValueError(f"Island {island.label} produced empty geometry")

    new_mesh = bpy.data.meshes.new(f"SkadisExport_{island.label}")
    new_mesh.from_pydata(new_verts, [], new_faces)
    new_mesh.update()

    ob = bpy.data.objects.new(new_mesh.name, new_mesh)
    context.collection.objects.link(ob)
    ob.matrix_world = host.matrix_world.copy()
    return ob


class SKADIS_OT_export_stl_batch(bpy.types.Operator):
    bl_idname = "skadis.export_stl_batch"
    bl_label = "Batch Export STLs"
    bl_description = (
        "Export each face/circle island (pad + pegs + markers) as its own STL, "
        "or one STL per Blender object"
    )
    bl_options = {"REGISTER"}

    directory: bpy.props.StringProperty(subtype="DIR_PATH")
    filter_folder: bpy.props.BoolProperty(default=True, options={"HIDDEN"})

    def invoke(self, context, event):
        props = context.scene.skadis_pegs
        if props.export_directory:
            self.directory = bpy.path.abspath(props.export_directory)
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        props = context.scene.skadis_pegs
        hosts = _hosts_to_export(context)
        if not hosts:
            self.report({"ERROR"}, "No managed/selected objects to export")
            return {"CANCELLED"}

        out_dir = bpy.path.abspath(self.directory or props.export_directory or "//")
        if not out_dir or not os.path.isdir(out_dir):
            self.report({"ERROR"}, f"Invalid export directory: {out_dir}")
            return {"CANCELLED"}

        props.export_directory = out_dir

        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        mode = getattr(props, "export_mode", "ISLAND")
        peg_dir = None
        if props.hole_source == "BOARD_MESHES":
            holes = detect_all_board_holes(props.board_name_prefix, use_cache=True)
            if holes:
                _, peg_dir = average_board_frame(holes)
        # Prefer actual peg +Z when available.
        for peg in bpy.data.objects:
            if peg.get(PEG_CUSTOM_PROP) in {h.name for h in hosts} and peg.type == "MESH":
                peg_dir = (peg.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
                break

        from ..geom.mesh_util import temporary_disable_modifiers

        exported = 0
        errors: List[str] = []
        units: List[ExportIsland] = []

        # Heavy host modifiers (e.g. Subsurf) crash Blender if evaluated here.
        with temporary_disable_modifiers(hosts):
            if mode == "OBJECT":
                for host in hosts:
                    pegs, markers = _children_pegs_and_markers(host)
                    center = (
                        sum((host.matrix_world @ Vector(c) for c in host.bound_box), Vector())
                        / 8.0
                    )
                    idx = 1
                    if markers:
                        idx = min(int(m.get(MARKER_INDEX_PROP, 1)) for m in markers)
                    units.append(
                        ExportIsland(
                            host=host,
                            face_indices=set(range(len(host.data.polygons))),
                            world_center=center,
                            back_normal=peg_dir or Vector((0.0, 1.0, 0.0)),
                            pegs=pegs,
                            markers=markers,
                            sort_key=(0.0, 0.0, idx),
                            label=host.name,
                            index=idx,
                        )
                    )
                units.sort(key=lambda u: (u.index, u.label))
            else:
                units = collect_export_islands(context, hosts, peg_direction=peg_dir)

            if not units:
                self.report({"ERROR"}, "No islands/objects found to export")
                return {"CANCELLED"}

            for unit in units:
                try:
                    path = self._export_unit(context, unit, out_dir, mode)
                    if path:
                        exported += 1
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{unit.label}: {exc}")

        msg = f"Exported {exported}/{len(units)} STL(s) to {out_dir}"
        if errors:
            msg += f" · {len(errors)} error(s)"
            self.report({"WARNING"}, msg)
        else:
            self.report({"INFO"}, msg)
        return {"FINISHED"} if exported else {"CANCELLED"}

    def _export_unit(
        self,
        context,
        unit: ExportIsland,
        out_dir: str,
        mode: str,
    ) -> str:
        prefix = f"{unit.index:03d}_"
        host_bit = _safe_name(unit.host.name)
        if mode == "ISLAND" and unit.label != unit.host.name:
            filename = f"{prefix}{host_bit}_{unit.index:03d}.stl"
        else:
            filename = f"{prefix}{host_bit}.stl"
        filepath = os.path.join(out_dir, filename)

        bpy.ops.object.select_all(action="DESELECT")
        duplicates: List[bpy.types.Object] = []

        def dup_obj(obj: bpy.types.Object) -> bpy.types.Object:
            d = obj.copy()
            d.data = obj.data.copy()
            # Never carry host Subsurf/etc onto export temps.
            for mod in list(d.modifiers):
                d.modifiers.remove(mod)
            context.collection.objects.link(d)
            d.parent = None
            d.matrix_world = obj.matrix_world.copy()
            d.select_set(True)
            duplicates.append(d)
            return d

        try:
            if mode == "ISLAND" and unit.face_indices != set(
                range(len(unit.host.data.polygons))
            ):
                host_part = _extract_island_object(context, unit)
                host_part.select_set(True)
                duplicates.append(host_part)
                context.view_layer.objects.active = host_part
            else:
                # Object mode: still avoid evaluating giant modifiers.
                context.view_layer.objects.active = dup_obj(unit.host)

            for peg in unit.pegs:
                dup_obj(peg)
            for marker in unit.markers:
                dup_obj(marker)

            bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)

            if len(duplicates) > 1:
                bpy.ops.object.join()

            joined = context.view_layer.objects.active
            bpy.ops.object.select_all(action="DESELECT")
            joined.select_set(True)
            context.view_layer.objects.active = joined

            bpy.ops.object.origin_set(type="ORIGIN_GEOMETRY", center="BOUNDS")
            joined.location = (0.0, 0.0, 0.0)

            # Temps have no modifiers; skip apply_modifiers to avoid scene-wide eval.
            bpy.ops.wm.stl_export(
                filepath=filepath,
                export_selected_objects=True,
                apply_modifiers=False,
                ascii_format=False,
            )
        finally:
            # Cleanup whatever temps still exist (join collapses to one).
            surviving = []
            for obj in duplicates:
                try:
                    if obj.name in bpy.data.objects:
                        surviving.append(obj)
                except ReferenceError:
                    pass
            # After join, only active joined object remains in duplicates list refs.
            seen = set()
            for obj in surviving:
                try:
                    name = obj.name
                except ReferenceError:
                    continue
                if name in seen or name not in bpy.data.objects:
                    continue
                seen.add(name)
                mesh = obj.data if obj.type == "MESH" else None
                bpy.data.objects.remove(obj, do_unlink=True)
                if mesh is not None and getattr(mesh, "users", 1) == 0:
                    bpy.data.meshes.remove(mesh)

        return filepath


CLASSES = (SKADIS_OT_export_stl_batch,)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister() -> None:
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
