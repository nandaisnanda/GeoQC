"""GeoQC QGIS plugin entry point."""

from __future__ import annotations


def classFactory(iface: object) -> object:
    from .plugin import GeoQCPlugin

    return GeoQCPlugin(iface)
