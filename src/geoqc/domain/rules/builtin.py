"""Framework-free specifications and registry builder for built-in GeoQC rules."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from geoqc.domain.rules.examples.non_empty import NonEmptyRule
from geoqc.domain.rules.models import (
    BUILT_IN_PROVENANCE,
    DEFAULT_RULE_VERSION,
    FindingKind,
    Provenance,
    RuleCategory,
    RuleMetadata,
    RuleResult,
    Severity,
    Tolerance,
)
from geoqc.domain.rules.registry import RuleRegistry


@dataclass(frozen=True, slots=True)
class BuiltinRuleSpec:
    """Declarative domain metadata for one built-in quality rule."""

    id: str
    legacy_code: str
    name: str
    description: str
    category: RuleCategory
    severity: Severity
    finding_kind: FindingKind = FindingKind.RULE_VIOLATION
    version: str = DEFAULT_RULE_VERSION
    tolerance: Tolerance | None = None
    provenance: Provenance = BUILT_IN_PROVENANCE

    def to_metadata(self) -> RuleMetadata:
        """Build the ADR 0006 ``RuleMetadata`` value object for registration."""
        return RuleMetadata(
            rule_id=self.id,
            severity=self.severity,
            version=self.version,
            tolerance=self.tolerance,
            provenance=self.provenance,
        )


class RegisteredRule[ContextT]:
    """Domain rule object pairing a ``BuiltinRuleSpec`` with an optional evaluator port."""

    def __init__(
        self,
        spec: BuiltinRuleSpec,
        evaluator: Callable[[ContextT], RuleResult] | None = None,
    ) -> None:
        self.spec = spec
        self.id = spec.id
        self.name = spec.name
        self.description = spec.description
        self.severity = spec.severity
        self.category = spec.category
        self._evaluator = evaluator

    def execute(self, context: ContextT) -> RuleResult:
        """Evaluate ``context`` through the bound infrastructure port."""
        if self._evaluator is None:
            raise NotImplementedError(
                f"Rule {self.id!r} has no evaluator bound; use an infrastructure rule registry."
            )
        return self._evaluator(context)


GEOMETRY_RULE_SPECS: tuple[BuiltinRuleSpec, ...] = (
    BuiltinRuleSpec(
        id="core.geometry.invalid-geometry",
        legacy_code="GEO-INVALID_GEOMETRY",
        name="Invalid geometry",
        description="Detects geometries that fail OGC/GEOS validity checks.",
        category=RuleCategory.GEOMETRY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.geometry.empty-geometry",
        legacy_code="GEO-EMPTY_GEOMETRY",
        name="Empty geometry",
        description="Detects features with empty geometries.",
        category=RuleCategory.GEOMETRY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.geometry.self-intersection",
        legacy_code="GEO-SELF_INTERSECTION",
        name="Self-intersection",
        description="Detects self-intersecting polygons and non-simple linework.",
        category=RuleCategory.GEOMETRY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.geometry.ring-error",
        legacy_code="GEO-RING_ERROR",
        name="Polygon ring error",
        description="Detects invalid polygon shell/hole ring topology.",
        category=RuleCategory.GEOMETRY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.geometry.duplicate-vertex",
        legacy_code="GEO-DUPLICATE_VERTEX",
        name="Duplicate vertex",
        description="Detects repeated vertices within a coordinate sequence.",
        category=RuleCategory.GEOMETRY,
        severity=Severity.WARNING,
    ),
    BuiltinRuleSpec(
        id="core.geometry.unexpected-type",
        legacy_code="GEO-UNEXPECTED-TYPE",
        name="Unexpected geometry type",
        description="Detects features whose geometry type is not allowed by the profile.",
        category=RuleCategory.GEOMETRY,
        severity=Severity.ERROR,
    ),
)

TOPOLOGY_RULE_SPECS: tuple[BuiltinRuleSpec, ...] = (
    BuiltinRuleSpec(
        id="core.topology.no-overlap",
        legacy_code="TOP-NO-OVERLAP",
        name="No overlap",
        description="Detects overlapping features within a layer beyond the area tolerance.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.no-gap",
        legacy_code="TOP-NO-GAP",
        name="No gap",
        description="Detects enclosed coverage gaps between polygonal features.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.WARNING,
    ),
    BuiltinRuleSpec(
        id="core.topology.no-duplicate",
        legacy_code="TOP-NO-DUPLICATE",
        name="No duplicate",
        description="Detects duplicate feature geometries within a layer.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.WARNING,
    ),
    BuiltinRuleSpec(
        id="core.topology.minimum-area",
        legacy_code="TOP-MINIMUM-AREA",
        name="Minimum area",
        description="Detects valid features whose area is below the configured minimum.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.WARNING,
    ),
    BuiltinRuleSpec(
        id="core.topology.sliver",
        legacy_code="TOP-SLIVER",
        name="Sliver polygon",
        description="Detects very small or very thin sliver polygons.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.WARNING,
        tolerance=Tolerance(1.0, "m2"),
    ),
    BuiltinRuleSpec(
        id="core.topology.must-be-inside",
        legacy_code="TOP-MUST_BE_INSIDE",
        name="Must be inside",
        description="Detects features that fall outside a reference layer.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.must-not-intersect",
        legacy_code="TOP-MUST_NOT_INTERSECT",
        name="Must not intersect",
        description="Detects forbidden intersections with a reference layer.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.boundary-must-match",
        legacy_code="TOP-BOUNDARY-MUST-MATCH",
        name="Boundary must match",
        description="Detects feature boundaries that do not align with a reference boundary.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.no-dangles",
        legacy_code="TOP-NO-DANGLES",
        name="No dangles",
        description="Detects line endpoints that do not connect to another endpoint.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.endpoint-must-connect",
        legacy_code="TOP-ENDPOINT-MUST-CONNECT",
        name="Endpoint must connect",
        description="Detects line endpoints that do not touch another network feature.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.no-overshoot-undershoot",
        legacy_code="TOP-NO-OVERSHOOT-UNDERSHOOT",
        name="No overshoot or undershoot",
        description="Detects line endpoints overshooting or stopping short of nearby lines.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.allowed-geometry-type",
        legacy_code="TOP-ALLOWED-GEOMETRY-TYPE",
        name="Allowed geometry type",
        description="Detects features violating a topology rule's allowed geometry types.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.singlepart-only",
        legacy_code="TOP-SINGLEPART-ONLY",
        name="Singlepart only",
        description="Detects multipart geometries where only singlepart features are allowed.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.no-spikes",
        legacy_code="TOP-NO-SPIKES",
        name="No spikes",
        description="Detects acute vertex angles below the configured minimum angle.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.minimum-segment-length",
        legacy_code="TOP-MINIMUM-SEGMENT-LENGTH",
        name="Minimum segment length",
        description="Detects line or ring segments shorter than the configured minimum.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.minimum-vertex-distance",
        legacy_code="TOP-MINIMUM-VERTEX-DISTANCE",
        name="Minimum vertex distance",
        description="Detects non-adjacent vertices closer than the configured minimum distance.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.must-touch",
        legacy_code="TOP-MUST-TOUCH",
        name="Must touch",
        description="Detects features that do not touch a reference layer.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.must-intersect",
        legacy_code="TOP-MUST-INTERSECT",
        name="Must intersect",
        description="Detects features that do not intersect a reference layer.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.must-cover",
        legacy_code="TOP-MUST-COVER",
        name="Must cover",
        description="Detects features that fail to cover a reference layer.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.attribute-overlap",
        legacy_code="TOP-ATTRIBUTE-OVERLAP",
        name="Attribute-controlled overlap",
        description="Detects overlaps that violate an attribute equality/difference policy.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.topology.precision-grid",
        legacy_code="TOP-PRECISION-GRID",
        name="Precision grid",
        description="Detects vertices that deviate from the configured coordinate precision grid.",
        category=RuleCategory.TOPOLOGY,
        severity=Severity.ERROR,
    ),
)

NETWORK_RULE_SPECS: tuple[BuiltinRuleSpec, ...] = (
    BuiltinRuleSpec(
        id="core.network.dead-end",
        legacy_code="ROAD-DEAD_END",
        name="Road dead end",
        description="Detects degree-one endpoints in a road network.",
        category=RuleCategory.NETWORK,
        severity=Severity.WARNING,
    ),
    BuiltinRuleSpec(
        id="core.network.dangling-road",
        legacy_code="ROAD-DANGLING_ROAD",
        name="Dangling road",
        description="Detects short unconnected road segments below the dangling threshold.",
        category=RuleCategory.NETWORK,
        severity=Severity.WARNING,
    ),
    BuiltinRuleSpec(
        id="core.network.broken-connection",
        legacy_code="ROAD-BROKEN_CONNECTION",
        name="Broken connection",
        description="Detects road endpoints nearly touching another segment within tolerance.",
        category=RuleCategory.NETWORK,
        severity=Severity.WARNING,
    ),
    BuiltinRuleSpec(
        id="core.network.unnoded-intersection",
        legacy_code="ROAD-UNNODED_INTERSECTION",
        name="Unnoded intersection",
        description="Detects road crossings or T-junctions missing a shared endpoint node.",
        category=RuleCategory.NETWORK,
        severity=Severity.WARNING,
    ),
    BuiltinRuleSpec(
        id="core.network.duplicate-segment",
        legacy_code="ROAD-DUPLICATE_SEGMENT",
        name="Duplicate road segment",
        description="Detects overlapping duplicate segments in a road network.",
        category=RuleCategory.NETWORK,
        severity=Severity.WARNING,
    ),
    BuiltinRuleSpec(
        id="core.network.loop-error",
        legacy_code="ROAD-LOOP_ERROR",
        name="Road loop error",
        description="Detects unexpected short closed loops in a road network.",
        category=RuleCategory.NETWORK,
        severity=Severity.WARNING,
    ),
)

ATTRIBUTE_RULE_SPECS: tuple[BuiltinRuleSpec, ...] = (
    BuiltinRuleSpec(
        id="core.attribute.required",
        legacy_code="ATTR-REQUIRED",
        name="Required column",
        description="Detects required attribute columns missing from the dataset.",
        category=RuleCategory.ATTRIBUTE,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.attribute.not-null",
        legacy_code="ATTR-NOT_NULL",
        name="Not null",
        description="Detects null values in columns marked non-nullable by the profile.",
        category=RuleCategory.ATTRIBUTE,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.attribute.unique",
        legacy_code="ATTR-UNIQUE",
        name="Unique values",
        description="Detects duplicate values in columns required to be unique.",
        category=RuleCategory.ATTRIBUTE,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.attribute.allowed-values",
        legacy_code="ATTR-ALLOWED_VALUES",
        name="Allowed values",
        description="Detects attribute values outside the configured allowlist.",
        category=RuleCategory.ATTRIBUTE,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.attribute.numeric-range",
        legacy_code="ATTR-NUMERIC_RANGE",
        name="Numeric range",
        description="Detects non-numeric or out-of-range values in numeric columns.",
        category=RuleCategory.ATTRIBUTE,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.attribute.schema-missing-column",
        legacy_code="missing_column",
        name="Schema missing column",
        description="Detects columns required by an AttributeSchema that are absent.",
        category=RuleCategory.ATTRIBUTE,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.attribute.schema-drift",
        legacy_code="schema_drift",
        name="Schema drift",
        description="Detects added or missing columns relative to an AttributeSchema.",
        category=RuleCategory.ATTRIBUTE,
        severity=Severity.WARNING,
    ),
    BuiltinRuleSpec(
        id="core.attribute.schema-null-value",
        legacy_code="null_value",
        name="Schema null value",
        description="Detects nulls in non-nullable AttributeSchema columns.",
        category=RuleCategory.ATTRIBUTE,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.attribute.schema-invalid-type",
        legacy_code="invalid_data_type",
        name="Schema invalid data type",
        description="Detects values whose runtime type mismatches an AttributeSchema.",
        category=RuleCategory.ATTRIBUTE,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.attribute.schema-duplicate-id",
        legacy_code="duplicate_id",
        name="Schema duplicate ID",
        description="Detects duplicate identifiers in an AttributeSchema ID column.",
        category=RuleCategory.ATTRIBUTE,
        severity=Severity.ERROR,
    ),
)

CRS_RULE_SPECS: tuple[BuiltinRuleSpec, ...] = (
    BuiltinRuleSpec(
        id="core.crs.missing-crs",
        legacy_code="META-MISSING_CRS",
        name="Missing CRS",
        description="Detects datasets with no coordinate reference system defined.",
        category=RuleCategory.CRS,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.crs.projected-required",
        legacy_code="META-GEOGRAPHIC_CRS",
        name="Projected CRS required",
        description="Detects geographic CRS datasets when a projected CRS is required.",
        category=RuleCategory.CRS,
        severity=Severity.ERROR,
    ),
    BuiltinRuleSpec(
        id="core.crs.allowed-crs",
        legacy_code="META-DISALLOWED_CRS",
        name="Allowed CRS",
        description="Detects datasets whose CRS is not in the profile allowlist.",
        category=RuleCategory.CRS,
        severity=Severity.ERROR,
    ),
)

COMPLETENESS_RULE_SPECS: tuple[BuiltinRuleSpec, ...] = (
    BuiltinRuleSpec(
        id="core.completeness.non-empty",
        legacy_code="core.completeness.non-empty",
        name="Non-empty dataset",
        description="Checks that the supplied dataset contains at least one item.",
        category=RuleCategory.COMPLETENESS,
        severity=Severity.ERROR,
    ),
)

BUILTIN_RULE_SPECS: tuple[BuiltinRuleSpec, ...] = (
    *GEOMETRY_RULE_SPECS,
    *TOPOLOGY_RULE_SPECS,
    *NETWORK_RULE_SPECS,
    *ATTRIBUTE_RULE_SPECS,
    *CRS_RULE_SPECS,
    *COMPLETENESS_RULE_SPECS,
)

_SPEC_BY_ID: dict[str, BuiltinRuleSpec] = {spec.id: spec for spec in BUILTIN_RULE_SPECS}
_SPEC_BY_CODE: dict[str, BuiltinRuleSpec] = {spec.legacy_code: spec for spec in BUILTIN_RULE_SPECS}


def spec_by_id(rule_id: str) -> BuiltinRuleSpec:
    """Return the built-in specification for ``rule_id``."""
    return _SPEC_BY_ID[rule_id]


def spec_by_code(code: str) -> BuiltinRuleSpec | None:
    """Return the built-in specification for a legacy finding ``code``, if any."""
    return _SPEC_BY_CODE.get(code)


def build_builtin_rule_registry() -> RuleRegistry[object]:
    """Build a framework-free ``RuleRegistry`` containing every built-in rule."""
    registry: RuleRegistry[object] = RuleRegistry()
    for spec in BUILTIN_RULE_SPECS:
        if spec.id == NonEmptyRule.id:
            registry.register(NonEmptyRule(), spec.to_metadata())  # type: ignore[arg-type]
        else:
            registry.register(RegisteredRule(spec), spec.to_metadata())
    return registry
