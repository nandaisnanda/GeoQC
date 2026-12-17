"""Processing algorithm: Check layer."""

from __future__ import annotations

import time
from pathlib import Path

from qgis.core import (
    Qgis,
    QgsProcessingAlgorithm,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProcessingOutputBoolean,
    QgsProcessingOutputFile,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFolderDestination,
    QgsProcessingParameterVectorLayer,
)
from qgis.PyQt.QtGui import QIcon

from ..runtime.runner import EXIT_OK, PRESETS, check_args, safe_stem
from . import common

ICON = str(Path(__file__).parents[1] / "icon.png")


class CheckLayerAlgorithm(QgsProcessingAlgorithm):
    INPUT = "INPUT"
    PRESET = "PRESET"
    OUTPUT_FOLDER = "OUTPUT_FOLDER"
    ISSUES = "ISSUES"
    REPORT = "REPORT"
    PASSED = "PASSED"

    def name(self) -> str:
        return "check_layer"

    def displayName(self) -> str:
        return "Check layer"

    def shortHelpString(self) -> str:
        return (
            "Checks a vector layer with the GeoQC engine and loads the issue layers "
            "into the project. The input is never modified.\n\n"
            "Preset: leave on Auto-detect and GeoQC picks one from the geometry type, "
            "or choose an Indonesian or general preset.\n\n"
            "Outputs: an issue GeoPackage and a JSON report in the output folder. "
            "PASSED is the engine's quality gate verdict.\n\n"
            "First use installs the engine (PyPI package geoqc) into a private venv "
            "and needs internet and Python 3.12+."
        )

    def icon(self) -> QIcon:
        return QIcon(ICON)

    def createInstance(self) -> CheckLayerAlgorithm:
        return CheckLayerAlgorithm()

    def initAlgorithm(self, config: dict[str, object] | None = None) -> None:
        self.addParameter(
            QgsProcessingParameterVectorLayer(
                self.INPUT, "Input layer", [Qgis.ProcessingSourceType.VectorAnyGeometry]
            )
        )
        labels = ["Auto-detect"] + [name for name in PRESETS if name]
        self.addParameter(
            QgsProcessingParameterEnum(self.PRESET, "Preset", options=labels, defaultValue=0)
        )
        self.addParameter(
            QgsProcessingParameterFolderDestination(self.OUTPUT_FOLDER, "Output folder")
        )
        self.addOutput(QgsProcessingOutputFile(self.ISSUES, "Issue GeoPackage"))
        self.addOutput(QgsProcessingOutputFile(self.REPORT, "JSON report"))
        self.addOutput(QgsProcessingOutputBoolean(self.PASSED, "Quality gate passed"))

    def processAlgorithm(
        self,
        parameters: dict[str, object],
        context: QgsProcessingContext,
        feedback: QgsProcessingFeedback,
    ) -> dict[str, object]:
        source, layer = common.input_path(self, parameters, self.INPUT, context, feedback)
        preset = PRESETS[self.parameterAsEnum(parameters, self.PRESET, context)]
        folder = Path(self.parameterAsString(parameters, self.OUTPUT_FOLDER, context))
        folder.mkdir(parents=True, exist_ok=True)
        feedback.setProgress(5)
        exe = common.engine(feedback).executable
        feedback.setProgress(20)

        # A timestamp keeps earlier results; the plugin never deletes files.
        stem = f"{safe_stem(layer or source.stem)}_{time.strftime('%Y%m%d-%H%M%S')}"
        issues = folder / f"{stem}_issues.gpkg"
        report = folder / f"{stem}_report.json"
        args = check_args(exe, source, layer=layer, preset=preset, issues=issues, report=report)
        result = common.run(args, feedback)
        if result is None:
            return {}
        feedback.setProgress(90)
        loaded = common.load_gpkg_layers(issues, f"GeoQC check: {stem}", context, feedback)
        feedback.pushInfo(f"Issue layers queued for loading: {', '.join(loaded) or 'none'}")
        feedback.setProgress(100)
        return {
            self.OUTPUT_FOLDER: str(folder),
            self.ISSUES: str(issues),
            self.REPORT: str(report),
            self.PASSED: result.returncode == EXIT_OK,
        }
