"""Shared helpers for executing registered GIS rules under the ADR 0006 contract."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from geoqc.domain.models import DatasetIssue
from geoqc.domain.rules import RuleFinding, RuleMetadata, RuleRegistry, RuleResult


def stamp_issue[ContextT](
    issue: DatasetIssue,
    registry: RuleRegistry[ContextT],
    rule_id: str,
) -> DatasetIssue:
    """Attach ``rule_id``, ``rule_version``, and ``provenance`` from ``registry``."""
    meta: RuleMetadata = registry.metadata(rule_id)
    return replace(
        issue,
        rule_id=meta.rule_id,
        rule_version=meta.version,
        provenance=meta.provenance,
    )


def issues_to_rule_result(rule_id: str, issues: Sequence[DatasetIssue]) -> RuleResult:
    """Convert ``DatasetIssue`` items into a domain ``RuleResult``."""
    if not issues:
        return RuleResult.passed(rule_id)
    return RuleResult.failed(
        rule_id,
        *(
            RuleFinding(
                message=item.message,
                feature_id=item.feature_id if item.feature_id is not None else item.feature_index,
                details=item.metadata,
                kind=item.kind,
            )
            for item in issues
        ),
    )
