"""QgsTask wrappers. Workers never touch layers, the project or widgets."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from qgis.core import Qgis, QgsApplication, QgsBlockingNetworkRequest, QgsMessageLog, QgsTask
from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtNetwork import QNetworkRequest

from .runtime.installer import EngineError, EngineInfo, install_engine, read_engine, venv_dir
from .runtime.process import ProcessCanceled, ProcessTimeout
from .runtime.versions import Version, check_for_update

LOG_TAG = "GeoQC"


def log(message: str, level: Qgis.MessageLevel = Qgis.MessageLevel.Info) -> None:
    """Thread-safe log to the GeoQC tab of the Log Messages panel."""
    QgsMessageLog.logMessage(message, LOG_TAG, level)


def engine_venv() -> Path:
    """Private venv inside the active QGIS profile."""
    return venv_dir(Path(QgsApplication.qgisSettingsDirPath()))


def qgis_fetch(url: str) -> bytes:
    """GET through QGIS networking, so proxy and SSL settings apply."""
    request = QgsBlockingNetworkRequest()
    error = request.get(QNetworkRequest(QUrl(url)), True)
    if error != QgsBlockingNetworkRequest.ErrorCode.NoError:
        raise OSError(request.errorMessage())
    return bytes(request.reply().content())


class EngineInstallTask(QgsTask):
    """Create or repair the venv and install the pinned engine."""

    def __init__(
        self,
        done: Callable[[EngineInstallTask], None],
        *,
        spec: str | None = None,
        upgrade: bool = False,
        recreate: bool = False,
    ) -> None:
        super().__init__("GeoQC: install engine", QgsTask.Flag.CanCancel)
        self.done = done
        self.spec = spec
        self.upgrade = upgrade
        self.recreate = recreate
        self.venv = engine_venv()
        self.info: EngineInfo | None = None
        self.error = ""

    def run(self) -> bool:
        try:
            self.info = install_engine(
                self.venv,
                spec=self.spec,
                upgrade=self.upgrade,
                recreate=self.recreate,
                is_canceled=self.isCanceled,
                log=log,
                on_progress=self.setProgress,
            )
        except ProcessCanceled:
            self.error = "Cancelled."
            return False
        except (EngineError, ProcessTimeout, OSError) as error:
            self.error = str(error)
            log(self.error, Qgis.MessageLevel.Critical)
            return False
        return True

    def finished(self, result: bool) -> None:
        self.done(self)


class UpdateCheckTask(QgsTask):
    """Compare the installed engine with PyPI. Never installs anything."""

    def __init__(self, done: Callable[[UpdateCheckTask], None]) -> None:
        super().__init__("GeoQC: check for engine update", QgsTask.Flag.CanCancel)
        self.done = done
        self.venv = engine_venv()
        self.installed: Version | None = None
        self.latest: Version | None = None
        self.error = ""

    def run(self) -> bool:
        try:
            info = read_engine(self.venv)
            if info is None:
                return True
            self.installed = info.version
            if self.isCanceled():
                return False
            self.latest = check_for_update(info.version, qgis_fetch)
        except (OSError, ValueError) as error:
            self.error = str(error)
            log(f"Engine update check failed: {error}", Qgis.MessageLevel.Warning)
            return False
        return True

    def finished(self, result: bool) -> None:
        self.done(self)
