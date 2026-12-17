"""Registered pyproj-backed CRS rules following ADR 0006."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import geopandas as gpd  # type: ignore[import-untyped]
from pyproj import CRS
from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry

from geoqc.domain.models import DatasetIssue, QualityProfile, RepairRisk
from geoqc.domain.rules import RuleEngine, RuleRegistry, RuleResult, Severity
from geoqc.domain.rules.builtin import CRS_RULE_SPECS, RegisteredRule
from geoqc.infrastructure.gis.crs_analysis import _guess_missing_crs
from geoqc.infrastructure.gis.dataset_values import _kind, _wkt
from geoqc.infrastructure.gis.rule_execution import issues_to_rule_result, stamp_issue

MISSING_CRS_MESSAGE = "Dataset CRS is missing."


@dataclass(slots=True)
class CrsRuleContext:
    """Execution context passed to registered CRS rules."""

    geometries: Sequence[BaseGeometry]
    crs: object | None
    layer: str
    profile: QualityProfile
    collected: list[DatasetIssue] = field(default_factory=list)

    @property
    def anchor(self) -> BaseGeometry:
        return next((item for item in self.geometries if not item.is_empty), Point())


def _metadata_issue(
    layer: str,
    geometry: BaseGeometry,
    issue_type: str,
    message: str,
    rule_id: str,
    severity: Severity = Severity.ERROR,
) -> DatasetIssue:
    return stamp_issue(
        DatasetIssue(
            code=f"META-{issue_type.upper()}",
            issue_type=issue_type,
            title=issue_type.replace("_", " ").title(),
            message=message,
            severity=severity,
            category="metadata",
            recommendation=(
                "Define a valid projected CRS, or transform to a CRS allowed "
                "by the quality profile."
            ),
            repair_risk=RepairRisk.NOT_REPAIRABLE,
            geometry_kind=_kind(geometry),
            geometry_wkt=_wkt(geometry),
            layer=layer,
        ),
        CRS_RULE_REGISTRY,
        rule_id,
    )


def _eval_missing_crs(context: CrsRuleContext) -> RuleResult:
    rule_id = "core.crs.missing-crs"
    if context.crs is not None:
        return RuleResult.passed(rule_id)
    hint, _ = _guess_missing_crs(tuple(context.geometries))
    severity = Severity.ERROR if context.profile.require_crs else Severity.WARNING
    issue = _metadata_issue(
        context.layer,
        context.anchor,
        "missing_crs",
        MISSING_CRS_MESSAGE + hint,
        rule_id,
        severity=severity,
    )
    context.collected.append(issue)
    return issues_to_rule_result(rule_id, (issue,))


def _eval_projected_required(context: CrsRuleContext) -> RuleResult:
    rule_id = "core.crs.projected-required"
    if context.crs is None or not context.profile.require_projected_crs:
        return RuleResult.passed(rule_id)
    parsed = CRS.from_user_input(context.crs)
    if not parsed.is_geographic:
        return RuleResult.passed(rule_id)
    issue = _metadata_issue(
        context.layer, context.anchor, "geographic_crs", "Projected CRS is required.", rule_id
    )
    context.collected.append(issue)
    return issues_to_rule_result(rule_id, (issue,))


def _eval_allowed_crs(context: CrsRuleContext) -> RuleResult:
    rule_id = "core.crs.allowed-crs"
    if context.crs is None or not context.profile.allowed_crs:
        return RuleResult.passed(rule_id)
    parsed = CRS.from_user_input(context.crs)
    allowed = {CRS.from_user_input(value) for value in context.profile.allowed_crs}
    if parsed in allowed:
        return RuleResult.passed(rule_id)
    issue = _metadata_issue(
        context.layer, context.anchor, "disallowed_crs", "CRS is not allowlisted.", rule_id
    )
    context.collected.append(issue)
    return issues_to_rule_result(rule_id, (issue,))


_CRS_EVALUATORS = {
    "core.crs.missing-crs": _eval_missing_crs,
    "core.crs.projected-required": _eval_projected_required,
    "core.crs.allowed-crs": _eval_allowed_crs,
}


def build_crs_rule_registry() -> RuleRegistry[CrsRuleContext]:
    """Build the registry of all 3 built-in CRS rules."""
    registry: RuleRegistry[CrsRuleContext] = RuleRegistry()
    for spec in CRS_RULE_SPECS:
        registry.register(RegisteredRule(spec, _CRS_EVALUATORS[spec.id]), spec.to_metadata())
    return registry


CRS_RULE_REGISTRY: RuleRegistry[CrsRuleContext] = build_crs_rule_registry()


def run_crs_rules(
    frame: gpd.GeoDataFrame,
    layer: str,
    profile: QualityProfile,
) -> list[DatasetIssue]:
    """Execute all registered CRS rules through ``RuleEngine``."""
    context = CrsRuleContext(
        geometries=tuple(frame.geometry),
        crs=frame.crs,
        layer=layer,
        profile=profile,
    )
    RuleEngine(CRS_RULE_REGISTRY).execute(context)
    return context.collected
