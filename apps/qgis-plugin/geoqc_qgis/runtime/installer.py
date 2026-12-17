"""Find Python 3.12+, create the private venv, install and verify the engine.

Uses ``python -m venv`` and ``python -m pip`` only (ADR 0007, C4).
"""

from __future__ import annotations

import os
import shutil
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from .process import ProcessResult, run_process
from .versions import ENGINE_SPEC, Version, format_version, is_supported, version_from_cli

MIN_PYTHON = (3, 12)
INSTALL_TIMEOUT = 3600.0  # slow links; the user can cancel at any time
QUICK_TIMEOUT = 60.0
SPEC_ENV = "GEOQC_SPEC"

Runner = Callable[..., ProcessResult]
Which = Callable[[str], "str | None"]
Log = Callable[[str], None]

_INSTALL_LOCK = threading.Lock()
_PROBE = "import sys; print('%d.%d' % sys.version_info[:2])"


class EngineError(RuntimeError):
    """A problem the user can act on, written in plain text."""


@dataclass(frozen=True)
class EngineInfo:
    executable: Path
    version: Version

    @property
    def version_text(self) -> str:
        return format_version(self.version)


def venv_dir(settings_dir: Path) -> Path:
    return settings_dir / "geoqc" / "venv"


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def engine_executable(venv: Path) -> Path:
    return venv / ("Scripts/geoqc.exe" if os.name == "nt" else "bin/geoqc")


def install_spec() -> str:
    """Pinned range, or ``GEOQC_SPEC`` (a wheel or path) for development."""
    return os.environ.get(SPEC_ENV, "").strip() or ENGINE_SPEC


def python_candidates(
    which: Which = shutil.which, windows: bool = os.name == "nt"
) -> list[list[str]]:
    """Commands that may start a system Python, most specific first."""
    names = ["python3.14", "python3.13", "python3.12", "python3", "python"]
    found: list[list[str]] = []
    if windows:
        launcher = which("py")
        if launcher:
            found.append([launcher, "-3"])
    for name in names:
        path = which(name)
        # Windows Store stubs open the Store instead of running Python.
        if path and "WindowsApps" not in path and [path] not in found:
            found.append([path])
    return found


def _parse_probe(output: str) -> tuple[int, int] | None:
    for line in reversed(output.splitlines()):
        major, dot, minor = line.strip().partition(".")
        if dot and major.isdigit() and minor.isdigit():
            return int(major), int(minor)
    return None


def find_python(
    run: Runner = run_process,
    which: Which = shutil.which,
    windows: bool = os.name == "nt",
) -> list[str]:
    """Return the command for a Python 3.12+ interpreter, or raise EngineError."""
    seen: list[str] = []
    for command in python_candidates(which, windows):
        try:
            result = run([*command, "-c", _PROBE], timeout=QUICK_TIMEOUT)
        except OSError:
            continue
        version = _parse_probe(result.output) if result.returncode == 0 else None
        if version is None:
            continue
        if version >= MIN_PYTHON:
            return command
        seen.append(f"{version[0]}.{version[1]} at {' '.join(command)}")
    found = f" Found: {'; '.join(seen)}." if seen else " No Python found on PATH."
    raise EngineError(
        "GeoQC needs Python 3.12 or newer installed outside QGIS."
        + found
        + " Install Python 3.12+ from python.org, then run GeoQC again."
    )


def read_engine(venv: Path, run: Runner = run_process) -> EngineInfo | None:
    """Version of the engine in ``venv``, or None if it is not installed."""
    exe = engine_executable(venv)
    if not exe.exists():
        return None
    try:
        result = run([str(exe), "--version"], timeout=QUICK_TIMEOUT)
    except OSError:
        return None
    version = version_from_cli(result.output) if result.returncode == 0 else None
    return EngineInfo(exe, version) if version is not None else None


def install_command(python: Path, spec: str, *, upgrade: bool = False) -> list[str]:
    cmd = [str(python), "-m", "pip", "install", "--disable-pip-version-check", "--no-input"]
    if upgrade:
        cmd.append("--upgrade")
    cmd.append(spec)
    return cmd


def _check(result: ProcessResult, what: str) -> None:
    if result.returncode != 0:
        raise EngineError(f"{what} failed (exit code {result.returncode}):\n{result.tail()}")


def install_engine(
    venv: Path,
    *,
    spec: str | None = None,
    upgrade: bool = False,
    run: Runner = run_process,
    is_canceled: Callable[[], bool] = lambda: False,
    log: Log | None = None,
    base_python: Sequence[str] | None = None,
    recreate: bool = False,
    on_progress: Callable[[float], None] | None = None,
) -> EngineInfo:
    """Create ``venv`` if needed, pip-install ``spec`` and verify the version.

    ``recreate`` rebuilds the venv from scratch. ``on_progress`` gets 0-100 at
    stage boundaries (venv, install, verify); pip output is never parsed.
    """

    def stage(value: float) -> None:
        if on_progress is not None:
            on_progress(value)

    with _INSTALL_LOCK:
        stage(5)
        python = venv_python(venv)
        if recreate or not python.exists():
            command = list(base_python) if base_python else find_python(run)
            if log:
                log(f"Creating venv at {venv} with {' '.join(command)}")
            venv.parent.mkdir(parents=True, exist_ok=True)
            result = run(
                [*command, "-m", "venv", "--clear", str(venv)],
                timeout=QUICK_TIMEOUT * 5,
                is_canceled=is_canceled,
                on_line=log,
            )
            _check(result, "Creating the venv")
            if not python.exists():
                raise EngineError(f"The venv has no Python at {python}.")
        stage(25)
        target = spec or install_spec()
        if log:
            log(f"Installing {target}")
        result = run(
            install_command(python, target, upgrade=upgrade),
            timeout=INSTALL_TIMEOUT,
            is_canceled=is_canceled,
            on_line=log,
        )
        _check(result, f"Installing {target}")
        stage(90)
        info = read_engine(venv, run)
        if info is None:
            raise EngineError("GeoQC installed, but `geoqc --version` did not run.")
        if not is_supported(info.version) and SPEC_ENV not in os.environ:
            raise EngineError(
                f"Installed GeoQC {info.version_text} is outside {ENGINE_SPEC}. "
                "Use 'Install or repair GeoQC engine' from the GeoQC menu."
            )
        stage(100)
        return info


def ensure_engine(
    venv: Path,
    *,
    run: Runner = run_process,
    is_canceled: Callable[[], bool] = lambda: False,
    log: Log | None = None,
) -> EngineInfo:
    """Return a working engine, installing it on first use."""
    info = read_engine(venv, run)
    if info is not None and (is_supported(info.version) or SPEC_ENV in os.environ):
        return info
    if info is not None and log:
        log(f"GeoQC {info.version_text} is outside {ENGINE_SPEC}; reinstalling.")
    return install_engine(venv, run=run, is_canceled=is_canceled, log=log)
