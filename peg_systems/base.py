"""Abstract peg-system interface.

Add a new hanging mechanism by subclassing PegSystem, implementing the
methods below, then registering it in peg_systems/__init__.py.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Iterable, Sequence

from mathutils import Matrix, Vector


@dataclass(frozen=True)
class FaceFrame:
    """Local coordinate frame on a selected face.

    origin: world-space point on the face plane
    x_axis / y_axis: in-plane unit vectors (world)
    z_axis: outward face normal (world) — pegs grow along +Z from the face
    polygon_2d: face vertices projected into the local XY plane (mm)
    """

    origin: Vector
    x_axis: Vector
    y_axis: Vector
    z_axis: Vector
    polygon_2d: tuple[tuple[float, float], ...]

    def world_matrix(self) -> Matrix:
        """3x3 rotation + translation as a 4x4 matrix (axes in columns)."""
        mat = Matrix(
            (
                (self.x_axis.x, self.y_axis.x, self.z_axis.x, self.origin.x),
                (self.x_axis.y, self.y_axis.y, self.z_axis.y, self.origin.y),
                (self.x_axis.z, self.y_axis.z, self.z_axis.z, self.origin.z),
                (0.0, 0.0, 0.0, 1.0),
            )
        )
        return mat


@dataclass(frozen=True)
class PegPlacement:
    """One peg instance in face-local millimeters, plus world transform."""

    local_xy_mm: tuple[float, float]
    world_matrix: Matrix


class PegSystem(ABC):
    """Pluggable peg / hook definition."""

    id: str = "base"
    label: str = "Base"

    @abstractmethod
    def grid_points_mm(
        self,
        props,
        polygon_2d_mm: Sequence[tuple[float, float]],
    ) -> Iterable[tuple[float, float]]:
        """Yield peg center (x, y) in face-local millimeters inside the polygon."""

    @abstractmethod
    def build_peg_mesh_data(self, props, name: str):
        """Return a new bpy.types.Mesh for one peg at the origin, +Z out of face."""

    def draw_props(self, layout, props) -> None:
        """Optional: draw system-specific properties in the sidebar."""
