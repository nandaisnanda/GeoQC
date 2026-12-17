# Built-in Rules Catalog

This catalog is the canonical inventory of every built-in GeoQC quality rule
registered under the [ADR 0006](adr/0006-rule-contract.md) rule contract.

Every built-in rule carries a stable `rule_id`, semver `version`, `category`,
default `severity`, default `finding_kind`, and `built-in` provenance while
preserving legacy `code` values (`GEO-*`, `TOP-*`, `ROAD-*`, `ATTR-*`,
`META-*`) for backward compatibility.

| rule_id | legacy_code | category | finding_kind | default_severity | version | parameters_tolerance | current_file |
|---|---|---|---|---|---|---|---|
| `core.geometry.invalid-geometry` | `GEO-INVALID_GEOMETRY` | `geometry` | `rule_violation` | `error` | `1.0.0` | — | `src/geoqc/infrastructure/gis/shapely_geometry_validator.py`, `src/geoqc/infrastructure/gis/finding_builders.py` |
| `core.geometry.empty-geometry` | `GEO-EMPTY_GEOMETRY` | `geometry` | `rule_violation` | `error` | `1.0.0` | — | `src/geoqc/infrastructure/gis/shapely_geometry_validator.py`, `src/geoqc/infrastructure/gis/finding_builders.py` |
| `core.geometry.self-intersection` | `GEO-SELF_INTERSECTION` | `geometry` | `rule_violation` | `error` | `1.0.0` | — | `src/geoqc/infrastructure/gis/shapely_geometry_validator.py`, `src/geoqc/infrastructure/gis/finding_builders.py` |
| `core.geometry.ring-error` | `GEO-RING_ERROR` | `geometry` | `rule_violation` | `error` | `1.0.0` | — | `src/geoqc/infrastructure/gis/shapely_geometry_validator.py`, `src/geoqc/infrastructure/gis/finding_builders.py` |
| `core.geometry.duplicate-vertex` | `GEO-DUPLICATE_VERTEX` | `geometry` | `rule_violation` | `warning` | `1.0.0` | — | `src/geoqc/infrastructure/gis/shapely_geometry_validator.py`, `src/geoqc/infrastructure/gis/finding_builders.py` |
| `core.geometry.unexpected-type` | `GEO-UNEXPECTED-TYPE` | `geometry` | `rule_violation` | `error` | `1.0.0` | `expected_geometry_types` | `src/geoqc/infrastructure/gis/dataset_checks.py`, `src/geoqc/infrastructure/gis/finding_builders.py` |
| `core.topology.no-overlap` | `TOP-NO-OVERLAP` | `topology` | `rule_violation` | `error` | `1.0.0` | `tolerance` (area, CRS units) | `src/geoqc/infrastructure/gis/finding_builders.py`, `src/geoqc/infrastructure/gis/topology_service.py` |
| `core.topology.no-gap` | `TOP-NO-GAP` | `topology` | `rule_violation` | `warning` | `1.0.0` | `tolerance` (max gap area) | `src/geoqc/infrastructure/gis/finding_builders.py`, `src/geoqc/infrastructure/gis/topology_service.py` |
| `core.topology.no-duplicate` | `TOP-NO-DUPLICATE` | `topology` | `rule_violation` | `warning` | `1.0.0` | `tolerance` (distance; baseline audit uses `error`) | `src/geoqc/infrastructure/gis/finding_builders.py`, `src/geoqc/infrastructure/gis/topology_service.py` |
| `core.topology.minimum-area` | `TOP-MINIMUM-AREA` | `topology` | `rule_violation` | `warning` | `1.0.0` | `minimum_area` (CRS area units) | `src/geoqc/infrastructure/gis/finding_builders.py`, `src/geoqc/infrastructure/gis/topology_service.py` |
| `core.topology.sliver` | `TOP-SLIVER` | `topology` | `rule_violation` | `warning` | `1.0.0` | `minimum_area=1.0 m²`, `compactness=0.05` | `src/geoqc/infrastructure/gis/finding_builders.py`, `src/geoqc/infrastructure/gis/dataset_audit.py` |
| `core.topology.must-be-inside` | `TOP-MUST_BE_INSIDE` | `topology` | `rule_violation` | `error` | `1.0.0` | `reference_layer`, `tolerance` | `src/geoqc/infrastructure/gis/finding_builders.py`, `src/geoqc/infrastructure/gis/topology_service.py` |
| `core.topology.must-not-intersect` | `TOP-MUST_NOT_INTERSECT` | `topology` | `rule_violation` | `error` | `1.0.0` | `reference_layer` | `src/geoqc/infrastructure/gis/finding_builders.py`, `src/geoqc/infrastructure/gis/topology_service.py` |
| `core.topology.boundary-must-match` | `TOP-BOUNDARY-MUST-MATCH` | `topology` | `rule_violation` | `error` | `1.0.0` | `reference_layer`, `tolerance` | `src/geoqc/infrastructure/gis/topology_network_rules.py` |
| `core.topology.no-dangles` | `TOP-NO-DANGLES` | `topology` | `rule_violation` | `error` | `1.0.0` | `tolerance` (`contextual_inconsistency` if info road end) | `src/geoqc/infrastructure/gis/topology_network_rules.py` |
| `core.topology.endpoint-must-connect` | `TOP-ENDPOINT-MUST-CONNECT` | `topology` | `rule_violation` | `error` | `1.0.0` | `tolerance` | `src/geoqc/infrastructure/gis/topology_network_rules.py` |
| `core.topology.no-overshoot-undershoot` | `TOP-NO-OVERSHOOT-UNDERSHOOT` | `topology` | `rule_violation` | `error` | `1.0.0` | `tolerance` | `src/geoqc/infrastructure/gis/topology_network_rules.py` |
| `core.topology.allowed-geometry-type` | `TOP-ALLOWED-GEOMETRY-TYPE` | `topology` | `rule_violation` | `error` | `1.0.0` | `allowed_geometry_types` | `src/geoqc/infrastructure/gis/topology_geometry_rules.py` |
| `core.topology.singlepart-only` | `TOP-SINGLEPART-ONLY` | `topology` | `rule_violation` | `error` | `1.0.0` | — | `src/geoqc/infrastructure/gis/topology_geometry_rules.py` |
| `core.topology.no-spikes` | `TOP-NO-SPIKES` | `topology` | `rule_violation` | `error` | `1.0.0` | `minimum_angle` (degrees) | `src/geoqc/infrastructure/gis/topology_geometry_rules.py` |
| `core.topology.minimum-segment-length` | `TOP-MINIMUM-SEGMENT-LENGTH` | `topology` | `rule_violation` | `error` | `1.0.0` | `minimum_length` | `src/geoqc/infrastructure/gis/topology_geometry_rules.py` |
| `core.topology.minimum-vertex-distance` | `TOP-MINIMUM-VERTEX-DISTANCE` | `topology` | `rule_violation` | `error` | `1.0.0` | `minimum_distance` | `src/geoqc/infrastructure/gis/topology_geometry_rules.py` |
| `core.topology.must-touch` | `TOP-MUST-TOUCH` | `topology` | `rule_violation` | `error` | `1.0.0` | `reference_layer` | `src/geoqc/infrastructure/gis/topology_relation_rules.py` |
| `core.topology.must-intersect` | `TOP-MUST-INTERSECT` | `topology` | `rule_violation` | `error` | `1.0.0` | `reference_layer` | `src/geoqc/infrastructure/gis/topology_relation_rules.py` |
| `core.topology.must-cover` | `TOP-MUST-COVER` | `topology` | `rule_violation` | `error` | `1.0.0` | `reference_layer`, `tolerance` | `src/geoqc/infrastructure/gis/topology_relation_rules.py` |
| `core.topology.attribute-overlap` | `TOP-ATTRIBUTE-OVERLAP` | `topology` | `rule_violation` | `error` | `1.0.0` | `attribute_column`, `overlap_policy`, `tolerance` | `src/geoqc/infrastructure/gis/topology_relation_rules.py` |
| `core.topology.precision-grid` | `TOP-PRECISION-GRID` | `topology` | `rule_violation` | `error` | `1.0.0` | `precision_grid_size`, `tolerance` | `src/geoqc/infrastructure/gis/topology_relation_rules.py` |
| `core.network.dead-end` | `ROAD-DEAD_END` | `network` | `rule_violation` | `warning` | `1.0.0` | `duplicate_tolerance` (`contextual_inconsistency` if info road end) | `src/geoqc/infrastructure/gis/road_network_analysis.py`, `src/geoqc/infrastructure/gis/finding_builders.py` |
| `core.network.dangling-road` | `ROAD-DANGLING_ROAD` | `network` | `rule_violation` | `warning` | `1.0.0` | `dangling_length_threshold` | `src/geoqc/infrastructure/gis/road_network_analysis.py`, `src/geoqc/infrastructure/gis/finding_builders.py` |
| `core.network.broken-connection` | `ROAD-BROKEN_CONNECTION` | `network` | `rule_violation` | `warning` | `1.0.0` | `connection_tolerance` | `src/geoqc/infrastructure/gis/road_network_analysis.py`, `src/geoqc/infrastructure/gis/finding_builders.py` |
| `core.network.unnoded-intersection` | `ROAD-UNNODED_INTERSECTION` | `network` | `rule_violation` | `warning` | `1.0.0` | `duplicate_tolerance` | `src/geoqc/infrastructure/gis/road_network_analysis.py`, `src/geoqc/infrastructure/gis/finding_builders.py` |
| `core.network.duplicate-segment` | `ROAD-DUPLICATE_SEGMENT` | `network` | `rule_violation` | `warning` | `1.0.0` | `duplicate_tolerance`, `duplicate_overlap_ratio` | `src/geoqc/infrastructure/gis/road_network_analysis.py`, `src/geoqc/infrastructure/gis/finding_builders.py` |
| `core.network.loop-error` | `ROAD-LOOP_ERROR` | `network` | `rule_violation` | `warning` | `1.0.0` | `max_loop_length` | `src/geoqc/infrastructure/gis/road_network_analysis.py`, `src/geoqc/infrastructure/gis/finding_builders.py` |
| `core.attribute.required` | `ATTR-REQUIRED` | `attribute` | `rule_violation` | `error` | `1.0.0` | `column` (`critical` if `id_column` or topology rule column) | `src/geoqc/infrastructure/gis/dataset_checks.py` |
| `core.attribute.not-null` | `ATTR-NOT_NULL` | `attribute` | `rule_violation` | `error` | `1.0.0` | `column` | `src/geoqc/infrastructure/gis/dataset_checks.py` |
| `core.attribute.unique` | `ATTR-UNIQUE` | `attribute` | `rule_violation` | `error` | `1.0.0` | `column` | `src/geoqc/infrastructure/gis/dataset_checks.py` |
| `core.attribute.allowed-values` | `ATTR-ALLOWED_VALUES` | `attribute` | `rule_violation` | `error` | `1.0.0` | `column`, `allowed_values` | `src/geoqc/infrastructure/gis/dataset_checks.py` |
| `core.attribute.numeric-range` | `ATTR-NUMERIC_RANGE` | `attribute` | `rule_violation` | `error` | `1.0.0` | `column`, `minimum`, `maximum` | `src/geoqc/infrastructure/gis/dataset_checks.py` |
| `core.attribute.schema-missing-column` | `missing_column` | `attribute` | `rule_violation` | `error` | `1.0.0` | `AttributeSchema.columns` | `src/geoqc/infrastructure/gis/pandas_attribute_scanner.py` |
| `core.attribute.schema-drift` | `schema_drift` | `attribute` | `rule_violation` | `warning` | `1.0.0` | `AttributeSchema.columns` | `src/geoqc/infrastructure/gis/pandas_attribute_scanner.py` |
| `core.attribute.schema-null-value` | `null_value` | `attribute` | `rule_violation` | `error` | `1.0.0` | `AttributeColumnSchema.nullable` | `src/geoqc/infrastructure/gis/pandas_attribute_scanner.py` |
| `core.attribute.schema-invalid-type` | `invalid_data_type` | `attribute` | `rule_violation` | `error` | `1.0.0` | `AttributeColumnSchema.data_type` | `src/geoqc/infrastructure/gis/pandas_attribute_scanner.py` |
| `core.attribute.schema-duplicate-id` | `duplicate_id` | `attribute` | `rule_violation` | `error` | `1.0.0` | `AttributeSchema.id_column` | `src/geoqc/infrastructure/gis/pandas_attribute_scanner.py` |
| `core.crs.missing-crs` | `META-MISSING_CRS` | `crs` | `rule_violation` | `error` | `1.0.0` | `require_crs` (`warning` when `require_crs=False`) | `src/geoqc/infrastructure/gis/dataset_checks.py`, `src/geoqc/infrastructure/gis/crs_analysis.py` |
| `core.crs.projected-required` | `META-GEOGRAPHIC_CRS` | `crs` | `rule_violation` | `error` | `1.0.0` | `require_projected_crs` | `src/geoqc/infrastructure/gis/dataset_checks.py` |
| `core.crs.allowed-crs` | `META-DISALLOWED_CRS` | `crs` | `rule_violation` | `error` | `1.0.0` | `allowed_crs` | `src/geoqc/infrastructure/gis/dataset_checks.py` |
| `core.completeness.non-empty` | `core.completeness.non-empty` | `completeness` | `rule_violation` | `error` | `1.0.0` | — | `src/geoqc/domain/rules/examples/non_empty.py` |
