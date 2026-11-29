"""SKÅDIS Pegs — Blender 5.3 extension.

Place printable SKÅDIS hook tabs on a selected mesh face.
Metadata lives in blender_manifest.toml (no bl_info).
"""

from __future__ import annotations

from . import props
from . import ui
from .operators import clear_pegs, export_stl, markers, mass_place, place_pegs
from .peg_systems import register_systems, unregister_systems


MODULES = (
    props,
    place_pegs,
    clear_pegs,
    mass_place,
    markers,
    export_stl,
    ui,
)


def register() -> None:
    register_systems()
    for mod in MODULES:
        mod.register()


def unregister() -> None:
    for mod in reversed(MODULES):
        mod.unregister()
    unregister_systems()
