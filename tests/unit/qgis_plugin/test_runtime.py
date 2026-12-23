"""Unit tests for the QGIS plugin runtime (no QGIS needed)."""

import ast
import importlib.util
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).parents[3]
PLUGIN = ROOT / "apps" / "qgis-plugin" / "geoqc_qgis"
RUNTIME = PLUGIN / "runtime"
PACKAGE = "geoqc_qgis_runtime_under_test"


def _load() -> dict[str, ModuleType]:
    spec = importlib.util.spec_from_file_location(
        PACKAGE, RUNTIME / "__init__.py", submodule_search_locations=[str(RUNTIME)]
    )
    assert spec is not None and spec.loader is not None
    package = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = package
    spec.loader.exec_module(package)
    return {
        name: importlib.import_module(f"{PACKAGE}.{name}")
        for name in ("versions", "process", "installer", "runner")
    }


MODULES = _load()
versions = MODULES["versions"]
process = MODULES["process"]
installer = MODULES["installer"]
runner = MODULES["runner"]


def _result(code: int, *lines: str) -> Any:  # noqa: ANN401
    return process.ProcessResult(code, list(lines))


# --- versions ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [("0.2.0", (0, 2, 0)), ("1.4", (1, 4, 0)), (" 10.0.3 ", (10, 0, 3)), ("0.3.0rc1", None)],
)
def test_parse_version(text: str, expected: tuple[int, int, int] | None) -> None:
    assert versions.parse_version(text) == expected


def test_version_from_cli_output() -> None:
    assert versions.version_from_cli("GeoQC 0.2.0\n") == (0, 2, 0)
    assert versions.version_from_cli("garbage") is None


def test_supported_range_matches_pin() -> None:
    assert versions.ENGINE_SPEC == "geoqc>=0.2,<1"
    assert versions.is_supported((0, 2, 0))
    assert versions.is_supported((0, 9, 9))
    assert not versions.is_supported((0, 1, 9))
    assert not versions.is_supported((1, 0, 0))


def test_newest_compatible_skips_prerelease_yanked_and_major_bump() -> None:
    file = [{"yanked": False}]
    releases = {
        "0.1.0": file,
        "0.2.0": file,
        "0.3.0": file,
        "0.4.0": [{"yanked": True}],
        "0.5.0rc1": file,
        "0.3.5": [],
        "1.0.0": file,
    }
    assert versions.newest_compatible((0, 2, 0), releases) == (0, 3, 0)
    assert versions.newest_compatible((0, 3, 0), releases) is None


def test_check_for_update_uses_injected_fetch() -> None:
    payload = {"releases": {"0.2.0": [{}], "0.2.1": [{"yanked": False}]}}
    seen: list[str] = []

    def fetch(url: str) -> bytes:
        seen.append(url)
        return json.dumps(payload).encode()

    assert versions.check_for_update((0, 2, 0), fetch) == (0, 2, 1)
    assert seen == [versions.PYPI_URL]


def test_check_for_update_rejects_bad_payload() -> None:
    with pytest.raises(ValueError, match="no releases"):
        versions.check_for_update((0, 2, 0), lambda _url: b"{}")


# --- process ----------------------------------------------------------------


def test_clean_env_strips_qgis_python_and_gdal_vars() -> None:
    env = process.clean_env({"PYTHONHOME": "x", "PYTHONPATH": "y", "GDAL_DATA": "z", "KEEP": "1"})
    assert "PYTHONHOME" not in env and "PYTHONPATH" not in env and "GDAL_DATA" not in env
    assert env["KEEP"] == "1"
    assert env["PYTHONUTF8"] == "1"


def test_clean_env_sets_pip_retry_defaults() -> None:
    env = process.clean_env({})
    assert env["PIP_RESUME_RETRIES"] == "20"
    assert env["PIP_RETRIES"] == "10"
    assert env["PIP_DEFAULT_TIMEOUT"] == "60"


def test_clean_env_keeps_user_pip_settings() -> None:
    env = process.clean_env({"PIP_DEFAULT_TIMEOUT": "5", "PIP_RETRIES": "2"})
    assert env["PIP_DEFAULT_TIMEOUT"] == "5" and env["PIP_RETRIES"] == "2"
    env = process.clean_env({"PIP_TIMEOUT": "7"})
    assert env["PIP_TIMEOUT"] == "7" and "PIP_DEFAULT_TIMEOUT" not in env


def test_run_process_streams_lines() -> None:
    lines: list[str] = []
    result = process.run_process(
        [sys.executable, "-c", "print('a'); import sys; print('b', file=sys.stderr)"],
        timeout=30,
        on_line=lines.append,
    )
    assert result.returncode == 0
    assert sorted(result.lines) == ["a", "b"]
    assert sorted(lines) == ["a", "b"]


def test_run_process_cancel_kills_child() -> None:
    started = time.monotonic()
    with pytest.raises(process.ProcessCanceled):
        process.run_process(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            timeout=120,
            is_canceled=lambda: time.monotonic() - started > 0.5,
        )
    assert time.monotonic() - started < 20


def test_run_process_timeout() -> None:
    with pytest.raises(process.ProcessTimeout):
        process.run_process([sys.executable, "-c", "import time; time.sleep(60)"], timeout=0.5)


# --- installer --------------------------------------------------------------


def _which(table: dict[str, str]) -> Callable[[str], str | None]:
    return table.get


def test_python_candidates_skip_windows_store_stub_and_prefer_launcher() -> None:
    which = _which(
        {"py": "C:/py.exe", "python3": "C:/Users/u/AppData/Local/Microsoft/WindowsApps/python3.exe"}
    )
    assert installer.python_candidates(which, windows=True) == [["C:/py.exe", "-3"]]


def test_find_python_picks_first_312_plus() -> None:
    which = _which({"python3": "/usr/bin/python3", "python3.12": "/opt/py312"})

    def run(args: list[str], **_: object) -> Any:  # noqa: ANN401
        return _result(0, "3.12" if args[0] == "/opt/py312" else "3.10")

    assert installer.find_python(run, which, windows=False) == ["/opt/py312"]


def test_find_python_reports_old_version_in_plain_text() -> None:
    which = _which({"python3": "/usr/bin/python3"})
    with pytest.raises(installer.EngineError, match=r"3\.12 or newer.*3\.10 at /usr/bin/python3"):
        installer.find_python(lambda *_a, **_k: _result(0, "3.10"), which, windows=False)


def test_find_python_without_any_python() -> None:
    with pytest.raises(installer.EngineError, match="No Python found"):
        installer.find_python(lambda *_a, **_k: _result(0), _which({}), windows=False)


def test_install_command_is_pinned_pip_install() -> None:
    cmd = installer.install_command(Path("py"), versions.ENGINE_SPEC, upgrade=True)
    assert cmd[1:4] == ["-m", "pip", "install"]
    assert "--upgrade" in cmd and cmd[-1] == "geoqc>=0.2,<1"


def test_install_spec_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(installer.SPEC_ENV, raising=False)
    assert installer.install_spec() == "geoqc>=0.2,<1"
    monkeypatch.setenv(installer.SPEC_ENV, "/tmp/geoqc.whl")
    assert installer.install_spec() == "/tmp/geoqc.whl"


class FakeRun:
    """Simulates venv creation, pip install and ``geoqc --version``."""

    def __init__(self, venv: Path, version: str = "0.2.0", pip_code: int = 0) -> None:
        self.venv = venv
        self.version = version
        self.pip_code = pip_code
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str], **_: object) -> Any:  # noqa: ANN401
        self.calls.append(list(args))
        if args[-3:-1] == ["venv", "--clear"]:
            python = installer.venv_python(self.venv)
            python.parent.mkdir(parents=True, exist_ok=True)
            python.write_text("")
            return _result(0)
        if "pip" in args:
            if self.pip_code == 0:
                installer.engine_executable(self.venv).write_text("")
            return _result(self.pip_code, "ERROR: no matching distribution")
        if args[-1] == "--version":
            return _result(0, f"GeoQC {self.version}")
        return _result(0, "3.12")


def test_install_engine_creates_venv_installs_and_verifies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(installer.SPEC_ENV, raising=False)
    venv = installer.venv_dir(tmp_path)
    fake = FakeRun(venv)
    info = installer.install_engine(venv, run=fake, base_python=["/opt/py312"])
    assert info.version == (0, 2, 0)
    assert fake.calls[0][:3] == ["/opt/py312", "-m", "venv"]
    assert fake.calls[1][-1] == "geoqc>=0.2,<1"


def test_install_engine_reports_stage_progress_and_recreates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(installer.SPEC_ENV, raising=False)
    venv = installer.venv_dir(tmp_path)
    fake = FakeRun(venv)
    installer.install_engine(venv, run=fake, base_python=["py"])
    steps: list[float] = []
    installer.install_engine(
        venv, run=fake, base_python=["py"], recreate=True, on_progress=steps.append
    )
    assert steps == [5, 25, 90, 100]
    assert sum(1 for call in fake.calls if "venv" in call) == 2


def test_install_engine_rejects_version_outside_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(installer.SPEC_ENV, raising=False)
    venv = installer.venv_dir(tmp_path)
    with pytest.raises(installer.EngineError, match="outside geoqc>=0.2,<1"):
        installer.install_engine(venv, run=FakeRun(venv, "1.0.0"), base_python=["py"])


def test_install_engine_surfaces_pip_failure(tmp_path: Path) -> None:
    venv = installer.venv_dir(tmp_path)
    with pytest.raises(installer.EngineError, match="no matching distribution"):
        installer.install_engine(venv, run=FakeRun(venv, pip_code=1), base_python=["py"])


def test_ensure_engine_skips_install_when_supported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(installer.SPEC_ENV, raising=False)
    venv = installer.venv_dir(tmp_path)
    exe = installer.engine_executable(venv)
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    fake = FakeRun(venv)
    assert installer.ensure_engine(venv, run=fake).version_text == "0.2.0"
    assert fake.calls == [[str(exe), "--version"]]


def test_read_engine_missing(tmp_path: Path) -> None:
    assert installer.read_engine(tmp_path / "nope") is None


# --- runner -----------------------------------------------------------------


def test_check_args_auto_preset_and_explicit_preset() -> None:
    base = {"issues": Path("i.gpkg"), "report": Path("r.json")}
    auto = runner.check_args(Path("geoqc"), Path("a.gpkg"), layer="roads", preset="", **base)
    assert auto == [
        "geoqc", "check", "a.gpkg", "--layer", "roads",
        "--issues", "i.gpkg", "--report", "r.json", "--overwrite",
    ]  # fmt: skip
    named = runner.check_args(Path("geoqc"), Path("a.shp"), layer=None, preset="jalan", **base)
    assert named[3:5] == ["--preset", "jalan"]


def test_fix_args_never_approve_anything() -> None:
    args = runner.fix_args(Path("geoqc"), Path("a.gpkg"), Path("out.gpkg"), layer="parcels")
    assert args == ["geoqc", "fix", "a.gpkg", "out.gpkg", "--layer", "parcels", "--overwrite"]
    assert not any(item.startswith("--approve") for item in args)


def test_parse_paths_and_failure_codes() -> None:
    lines = ["QUALITY FAIL", "Issue layers: /x/i.gpkg", "Report: /x/r.json"]
    run = runner.run_cli(["geoqc"], run=lambda *_a, **_k: _result(1, *lines))
    assert run.paths == {"Issue layers": Path("/x/i.gpkg"), "Report": Path("/x/r.json")}
    assert not run.failed
    broken = runner.run_cli(["geoqc"], run=lambda *_a, **_k: _result(2, "x", "Error: bad"))
    assert broken.failed and broken.error_text() == "Error: bad"


def test_safe_stem() -> None:
    assert runner.safe_stem("jalan raya/2024") == "jalan_raya_2024"
    assert runner.safe_stem("...") == "layer"


def test_read_plan_groups_manifest_operations(tmp_path: Path) -> None:
    manifest = tmp_path / "out_manifest.json"
    operations = [
        {"operation_kind": "duplicate_vertex_removal", "risk": "safe", "applied": True},
        {"operation_kind": "ring_repair", "risk": "review_required", "applied": True},
        {"operation_kind": "overlap_removal", "risk": "high_risk", "applied": False},
    ]
    manifest.write_text(json.dumps({"operations": operations, "succeeded": True}))
    plan = runner.read_plan(manifest)
    assert len(plan.applied) == 2 and len(plan.flagged) == 1 and plan.succeeded
    assert [item["operation_kind"] for item in plan.applied_beyond_safe()] == ["ring_repair"]
    assert "Flagged for review: 1" in plan.summary_lines()


# --- boundaries (ADR 0007 section 6) ----------------------------------------

BANNED_EVERYWHERE = {"geoqc", "shapely", "geopandas", "pyogrio", "pyproj"}


def _imported_roots(path: Path) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return roots


@pytest.mark.parametrize(
    "path", sorted(PLUGIN.rglob("*.py")), ids=lambda p: str(p.relative_to(PLUGIN))
)
def test_plugin_never_imports_the_engine(path: Path) -> None:
    assert not _imported_roots(path) & BANNED_EVERYWHERE


@pytest.mark.parametrize(
    "path", sorted(RUNTIME.rglob("*.py")), ids=lambda p: str(p.relative_to(RUNTIME))
)
def test_runtime_has_no_qgis_imports(path: Path) -> None:
    assert not _imported_roots(path) & {"qgis", "PyQt5", "PyQt6"}


@pytest.mark.skipif(os.name != "nt", reason="Windows path layout")
def test_windows_venv_layout(tmp_path: Path) -> None:
    assert installer.venv_python(tmp_path).name == "python.exe"
    assert installer.engine_executable(tmp_path).name == "geoqc.exe"
