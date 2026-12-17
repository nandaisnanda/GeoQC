"""Registered pandas-backed attribute and schema rules following ADR 0006."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import geopandas as gpd  # type: ignore[import-untyped]
import pandas as pd

from geoqc.domain.models import (
    AttributeIssueType,
    AttributeRule,
    AttributeRuleType,
    AttributeSchema,
    DatasetIssue,
)
from geoqc.domain.rules import RuleFinding, RuleRegistry, RuleResult
from geoqc.domain.rules.builtin import ATTRIBUTE_RULE_SPECS, RegisteredRule
from geoqc.infrastructure.gis.pandas_attribute_scanner import PandasAttributeScanner
from geoqc.infrastructure.gis.rule_execution import issues_to_rule_result, stamp_issue

_ATTRIBUTE_RULE_ID_BY_TYPE: dict[AttributeRuleType, str] = {
    AttributeRuleType.REQUIRED: "core.attribute.required",
    AttributeRuleType.NOT_NULL: "core.attribute.not-null",
    AttributeRuleType.UNIQUE: "core.attribute.unique",
    AttributeRuleType.ALLOWED_VALUES: "core.attribute.allowed-values",
    AttributeRuleType.NUMERIC_RANGE: "core.attribute.numeric-range",
}

_SCHEMA_RULE_ID_BY_TYPE: dict[AttributeIssueType, str] = {
    AttributeIssueType.MISSING_COLUMN: "core.attribute.schema-missing-column",
    AttributeIssueType.SCHEMA_DRIFT: "core.attribute.schema-drift",
    AttributeIssueType.NULL_VALUE: "core.attribute.schema-null-value",
    AttributeIssueType.INVALID_DATA_TYPE: "core.attribute.schema-invalid-type",
    AttributeIssueType.DUPLICATE_ID: "core.attribute.schema-duplicate-id",
}


@dataclass(slots=True)
class AttributeRuleContext:
    """Execution context passed to registered attribute/schema rules."""

    frame: pd.DataFrame | gpd.GeoDataFrame
    layer: str = "dataset"
    rules: Sequence[AttributeRule] = ()
    schema: AttributeSchema | None = None
    collected: list[DatasetIssue] = field(default_factory=list)


def _make_profile_attribute_evaluator(
    rule_type: AttributeRuleType,
    rule_id: str,
) -> RegisteredRule[AttributeRuleContext]:
    def _evaluate(context: AttributeRuleContext) -> RuleResult:
        if not isinstance(context.frame, gpd.GeoDataFrame):
            return RuleResult.passed(rule_id)
        from geoqc.infrastructure.gis.dataset_checks import _attribute_issues

        matching = tuple(rule for rule in context.rules if rule.rule_type is rule_type)
        if not matching:
            return RuleResult.passed(rule_id)
        issues = _attribute_issues(context.frame, context.layer, matching)
        context.collected.extend(issues)
        return issues_to_rule_result(rule_id, issues)

    for spec in ATTRIBUTE_RULE_SPECS:
        if spec.id == rule_id:
            return RegisteredRule(spec, _evaluate)
    raise KeyError(f"Unknown attribute rule id: {rule_id!r}")


def _make_schema_attribute_evaluator(
    issue_type: AttributeIssueType,
    rule_id: str,
) -> RegisteredRule[AttributeRuleContext]:
    def _evaluate(context: AttributeRuleContext) -> RuleResult:
        if context.schema is None:
            return RuleResult.passed(rule_id)
        result = PandasAttributeScanner().scan(context.frame, context.schema)
        matched = [item for item in result.issues if item.issue_type is issue_type]
        if not matched:
            return RuleResult.passed(rule_id)
        return RuleResult.failed(
            rule_id,
            *(
                RuleFinding(
                    message=item.message,
                    details={"column": item.column} if item.column is not None else {},
                )
                for item in matched
            ),
        )

    for spec in ATTRIBUTE_RULE_SPECS:
        if spec.id == rule_id:
            return RegisteredRule(spec, _evaluate)
    raise KeyError(f"Unknown schema attribute rule id: {rule_id!r}")


def build_attribute_rule_registry() -> RuleRegistry[AttributeRuleContext]:
    """Build the registry of all 10 built-in attribute and schema rules."""
    registry: RuleRegistry[AttributeRuleContext] = RuleRegistry()
    profile_by_id = {rid: rtype for rtype, rid in _ATTRIBUTE_RULE_ID_BY_TYPE.items()}
    schema_by_id = {rid: itype for itype, rid in _SCHEMA_RULE_ID_BY_TYPE.items()}
    for spec in ATTRIBUTE_RULE_SPECS:
        if spec.id in profile_by_id:
            rule = _make_profile_attribute_evaluator(profile_by_id[spec.id], spec.id)
        else:
            rule = _make_schema_attribute_evaluator(schema_by_id[spec.id], spec.id)
        registry.register(rule, spec.to_metadata())
    return registry


ATTRIBUTE_RULE_REGISTRY: RuleRegistry[AttributeRuleContext] = build_attribute_rule_registry()


def rule_id_for_attribute_rule(rule_type: AttributeRuleType) -> str:
    """Return the registered ``rule_id`` for an ``AttributeRuleType``."""
    return _ATTRIBUTE_RULE_ID_BY_TYPE[rule_type]


def rule_id_for_schema_issue(issue_type: AttributeIssueType) -> str:
    """Return the registered ``rule_id`` for an ``AttributeIssueType``."""
    return _SCHEMA_RULE_ID_BY_TYPE[issue_type]


def stamp_attribute_issue(issue: DatasetIssue, rule_type: AttributeRuleType) -> DatasetIssue:
    """Attach ADR 0006 metadata from ``ATTRIBUTE_RULE_REGISTRY`` to ``issue``."""
    return stamp_issue(issue, ATTRIBUTE_RULE_REGISTRY, _ATTRIBUTE_RULE_ID_BY_TYPE[rule_type])
