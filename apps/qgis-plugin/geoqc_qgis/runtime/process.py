"""Run a child process that can be cancelled, killing its whole process tree."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

# QGIS sets these for its own interpreter, GDAL and PROJ. Passing them to the
# venv's Python breaks imports or points pyogrio/pyproj at mismatched data.
_STRIPPED_ENV = (
    "PYTHONHOME",
    "PYTHONPATH",
    "PYTHONSTARTUP",
    "PYTHONEXECUTABLE",
    "VIRTUAL_ENV",
    "CONDA_PREFIX",
    "GDAL_DATA",
    "GDAL_DRIVER_PATH",
    "PROJ_LIB",
    "PROJ_DATA",
)
POLL_SECONDS = 0.2


class ProcessCanceled(Exception):
    """The user cancelled the task; the child process was killed."""


class ProcessTimeout(Exception):
    """The child process ran past its timeout and was killed."""


@dataclass
class ProcessResult:
    returncode: int
    lines: list[str] = field(default_factory=list)

    @property
    def output(self) -> str:
        return "\n".join(self.lines)

    def tail(self, count: int = 15) -> str:
        return "\n".join(self.lines[-count:])


def clean_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """Environment for the engine: no QGIS Python/GDAL/PROJ variables, UTF-8 I/O."""
    env = dict(os.environ if base is None else base)
    for name in _STRIPPED_ENV:
        env.pop(name, None)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    # Slow links: retry and wait longer per read. PIP_RESUME_RETRIES resumes
    # broken wheel downloads only when the venv's pip is 25.1+; older pip
    # ignores it, where an unknown CLI flag would fail the install. Values the
    # user set win. PIP_TIMEOUT and PIP_DEFAULT_TIMEOUT set the same option.
    env.setdefault("PIP_RESUME_RETRIES", "20")
    env.setdefault("PIP_RETRIES", "10")
    if "PIP_TIMEOUT" not in env:
        env.setdefault("PIP_DEFAULT_TIMEOUT", "60")
    return env


def kill_tree(process: subprocess.Popen[str]) -> None:
    """Kill ``process`` and everything it started."""
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(process.pid)],
            capture_output=True,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            process.kill()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()


def run_process(
    args: Sequence[str],
    *,
    timeout: float,
    is_canceled: Callable[[], bool] = lambda: False,
    on_line: Callable[[str], None] | None = None,
    env: Mapping[str, str] | None = None,
) -> ProcessResult:
    """Run ``args``, streaming merged stdout/stderr lines to ``on_line``.

    Polls ``is_canceled`` and the timeout; either one kills the process tree.
    """
    kwargs: dict[str, object] = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        kwargs["start_new_session"] = True
    process = subprocess.Popen(
        list(args),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=dict(env) if env is not None else clean_env(),
        **kwargs,
    )
    result = ProcessResult(returncode=-1)

    def _read() -> None:
        assert process.stdout is not None
        for raw in process.stdout:
            line = raw.rstrip("\r\n")
            result.lines.append(line)
            if on_line is not None:
                on_line(line)

    reader = threading.Thread(target=_read, daemon=True)
    reader.start()
    deadline = time.monotonic() + timeout
    while process.poll() is None:
        if is_canceled():
            kill_tree(process)
            reader.join(timeout=5)
            raise ProcessCanceled("Cancelled.")
        if time.monotonic() > deadline:
            kill_tree(process)
            reader.join(timeout=5)
            raise ProcessTimeout(f"Timed out after {int(timeout)} s.")
        time.sleep(POLL_SECONDS)
    reader.join(timeout=10)
    result.returncode = process.returncode
    return result
