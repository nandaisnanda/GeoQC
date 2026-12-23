"""Processing algorithm: Repair to new file."""

from __future__ import annotations

from pathlib import Path

from qgis.core import (
    Qgis,
    QgsProcessingAlgorithm,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProcessingOutputFile,
    QgsProcessingOutputNumber,
    QgsProcessingParameterFileDestination,
    QgsProcessingParameterVectorLayer,
)
from qgis.PyQt.QtGui import QIcon

from ..runtime.runner import fix_args, read_plan
from . import common

ICON = str(Path(__file__).parents[1] / "icon.png")


class RepairToNewFileAlgorithm(QgsProcessingAlgorithm):
    INPUT = "INPUT"
    OUTPUT = "OUTPUT"
    MANIFEST = "MANIFEST"
    APPLIED = "APPLIED"
    FLAGGED = "FLAGGED"

    def name(self) -> str:
        return "repair_to_new_file"

    def displayName(self) -> str:
        return "Repair to new file"

    def shortHelpString(self) -> str:
        return (
            "Writes a repaired copy of the layer to a new GeoPackage. The input is "
            "never modified.\n\n"
            "The plugin approves nothing: it runs `geoqc fix` without approval flags, "
            "so only the engine's default shape-preserving fixes are applied. Overlaps, "
            "gaps and other high-risk changes are only flagged for review.\n\n"
            "The log lists the repair plan from the engine's manifest (applied and "
            "flagged operations with their risk). The output also holds a "
            "geoqc_fix_log table. Review the result before you use it."
        )

    def icon(self) -> QIcon:
        return QIcon(ICON)

    def createInstance(self) -> RepairToNewFileAlgorithm:
        return RepairToNewFileAlgorithm()

    def initAlgorithm(self, config: dict[str, object] | None = None) -> None:
        self.addParameter(
            QgsProcessingParameterVectorLayer(
                self.INPUT, "Input layer", [Qgis.ProcessingSourceType.VectorAnyGeometry]
            )
        )
        self.addParameter(
            QgsProcessingParameterFileDestination(
                self.OUTPUT, "Repaired GeoPackage", fileFilter="GeoPackage (*.gpkg)"
            )
        )
        self.addOutput(QgsProcessingOutputFile(self.MANIFEST, "Repair manifest (JSON)"))
        self.addOutput(QgsProcessingOutputNumber(self.APPLIED, "Applied operations"))
        self.addOutput(QgsProcessingOutputNumber(self.FLAGGED, "Operations flagged for review"))

    def processAlgorithm(
        self,
        parameters: dict[str, object],
        context: QgsProcessingContext,
        feedback: QgsProcessingFeedback,
    ) -> dict[str, object]:
        source, layer = common.input_path(self, parameters, self.INPUT, context, feedback)
        output = Path(self.parameterAsFileOutput(parameters, self.OUTPUT, context))
        if output.suffix.lower() != ".gpkg":
            output = output.with_suffix(".gpkg")
        if output.resolve() == source.resolve():
            raise QgsProcessingException("The output must be a new file, not the input.")
        feedback.setProgress(5)
        exe = common.engine(feedback).executable
        feedback.setProgress(20)

        result = common.run(fix_args(exe, source, output, layer=layer), feedback)
        if result is None:
            return {}
        feedback.setProgress(90)
        manifest = result.paths.get("Manifest")
        if manifest is None or not manifest.exists():
            raise QgsProcessingException("GeoQC did not write a repair manifest.")
        plan = read_plan(manifest)
        feedback.pushInfo("Repair plan (from the engine manifest):")
        for line in plan.summary_lines():
            feedback.pushInfo(line)
        beyond = plan.applied_beyond_safe()
        if beyond:
            kinds = sorted({str(item.get("operation_kind")) for item in beyond})
            feedback.pushWarning(
                f"{len(beyond)} applied operations are not rated 'safe' in the manifest "
                f"({', '.join(kinds)}). Review them in geoqc_fix_log before using the output."
            )
        if not plan.succeeded:
            feedback.pushWarning("The engine's verification of the output did not pass.")
        common.load_gpkg_layers(output, f"GeoQC repair: {output.stem}", context, feedback)
        feedback.setProgress(100)
        return {
            self.OUTPUT: str(output),
            self.MANIFEST: str(manifest),
            self.APPLIED: len(plan.applied),
            self.FLAGGED: len(plan.flagged),
        }
