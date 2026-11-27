"""Unit helpers. Blender mesh coordinates are meters internally."""

from __future__ import annotations

import math

import bpy


def mm_to_bu(mm: float) -> float:
    """Convert millimeters to Blender units (meters)."""
    return float(mm) * 0.001


def bu_to_mm(bu: float) -> float:
    """Convert Blender units (meters) to millimeters."""
    return float(bu) * 1000.0


def scene_unit_warning(scene: bpy.types.Scene) -> str | None:
    """Return a short warning if scene units are awkward for mm CAD work."""
    us = scene.unit_settings
    if us.system != "METRIC":
        return "Scene units are not Metric. Peg sizes use millimeters converted to meters."
    if us.length_unit not in {"MILLIMETERS", "CENTIMETERS", "METERS"}:
        return "Unexpected length unit. Peg geometry still uses true millimeter sizes."
    return None


def deg_to_rad(deg: float) -> float:
    return math.radians(float(deg))
