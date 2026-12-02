"""Registered Shapely-backed topology rules following ADR 0006."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from geoqc.domain.models import DatasetIssue, DatasetLayer, TopologyRule, TopologyRuleType
from geoqc.domain.rules import RuleRegistry, RuleResult
from geoqc.domain.rules.builtin import TOPOLOGY_RULE_SPECS, RegisteredRule
from geoqc.infrastructure.gis.rule_execution import issues_to_rule_result, stamp_issue

_TOPOLOGY_RULE_ID_BY_TYPE: dict[TopologyRuleType, str] = {
    TopologyRuleType.NO_OVERLAP: "core.topology.no-overlap",
    TopologyRuleType.NO_GAP: "core.topology.no-gap",
    TopologyRuleType.NO_DUPLICATE: "core.topology.no-duplicate",
    TopologyRuleType.MINIMUM_AREA: "core.topology.minimum-area",
    TopologyRuleType.MUST_BE_INSIDE: "core.topology.must-be-inside",
    TopologyRuleType.MUST_NOT_INTERSECT: "core.topology.must-not-intersect",
    TopologyRuleType.BOUNDARY_MUST_MATCH: "core.topology.boundary-must-match",
    TopologyRuleType.NO_DANGLES: "core.topology.no-dangles",
    TopologyRuleType.ENDPOINT_MUST_CONNECT: "core.topology.endpoint-must-connect",
    TopologyRuleType.NO_OVERSHOOT_UNDERSHOOT: "core.topology.no-overshoot-undershoot",
    TopologyRuleType.ALLOWED_GEOMETRY_TYPE: "core.topology.allowed-geometry-type",
    TopologyRuleType.SINGLEPART_ONLY: "core.topology.singlepart-only",
    TopologyRuleType.NO_SPIKES: "core.topology.no-spikes",
    TopologyRuleType.MINIMUM_SEGMENT_LENGTH: "core.topology.minimum-segment-length",
    TopologyRuleType.MINIMUM_VERTEX_DISTANCE: "core.topology.minimum-vertex-distance",
    TopologyRuleType.MUST_TOUCH: "core.topology.must-touch",
    TopologyRuleType.MUST_INTERSECT: "core.topology.must-intersect",
    TopologyRuleType.MUST_COVER: "core.topology.must-cover",
    TopologyRuleType.ATTRIBUTE_OVERLAP: "core.topology.attribute-overlap",
    TopologyRuleType.PRECISION_GRID: "core.topology.precision-grid",
}


@dataclass(slots=True)
class TopologyRuleContext:
    """Execution context passed to registered topology rules."""

    layers: Sequence[DatasetLayer]
    rules: Sequence[TopologyRule]
    collected: list[DatasetIssue] = field(default_factory=list)


def _make_topology_evaluator(rule_id: str) -> RegisteredRule[TopologyRuleContext]:
    type_by_id = {rid: rtype for rtype, rid in _TOPOLOGY_RULE_ID_BY_TYPE.items()}
    target_type = type_by_id.get(rule_id)

    def _evaluate(context: TopologyRuleContext) -> RuleResult:
        if target_type is None:
            return RuleResult.passed(rule_id)
        from geoqc.infrastructure.gis.topology_service import evaluate_topology_rules

        matching = tuple(rule for rule in context.rules if rule.rule_type is target_type)
        if not matching:
            return RuleResult.passed(rule_id)
        issues = evaluate_topology_rules(context.layers, matching)
        context.collected.extend(issues)
        return issues_to_rule_result(rule_id, issues)

    for spec in TOPOLOGY_RULE_SPECS:
        if spec.id == rule_id:
            return RegisteredRule(spec, _evaluate)
    raise KeyError(f"Unknown topology rule id: {rule_id!r}")


def build_topology_rule_registry() -> RuleRegistry[TopologyRuleContext]:
    """Build the registry of all 21 built-in topology rules."""
    registry: RuleRegistry[TopologyRuleContext] = RuleRegistry()
    for spec in TOPOLOGY_RULE_SPECS:
        registry.register(_make_topology_evaluator(spec.id), spec.to_metadata())
    return registry


TOPOLOGY_RULE_REGISTRY: RuleRegistry[TopologyRuleContext] = build_topology_rule_registry()


def rule_id_for_topology_type(rule_type: TopologyRuleType) -> str:
    """Return the registered ``rule_id`` for a ``TopologyRuleType``."""
    return _TOPOLOGY_RULE_ID_BY_TYPE[rule_type]


def stamp_topology_issue(issue: DatasetIssue, rule_id: str) -> DatasetIssue:
    """Attach ADR 0006 metadata from ``TOPOLOGY_RULE_REGISTRY`` to ``issue``."""
    return stamp_issue(issue, TOPOLOGY_RULE_REGISTRY, rule_id)
