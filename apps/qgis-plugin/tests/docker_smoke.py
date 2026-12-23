"""Load test run by QGIS desktop (``qgis --code``) inside the qgis/qgis image.

Writes a JSON verdict to $GEOQC_SMOKE_OUT and quits QGIS. Not part of the zip.
"""

from __future__ import annotations

import json
import os
import time
import traceback
from pathlib import Path

import qgis.utils
from qgis.core import Qgis, QgsApplication, QgsProject
from qgis.PyQt.QtCore import QCoreApplication, QTimer

OUT = Path(os.environ["GEOQC_SMOKE_OUT"])
SAMPLE = Path(os.environ["GEOQC_SMOKE_SAMPLE"])
WORK = Path(os.environ["GEOQC_SMOKE_WORK"])
report: dict[str, object] = {
    "qgis": Qgis.version(),
    "qt": QCoreApplication.instance().applicationVersion(),
    "steps": {},
}
steps: dict[str, object] = report["steps"]  # type: ignore[assignment]
errors: list[str] = []


def _capture(message: str, tag: str, level: Qgis.MessageLevel) -> None:
    if level in (Qgis.MessageLevel.Critical,) or "Traceback" in message:
        errors.append(f"[{tag}] {message[:2000]}")


QgsApplication.messageLog().messageReceived.connect(_capture)


def _wait(predicate: object, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():  # type: ignore[operator]
            return True
        time.sleep(0.1)
    return False


def main() -> None:
    import processing

    steps["plugin_active"] = "geoqc_qgis" in qgis.utils.active_plugins
    plugin = qgis.utils.plugins.get("geoqc_qgis")
    steps["provider_registered"] = (
        QgsApplication.processingRegistry().providerById("geoqc") is not None
    )
    steps["menu_actions"] = [action.text() for action in getattr(plugin, "actions", [])]

    WORK.mkdir(parents=True, exist_ok=True)
    project = QgsProject.instance()
    before = set(project.mapLayers())
    started = time.monotonic()
    check = processing.runAndLoadResults(
        "geoqc:check_layer",
        {"INPUT": f"{SAMPLE}|layername=parcels", "PRESET": 0, "OUTPUT_FOLDER": str(WORK)},
    )
    steps["check_seconds"] = round(time.monotonic() - started, 1)
    steps["check_result"] = {key: str(value) for key, value in check.items()}
    loaded = [project.mapLayer(i).name() for i in set(project.mapLayers()) - before]
    steps["check_layers_loaded"] = sorted(loaded)

    before = set(project.mapLayers())
    repair = processing.runAndLoadResults(
        "geoqc:repair_to_new_file",
        {"INPUT": f"{SAMPLE}|layername=parcels", "OUTPUT": str(WORK / "parcels_fixed.gpkg")},
    )
    steps["repair_result"] = {key: str(value) for key, value in repair.items()}
    loaded = [project.mapLayer(i).name() for i in set(project.mapLayers()) - before]
    steps["repair_layers_loaded"] = sorted(loaded)

    outcome: dict[str, object] = {}

    def done(task: object, *, quiet: bool) -> None:
        outcome["installed"] = str(getattr(task, "installed", None))
        outcome["latest"] = str(getattr(task, "latest", None))
        outcome["error"] = getattr(task, "error", "")

    plugin._update_done = done
    plugin.check_update_now()
    steps["update_check_finished"] = _wait(lambda: bool(outcome), 120)
    steps["update_check"] = outcome


try:
    main()
except Exception:  # noqa: BLE001 - report everything
    errors.append(traceback.format_exc())
report["errors"] = errors
OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
# --code runs before the event loop starts; a queued quit fires once it does.
QTimer.singleShot(0, QgsApplication.instance().quit)
