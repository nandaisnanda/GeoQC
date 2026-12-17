"""Shared helpers for the algorithms: input export, engine, CLI run, layer loading.

Algorithms run inside Processing's own background task. Layers created here
go to the context's temporary store and load on the main thread when the run
finishes.
"""

from __future__ import annotations

from pathlib import Path

from qgis.core import (
    QgsProcessingAlgorithm,
    QgsProcessingContext,
    QgsProcessingException,
    QgsProcessingFeedback,
    QgsProviderRegistry,
    QgsVectorLayer,
)

from ..runtime.installer import EngineError, EngineInfo, ensure_engine
from ..runtime.process import ProcessCanceled, ProcessTimeout
from ..runtime.runner import CliRun, run_cli
from ..tasks import engine_venv

# Formats geoqc reads directly; anything else is exported to GeoPackage first.
ENGINE_FORMATS = ["gpkg", "shp", "geojson", "fgb", "parquet"]


def input_path(
    algorithm: QgsProcessingAlgorithm,
    parameters: dict[str, object],
    name: str,
    context: QgsProcessingContext,
    feedback: QgsProcessingFeedback,
) -> tuple[Path, str | None]:
    """File path and layer name for the input. Memory/database layers are exported."""
    path, layer_name = algorithm.parameterAsCompatibleSourceLayerPathAndLayerName(
        parameters, name, context, ENGINE_FORMATS, "gpkg", feedback
    )
    if not path:
        raise QgsProcessingException("Could not read the input layer.")
    return Path(path), (layer_name or None)


def engine(feedback: QgsProcessingFeedback) -> EngineInfo:
    """Return the engine, installing it on first use inside this background run."""
    feedback.pushInfo("Checking the GeoQC engine (first use installs it; this can take minutes).")
    try:
        info = ensure_engine(engine_venv(), is_canceled=feedback.isCanceled, log=feedback.pushInfo)
    except ProcessCanceled as error:
        raise QgsProcessingException("Cancelled.") from error
    except (EngineError, ProcessTimeout, OSError) as error:
        raise QgsProcessingException(str(error)) from error
    feedback.pushInfo(f"GeoQC engine {info.version_text} at {info.executable}")
    return info


def run(args: list[str], feedback: QgsProcessingFeedback) -> CliRun | None:
    """Run the CLI, streaming its output to the log. Returns None when cancelled."""
    feedback.pushCommandInfo(" ".join(args))
    try:
        result = run_cli(args, is_canceled=feedback.isCanceled, on_line=feedback.pushConsoleInfo)
    except ProcessCanceled:
        feedback.reportError("Cancelled; the GeoQC process was stopped.")
        return None
    except (ProcessTimeout, OSError) as error:
        raise QgsProcessingException(str(error)) from error
    if result.failed:
        raise QgsProcessingException(f"GeoQC failed:\n{result.error_text()}")
    return result


def load_gpkg_layers(
    path: Path, group: str, context: QgsProcessingContext, feedback: QgsProcessingFeedback
) -> list[str]:
    """Queue every layer in ``path`` to load into the project when the run ends."""
    names: list[str] = []
    if not path.exists():
        return names
    for detail in QgsProviderRegistry.instance().querySublayers(str(path)):
        if detail.providerKey() != "ogr":
            continue
        layer = QgsVectorLayer(detail.uri(), detail.name(), "ogr")
        if not layer.isValid():
            feedback.reportError(f"Could not open {detail.name()} in {path}")
            continue
        context.temporaryLayerStore().addMapLayer(layer)
        details = QgsProcessingContext.LayerDetails(detail.name(), context.project(), detail.name())
        if hasattr(details, "groupName"):
            details.groupName = group
        context.addLayerToLoadOnCompletion(layer.id(), details)
        names.append(detail.name())
    return names
