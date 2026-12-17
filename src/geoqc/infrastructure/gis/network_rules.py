"""Registered Shapely-backed road-network rules following ADR 0006."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from geoqc.domain.models import DatasetIssue
from geoqc.domain.models.spatial_intelligence import RoadIssueType, RoadNetworkConfig
from geoqc.domain.rules import RuleRegistry, RuleResult
from geoqc.domain.rules.builtin import NETWORK_RULE_SPECS, RegisteredRule
from geoqc.infrastructure.gis.rule_execution import issues_to_rule_result, stamp_issue
from geoqc.infrastructure.gis.shapely_spatial_intelligence import ShapelyRoadNetworkAnalyzer

_NETWORK_RULE_ID_BY_TYPE: dict[RoadIssueType, str] = {
    RoadIssueType.DEAD_END: "core.network.dead-end",
    RoadIssueType.DANGLING_ROAD: "core.network.dangling-road",
    RoadIssueType.BROKEN_CONNECTION: "core.network.broken-connection",
    RoadIssueType.UNNODED_INTERSECTION: "core.network.unnoded-intersection",
    RoadIssueType.DUPLICATE_SEGMENT: "core.network.duplicate-segment",
    RoadIssueType.LOOP_ERROR: "core.network.loop-error",
}


@dataclass(slots=True)
class NetworkRuleContext:
    """Execution context passed to registered road-network rules."""

    geometries_wkt: Sequence[str]
    config: RoadNetworkConfig
    collected: list[DatasetIssue] = field(default_factory=list)


def _make_network_evaluator(
    issue_type: RoadIssueType,
    rule_id: str,
) -> RegisteredRule[NetworkRuleContext]:
    def _evaluate(context: NetworkRuleContext) -> RuleResult:
        report = ShapelyRoadNetworkAnalyzer().analyze(context.geometries_wkt, context.config)
        matched = [item for item in report.findings if item.issue_type is issue_type]
        if not matched:
            return RuleResult.passed(rule_id)
        return issues_to_rule_result(rule_id, context.collected)

    for spec in NETWORK_RULE_SPECS:
        if spec.id == rule_id:
            return RegisteredRule(spec, _evaluate)
    raise KeyError(f"Unknown network rule id: {rule_id!r}")


def build_network_rule_registry() -> RuleRegistry[NetworkRuleContext]:
    """Build the registry of all 6 built-in road-network rules."""
    registry: RuleRegistry[NetworkRuleContext] = RuleRegistry()
    type_by_id = {rid: rtype for rtype, rid in _NETWORK_RULE_ID_BY_TYPE.items()}
    for spec in NETWORK_RULE_SPECS:
        registry.register(
            _make_network_evaluator(type_by_id[spec.id], spec.id),
            spec.to_metadata(),
        )
    return registry


NETWORK_RULE_REGISTRY: RuleRegistry[NetworkRuleContext] = build_network_rule_registry()


def rule_id_for_road_issue(issue_type: RoadIssueType) -> str:
    """Return the registered ``rule_id`` for a ``RoadIssueType``."""
    return _NETWORK_RULE_ID_BY_TYPE[issue_type]


def stamp_network_issue(issue: DatasetIssue, rule_id: str) -> DatasetIssue:
    """Attach ADR 0006 metadata from ``NETWORK_RULE_REGISTRY`` to ``issue``."""
    return stamp_issue(issue, NETWORK_RULE_REGISTRY, rule_id)
