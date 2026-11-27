"""Runtime registry of peg systems."""

from __future__ import annotations

from typing import Dict, Iterable, List, Tuple

from .base import PegSystem

_SYSTEMS: Dict[str, PegSystem] = {}


def register(system: PegSystem) -> None:
    if not system.id:
        raise ValueError("PegSystem.id must be a non-empty string")
    _SYSTEMS[system.id] = system


def unregister(system_id: str) -> None:
    _SYSTEMS.pop(system_id, None)


def clear() -> None:
    _SYSTEMS.clear()


def get(system_id: str) -> PegSystem | None:
    return _SYSTEMS.get(system_id)


def items() -> List[Tuple[str, str, str]]:
    """Enum items for bpy.props.EnumProperty: (id, name, description)."""
    return [(s.id, s.label, s.label) for s in _SYSTEMS.values()]


def all_systems() -> Iterable[PegSystem]:
    return _SYSTEMS.values()


def default_id() -> str:
    if "skadis" in _SYSTEMS:
        return "skadis"
    if _SYSTEMS:
        return next(iter(_SYSTEMS))
    return "skadis"
