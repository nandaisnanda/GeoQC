"""Registered Shapely-backed geometry rules following ADR 0006."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from shapely.geometry.base import BaseGeometry

from geoqc.domain.models import DatasetIssue, GeometryIssueType, RepairRisk
from geoqc.domain.rules import RuleEngine, RuleRegistry, RuleResult, Severity
from geoqc.domain.rules.builtin import GEOMETRY_RULE_SPECS, RegisteredRule, spec_by_id
from geoqc.infrastructure.gis.dataset_values import _kind, _wkt
from geoqc.infrastructure.gis.rule_execution import issues_to_rule_result, stamp_issue
from geoqc.infrastructure.gis.shapely_geometry_validator import ShapelyGeometryValidator

_GEOMETRY_RULE_ID_BY_TYPE: dict[GeometryIssueType, str] = {
    GeometryIssueType.INVALID_GEOMETRY: "core.geometry.invalid-geometry",
    GeometryIssueType.EMPTY_GEOMETRY: "core.geometry.empty-geometry",
    GeometryIssueType.SELF_INTERSECTION: "core.geometry.self-intersection",
    GeometryIssueType.RING_ERROR: "core.geometry.ring-error",
    GeometryIssueType.DUPLICATE_VERTEX: "core.geometry.duplicate-vertex",
}


@dataclass(slots=True)
class GeometryRuleContext:
    """Execution context passed to registered geometry rules."""

    geometries: Sequence[BaseGeometry]
    layer: str
    expected_geometry_types: tuple[str, ...] = ()
    collected: list[DatasetIssue] = field(default_factory=list)


def _evaluate_unexpected_type(context: GeometryRuleContext) -> RuleResult:
    rule_id = "core.geometry.unexpected-type"
    if not context.expected_geometry_types:
        return RuleResult.passed(rule_id)
    allowed = {item.casefold() for item in context.expected_geometry_types}
    found: list[DatasetIssue] = []
    for index, geometry in enumerate(context.geometries):
        if geometry.geom_type.casefold() not in allowed:
            issue = DatasetIssue(
                code="GEO-UNEXPECTED-TYPE",
                issue_type="unexpected_geometry_type",
                title="Unexpected Geometry Type",
                message=f"{geometry.geom_type} is not allowed by the profile.",
                severity=Severity.ERROR,
                category="geometry",
                recommendation=(
                    "Convert the feature to one of: "
                    + ", ".join(context.expected_geometry_types)
                    + "."
                ),
                repair_risk=RepairRisk.REVIEW,
                geometry_kind=_kind(geometry),
                geometry_wkt=_wkt(geometry),
                layer=context.layer,
                feature_index=index,
                check_name="geometry",
            )
            found.append(stamp_issue(issue, GEOMETRY_RULE_REGISTRY, rule_id))
    context.collected.extend(found)
    return issues_to_rule_result(rule_id, found)


def _make_shapely_defect_evaluator(
    issue_type: GeometryIssueType,
    rule_id: str,
) -> RegisteredRule[GeometryRuleContext]:
    def _evaluate(context: GeometryRuleContext) -> RuleResult:
        validator = ShapelyGeometryValidator()
        matched: list[DatasetIssue] = []
        for index, geometry in enumerate(context.geometries):
            for detected in validator.validate(geometry).issues:
                if detected.issue_type is issue_type:
                    matched.append(
                        stamp_issue(
                            DatasetIssue(
                                code=f"GEO-{issue_type.value.upper()}",
                                issue_type=issue_type.value,
                                title=spec_by_id(rule_id).name,
                                message=detected.message,
                                severity=spec_by_id(rule_id).severity,
                                category="geometry",
                                recommendation="Repair the geometry and validate it again.",
                                repair_risk=RepairRisk.REVIEW,
                                geometry_kind=_kind(geometry),
                                geometry_wkt=_wkt(geometry),
                                layer=context.layer,
                                feature_index=index,
                            ),
                            GEOMETRY_RULE_REGISTRY,
                            rule_id,
                        )
                    )
        context.collected.extend(matched)
        return issues_to_rule_result(rule_id, matched)

    return RegisteredRule(spec_by_id(rule_id), _evaluate)


def build_geometry_rule_registry() -> RuleRegistry[GeometryRuleContext]:
    """Build the registry of all 6 built-in geometry rules."""
    registry: RuleRegistry[GeometryRuleContext] = RuleRegistry()
    type_by_id = {rule_id: issue_type for issue_type, rule_id in _GEOMETRY_RULE_ID_BY_TYPE.items()}
    for spec in GEOMETRY_RULE_SPECS:
        if spec.id == "core.geometry.unexpected-type":
            rule = RegisteredRule(spec, _evaluate_unexpected_type)
        else:
            rule = _make_shapely_defect_evaluator(type_by_id[spec.id], spec.id)
        registry.register(rule, spec.to_metadata())
    return registry


GEOMETRY_RULE_REGISTRY: RuleRegistry[GeometryRuleContext] = build_geometry_rule_registry()


def rule_id_for_geometry_issue(issue_type: GeometryIssueType) -> str:
    """Return the registered ``rule_id`` for a ``GeometryIssueType``."""
    return _GEOMETRY_RULE_ID_BY_TYPE[issue_type]


def run_unexpected_geometry_type_rule(
    geometries: Sequence[BaseGeometry],
    layer: str,
    expected_geometry_types: tuple[str, ...],
) -> list[DatasetIssue]:
    """Execute ``core.geometry.unexpected-type`` through ``RuleEngine``."""
    context = GeometryRuleContext(
        geometries=geometries,
        layer=layer,
        expected_geometry_types=expected_geometry_types,
    )
    RuleEngine(GEOMETRY_RULE_REGISTRY).execute(context, rule_ids=("core.geometry.unexpected-type",))
    return context.collected
