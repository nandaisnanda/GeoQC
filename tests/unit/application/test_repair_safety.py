"""Unit tests for RepairRisk classification, approval gates, verification, and manifests."""

from __future__ import annotations

from pathlib import Path

import pytest

from geoqc.application.services.repair_executor import (
    ProposedRepairOperation,
    RepairApprovalError,
    RepairExecutor,
)
from geoqc.domain.models.topology import (
    DatasetIssue,
    IssueGeometryKind,
    RepairRisk,
)
from geoqc.domain.models.topology_repair import (
    REPAIR_OPERATION_RISK,
    DatasetFingerprint,
    RepairAction,
    RepairApprovalPolicy,
    RepairApprovalStatus,
    RepairIssueType,
    RepairOperationKind,
    RepairRunManifest,
    risk_for_operation,
)
from geoqc.domain.rules.models import Severity
from geoqc.infrastructure.gis.repair_audit import assert_non_destructive_paths


def _issue(
    *,
    code: str,
    rule_id: str,
    issue_type: str,
    severity: Severity = Severity.ERROR,
    feature_index: int = 0,
    layer: str = "parcels",
) -> DatasetIssue:
    return DatasetIssue(
        code=code,
        rule_id=rule_id,
        issue_type=issue_type,
        title=issue_type,
        message=f"{issue_type} on {feature_index}",
        severity=severity,
        category="geometry",
        recommendation="Fix it.",
        repair_risk=RepairRisk.REVIEW_REQUIRED,
        geometry_kind=IssueGeometryKind.POLYGON,
        geometry_wkt="POLYGON ((0 0, 1 0, 1 1, 0 1, 0 0))",
        layer=layer,
        feature_index=feature_index,
    )


def test_every_operation_kind_declares_expected_risk_tier() -> None:
    assert set(REPAIR_OPERATION_RISK) == set(RepairOperationKind)

    assert risk_for_operation(RepairOperationKind.DUPLICATE_VERTEX_REMOVAL) is RepairRisk.SAFE
    for review_kind in (
        RepairOperationKind.ENDPOINT_SNAPPING,
        RepairOperationKind.RING_REPAIR,
        RepairOperationKind.SELF_INTERSECTION_REPAIR,
        RepairOperationKind.LINE_SPLITTING,
    ):
        assert risk_for_operation(review_kind) is RepairRisk.REVIEW_REQUIRED
    for high_risk_kind in (
        RepairOperationKind.GAP_FILLING,
        RepairOperationKind.OVERLAP_REMOVAL,
        RepairOperationKind.SLIVER_REMOVAL,
        RepairOperationKind.CRS_REASSIGNMENT,
        RepairOperationKind.FEATURE_DELETION,
    ):
        assert risk_for_operation(high_risk_kind) is RepairRisk.HIGH_RISK


def test_repair_action_derives_default_risk() -> None:
    safe_action = RepairAction(RepairIssueType.DUPLICATE_VERTEX, "remove_repeated_points", "dedup")
    review_action = RepairAction(RepairIssueType.INVALID_RING, "make_valid", "ring")
    high_action = RepairAction(RepairIssueType.OVERLAP, "erase", "overlap")

    assert safe_action.risk is RepairRisk.SAFE
    assert review_action.risk is RepairRisk.REVIEW_REQUIRED
    assert high_action.risk is RepairRisk.HIGH_RISK


def test_approval_policy_gates_safe_review_and_high_risk() -> None:
    safe_op = ProposedRepairOperation("op-safe", RepairOperationKind.DUPLICATE_VERTEX_REMOVAL, 0)
    review_op = ProposedRepairOperation("op-review", RepairOperationKind.RING_REPAIR, 1)
    high_op = ProposedRepairOperation("op-high", RepairOperationKind.OVERLAP_REMOVAL, 2)

    # Default policy: SAFE auto-approved; REVIEW_REQUIRED and HIGH_RISK refused.
    approved, records = RepairExecutor.evaluate_approvals(
        (safe_op, review_op, high_op), RepairApprovalPolicy()
    )
    assert approved == (safe_op,)
    assert [r.approval_status for r in records] == [
        RepairApprovalStatus.AUTO_APPROVED,
        RepairApprovalStatus.REFUSED,
        RepairApprovalStatus.REFUSED,
    ]
    with pytest.raises(RepairApprovalError) as exc_info:
        RepairExecutor.require_approvals((safe_op, review_op, high_op), RepairApprovalPolicy())
    assert {r.operation_id for r in exc_info.value.refused} == {"op-review", "op-high"}

    # --approve-all-review unlocks REVIEW_REQUIRED but NEVER unlocks HIGH_RISK.
    approved_review, records_review = RepairExecutor.evaluate_approvals(
        (safe_op, review_op, high_op),
        RepairApprovalPolicy(approve_all_review=True),
    )
    assert approved_review == (safe_op, review_op)
    assert records_review[2].approval_status is RepairApprovalStatus.REFUSED

    # Explicit per-operation ID unlocks HIGH_RISK.
    approved_all = RepairExecutor.require_approvals(
        (safe_op, review_op, high_op),
        RepairApprovalPolicy(approved_ids=frozenset({"op-high"}), approve_all_review=True),
    )
    assert all(r.applied for r in approved_all)
    assert approved_all[2].approval_status is RepairApprovalStatus.APPROVED


def test_non_destructive_guard_rejects_same_source_and_output(tmp_path: Path) -> None:
    source = tmp_path / "data.gpkg"
    source.write_bytes(b"gpkg")
    with pytest.raises(ValueError, match="differ from the input"):
        assert_non_destructive_paths(source, source)


def test_verification_tracks_per_rule_deltas_unchanged_and_newly_introduced() -> None:
    before = (
        _issue(
            code="GEO-SELF_INTERSECTION",
            rule_id="core.geometry.self-intersection",
            issue_type="self_intersection",
            feature_index=1,
        ),
    )
    # Clean repair: error resolved, 2 of 3 features unchanged by hash.
    ok = RepairExecutor.verify(
        before_issues=before,
        after_issues=(),
        before_geometry_hashes=("h0", "h1", "h2"),
        after_geometry_hashes=("h0", "h1_fixed", "h2"),
    )
    assert ok.passed is True
    assert ok.newly_introduced == ()
    assert ok.unchanged_feature_count == 2
    assert ok.total_feature_count == 3
    assert len(ok.per_rule) == 1
    assert ok.per_rule[0].rule_id == "core.geometry.self-intersection"
    assert ok.per_rule[0].before_count == 1
    assert ok.per_rule[0].after_count == 0

    # Regression: repair introduced a new error -> verification fails.
    new_err = _issue(
        code="GEO-RING_ERROR",
        rule_id="core.geometry.ring-error",
        issue_type="ring_error",
        feature_index=2,
    )
    failed = RepairExecutor.verify(
        before_issues=before,
        after_issues=(new_err,),
        before_geometry_hashes=("h0", "h1", "h2"),
        after_geometry_hashes=("h0", "h1_fixed", "h2_broken"),
    )
    assert failed.passed is False
    assert len(failed.newly_introduced) == 1
    assert "core.geometry.ring-error" in failed.newly_introduced[0]

    with pytest.raises(ValueError, match="verification failed"):
        RepairRunManifest(
            geoqc_version="0.2.0",
            input_fingerprint=DatasetFingerprint(sha256="abc", feature_count=3),
            rules=(("core.geometry.ring-error", "1.0.0"),),
            parameters={},
            operations=(),
            verification=failed,
            succeeded=True,
        )
