"""Menu, toolbar, Processing provider registration and engine update prompt."""

from __future__ import annotations

from pathlib import Path

from qgis.core import Qgis, QgsApplication, QgsSettings
from qgis.PyQt.QtCore import QTimer
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QPushButton

try:  # Qt6 moved QAction to QtGui.
    from qgis.PyQt.QtGui import QAction
except ImportError:  # Qt5
    from qgis.PyQt.QtWidgets import QAction

from .processing.provider import GeoQCProvider
from .runtime.versions import ENGINE_SPEC, format_version
from .tasks import EngineInstallTask, UpdateCheckTask

MENU = "&GeoQC"
TITLE = "GeoQC"
ICON = str(Path(__file__).parent / "icon.png")
SETTING_STARTUP_CHECK = "geoqc/checkEngineUpdatesOnStartup"
STARTUP_DELAY_MS = 5000


class GeoQCPlugin:
    def __init__(self, iface: object) -> None:
        self.iface = iface
        self.actions: list[QAction] = []
        self.tasks: list[object] = []  # keep Python references alive while running
        self.update_widget: object | None = None
        self.provider: GeoQCProvider | None = None

    # QGIS plugin interface -------------------------------------------------

    def initProcessing(self) -> None:
        self.provider = GeoQCProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self) -> None:
        self.initProcessing()
        window = self.iface.mainWindow()
        self._add_action(
            "Check layer…",
            lambda: self._open_algorithm("geoqc:check_layer"),
            window,
            toolbar=True,
        )
        self._add_action(
            "Repair to new file…",
            lambda: self._open_algorithm("geoqc:repair_to_new_file"),
            window,
        )
        self._add_action("Install or repair GeoQC engine", lambda: self.install_engine(), window)
        self._add_action("Check for GeoQC engine update", lambda: self.check_update_now(), window)
        if QgsSettings().value(SETTING_STARTUP_CHECK, True, type=bool):
            QTimer.singleShot(STARTUP_DELAY_MS, self._startup_update_check)

    def unload(self) -> None:
        for action in self.actions:
            self.iface.removePluginMenu(MENU, action)
            self.iface.removeToolBarIcon(action)
        self.actions = []
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

    def _open_algorithm(self, algorithm_id: str) -> None:
        import processing  # QGIS's Processing plugin, not this package

        processing.execAlgorithmDialog(algorithm_id)

    # Actions ----------------------------------------------------------------

    def _add_action(
        self, text: str, slot: object, parent: object, *, toolbar: bool = False
    ) -> QAction:
        action = QAction(QIcon(ICON), text, parent)
        action.triggered.connect(slot)
        self.iface.addPluginToMenu(MENU, action)
        if toolbar:
            self.iface.addToolBarIcon(action)
        self.actions.append(action)
        return action

    def _bar(self) -> object:
        return self.iface.messageBar()

    def _start(self, task: object) -> None:
        self.tasks.append(task)
        QgsApplication.taskManager().addTask(task)

    def install_engine(self, *, spec: str | None = None, upgrade: bool = False) -> None:
        """Explicit install or repair. Rebuilds the venv unless this is an update."""
        self._bar().pushMessage(
            TITLE,
            f"Installing the GeoQC engine ({spec or ENGINE_SPEC}) in the background. "
            "See the task manager for progress.",
            level=Qgis.MessageLevel.Info,
            duration=8,
        )
        task = EngineInstallTask(
            self._install_done, spec=spec, upgrade=upgrade, recreate=not upgrade
        )
        self._start(task)

    def _install_done(self, task: EngineInstallTask) -> None:
        self.tasks = [item for item in self.tasks if item is not task]
        if task.info is not None:
            self._bar().pushMessage(
                TITLE,
                f"GeoQC engine {task.info.version_text} is ready.",
                level=Qgis.MessageLevel.Success,
                duration=8,
            )
        else:
            self._bar().pushMessage(
                TITLE,
                f"Engine install failed: {task.error}",
                level=Qgis.MessageLevel.Critical,
                duration=0,
            )

    # Engine updates -----------------------------------------------------------

    def _startup_update_check(self) -> None:
        self._start(UpdateCheckTask(lambda task: self._update_done(task, quiet=True)))

    def check_update_now(self) -> None:
        self._start(UpdateCheckTask(lambda task: self._update_done(task, quiet=False)))

    def _update_done(self, task: UpdateCheckTask, *, quiet: bool) -> None:
        self.tasks = [item for item in self.tasks if item is not task]
        if task.latest is not None and task.installed is not None:
            self._offer_update(format_version(task.installed), format_version(task.latest))
        elif quiet:
            return
        elif task.error:
            self._bar().pushMessage(
                TITLE,
                f"Could not check for engine updates: {task.error}",
                level=Qgis.MessageLevel.Warning,
                duration=8,
            )
        elif task.installed is None:
            self._bar().pushMessage(
                TITLE,
                "The GeoQC engine is not installed yet. It installs on first use.",
                level=Qgis.MessageLevel.Info,
                duration=8,
            )
        else:
            self._bar().pushMessage(
                TITLE,
                f"GeoQC engine {format_version(task.installed)} is up to date.",
                level=Qgis.MessageLevel.Success,
                duration=5,
            )

    def _offer_update(self, installed: str, latest: str) -> None:
        """Message bar with an Update button. Nothing installs without a click."""
        bar = self._bar()
        widget = bar.createMessage(TITLE, f"GeoQC engine update available: {installed} → {latest}.")
        button = QPushButton("Update", widget)

        def update() -> None:
            bar.popWidget(widget)
            self.install_engine(spec=f"geoqc=={latest}", upgrade=True)

        button.clicked.connect(update)
        widget.layout().addWidget(button)
        bar.pushWidget(widget, Qgis.MessageLevel.Info, 0)
        self.update_widget = widget
