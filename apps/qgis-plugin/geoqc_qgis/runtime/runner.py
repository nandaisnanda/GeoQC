"""Build ``geoqc`` CLI arguments and read the paths it prints.

The plugin holds no QC logic: verdicts, counts and repair decisions all come
from the CLI and the files it writes.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .process import ProcessResult, run_process

RUN_TIMEOUT = 3600.0
AUTO_PRESET = ""
# Presets shipped by geoqc 0.2 (`geoqc presets`). Empty string = auto-detect.
PRESETS = (
    AUTO_PRESET,
    "bidang-tanah",
    "kawasan-hutan",
    "batas-administrasi",
    "jalan",
    "parcel",
    "road",
    "admin_boundary",
    "point_survey",
)
EXIT_OK = 0
EXIT_QUALITY_FAILED = 1

_PATH_LINE = re.compile(r"^(Issue layers|Report|Output|Manifest):\s+(.+?)\s*$")


@dataclass
class CliRun:
    returncode: int
    lines: list[str]
    paths: dict[str, Path] = field(default_factory=dict)

    @property
    def failed(self) -> bool:
        """Exit codes other than 0 and 1 mean the CLI could not finish."""
        return self.returncode not in (EXIT_OK, EXIT_QUALITY_FAILED)

    def error_text(self) -> str:
        errors = [line for line in self.lines if line.startswith("Error:")]
        return "\n".join(errors or self.lines[-15:])


def safe_stem(text: str) -> str:
    """File-name-safe version of a layer name."""
    cleaned = re.sub(r"[^\w.-]+", "_", text, flags=re.UNICODE).strip("._")
    return cleaned or "layer"


def check_args(
    exe: Path,
    source: Path,
    *,
    layer: str | None,
    preset: str,
    issues: Path,
    report: Path,
) -> list[str]:
    """``geoqc check``: auto-detects a preset when ``preset`` is empty."""
    args = [str(exe), "check", str(source)]
    if layer:
        args += ["--layer", layer]
    if preset:
        args += ["--preset", preset]
    args += ["--issues", str(issues), "--report", str(report), "--overwrite"]
    return args


def fix_args(exe: Path, source: Path, output: Path, *, layer: str | None) -> list[str]:
    """``geoqc fix`` with no approval flags: only the engine's default fixes apply.

    The plugin never passes ``--approve`` or ``--approve-all-review``.
    """
    args = [str(exe), "fix", str(source), str(output)]
    if layer:
        args += ["--layer", layer]
    args.append("--overwrite")
    return args


def parse_paths(lines: list[str]) -> dict[str, Path]:
    """Map ``Issue layers``/``Report``/``Output``/``Manifest`` to printed paths."""
    paths: dict[str, Path] = {}
    for line in lines:
        match = _PATH_LINE.match(line.strip())
        if match:
            paths[match.group(1)] = Path(match.group(2))
    return paths


def run_cli(
    args: list[str],
    *,
    is_canceled: Callable[[], bool] = lambda: False,
    on_line: Callable[[str], None] | None = None,
    run: Callable[..., ProcessResult] = run_process,
) -> CliRun:
    result = run(args, timeout=RUN_TIMEOUT, is_canceled=is_canceled, on_line=on_line)
    return CliRun(result.returncode, result.lines, parse_paths(result.lines))


@dataclass(frozen=True)
class RepairPlan:
    """Operations recorded in the repair manifest, grouped for display."""

    applied: list[dict[str, object]]
    flagged: list[dict[str, object]]
    succeeded: bool

    def summary_lines(self) -> list[str]:
        lines = [
            f"Applied operations: {len(self.applied)}",
            f"Flagged for review: {len(self.flagged)}",
        ]
        for title, items in (("Applied", self.applied), ("Flagged", self.flagged)):
            counts: dict[str, int] = {}
            for item in items:
                key = f"{item.get('operation_kind')} ({item.get('risk')})"
                counts[key] = counts.get(key, 0) + 1
            lines += [f"  {title}: {key} x{count}" for key, count in sorted(counts.items())]
        return lines

    def applied_beyond_safe(self) -> list[dict[str, object]]:
        """Applied operations whose manifest risk is not ``safe``."""
        return [item for item in self.applied if item.get("risk") != "safe"]


def read_plan(manifest: Path) -> RepairPlan:
    data = json.loads(manifest.read_text(encoding="utf-8"))
    operations = [item for item in data.get("operations", []) if isinstance(item, dict)]
    return RepairPlan(
        applied=[item for item in operations if item.get("applied")],
        flagged=[item for item in operations if not item.get("applied")],
        succeeded=bool(data.get("succeeded")),
    )
