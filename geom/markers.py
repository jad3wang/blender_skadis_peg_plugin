"""Sequential placement markers on the back of pegged objects / face islands."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import bmesh
import bpy
from mathutils import Matrix, Vector

from .units import mm_to_bu
from ..props import PEG_CUSTOM_PROP


MARKER_PROP = "skadis_marker"
MARKER_INDEX_PROP = "skadis_marker_index"
MARKER_COLLECTION = "SkadisMarkers"
MARKER_MATERIAL = "SkadisMarker_Yellow"


@dataclass
class MarkerTarget:
    """One place that should receive a sequential number."""

    host: bpy.types.Object
    world_center: Vector
    back_normal: Vector  # points out the board-facing / peg side
    sort_key: Tuple[float, float]
    label: str
    face_index: int = -1


def clear_markers_for_hosts(hosts: Optional[Sequence[bpy.types.Object]] = None) -> int:
    host_names = None if hosts is None else {h.name for h in hosts}
    removed = 0
    for ob in list(bpy.data.objects):
        if MARKER_PROP not in ob:
            continue
        if host_names is not None and ob.get(MARKER_PROP) not in host_names:
            continue
        mesh = ob.data if ob.type == "MESH" else None
        bpy.data.objects.remove(ob, do_unlink=True)
        if mesh is not None and getattr(mesh, "users", 1) == 0:
            bpy.data.meshes.remove(mesh)
        removed += 1
    return removed


def collect_peg_world_origins(hosts: Sequence[bpy.types.Object]) -> Dict[str, List[Vector]]:
    """Map host name → world origins of its generated pegs."""
    host_names = {h.name for h in hosts}
    out: Dict[str, List[Vector]] = {name: [] for name in host_names}
    for ob in bpy.data.objects:
        host_name = ob.get(PEG_CUSTOM_PROP)
        if host_name not in host_names:
            continue
        if ob.type != "MESH":
            continue
        out[host_name].append(ob.matrix_world.translation.copy())
    return out


def collect_marker_targets(
    hosts: Sequence[bpy.types.Object],
    *,
    mode: str,
    peg_direction: Optional[Vector] = None,
) -> List[MarkerTarget]:
    """Build marker targets. Sorted later right→left, top→bottom (reads L→R when flipped)."""
    mode = (mode or "ISLAND").upper()
    targets: List[MarkerTarget] = []

    for host in hosts:
        if host is None or host.type != "MESH":
            continue
        world = host.matrix_world

        if mode == "OBJECT":
            center = sum((world @ Vector(c) for c in host.bound_box), Vector()) / 8.0
            face_n = _dominant_world_normal(host)
            if peg_direction is not None and peg_direction.length > 1e-8:
                back_n = peg_direction.normalized()
            else:
                back_n = face_n
                if back_n.dot(Vector((0.0, 1.0, 0.0))) < 0:
                    back_n = -back_n
            targets.append(
                MarkerTarget(
                    host, center, back_n.normalized(), (0.0, 0.0), host.name, -1
                )
            )
            continue

        from .mesh_util import iter_mount_pads

        prefer = (
            peg_direction.normalized()
            if peg_direction is not None and peg_direction.length > 1e-8
            else Vector((0.0, 1.0, 0.0))
        )
        pads, back_n = iter_mount_pads(
            host, board_normal=prefer, peg_direction=peg_direction
        )
        if not pads:
            continue
        if peg_direction is None or peg_direction.length < 1e-8:
            if back_n.dot(Vector((0.0, 1.0, 0.0))) < 0:
                back_n = -back_n

        for pad in pads:
            # One marker per pad (clustered after Subsurf), not per tiny face.
            centers = [world @ host.data.polygons[fi].center for fi in pad]
            center = sum(centers, Vector()) / len(centers)
            seed = next(iter(pad))
            targets.append(
                MarkerTarget(
                    host,
                    center,
                    back_n.normalized(),
                    (0.0, 0.0),
                    f"{host.name}:{seed}",
                    seed,
                )
            )

    if not targets:
        return []

    avg_n = sum((t.back_normal for t in targets), Vector())
    if avg_n.length < 1e-8:
        avg_n = Vector((0.0, 1.0, 0.0))
    avg_n.normalize()
    x_axis, y_axis = _plane_axes(avg_n)
    origin = sum((t.world_center for t in targets), Vector()) / len(targets)

    decorated: List[MarkerTarget] = []
    for t in targets:
        delta = t.world_center - origin
        x = delta.dot(x_axis)
        y = delta.dot(y_axis)
        decorated.append(
            MarkerTarget(
                t.host,
                t.world_center,
                t.back_normal,
                (-y, -x),  # top→bottom, then right→left (L→R when board is flipped)
                t.label,
                t.face_index,
            )
        )
    decorated.sort(key=lambda t: t.sort_key)
    return decorated


def create_number_markers(
    context,
    targets: Sequence[MarkerTarget],
    *,
    size_mm: float = 8.0,
    depth_mm: float = 1.2,
    start_index: int = 1,
    avoid_radius_mm: float = 8.0,
) -> List[bpy.types.Object]:
    """Create extruded number meshes on the board-facing (peg) side.

    Positions are nudged in-plane so they do not sit on top of existing pegs.
    """
    coll = bpy.data.collections.get(MARKER_COLLECTION)
    if coll is None:
        coll = bpy.data.collections.new(MARKER_COLLECTION)
        context.scene.collection.children.link(coll)

    if context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")

    mat = _ensure_marker_material()
    created: List[bpy.types.Object] = []
    size = mm_to_bu(size_mm)
    depth = mm_to_bu(depth_mm)
    avoid_r = mm_to_bu(max(avoid_radius_mm, size_mm * 0.65))

    hosts = list({t.host for t in targets})
    pegs_by_host = collect_peg_world_origins(hosts)

    for i, target in enumerate(targets):
        number = start_index + i
        marker = _build_digit_mesh_object(
            context,
            coll,
            number=number,
            size=size,
            depth=depth,
            host_name=target.host.name,
        )
        if marker is None:
            continue

        back = target.back_normal.normalized()
        x_axis, y_axis = _plane_axes(back)
        pegs = pegs_by_host.get(target.host.name, [])
        place = _placement_avoiding_pegs(
            target,
            pegs,
            x_axis=x_axis,
            y_axis=y_axis,
            avoid_radius=avoid_r,
            marker_half=size * 0.55,
        )

        # Local +Z tracks the outward peg/back normal; local +Y tracks world up.
        # Digits read correctly when looking at the peg/back face (along -back).
        # Tip: for this board layout that is Blender Front view; Back view looks
        # through the reverse of the glyph and appears mirrored.
        rot = back.to_track_quat("Z", "Y").to_matrix()
        m = rot.to_4x4()
        m.translation = place + back * (depth * 0.5 + mm_to_bu(0.15))
        marker.matrix_world = m

        if marker.data.materials:
            marker.data.materials[0] = mat
        else:
            marker.data.materials.append(mat)

        marker.parent = target.host
        marker.matrix_parent_inverse = target.host.matrix_world.inverted()
        marker.hide_set(False)
        marker.hide_viewport = False
        marker.hide_render = False
        marker.select_set(False)
        created.append(marker)

    return created


def _placement_avoiding_pegs(
    target: MarkerTarget,
    pegs: Sequence[Vector],
    *,
    x_axis: Vector,
    y_axis: Vector,
    avoid_radius: float,
    marker_half: float,
) -> Vector:
    """Pick an in-plane point near the face center that clears peg footprints."""
    origin = target.world_center
    back = target.back_normal.normalized()

    if not pegs:
        return origin

    # Project pegs onto the marker plane.
    peg_uv = []
    for peg in pegs:
        delta = peg - origin
        # Ignore pegs far off this island (other circles on the same object).
        planar = delta - back * delta.dot(back)
        if planar.length > avoid_radius * 4.0 and target.face_index >= 0:
            # Still consider if very close in plane to the face center.
            if planar.length > mm_to_bu(25.0):
                continue
        peg_uv.append((planar.dot(x_axis), planar.dot(y_axis)))

    if not peg_uv:
        return origin

    clear = avoid_radius + marker_half

    # Candidate offsets: center first, then ring samples pushed away from pegs.
    candidates = [(0.0, 0.0)]

    # Push directly away from each nearby peg.
    for pu, pv in peg_uv:
        dist = math.hypot(pu, pv)
        if dist < 1e-9:
            # Peg is on the face center — bias toward local +Y (up) then +X.
            candidates.extend(
                [
                    (0.0, clear),
                    (0.0, -clear),
                    (clear, 0.0),
                    (-clear, 0.0),
                    (clear * 0.7, clear * 0.7),
                    (-clear * 0.7, clear * 0.7),
                ]
            )
            continue
        scale = clear / dist
        # Away from peg relative to face center.
        candidates.append((-pu * scale, -pv * scale))
        # Also try a side-step perpendicular to peg offset.
        candidates.append((-pv * scale, pu * scale))
        candidates.append((pv * scale, -pu * scale))

    # Extra ring around the face for stubborn overlaps.
    for ang_i in range(8):
        a = (2.0 * math.pi) * ang_i / 8.0
        candidates.append((clear * math.cos(a), clear * math.sin(a)))
        candidates.append((clear * 1.6 * math.cos(a), clear * 1.6 * math.sin(a)))

    # Clamp candidates to stay roughly on the face island if we know it.
    max_reach = _face_inplane_radius(target, x_axis, y_axis)
    if max_reach > 0:
        keep = max_reach - marker_half * 0.35
        if keep > mm_to_bu(1.0):
            clamped = []
            for u, v in candidates:
                r = math.hypot(u, v)
                if r > keep:
                    s = keep / r
                    u, v = u * s, v * s
                clamped.append((u, v))
            candidates = clamped

    best = candidates[0]
    best_score = -1e18
    for u, v in candidates:
        nearest = min(math.hypot(u - pu, v - pv) for pu, pv in peg_uv)
        # Prefer clearance, then closeness to center.
        s = nearest * 10.0 - math.hypot(u, v)
        if nearest < clear:
            s -= (clear - nearest) * 50.0
        if s > best_score:
            best_score = s
            best = (u, v)

    return origin + x_axis * best[0] + y_axis * best[1]


def _face_inplane_radius(
    target: MarkerTarget, x_axis: Vector, y_axis: Vector
) -> float:
    """Approx radius of the target face in the marker plane (BU)."""
    if target.face_index < 0 or target.host.type != "MESH":
        return mm_to_bu(12.0)
    mesh = target.host.data
    if target.face_index >= len(mesh.polygons):
        return mm_to_bu(12.0)
    world = target.host.matrix_world
    poly = mesh.polygons[target.face_index]
    origin = target.world_center
    best = 0.0
    for vi in poly.vertices:
        delta = world @ mesh.vertices[vi].co - origin
        u = delta.dot(x_axis)
        v = delta.dot(y_axis)
        best = max(best, math.hypot(u, v))
    return best


def _build_digit_mesh_object(
    context,
    coll: bpy.types.Collection,
    *,
    number: int,
    size: float,
    depth: float,
    host_name: str,
) -> Optional[bpy.types.Object]:
    """Font → mesh digit with a solid extrusion, without leaving temp curves behind."""
    curve = bpy.data.curves.new(f"SkadisMarkerCurve_{number}", type="FONT")
    curve.body = str(number)
    curve.size = size
    curve.align_x = "CENTER"
    curve.align_y = "CENTER"
    curve.extrude = max(depth * 0.5, mm_to_bu(0.2))
    tmp = bpy.data.objects.new(f"SkadisMarkerTmp_{number}", curve)
    coll.objects.link(tmp)

    depsgraph = context.evaluated_depsgraph_get()
    eval_obj = tmp.evaluated_get(depsgraph)
    try:
        mesh = bpy.data.meshes.new_from_object(eval_obj)
    except RuntimeError:
        bpy.ops.object.select_all(action="DESELECT")
        tmp.select_set(True)
        context.view_layer.objects.active = tmp
        try:
            bpy.ops.object.convert(target="MESH")
            marker = context.view_layer.objects.active
            if marker is None or marker.type != "MESH":
                bpy.data.objects.remove(tmp, do_unlink=True)
                bpy.data.curves.remove(curve)
                return None
            marker.name = f"SkadisMarker_{number:03d}"
            marker[MARKER_PROP] = host_name
            marker[MARKER_INDEX_PROP] = number
            return marker
        except RuntimeError:
            bpy.data.objects.remove(tmp, do_unlink=True)
            if curve.users == 0:
                bpy.data.curves.remove(curve)
            return None

    bpy.data.objects.remove(tmp, do_unlink=True)
    if curve.users == 0:
        bpy.data.curves.remove(curve)

    if mesh is None or len(mesh.vertices) == 0:
        if mesh is not None:
            bpy.data.meshes.remove(mesh)
        return None

    bm = bmesh.new()
    bm.from_mesh(mesh)
    if bm.faces and depth > 1e-9:
        flat = True
        zs = [v.co.z for v in bm.verts]
        if zs and (max(zs) - min(zs)) > depth * 0.25:
            flat = False
        if flat:
            result = bmesh.ops.extrude_face_region(bm, geom=list(bm.faces))
            verts = [
                ele for ele in result["geom"] if isinstance(ele, bmesh.types.BMVert)
            ]
            bmesh.ops.translate(bm, verts=verts, vec=Vector((0.0, 0.0, depth)))
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    marker = bpy.data.objects.new(f"SkadisMarker_{number:03d}", mesh)
    marker[MARKER_PROP] = host_name
    marker[MARKER_INDEX_PROP] = number
    coll.objects.link(marker)
    return marker


def _dominant_world_normal(obj: bpy.types.Object) -> Vector:
    world = obj.matrix_world
    areas = {}
    for poly in obj.data.polygons:
        n = (world.to_3x3() @ poly.normal).normalized()
        key = (round(n.x, 2), round(n.y, 2), round(n.z, 2))
        areas[key] = areas.get(key, 0.0) + poly.area
    if not areas:
        return Vector((0.0, 1.0, 0.0))
    return Vector(max(areas.items(), key=lambda kv: kv[1])[0]).normalized()


def _plane_axes(z_axis: Vector) -> Tuple[Vector, Vector]:
    z_axis = z_axis.normalized()
    world_up = Vector((0.0, 0.0, 1.0))
    y_axis = world_up - z_axis * world_up.dot(z_axis)
    if y_axis.length < 1e-6:
        y_axis = z_axis.orthogonal()
    y_axis = y_axis.normalized()
    x_axis = y_axis.cross(z_axis).normalized()
    y_axis = z_axis.cross(x_axis).normalized()
    return x_axis, y_axis


def _ensure_marker_material() -> bpy.types.Material:
    mat = bpy.data.materials.get(MARKER_MATERIAL)
    if mat is None:
        mat = bpy.data.materials.new(MARKER_MATERIAL)
        mat.use_nodes = True
        mat.diffuse_color = (1.0, 0.85, 0.1, 1.0)
    if mat.use_nodes and mat.node_tree:
        for node in mat.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                node.inputs["Base Color"].default_value = (1.0, 0.85, 0.1, 1.0)
                if "Emission Color" in node.inputs:
                    node.inputs["Emission Color"].default_value = (1.0, 0.85, 0.1, 1.0)
                    node.inputs["Emission Strength"].default_value = 0.45
                break
    return mat
