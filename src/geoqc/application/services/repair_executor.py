"""Application-level repair approval gate, verification, and manifest builder."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from geoqc.domain.models.topology import DatasetIssue, RepairRisk
from geoqc.domain.models.topology_repair import (
    DatasetFingerprint,
    RepairApprovalPolicy,
    RepairApprovalStatus,
    RepairOperationKind,
    RepairOperationRecord,
    RepairRunManifest,
    RepairVerificationResult,
    RuleVerificationDelta,
    risk_for_operation,
)
from geoqc.domain.rules.models import Severity

_FAILING_SEVERITIES = frozenset({Severity.ERROR, Severity.CRITICAL})


class RepairApprovalError(PermissionError):
    """Raised when one or more repair operations lack required user approval."""

    def __init__(self, refused: Sequence[RepairOperationRecord]) -> None:
        self.refused = tuple(refused)
        summary = ", ".join(f"{item.operation_id} ({item.risk.value})" for item in self.refused)
        super().__init__(f"Repair refused without explicit approval: {summary}")


@dataclass(frozen=True, slots=True)
class ProposedRepairOperation:
    """One candidate repair operation awaiting risk-based approval."""

    operation_id: str
    operation_kind: RepairOperationKind
    feature_index: int | None = None
    detail: str = ""

    @property
    def risk(self) -> RepairRisk:
        return risk_for_operation(self.operation_kind)


class RepairExecutor:
    """Enforce risk approval gates, verify repaired outputs, and build manifests."""

    @staticmethod
    def evaluate_approvals(
        operations: Sequence[ProposedRepairOperation],
        policy: RepairApprovalPolicy,
    ) -> tuple[tuple[ProposedRepairOperation, ...], tuple[RepairOperationRecord, ...]]:
        """Partition ``operations`` into approved ones and auditable operation records."""
        approved: list[ProposedRepairOperation] = []
        records: list[RepairOperationRecord] = []
        for op in operations:
            status = policy.status_for(op.operation_id, op.risk)
            allowed = status is not RepairApprovalStatus.REFUSED
            if allowed:
                approved.append(op)
            records.append(
                RepairOperationRecord(
                    operation_id=op.operation_id,
                    operation_kind=op.operation_kind,
                    feature_index=op.feature_index,
                    risk=op.risk,
                    approval_status=status,
                    applied=allowed,
                    detail=op.detail,
                )
            )
        return tuple(approved), tuple(records)

    @classmethod
    def require_approvals(
        cls,
        operations: Sequence[ProposedRepairOperation],
        policy: RepairApprovalPolicy,
    ) -> tuple[RepairOperationRecord, ...]:
        """Require every operation in ``operations`` to be approved or raise."""
        _, records = cls.evaluate_approvals(operations, policy)
        refused = [item for item in records if item.approval_status is RepairApprovalStatus.REFUSED]
        if refused:
            raise RepairApprovalError(refused)
        return records

    @staticmethod
    def verify(
        before_issues: Sequence[DatasetIssue],
        after_issues: Sequence[DatasetIssue],
        before_geometry_hashes: Sequence[str],
        after_geometry_hashes: Sequence[str],
    ) -> RepairVerificationResult:
        """Compare findings and geometry hashes before and after repair."""
        before_by_rule: Counter[tuple[str, str]] = Counter(
            (issue.rule_id or issue.code, issue.rule_version) for issue in before_issues
        )
        after_by_rule: Counter[tuple[str, str]] = Counter(
            (issue.rule_id or issue.code, issue.rule_version) for issue in after_issues
        )
        all_rules = sorted(set(before_by_rule) | set(after_by_rule))
        per_rule = tuple(
            RuleVerificationDelta(
                rule_id=rule_id,
                rule_version=rule_version,
                before_count=before_by_rule[(rule_id, rule_version)],
                after_count=after_by_rule[(rule_id, rule_version)],
            )
            for rule_id, rule_version in all_rules
        )

        before_keys = Counter(
            (issue.rule_id or issue.code, issue.issue_type, issue.layer, issue.feature_index)
            for issue in before_issues
        )
        after_keys = Counter(
            (issue.rule_id or issue.code, issue.issue_type, issue.layer, issue.feature_index)
            for issue in after_issues
        )
        newly_introduced: list[str] = []
        introduced_error = False
        severity_by_key = {
            (issue.rule_id or issue.code, issue.issue_type, issue.layer, issue.feature_index): (
                issue.severity
            )
            for issue in after_issues
        }
        for key, after_count in sorted(after_keys.items(), key=str):
            delta = after_count - before_keys[key]
            if delta > 0:
                rule_id, issue_type, layer, feature_index = key
                newly_introduced.append(
                    f"{rule_id}:{issue_type}:layer={layer}:feature={feature_index} (+{delta})"
                )
                if severity_by_key[key] in _FAILING_SEVERITIES:
                    introduced_error = True

        unchanged = sum(
            1
            for before_hash, after_hash in zip(
                before_geometry_hashes, after_geometry_hashes, strict=False
            )
            if before_hash == after_hash
        )
        return RepairVerificationResult(
            passed=not introduced_error,
            per_rule=per_rule,
            newly_introduced=tuple(newly_introduced),
            unchanged_feature_count=unchanged,
            total_feature_count=len(after_geometry_hashes),
        )

    @staticmethod
    def build_manifest(
        *,
        geoqc_version: str,
        input_fingerprint: DatasetFingerprint,
        rules: Sequence[tuple[str, str]],
        parameters: Mapping[str, object],
        operations: Sequence[RepairOperationRecord],
        verification: RepairVerificationResult,
    ) -> RepairRunManifest:
        """Assemble a deterministic ``RepairRunManifest``."""
        return RepairRunManifest(
            geoqc_version=geoqc_version,
            input_fingerprint=input_fingerprint,
            rules=tuple(sorted(set(rules))),
            parameters=parameters,
            operations=tuple(operations),
            verification=verification,
            succeeded=verification.passed,
        )
