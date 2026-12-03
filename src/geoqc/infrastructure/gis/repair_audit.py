"""Infrastructure helpers for non-destructive repair verification and manifests."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import geopandas as gpd  # type: ignore[import-untyped]
import pyogrio  # type: ignore[import-untyped]
import shapely
from shapely.geometry.base import BaseGeometry

from geoqc.application.services.repair_executor import RepairExecutor
from geoqc.domain.models.topology import DatasetIssue
from geoqc.domain.models.topology_repair import (
    DatasetFingerprint,
    RepairOperationRecord,
    RepairRunManifest,
    RepairVerificationResult,
)
from geoqc.domain.rules.builtin import build_builtin_rule_registry
from geoqc.infrastructure.gis.dataset_audit import audit_dataset


def assert_non_destructive_paths(source: Path, output: Path) -> None:
    """Fail if ``output`` targets the same file as ``source``."""
    if output.resolve() == source.resolve():
        raise ValueError("Output path must differ from the input path.")


def file_sha256(path: Path) -> str:
    """Compute the SHA-256 hex digest of a file on disk."""
    digest = sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical_geometry(geometry: BaseGeometry) -> BaseGeometry:
    """Unwrap single-part Multi* wrappers (e.g. GPKG promotion) and normalize."""
    if geometry.geom_type in {"MultiPoint", "MultiLineString", "MultiPolygon"}:
        parts = shapely.get_parts(geometry)
        if len(parts) == 1:
            geometry = parts[0]
    try:
        return shapely.normalize(geometry)
    except shapely.errors.ShapelyError:
        return geometry


def geometry_hashes(geometries: Sequence[BaseGeometry]) -> tuple[str, ...]:
    """Return a deterministic SHA-256 hash per geometry using canonical WKB."""
    hashes: list[str] = []
    for geometry in geometries:
        wkb = shapely.to_wkb(_canonical_geometry(geometry), hex=False)
        hashes.append(sha256(wkb).hexdigest())
    return tuple(hashes)


def _spatial_layers(path: Path, layer: str | None) -> list[str | None]:
    if layer is not None:
        return [layer]
    layers = [str(row[0]) for row in pyogrio.list_layers(path) if row[1] is not None]
    return list(layers) if len(layers) > 1 else [layers[0] if layers else None]


def verify_repaired_dataset(
    source: Path,
    output: Path,
    *,
    layer: str | None = None,
    geoqc_version: str,
    parameters: Mapping[str, object],
    operations: Sequence[RepairOperationRecord],
) -> tuple[RepairVerificationResult, RepairRunManifest]:
    """Re-run canonical audit rules on ``source`` and ``output`` and build a manifest."""
    assert_non_destructive_paths(source, output)
    layers = _spatial_layers(source, layer)

    before_issues: list[DatasetIssue] = []
    after_issues: list[DatasetIssue] = []
    before_hashes: list[str] = []
    after_hashes: list[str] = []
    total_input_features = 0

    for current_layer in layers:
        before_frame = gpd.read_file(source, layer=current_layer)
        out_layer = current_layer or source.stem
        after_frame = gpd.read_file(output, layer=out_layer)

        total_input_features += len(before_frame)
        before_hashes.extend(geometry_hashes(tuple(before_frame.geometry)))
        after_hashes.extend(geometry_hashes(tuple(after_frame.geometry)))

        before_issues.extend(audit_dataset(source, layer=current_layer).issues)
        after_issues.extend(audit_dataset(output, layer=out_layer).issues)

    verification = RepairExecutor.verify(
        before_issues=before_issues,
        after_issues=after_issues,
        before_geometry_hashes=before_hashes,
        after_geometry_hashes=after_hashes,
    )

    registry = build_builtin_rule_registry()
    executed_rules = sorted(
        {
            (issue.rule_id or issue.code, issue.rule_version)
            for issue in (*before_issues, *after_issues)
        }
        | {(rule.id, registry.metadata(rule.id).version) for rule in registry}
    )

    fingerprint = DatasetFingerprint(
        sha256=file_sha256(source),
        feature_count=total_input_features,
    )
    manifest = RepairExecutor.build_manifest(
        geoqc_version=geoqc_version,
        input_fingerprint=fingerprint,
        rules=executed_rules,
        parameters=parameters,
        operations=operations,
        verification=verification,
    )
    return verification, manifest


def manifest_path_for(output_dataset: Path) -> Path:
    """Return the deterministic manifest path next to ``output_dataset``."""
    return output_dataset.with_name(f"{output_dataset.stem}_manifest.json")


def write_repair_manifest(manifest: RepairRunManifest, output_dataset: Path) -> Path:
    """Atomically write ``manifest`` as deterministic JSON beside ``output_dataset``."""
    destination = manifest_path_for(output_dataset)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(json.dumps(manifest.to_dict(), indent=2) + "\n", encoding="utf-8")
        temporary.replace(destination)
    finally:
        if temporary.exists():
            temporary.unlink()
    return destination
