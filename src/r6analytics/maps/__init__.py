"""Dedicated map layer: semantic regions, never inlined in analysis code."""

from .registry import MapEntry, MapRegistry, load_map_registry

__all__ = ["MapEntry", "MapRegistry", "load_map_registry"]
