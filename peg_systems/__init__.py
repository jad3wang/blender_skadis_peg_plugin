"""Peg system implementations and registry bootstrap."""

from . import registry
from . import skadis


def register_systems() -> None:
    registry.clear()
    registry.register(skadis.SKADISSystem())


def unregister_systems() -> None:
    registry.clear()
