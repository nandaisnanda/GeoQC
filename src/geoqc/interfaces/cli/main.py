"""Typer composition root for the GeoQC command-line interface."""

import json
import warnings
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Annotated
from uuid import uuid4

import geopandas as gpd  # type: ignore[import-untyped]
import pandas as pd
import shapely
import typer
from pyogrio import list_layers, read_info, write_dataframe  # type: ignore[import-untyped]
from pyogrio.errors import DataSourceError  # type: ignore[import-untyped]
from typer import _click
from typer.core import TyperGroup

from geoqc import (
    CheckStatus,
    QualityGatePolicy,
    QualityPreset,
    QualityProfile,
    RepairConfig,
    RepairIssueType,
    __version__,
    load_quality_profile,
    repair_geometries,
    write_audit_report,
    write_issue_layers,
)
from geoqc import (
    audit_dataset as run_dataset_audit,
)
from geoqc.application.benchmarking import BenchmarkReport
from geoqc.application.parallel import ParallelBatchExecutor
from geoqc.application.parallel.scheduler import TaskScheduler
from geoqc.application.services import BatchProcessor
from geoqc.domain.models import DatasetAuditResult, RepairStatus
from geoqc.domain.models.spatial_intelligence import RoadNetworkRepairConfig
from geoqc.domain.models.topology_repair import (
    RepairApprovalPolicy,
    RepairApprovalStatus,
    RepairOperationKind,
    RepairOperationRecord,
    risk_for_operation,
)
from geoqc.domain.rules import RuleCategory, Severity
from geoqc.domain.rules.builtin import build_builtin_rule_registry
from geoqc.infrastructure.gis.dataset_audit import _SUPPORTED_SUFFIXES
from geoqc.infrastructure.gis.dataset_checks import MISSING_CRS_MESSAGE
from geoqc.infrastructure.gis.impact import ImpactSummary, load_impact
from geoqc.infrastructure.gis.parallel_audit import (
    DatasetAudit,
    DatasetAuditWorker,
    audit_dataset_worker,
)
from geoqc.infrastructure.gis.profile_loading import (
    _generic_profile,
    list_builtin_presets,
    load_builtin_preset,
)
from geoqc.infrastructure.gis.repair_audit import (
    assert_non_destructive_paths,
    verify_repaired_dataset,
    write_repair_manifest,
)
from geoqc.infrastructure.gis.road_dataset_repair import RoadDatasetRepairer
from geoqc.infrastructure.reporting import BenchmarkFormat, write_benchmark_report
from geoqc.interfaces.cli.delivery import app as delivery_app
from geoqc.interfaces.cli.progress import ParallelConsoleProgress

_COMMAND_ORDER = ("check", "fix", "audit", "repair-roads", "presets")
_ADVANCED_COMMANDS = frozenset({"batch", "html-report", "crs-scan", "axis-order", "datum-shift"})


class _OrderedGroup(TyperGroup):
    """List the everyday commands first, in a fixed order."""

    def list_commands(self, ctx: _click.Context) -> list[str]:
        names = super().list_commands(ctx)
        first = [name for name in _COMMAND_ORDER if name in names]
        return first + [name for name in names if name not in first]


app: typer.Typer = typer.Typer(
    cls=_OrderedGroup,
    name="geoqc",
    help="GeoQC GIS quality-control toolkit.",
    invoke_without_command=True,
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)


app.add_typer(delivery_app)
# Advanced commands keep working but stay out of `geoqc --help`.
for _command in delivery_app.registered_commands:
    _name = _command.name or (
        _command.callback.__name__.replace("_", "-") if _command.callback else ""
    )
    if _name in _ADVANCED_COMMANDS:
        _command.hidden = True

rules_app: typer.Typer = typer.Typer(
    name="rules",
    help="Inspect registered GeoQC quality rules.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)
app.add_typer(rules_app, name="rules", hidden=True)


@rules_app.command("list", short_help="List all registered built-in quality rules.")
def list_rules(
    category: str | None = typer.Option(
        None,
        "--category",
        help="Filter rules by category (geometry, topology, attribute, crs, network).",
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Print rules as JSON.",
    ),
) -> None:
    """List registered built-in rules with id, version, category, and severity."""
    registry = build_builtin_rule_registry()
    selected_category: RuleCategory | None = None
    if category is not None:
        try:
            selected_category = RuleCategory(category.strip().casefold())
        except ValueError as error:
            valid = ", ".join(item.value for item in RuleCategory)
            typer.echo(f"Error: unknown category {category!r}. Valid: {valid}", err=True)
            raise typer.Exit(code=2) from error

    rows = []
    for rule in registry:
        if selected_category is not None and rule.category is not selected_category:
            continue
        meta = registry.metadata(rule.id)
        rows.append(
            {
                "id": rule.id,
                "version": meta.version,
                "category": rule.category.value,
                "severity": meta.severity.value,
            }
        )

    if json_output:
        typer.echo(json.dumps(rows, indent=2))
        return

    id_width = max((len(row["id"]) for row in rows), default=2)
    cat_width = max((len(row["category"]) for row in rows), default=8)
    typer.echo(f"{'ID':<{id_width}}  {'VERSION':<7}  {'CATEGORY':<{cat_width}}  SEVERITY")
    for row in rows:
        typer.echo(
            f"{row['id']:<{id_width}}  {row['version']:<7}  "
            f"{row['category']:<{cat_width}}  {row['severity']}"
        )


AUDIT_SUFFIXES = (".fgb", ".geojson", ".gpkg", ".parquet", ".shp")
_SHAPEFILE_SIDECARS = frozenset(
    {".cpg", ".dbf", ".prj", ".qix", ".qmd", ".sbn", ".sbx", ".shx", ".xml"}
)


OUTPUT_DIR_NAME = "geoqc_output"


def _is_check_output(path: Path, folder: Path) -> bool:
    """Whether a file found under a folder input is a `check` output, not data."""
    if path.name.casefold().endswith("_issues.gpkg"):
        return True
    return OUTPUT_DIR_NAME in path.relative_to(folder).parts[:-1]


def _drop_check_outputs(inputs: list[Path], sources: tuple[Path, ...]) -> tuple[Path, ...]:
    """Remove `check` outputs found via folder inputs; files named directly stay."""
    explicit = {item.resolve() for item in inputs if item.is_file()}
    folders = [item.resolve() for item in inputs if item.is_dir()]
    return tuple(
        source
        for source in sources
        if source in explicit
        or not any(
            source.is_relative_to(folder) and _is_check_output(source, folder) for folder in folders
        )
    )


def _skipped_files(inputs: list[Path], sources: tuple[Path, ...], recursive: bool) -> list[str]:
    """List folder files that discovery ignored, without shapefile sidecars."""
    kept = set(sources)
    shapefiles = {
        (item.parent, item.stem.casefold()) for item in sources if item.suffix.casefold() == ".shp"
    }
    skipped: list[str] = []
    for folder in inputs:
        if not folder.is_dir():
            continue
        candidates = folder.rglob("*") if recursive else folder.glob("*")
        for candidate in candidates:
            if not candidate.is_file() or candidate.resolve() in kept:
                continue
            resolved = candidate.resolve()
            if resolved.is_relative_to(folder.resolve()) and _is_check_output(
                resolved, folder.resolve()
            ):
                continue
            if (
                candidate.suffix.casefold() in _SHAPEFILE_SIDECARS
                and (resolved.parent, resolved.stem.casefold()) in shapefiles
            ):
                continue
            skipped.append(candidate.relative_to(folder).as_posix())
    return sorted(skipped, key=str.casefold)


def _echo_missing_crs(result: DatasetAuditResult) -> None:
    for issue in result.issues:
        if issue.code == "META-MISSING_CRS":
            detail = issue.message.removeprefix(MISSING_CRS_MESSAGE).strip()
            typer.echo(f"CRS: missing. {detail}".strip())
            return


def _echo_unmatched_rules(profile: QualityProfile | None, dataset_name: str) -> None:
    """Warn when a profile's topology rules name layers other than this dataset."""
    layers = sorted({rule.layer for rule in profile.topology_rules}) if profile else []
    if layers and dataset_name not in layers:
        typer.echo(
            f"Warning: no topology rule applies to '{dataset_name}'; the profile targets "
            f"layer(s) {', '.join(layers)}. Use --layer or rename the layer to match."
        )


def _echo_skipped(skipped: list[str]) -> None:
    if skipped:
        typer.echo(f"Skipped {len(skipped)} unsupported file(s): {', '.join(skipped)}")


def _skips_road_checks(profile: QualityProfile | None) -> bool:
    """Return True when a profile runs line geometry checks without road checks."""
    return profile is not None and profile.name == "generic-line"


def _pass_label(roads_skipped: bool) -> str:
    return "PASS (road checks skipped)" if roads_skipped else "PASS"


def _road_checks_skipped(source: Path, layer: str | None) -> bool:
    """Return True for a line layer audited without road checks (same rule as check)."""
    try:
        geometry_type = read_info(source, layer=layer).get("geometry_type")
    except (DataSourceError, OSError, ValueError):
        return False
    return _skips_road_checks(_generic_profile(geometry_type))


def _echo_audit_item(
    label: str | Path,
    engine: str,
    audit_result: DatasetAuditResult,
    roads_skipped: bool = False,
) -> bool:
    """Print one audit result and return whether it passed the quality gate."""
    invalid_count = len([issue for issue in audit_result.issues if issue.category == "geometry"])
    report_suffix = f" status={audit_result.status.value} issues={audit_result.issue_count}"
    quality_passed = (
        audit_result.status not in {CheckStatus.FAILED, CheckStatus.ERROR} and audit_result.passes()
    )
    typer.echo(
        f"PROCESSED {label}: engine={engine} "
        f"features={audit_result.feature_count} "
        f"invalid={invalid_count}{report_suffix}"
    )
    typer.echo(f"QUALITY {_pass_label(roads_skipped) if quality_passed else 'FAIL'} {label}")
    return quality_passed


def _echo_verdict(result: DatasetAuditResult, passed: bool, roads_skipped: bool = False) -> None:
    """Print why the check passed or failed, then the most frequent issue codes."""
    counts = Counter(issue.severity for issue in result.issues)
    parts = [
        f"{counts[level]} {level.value}{'s' if counts[level] > 1 else ''}"
        for level in (Severity.CRITICAL, Severity.ERROR, Severity.WARNING, Severity.INFO)
        if counts[level]
    ]
    if passed:
        typer.echo(_pass_label(roads_skipped))
    else:
        typer.echo(f"FAIL: {', '.join(parts) or 'quality gate not met'}")
    affected = {
        index
        for issue in result.issues
        if issue.severity is not Severity.INFO
        for index in (
            *issue.feature_indices,
            issue.feature_index,
            issue.related_feature_index,
        )
        if index is not None
    }
    if affected:
        total = result.feature_count
        percent = 100 * len(affected) / total if total else 0.0
        typer.echo(f"{len(affected)} of {total} features have errors ({percent:.1f}%)")
    dataset_issues = [
        issue
        for issue in result.issues
        if not issue.feature_indices
        and issue.feature_index is None
        and issue.related_feature_index is None
    ]
    if dataset_issues:
        typer.echo("Dataset-level:")
        for issue in dataset_issues:
            typer.echo(f"  {issue.code}: {issue.title}")
    for code, count in Counter(issue.code for issue in result.issues).most_common(3):
        typer.echo(f"  {code} x{count}")


def _gpkg_layers(source: Path) -> list[str]:
    """Return GeoPackage layer names, or an empty list for other inputs."""
    if source.suffix.casefold() != ".gpkg" or not source.is_file():
        return []
    return [str(item[0]) for item in list_layers(source)]


def _auto_profile(source: Path, layer: str | None) -> QualityProfile:
    """Pick a generic profile from the layer geometry type and say which one."""
    geometry_type = read_info(source, layer=layer).get("geometry_type")
    profile = _generic_profile(geometry_type) or QualityProfile(
        name="geometry-cli", require_crs=False
    )
    target = source.name if layer is None else f"{source.name}:{layer}"
    typer.echo(f"Preset: {profile.name} (geometry type {geometry_type or 'unknown'} in {target})")
    if _skips_road_checks(profile):
        # Unknown lines may be rivers or contours: run geometry checks only.
        typer.echo("Road network checks off; use --preset jalan for roads.")
        profile = replace(profile, preset=None)
    return profile


def _preset_profile(name: str) -> QualityProfile:
    """Resolve a packaged Indonesian preset or a generic preset by name."""
    if name in list_builtin_presets():
        return load_builtin_preset(name)
    try:
        generic = QualityPreset(name)
    except ValueError:
        valid = ", ".join([*list_builtin_presets(), *(item.value for item in QualityPreset)])
        raise ValueError(f"unknown preset '{name}'. Valid presets: {valid}") from None
    return QualityProfile(name=f"{generic.value}-cli", preset=generic, require_crs=False)


def _bind_preset_layer(profile: QualityProfile, preset: str, layer_name: str) -> QualityProfile:
    """Point a single-layer preset's topology rules at the audited layer."""
    names = {rule.layer for rule in profile.topology_rules}
    names |= {rule.reference_layer for rule in profile.topology_rules if rule.reference_layer}
    if len(names) != 1 or layer_name in names:
        return profile
    (old,) = names
    rules = tuple(
        replace(
            rule,
            layer=layer_name,
            reference_layer=layer_name if rule.reference_layer == old else rule.reference_layer,
        )
        for rule in profile.topology_rules
    )
    typer.echo(f"Preset {preset} applied to layer {layer_name}")
    return replace(profile, topology_rules=rules)


_REPORT_HINT = 'HTML report skipped: install the report extra with pip install "geoqc[report]".'


def _default_output(source: Path, layer: str | None, suffix: str) -> Path:
    stem = source.stem if layer is None else f"{source.stem}_{layer}"
    return source.parent / OUTPUT_DIR_NAME / f"{stem}_{suffix}"


def _write_check_outputs(
    result: DatasetAuditResult,
    issues: Path | None,
    report: Path | None,
    *,
    overwrite_issues: bool,
    overwrite_report: bool,
    impact: ImpactSummary | None = None,
    road_checks_skipped: bool = False,
) -> list[str]:
    """Write the issue GeoPackage and report, returning the lines to print."""
    lines = []
    for target in (issues, report):
        if target is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
    if issues is not None:
        write_issue_layers(result, issues, overwrite=overwrite_issues)
        lines.append(f"Issue layers: {issues.resolve()}")
    if report is not None:
        try:
            write_audit_report(
                result,
                report,
                overwrite=overwrite_report,
                impact=impact,
                road_checks_skipped=road_checks_skipped,
            )
        except ImportError:
            lines.append(_REPORT_HINT)
        else:
            lines.append(f"Report: {report.resolve()}")
    return lines


@app.callback()
def main(
    version: bool = typer.Option(
        False,
        "--version",
        is_eager=True,
        help="Show the installed GeoQC version and exit.",
    ),
) -> None:
    """Run the GeoQC command-line interface."""
    if version:
        typer.echo(f"GeoQC {__version__}")
        raise typer.Exit()


@app.command(short_help="Check many files or folders for geometry, CRS and duplicate problems.")
def audit(
    inputs: Annotated[
        list[Path],
        typer.Argument(help="Dataset files or folders to audit."),
    ],
    recursive: Annotated[
        bool,
        typer.Option("--recursive", "-r", help="Discover datasets recursively."),
    ] = False,
    benchmark: Annotated[
        bool,
        typer.Option("--benchmark/--no-benchmark", help="Collect process-local audit metrics."),
    ] = False,
    benchmark_output: Annotated[
        Path,
        typer.Option(help="Benchmark report path; suffix selects the format."),
    ] = Path("geoqc-benchmark.html"),
    benchmark_format: Annotated[
        BenchmarkFormat | None,
        typer.Option(help="Override benchmark output format: html, json, or markdown."),
    ] = None,
    workers: Annotated[
        int | None,
        typer.Option(min=1, help="Maximum worker processes."),
    ] = None,
    chunk_size: Annotated[
        int,
        typer.Option(min=1, help="Maximum features per streaming chunk."),
    ] = 16_384,
    profile_path: Annotated[
        Path | None,
        typer.Option("--profile", help="JSON/YAML profile or a built-in profile name."),
    ] = None,
    layer: Annotated[
        str | None,
        typer.Option(help="Layer name for a single multi-layer dataset."),
    ] = None,
    report: Annotated[
        Path | None,
        typer.Option("--report", help="Write the audit result as HTML."),
    ] = None,
    json_output: Annotated[
        Path | None,
        typer.Option("--json", help="Write the audit result as deterministic JSON."),
    ] = None,
    findings: Annotated[
        Path | None,
        typer.Option("--findings", help="Write findings as a GeoPackage."),
    ] = None,
    overwrite: Annotated[
        bool,
        typer.Option("--overwrite", help="Replace requested output files."),
    ] = False,
) -> None:
    """Audit independent datasets with automatic safe multiprocessing."""
    discovery = BatchProcessor[DatasetAudit](
        audit_dataset_worker, supported_suffixes=AUDIT_SUFFIXES
    )
    try:
        sources = _drop_check_outputs(inputs, discovery.discover(inputs, recursive=recursive))
    except (FileNotFoundError, ValueError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=2) from error
    skipped = _skipped_files(inputs, sources, recursive)

    outputs_requested = any(item is not None for item in (report, json_output, findings))
    if (outputs_requested or layer is not None) and len(sources) != 1:
        typer.echo(
            "Error: report, json, findings, and layer options require one dataset.", err=True
        )
        raise typer.Exit(code=2)
    try:
        profile = load_quality_profile(profile_path) if profile_path is not None else None
    except (FileNotFoundError, OSError, TypeError, ValueError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=2) from error

    if len(sources) == 1 and (outputs_requested or profile is not None or layer is not None):
        try:
            quality_result = run_dataset_audit(sources[0], layer=layer, profile=profile)
            roads_skipped = profile is None and _road_checks_skipped(sources[0], layer)
            for target in (report, json_output):
                if target is not None:
                    write_audit_report(
                        quality_result,
                        target,
                        overwrite=overwrite,
                        road_checks_skipped=roads_skipped,
                    )
            if findings is not None:
                quality_result.write_findings(findings, overwrite=overwrite)
        except (
            DataSourceError,
            FileExistsError,
            FileNotFoundError,
            OSError,
            TypeError,
            ValueError,
        ) as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(code=2) from error
        passed = quality_result.passes(profile.gate if profile is not None else None)
        typer.echo(
            f"PROCESSED {sources[0]}: features={quality_result.feature_count} "
            f"issues={len(quality_result.issues)} score={quality_result.quality_score:.2f}"
        )
        typer.echo(f"QUALITY {_pass_label(roads_skipped) if passed else 'FAIL'}")
        _echo_skipped(skipped)
        if not passed:
            raise typer.Exit(code=1)
        return

    # The worker reads one layer per path, so multi-layer GeoPackages are
    # audited layer by layer here instead of in the process pool.
    layered: dict[Path, list[str]] = {}
    for source in sources:
        try:
            layer_names = _gpkg_layers(source)
        except DataSourceError:
            continue
        if len(layer_names) > 1:
            layered[source] = layer_names
    pool_sources = tuple(source for source in sources if source not in layered)

    scheduler = TaskScheduler()
    worker_count = scheduler.worker_count(len(pool_sources), requested_workers=workers)
    worker = DatasetAuditWorker(
        benchmark_enabled=benchmark,
        chunk_size=chunk_size,
        worker_count=worker_count,
    )
    result = ParallelBatchExecutor(scheduler).run(
        pool_sources,
        worker,
        requested_workers=workers,
        progress=ParallelConsoleProgress(),
    )
    quality_failed = False
    for item in result.items:
        if item.value is None:
            typer.echo(f"FAILED {item.source}: {item.error}")
            continue
        passed = _echo_audit_item(
            item.source,
            item.value.decision.engine,
            item.value.result,
            _road_checks_skipped(Path(item.source), None),
        )
        quality_failed = quality_failed or not passed
    layer_total = layer_failed = 0
    for source, layer_names in layered.items():
        for name in layer_names:
            layer_total += 1
            label = f"{source} layer={name}"
            try:
                layer_result = run_dataset_audit(source, layer=name)
            except (DataSourceError, OSError, TypeError, ValueError) as error:
                typer.echo(f"FAILED {label}: {type(error).__name__}: {error}")
                layer_failed += 1
                continue
            passed = _echo_audit_item(
                label,
                layer_result.metadata.engine,
                layer_result,
                _road_checks_skipped(source, name),
            )
            quality_failed = quality_failed or not passed
    typer.echo(
        f"Audit complete: total={result.total + layer_total} "
        f"succeeded={result.succeeded + layer_total - layer_failed} "
        f"failed={result.failed + layer_failed}"
    )
    if benchmark:
        benchmark_report = BenchmarkReport(
            tuple(
                item.value.benchmark
                for item in result.items
                if item.value is not None and item.value.benchmark is not None
            )
        )
        try:
            write_benchmark_report(benchmark_report, benchmark_output, benchmark_format)
        except (OSError, ValueError) as error:
            typer.echo(f"Error writing benchmark report: {error}", err=True)
            raise typer.Exit(code=2) from error
        typer.echo(f"Benchmark report: {benchmark_output}")
    _echo_skipped(skipped)
    if not result.is_successful or layer_failed or quality_failed:
        raise typer.Exit(code=1)


@app.command("presets", short_help="List the built-in presets for check --preset.")
def list_presets() -> None:
    """List the built-in presets for `geoqc check --preset`."""
    general = {
        QualityPreset.PARCEL.value: "Land parcels: polygon validity, overlaps and gaps.",
        QualityPreset.ROAD.value: "Road lines: line types and network connectivity problems.",
        QualityPreset.ADMIN_BOUNDARY.value: "Admin boundaries: polygon validity, overlaps, gaps.",
        QualityPreset.POINT_SURVEY.value: "Survey points: point validity and duplicates.",
    }
    automatic = {
        "generic-polygon": "Polygon layers, parcel rules without CRS requirement.",
        "generic-line": "Line layers, road rules without CRS requirement.",
        "generic-point": "Point layers, survey rules without CRS requirement.",
    }
    groups = (
        ("Indonesian presets", list_builtin_presets()),
        ("General presets", general),
        ("Automatic (used when no preset is given)", automatic),
    )
    width = max(len(name) for _, group in groups for name in group)
    for index, (heading, group) in enumerate(groups):
        if index:
            typer.echo("")
        typer.echo(f"{heading}:")
        for name, description in group.items():
            typer.echo(f"  {name.ljust(width)}  {description}")


@app.command(
    "check",
    short_help="Check one dataset for errors and write an issue layer you can open in QGIS.",
)
def check_dataset(
    source: Annotated[Path, typer.Argument(help="Input vector dataset.")],
    profile_path: Annotated[
        Path | None,
        typer.Option("--profile", help="JSON or YAML quality profile."),
    ] = None,
    preset: Annotated[
        str | None,
        typer.Option(help="Built-in preset when no profile is supplied. See `geoqc presets`."),
    ] = None,
    layer: Annotated[
        str | None,
        typer.Option(help="Layer name for a multi-layer GeoPackage."),
    ] = None,
    issues: Annotated[
        Path | None,
        typer.Option(help="Optional output GeoPackage containing issue layers."),
    ] = None,
    report: Annotated[
        Path | None,
        typer.Option(help="Optional .json or .html quality report."),
    ] = None,
    minimum_score: Annotated[
        float | None,
        typer.Option(min=0, max=100, help="Override the profile quality threshold."),
    ] = None,
    fail_on: Annotated[
        Severity | None,
        typer.Option(help="Override failure severity: info, warning, error, critical."),
    ] = None,
    overwrite: Annotated[
        bool,
        typer.Option("--overwrite", help="Replace an existing issue GeoPackage."),
    ] = False,
    no_output: Annotated[
        bool,
        typer.Option(
            "--no-output",
            help="Skip the default report and issue GeoPackage written next to the input.",
        ),
    ] = False,
) -> None:
    """Run the unified, profile-driven dataset quality workflow."""
    warnings.warn(
        "geoqc check is deprecated; use geoqc audit DATASET --profile PROFILE.",
        DeprecationWarning,
        stacklevel=2,
    )
    try:
        if source.is_file() and source.suffix.casefold() not in _SUPPORTED_SUFFIXES:
            raise ValueError(f"unsupported dataset format: {source.suffix}")
        profile: QualityProfile | None = None
        if profile_path is not None:
            profile = load_quality_profile(profile_path)
        elif preset is not None:
            profile = _preset_profile(preset)
        layers = _gpkg_layers(source) if layer is None else []
        if preset is not None and profile is not None and len(layers) <= 1:
            target = layer or (layers[0] if layers else source.stem)
            profile = _bind_preset_layer(profile, preset, target)
        if profile is None and len(layers) <= 1:
            profile = _auto_profile(source, layer)
    except (DataSourceError, FileNotFoundError, OSError, TypeError, ValueError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=2) from error

    # Generic profiles use the default gate, so a per-layer pick does not change it.
    gate = profile.gate if profile is not None else QualityGatePolicy()
    policy = QualityGatePolicy(
        minimum_score=(minimum_score if minimum_score is not None else gate.minimum_score),
        fail_on=fail_on or gate.fail_on,
        allow_unknown_crs=gate.allow_unknown_crs,
    )
    if len(layers) > 1:
        if issues is not None or report is not None:
            typer.echo(
                "Error: --issues and --report need --layer for a multi-layer GeoPackage.",
                err=True,
            )
            raise typer.Exit(code=2)
        worst = 0
        for name in layers:
            try:
                layer_profile = profile or _auto_profile(source, name)
                layer_result = run_dataset_audit(source, layer=name, profile=layer_profile)
                layer_impact = load_impact(layer_result, source, name)
                written = (
                    []
                    if no_output
                    else _write_check_outputs(
                        layer_result,
                        _default_output(source, name, "issues.gpkg"),
                        _default_output(source, name, "report.html"),
                        overwrite_issues=True,
                        overwrite_report=True,
                        impact=layer_impact,
                        road_checks_skipped=_skips_road_checks(layer_profile),
                    )
                )
            except (DataSourceError, OSError, TypeError, ValueError) as error:
                typer.echo(f"QC error: dataset={source.name} layer={name} error={error}")
                worst = 2
                continue
            layer_passed = layer_result.passes(policy)
            _echo_unmatched_rules(layer_profile, name)
            typer.echo(f"Layer: {name}")
            _echo_verdict(layer_result, layer_passed, _skips_road_checks(layer_profile))
            for line in layer_impact.cli_lines():
                typer.echo(line)
            for line in written:
                typer.echo(line)
            if not layer_passed:
                worst = max(worst, 1)
        if worst:
            raise typer.Exit(code=worst)
        return

    # Default outputs are regenerated on every run; explicit paths keep --overwrite rules.
    issues_path = issues or (None if no_output else _default_output(source, layer, "issues.gpkg"))
    report_path = report or (None if no_output else _default_output(source, layer, "report.html"))
    try:
        result = run_dataset_audit(source, layer=layer, profile=profile)
        impact = load_impact(result, source, layer)
        written = _write_check_outputs(
            result,
            issues_path,
            report_path,
            overwrite_issues=overwrite or issues is None,
            overwrite_report=report is None,
            impact=impact,
            road_checks_skipped=_skips_road_checks(profile),
        )
    except (FileExistsError, FileNotFoundError, OSError, TypeError, ValueError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=2) from error

    _echo_verdict(result, result.passes(policy), _skips_road_checks(profile))
    for line in impact.cli_lines():
        typer.echo(line)
    _echo_missing_crs(result)
    _echo_unmatched_rules(profile, result.dataset_name)
    for line in written:
        typer.echo(line)
    if not result.passes(policy):
        raise typer.Exit(code=1)


@app.command(
    "repair-roads",
    short_help="Close small gaps and node intersections in a road layer, saved as a new file.",
)
def repair_roads(
    source: Annotated[Path, typer.Argument(help="Input road vector dataset.")],
    output: Annotated[Path, typer.Argument(help="New output GeoPackage path.")],
    layer: Annotated[
        str | None,
        typer.Option(help="Input layer name; required for multi-layer GeoPackages."),
    ] = None,
    output_layer: Annotated[
        str,
        typer.Option(help="Layer name to create in the output GeoPackage."),
    ] = "repaired_roads",
    snap_tolerance: Annotated[
        float,
        typer.Option(min=0, help="Maximum endpoint snap distance in CRS units."),
    ] = 0.0,
    minimum_segment_length: Annotated[
        float,
        typer.Option(min=1e-15, help="Discard noded segments shorter than this value."),
    ] = 1e-9,
    report: Annotated[
        Path | None,
        typer.Option(help="Optional JSON summary path."),
    ] = None,
    overwrite: Annotated[
        bool,
        typer.Option("--overwrite", help="Replace an existing output GeoPackage."),
    ] = False,
    allow_geographic: Annotated[
        bool,
        typer.Option(
            "--allow-geographic",
            help="Allow a nonzero snap tolerance in geographic CRS degrees.",
        ),
    ] = False,
    max_features: Annotated[
        int,
        typer.Option(min=1, help="In-memory safety limit for input features."),
    ] = 500_000,
) -> None:
    """Snap endpoint gaps and fully node a road network without changing the source."""
    try:
        config = RoadNetworkRepairConfig(
            snap_tolerance=snap_tolerance,
            minimum_segment_length=minimum_segment_length,
        )
        result = RoadDatasetRepairer().repair(
            source,
            output,
            config,
            layer=layer,
            output_layer=output_layer,
            overwrite=overwrite,
            allow_geographic=allow_geographic,
            max_features=max_features,
        )
        if report is not None:
            _write_json_report(report, result.to_dict(), protected={source, output})
    except (FileNotFoundError, OSError, TypeError, ValueError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=2) from error

    typer.echo(
        f"Repair complete: input={result.input_feature_count} "
        f"parts={result.input_part_count} snapped={result.snapped_endpoint_count} "
        f"segments={result.output_segment_count}"
    )
    typer.echo(f"Output: {result.output} layer={result.output_layer}")
    if report is not None:
        typer.echo(f"Report: {report.resolve()}")


# Shape-preserving fixes only; overlaps and gaps change shared boundaries.
_SAFE_FIX_CONFIG = RepairConfig(resolve_overlaps=False, fill_gaps=False)
# Preview-only pass: detects every overlap and enclosed gap without applying it.
_REVIEW_CONFIG = RepairConfig(gap_area_threshold=float("inf"))
_REVIEW_ISSUES = (RepairIssueType.OVERLAP, RepairIssueType.GAP)
_FIX_LOG_LAYER = "geoqc_fix_log"


_ISSUE_TO_OPERATION_KIND: dict[RepairIssueType, RepairOperationKind] = {
    RepairIssueType.DUPLICATE_VERTEX: RepairOperationKind.DUPLICATE_VERTEX_REMOVAL,
    RepairIssueType.INVALID_RING: RepairOperationKind.RING_REPAIR,
    RepairIssueType.SELF_INTERSECTION: RepairOperationKind.SELF_INTERSECTION_REPAIR,
    RepairIssueType.SLIVER_POLYGON: RepairOperationKind.SLIVER_REMOVAL,
    RepairIssueType.OVERLAP: RepairOperationKind.OVERLAP_REMOVAL,
    RepairIssueType.GAP: RepairOperationKind.GAP_FILLING,
}


def _parse_approved_ids(raw: list[str] | None) -> frozenset[str]:
    if not raw:
        return frozenset()
    items = (part.strip() for entry in raw for part in entry.split(","))
    return frozenset(item for item in items if item)


def _fix_layer(
    source: Path,
    layer: str | None,
    layer_name: str,
    policy: RepairApprovalPolicy | None = None,
) -> tuple[gpd.GeoDataFrame, int, int, list[dict[str, object]], list[RepairOperationRecord]]:
    """Fix one layer; return frame, fixed count, review count, log rows, and operation records."""
    approval_policy = policy or RepairApprovalPolicy()
    frame = gpd.read_file(source, layer=layer)
    positions = [
        index
        for index, geometry in enumerate(frame.geometry)
        if geometry is not None and not geometry.is_empty
    ]
    # Lines are never rewritten: a bad line is flagged and left as it is.
    line_types = {"LineString", "MultiLineString"}
    line_positions = [i for i in positions if frame.geometry.iloc[i].geom_type in line_types]
    line_set = set(line_positions)
    poly_positions = [i for i in positions if i not in line_set]
    geometries = [frame.geometry.iloc[index] for index in poly_positions]
    safe = repair_geometries(geometries, _SAFE_FIX_CONFIG)
    safe_geometries = [shapely.from_wkt(wkt) for wkt in safe.after_wkt]
    preview = repair_geometries(safe_geometries, _REVIEW_CONFIG)

    reasons: list[set[str]] = [set() for _ in geometries]
    actions: list[list[str]] = [[] for _ in geometries]
    operations: list[RepairOperationRecord] = []
    for item in safe.report.results:
        feature_idx = poly_positions[item.feature_index]
        if item.result.status is RepairStatus.FAILED:
            reasons[item.feature_index].add("repair_failed")
        for action in item.result.actions:
            actions[item.feature_index].append(str(action.issue_type.value))
            kind = _ISSUE_TO_OPERATION_KIND[action.issue_type]
            risk = risk_for_operation(kind)
            op_id = f"{layer_name}:{feature_idx}:{kind.value}"
            status = approval_policy.status_for(op_id, risk)
            if status is RepairApprovalStatus.REFUSED:
                status = RepairApprovalStatus.AUTO_APPROVED
            operations.append(
                RepairOperationRecord(
                    operation_id=op_id,
                    operation_kind=kind,
                    feature_index=feature_idx,
                    risk=risk,
                    approval_status=status,
                    applied=True,
                    detail=action.detail,
                )
            )
    for item in preview.report.results:
        feature_idx = poly_positions[item.feature_index]
        for action in item.result.actions:
            if action.issue_type in _REVIEW_ISSUES:
                kind = _ISSUE_TO_OPERATION_KIND[action.issue_type]
                risk = risk_for_operation(kind)
                op_id = f"{layer_name}:{feature_idx}:{kind.value}"
                status = approval_policy.status_for(op_id, risk)
                applied = status is not RepairApprovalStatus.REFUSED
                if not applied:
                    reasons[item.feature_index].add(str(action.issue_type.value))
                else:
                    safe_geometries[item.feature_index] = shapely.from_wkt(
                        preview.after_wkt[item.feature_index]
                    )
                    actions[item.feature_index].append(str(action.issue_type.value))
                operations.append(
                    RepairOperationRecord(
                        operation_id=op_id,
                        operation_kind=kind,
                        feature_index=feature_idx,
                        risk=risk,
                        approval_status=status,
                        applied=applied,
                        detail=action.detail,
                    )
                )

    output_geometries = list(frame.geometry)
    review_column: list[str | None] = [None] * len(frame)
    log: list[dict[str, object]] = []
    for offset, index in enumerate(poly_positions):
        before = geometries[offset]
        after = safe_geometries[offset]
        output_geometries[index] = after
        if reasons[offset]:
            review_column[index] = ",".join(sorted(reasons[offset]))
        if not reasons[offset] and not actions[offset]:
            continue
        area_before = float(before.area)
        area_after = float(after.area)
        was_invalid = not before.is_valid
        comparable = area_before > 0 and not was_invalid
        change = (area_after - area_before) / area_before * 100 if comparable else None
        note = None
        if was_invalid:
            note = "before invalid, area not comparable"
        elif not comparable:
            note = "before area is zero, area not comparable"
        log.append(
            {
                "layer": layer_name,
                "feature_index": index,
                "actions": ",".join(actions[offset]),
                "area_before": area_before,
                "area_after": area_after,
                "area_change_pct": change,
                "area_note": note,
                "max_shift": float(shapely.hausdorff_distance(before, after)),
                "review_reason": review_column[index],
            }
        )
    for index in line_positions:
        line = frame.geometry.iloc[index]
        if line.is_valid and line.is_simple:
            continue
        review_column[index] = RepairIssueType.SELF_INTERSECTION.value
        op_id = f"{layer_name}:{index}:{RepairOperationKind.SELF_INTERSECTION_REPAIR.value}"
        operations.append(
            RepairOperationRecord(
                operation_id=op_id,
                operation_kind=RepairOperationKind.SELF_INTERSECTION_REPAIR,
                feature_index=index,
                risk=risk_for_operation(RepairOperationKind.SELF_INTERSECTION_REPAIR),
                approval_status=RepairApprovalStatus.REFUSED,
                applied=False,
                detail="Line self-intersection flagged for manual review.",
            )
        )
        log.append(
            {
                "layer": layer_name,
                "feature_index": index,
                "actions": "",
                "area_before": None,
                "area_after": None,
                "area_change_pct": None,
                "area_note": None,
                "max_shift": 0.0,
                "review_reason": review_column[index],
            }
        )
    fixed = frame.set_geometry(gpd.GeoSeries(output_geometries, index=frame.index, crs=frame.crs))
    fixed["geoqc_review"] = review_column
    needs_review = sum(1 for value in review_column if value)
    repaired_count = sum(
        1
        for offset, index in enumerate(poly_positions)
        if not geometries[offset].equals_exact(safe_geometries[offset], 0.0)
    )
    return fixed, repaired_count, needs_review, log, operations


@app.command(
    "fix",
    short_help="Repair safe geometry errors into a new file; overlaps and gaps are only flagged.",
)
def fix(
    source: Annotated[Path, typer.Argument(help="Input vector dataset; never modified.")],
    output: Annotated[Path, typer.Argument(help="New output GeoPackage path.")],
    layer: Annotated[
        str | None,
        typer.Option(help="Input layer name; omit to fix every layer of a multi-layer input."),
    ] = None,
    overwrite: Annotated[
        bool,
        typer.Option("--overwrite", help="Replace an existing output GeoPackage."),
    ] = False,
    approve: Annotated[
        list[str] | None,
        typer.Option(
            "--approve",
            help="Explicitly approve operation IDs (required for HIGH_RISK operations).",
        ),
    ] = None,
    approve_all_review: Annotated[
        bool,
        typer.Option(
            "--approve-all-review",
            help="Approve all REVIEW_REQUIRED operations (never unlocks HIGH_RISK).",
        ),
    ] = False,
) -> None:
    """Apply safe geometry fixes and flag overlaps, gaps and bad lines for review."""
    lines: list[str] = []
    manifest_path: Path | None = None
    try:
        if output.suffix.lower() != ".gpkg":
            raise ValueError("Output must be a .gpkg file.")
        assert_non_destructive_paths(source, output)
        if output.exists() and not overwrite:
            raise FileExistsError(f"Output exists: {output}. Pass --overwrite to replace it.")
        if not source.exists():
            raise FileNotFoundError(f"Input not found: {source}")
        approved_ids = _parse_approved_ids(approve)
        policy = RepairApprovalPolicy(
            approved_ids=approved_ids,
            approve_all_review=approve_all_review,
        )
        names: list[str | None] = [layer]
        if layer is None:
            spatial = [str(row[0]) for row in list_layers(source) if row[1] is not None]
            if len(spatial) > 1:
                names = list(spatial)
        multi = layer is None and len(names) > 1

        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_name(f".{output.stem}.{uuid4().hex}.gpkg")
        log: list[dict[str, object]] = []
        all_operations: list[RepairOperationRecord] = []
        try:
            for name in names:
                out_name = name or layer or source.stem
                fixed, repaired, needs_review, rows, ops = _fix_layer(
                    source, name, out_name, policy=policy
                )
                fixed.to_file(temporary, layer=out_name, driver="GPKG", mode="a")
                log.extend(rows)
                all_operations.extend(ops)
                prefix = f"layer={out_name} " if multi else ""
                lines.append(f"{prefix}Fixed {repaired}, needs review {needs_review}")
            columns = [
                "layer",
                "feature_index",
                "actions",
                "area_before",
                "area_after",
                "area_change_pct",
                "area_note",
                "max_shift",
                "review_reason",
            ]
            write_dataframe(
                pd.DataFrame(log, columns=columns),
                temporary,
                layer=_FIX_LOG_LAYER,
                driver="GPKG",
                append=True,
            )
            temporary.replace(output)
        finally:
            if temporary.exists():
                temporary.unlink()

        _, manifest = verify_repaired_dataset(
            source,
            output,
            layer=layer,
            geoqc_version=__version__,
            parameters={
                "layer": layer,
                "approve": sorted(approved_ids),
                "approve_all_review": approve_all_review,
            },
            operations=all_operations,
        )
        manifest_path = write_repair_manifest(manifest, output)
    except (
        DataSourceError,
        FileExistsError,
        FileNotFoundError,
        OSError,
        TypeError,
        ValueError,
    ) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(code=2) from error

    for line in lines:
        typer.echo(line)
    typer.echo(f"Output: {output.resolve()}")
    if manifest_path is not None:
        typer.echo(f"Manifest: {manifest_path.resolve()}")


def _write_json_report(path: Path, payload: dict[str, object], *, protected: set[Path]) -> None:
    destination = path.resolve()
    if destination in {item.resolve() for item in protected}:
        raise ValueError("Report path must differ from input and output dataset paths.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        temporary.replace(destination)
    finally:
        if temporary.exists():
            temporary.unlink()


def run() -> None:
    """Execute the Typer application from the console-script entry point."""
    app()
