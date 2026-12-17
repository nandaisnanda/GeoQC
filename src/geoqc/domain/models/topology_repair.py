"""Framework-independent models for intelligent topology repair.

Geometries are carried as WKT strings so the domain and application layers stay
free of any GIS library; only the infrastructure adapter touches Shapely. The
before/after WKT pair on every result is the audit trail that makes a repair
reversible and reportable.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from hashlib import sha256
from types import MappingProxyType

from geoqc.domain.models.topology import RepairRisk


class RepairMode(StrEnum):
    """Whether a repair is computed only, or committed to the working set."""

    PREVIEW = "preview"
    APPLY = "apply"


class RepairIssueType(StrEnum):
    """Stable categories of topology problems that can be repaired."""

    SELF_INTERSECTION = "self_intersection"
    DUPLICATE_VERTEX = "duplicate_vertex"
    INVALID_RING = "invalid_ring"
    SLIVER_POLYGON = "sliver_polygon"
    OVERLAP = "overlap"
    GAP = "gap"


class RepairOperationKind(StrEnum):
    """Every classified repair operation supported by GeoQC."""

    DUPLICATE_VERTEX_REMOVAL = "duplicate_vertex_removal"
    ENDPOINT_SNAPPING = "endpoint_snapping"
    RING_REPAIR = "ring_repair"
    SELF_INTERSECTION_REPAIR = "self_intersection_repair"
    LINE_SPLITTING = "line_splitting"
    GAP_FILLING = "gap_filling"
    OVERLAP_REMOVAL = "overlap_removal"
    SLIVER_REMOVAL = "sliver_removal"
    CRS_REASSIGNMENT = "crs_reassignment"
    FEATURE_DELETION = "feature_deletion"


REPAIR_OPERATION_RISK: Mapping[RepairOperationKind, RepairRisk] = MappingProxyType(
    {
        RepairOperationKind.DUPLICATE_VERTEX_REMOVAL: RepairRisk.SAFE,
        RepairOperationKind.ENDPOINT_SNAPPING: RepairRisk.REVIEW_REQUIRED,
        RepairOperationKind.RING_REPAIR: RepairRisk.REVIEW_REQUIRED,
        RepairOperationKind.SELF_INTERSECTION_REPAIR: RepairRisk.REVIEW_REQUIRED,
        RepairOperationKind.LINE_SPLITTING: RepairRisk.REVIEW_REQUIRED,
        RepairOperationKind.GAP_FILLING: RepairRisk.HIGH_RISK,
        RepairOperationKind.OVERLAP_REMOVAL: RepairRisk.HIGH_RISK,
        RepairOperationKind.SLIVER_REMOVAL: RepairRisk.HIGH_RISK,
        RepairOperationKind.CRS_REASSIGNMENT: RepairRisk.HIGH_RISK,
        RepairOperationKind.FEATURE_DELETION: RepairRisk.HIGH_RISK,
    }
)

REPAIR_ISSUE_RISK: Mapping[RepairIssueType, RepairRisk] = MappingProxyType(
    {
        RepairIssueType.DUPLICATE_VERTEX: RepairRisk.SAFE,
        RepairIssueType.INVALID_RING: RepairRisk.REVIEW_REQUIRED,
        RepairIssueType.SELF_INTERSECTION: RepairRisk.REVIEW_REQUIRED,
        RepairIssueType.SLIVER_POLYGON: RepairRisk.HIGH_RISK,
        RepairIssueType.OVERLAP: RepairRisk.HIGH_RISK,
        RepairIssueType.GAP: RepairRisk.HIGH_RISK,
    }
)


def risk_for_operation(kind: RepairOperationKind) -> RepairRisk:
    """Return the declared ``RepairRisk`` for a repair operation kind."""
    return REPAIR_OPERATION_RISK[kind]


class RepairApprovalStatus(StrEnum):
    """Approval decision recorded for one repair operation."""

    AUTO_APPROVED = "auto_approved"
    APPROVED = "approved"
    REFUSED = "refused"


@dataclass(frozen=True, slots=True)
class RepairApprovalPolicy:
    """Controls which non-SAFE repair operations are permitted to execute."""

    approved_ids: frozenset[str] = field(default_factory=frozenset)
    approve_all_review: bool = False

    def status_for(self, operation_id: str, risk: RepairRisk) -> RepairApprovalStatus:
        """Return whether ``operation_id`` with ``risk`` is auto-approved, approved, or refused."""
        if risk is RepairRisk.SAFE:
            return RepairApprovalStatus.AUTO_APPROVED
        if risk in {RepairRisk.REVIEW_REQUIRED, RepairRisk.REVIEW}:
            if self.approve_all_review or operation_id in self.approved_ids:
                return RepairApprovalStatus.APPROVED
            return RepairApprovalStatus.REFUSED
        if risk in {RepairRisk.HIGH_RISK, RepairRisk.DANGEROUS}:
            if operation_id in self.approved_ids:
                return RepairApprovalStatus.APPROVED
            return RepairApprovalStatus.REFUSED
        return RepairApprovalStatus.REFUSED

    def is_approved(self, operation_id: str, risk: RepairRisk) -> bool:
        """Return ``True`` when the operation may execute under this policy."""
        return self.status_for(operation_id, risk) is not RepairApprovalStatus.REFUSED


class RepairStatus(StrEnum):
    """Outcome of a single geometry (or feature) repair attempt."""

    REPAIRED = "repaired"
    UNCHANGED = "unchanged"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class RepairConfig:
    """Tunable, unit-aware thresholds controlling repair aggressiveness.

    All area thresholds are expressed in the geometry's own coordinate units
    squared; callers working in degrees must scale accordingly. Defaults are
    intentionally small so only degenerate artifacts are removed.
    """

    remove_duplicate_vertices: bool = True
    duplicate_vertex_tolerance: float = 0.0
    fix_invalid: bool = True
    remove_slivers: bool = True
    sliver_area_threshold: float = 1e-9
    sliver_thinness_threshold: float = 1e-3
    resolve_overlaps: bool = True
    fill_gaps: bool = True
    gap_area_threshold: float = 1e-6
    max_shape_shift: float | None = None
    max_relative_area_change: float | None = None

    def __post_init__(self) -> None:
        for name in (
            "sliver_area_threshold",
            "sliver_thinness_threshold",
            "gap_area_threshold",
            "duplicate_vertex_tolerance",
        ):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be non-negative")
        for name in ("max_shape_shift", "max_relative_area_change"):
            value = getattr(self, name)
            if value is not None and value < 0:
                raise ValueError(f"{name} must be non-negative when provided")


@dataclass(frozen=True, slots=True)
class RepairAction:
    """One repair step applied to a geometry, for the audit trail."""

    issue_type: RepairIssueType
    strategy: str
    detail: str
    risk: RepairRisk | None = None

    def __post_init__(self) -> None:
        if self.risk is None:
            object.__setattr__(self, "risk", REPAIR_ISSUE_RISK[self.issue_type])


@dataclass(frozen=True, slots=True)
class RepairMetrics:
    """Quantified difference between the original and repaired geometry."""

    area_before: float
    area_after: float
    vertex_count_before: int
    vertex_count_after: int
    shape_shift: float

    @property
    def area_delta(self) -> float:
        """Signed change in area (negative means area was removed)."""
        return self.area_after - self.area_before

    @property
    def vertex_delta(self) -> int:
        """Signed change in vertex count."""
        return self.vertex_count_after - self.vertex_count_before


@dataclass(frozen=True, slots=True)
class GeometryRepairResult:
    """Complete, reversible outcome for repairing one geometry."""

    geometry_type: str
    status: RepairStatus
    before_wkt: str
    after_wkt: str
    actions: tuple[RepairAction, ...]
    metrics: RepairMetrics
    failure_reason: str | None = None

    @property
    def is_changed(self) -> bool:
        """Return whether the repaired geometry differs from the original."""
        return self.status is RepairStatus.REPAIRED and self.before_wkt != self.after_wkt

    def has_action(self, issue_type: RepairIssueType) -> bool:
        """Return whether a particular repair category was applied."""
        return any(action.issue_type is issue_type for action in self.actions)


@dataclass(frozen=True, slots=True)
class FeatureRepairResult:
    """One geometry's repair result, tagged with its position in a dataset."""

    feature_index: int
    result: GeometryRepairResult


@dataclass(frozen=True, slots=True)
class RepairReport:
    """Aggregate, serializable summary over a set of geometry repairs."""

    results: tuple[FeatureRepairResult, ...]

    @property
    def total(self) -> int:
        """Number of geometries considered."""
        return len(self.results)

    @property
    def repaired_count(self) -> int:
        """Number of geometries that were changed by repair."""
        return sum(1 for item in self.results if item.result.is_changed)

    @property
    def unchanged_count(self) -> int:
        """Number of geometries that needed no repair."""
        return sum(1 for item in self.results if item.result.status is RepairStatus.UNCHANGED)

    @property
    def failed_count(self) -> int:
        """Number of geometries that could not be repaired safely."""
        return sum(1 for item in self.results if item.result.status is RepairStatus.FAILED)

    @property
    def action_counts(self) -> dict[str, int]:
        """Count of applied repair actions grouped by issue type."""
        counts: dict[str, int] = {}
        for item in self.results:
            for action in item.result.actions:
                key = str(action.issue_type.value)
                counts[key] = counts.get(key, 0) + 1
        return dict(sorted(counts.items()))

    @property
    def total_area_delta(self) -> float:
        """Sum of signed area changes across all repairs."""
        return sum(item.result.metrics.area_delta for item in self.results)

    @property
    def max_shape_shift(self) -> float:
        """Largest single-geometry shape displacement (Hausdorff distance)."""
        return max((item.result.metrics.shape_shift for item in self.results), default=0.0)

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serializable summary of the report."""
        return {
            "total": self.total,
            "repaired": self.repaired_count,
            "unchanged": self.unchanged_count,
            "failed": self.failed_count,
            "action_counts": self.action_counts,
            "total_area_delta": self.total_area_delta,
            "max_shape_shift": self.max_shape_shift,
            "features": [
                {
                    "feature_index": item.feature_index,
                    "status": str(item.result.status.value),
                    "geometry_type": item.result.geometry_type,
                    "actions": [
                        {
                            "issue_type": str(action.issue_type.value),
                            "strategy": action.strategy,
                            "detail": action.detail,
                        }
                        for action in item.result.actions
                    ],
                    "area_before": item.result.metrics.area_before,
                    "area_after": item.result.metrics.area_after,
                    "vertex_delta": item.result.metrics.vertex_delta,
                    "shape_shift": item.result.metrics.shape_shift,
                    "before_wkt": item.result.before_wkt,
                    "after_wkt": item.result.after_wkt,
                    "failure_reason": item.result.failure_reason,
                }
                for item in self.results
            ],
        }


@dataclass(frozen=True, slots=True)
class CoverageRepairResult:
    """Result of repairing a set of geometries as one topological coverage."""

    before_wkt: tuple[str, ...]
    after_wkt: tuple[str, ...]
    report: RepairReport


@dataclass(frozen=True, slots=True)
class DatasetFingerprint:
    """Content identity of an input dataset (file SHA-256 + feature count)."""

    sha256: str
    feature_count: int

    def __post_init__(self) -> None:
        if not self.sha256.strip():
            raise ValueError("DatasetFingerprint sha256 must not be empty")
        if self.feature_count < 0:
            raise ValueError("DatasetFingerprint feature_count must be non-negative")

    def to_dict(self) -> dict[str, object]:
        return {"sha256": self.sha256, "feature_count": self.feature_count}


@dataclass(frozen=True, slots=True)
class RepairOperationRecord:
    """Auditable record of one proposed or executed repair operation."""

    operation_id: str
    operation_kind: RepairOperationKind
    feature_index: int | None
    risk: RepairRisk
    approval_status: RepairApprovalStatus
    applied: bool
    detail: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "operation_id": self.operation_id,
            "operation_kind": self.operation_kind.value,
            "feature_index": self.feature_index,
            "risk": self.risk.value,
            "approval_status": self.approval_status.value,
            "applied": self.applied,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class RuleVerificationDelta:
    """Before/after finding count for one registered rule."""

    rule_id: str
    rule_version: str
    before_count: int
    after_count: int

    def to_dict(self) -> dict[str, object]:
        return {
            "rule_id": self.rule_id,
            "rule_version": self.rule_version,
            "before_count": self.before_count,
            "after_count": self.after_count,
        }


@dataclass(frozen=True, slots=True)
class RepairVerificationResult:
    """Post-repair verification comparing rules before and after repair."""

    passed: bool
    per_rule: tuple[RuleVerificationDelta, ...]
    newly_introduced: tuple[str, ...]
    unchanged_feature_count: int
    total_feature_count: int

    def to_dict(self) -> dict[str, object]:
        return {
            "passed": self.passed,
            "per_rule": [item.to_dict() for item in self.per_rule],
            "newly_introduced": list(self.newly_introduced),
            "unchanged_feature_count": self.unchanged_feature_count,
            "total_feature_count": self.total_feature_count,
        }


@dataclass(frozen=True, slots=True)
class RepairRunManifest:
    """Deterministic, timestamp-free audit manifest written beside repair outputs."""

    geoqc_version: str
    input_fingerprint: DatasetFingerprint
    rules: tuple[tuple[str, str], ...]
    parameters: Mapping[str, object]
    operations: tuple[RepairOperationRecord, ...]
    verification: RepairVerificationResult
    succeeded: bool
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        if self.succeeded and not self.verification.passed:
            raise ValueError("A repair run cannot be marked succeeded when verification failed")
        object.__setattr__(self, "parameters", MappingProxyType(dict(self.parameters)))

    def to_dict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "schema_version": self.schema_version,
            "geoqc_version": self.geoqc_version,
            "input_fingerprint": self.input_fingerprint.to_dict(),
            "rules": [
                {"rule_id": rule_id, "version": version} for rule_id, version in sorted(self.rules)
            ],
            "parameters": dict(sorted(self.parameters.items())),
            "operations": [item.to_dict() for item in self.operations],
            "verification": self.verification.to_dict(),
            "succeeded": self.succeeded,
        }
        payload["manifest_sha256"] = self._hash_payload(payload)
        return payload

    @staticmethod
    def _hash_payload(payload: Mapping[str, object]) -> str:
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return sha256(canonical).hexdigest()

    def content_hash(self) -> str:
        """Return the deterministic SHA-256 hash of the manifest payload."""
        data = self.to_dict()
        return str(data["manifest_sha256"])
