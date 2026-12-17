"""GeoQC Processing provider."""

from __future__ import annotations

from pathlib import Path

from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .check_algorithm import CheckLayerAlgorithm
from .repair_algorithm import RepairToNewFileAlgorithm

ICON = str(Path(__file__).parents[1] / "icon.png")


class GeoQCProvider(QgsProcessingProvider):
    def id(self) -> str:
        return "geoqc"

    def name(self) -> str:
        return "GeoQC"

    def longName(self) -> str:
        return "GeoQC vector data quality checks"

    def icon(self) -> QIcon:
        return QIcon(ICON)

    def loadAlgorithms(self) -> None:
        self.addAlgorithm(CheckLayerAlgorithm())
        self.addAlgorithm(RepairToNewFileAlgorithm())
