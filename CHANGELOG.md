# Changelog

All notable changes to GeoQC are documented here. This project follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- QGIS plugin 0.1.0 in `apps/qgis-plugin/geoqc_qgis` (experimental, QGIS 3.44
  to 4.x). A "GeoQC" Processing provider offers "Check layer" and "Repair to
  new file". On first use the plugin installs `geoqc>=0.2,<1` into a private
  venv in a background task. That first run needs internet access and
  Python 3.12 or newer installed outside QGIS. At startup it checks PyPI and
  offers an Update button for a newer compatible engine.
- `tools/qgis_release/build_zip.py` and `validate_zip.py` build and check the
  plugin zip. See `docs/qgis-release.md`.

## [0.2.0] - 2026-12-17

### Highlights

- `geoqc fix` repairs safe geometry errors into a new file, processes every
  layer of a multi-layer input when `--layer` is omitted, writes a
  `geoqc_fix_log` audit layer, and flags overlaps, gaps, and self-intersecting
  lines for your review. It never edits the source.
- `geoqc check data.shp` works with no options. GeoQC picks a generic preset
  from the layer geometry and prints which one it chose.
- Generic line layers skip road-network checks, so rivers and contours no
  longer get `ROAD-DEAD_END` findings. Use `--preset jalan` for roads.
- Generic polygon layers flag slivers (under 1 m² or very thin) as warnings.
- Indonesian presets ship inside the package: `bidang-tanah`, `kawasan-hutan`,
  `konsesi-kawasan-hutan`, `batas-administrasi`, and `jalan`. Run `geoqc presets` to list them.
- A dataset with no CRS now gets a hint with a suggested CRS, and checks that
  need metres are skipped with a clear reason.
- `geoqc check` writes its issue GeoPackage and HTML report to a
  `geoqc_output` folder next to the input. `--no-output` turns this off.
- `geoqc check` on a multi-layer GeoPackage checks every layer and reports
  each one.
- Check results now end with a verdict line such as
  `FAIL: 2 errors, 1 warning (score 97/100)` and the three most common issue
  codes, plus an affected-area/length impact summary.
- `geoqc --help` lists five everyday commands: check, fix, audit,
  repair-roads, presets. `batch`, `html-report`, `crs-scan`, `axis-order`, and
  `datum-shift` still work and are documented under Advanced commands.

### Security

- Locked dependencies moved to the lowest releases without known advisories:
  certifi 2026.10.19, opentelemetry-api 1.45.2 (`api` extra, CVE-2026-126360),
  and in the web client undici 7.30.1, vite 8.4.4, vitest 5.0.3, and updated
  `cross-spawn`/`minimatch` transitive pins (`npm audit` clean). TypeScript
  in the web client is capped below 7.
- cryptography moved to 50.0.0 for PYSEC-2026-3552 (CVE-2026-69247). Only the
  Linux dev toolchain pulls it in, through twine, keyring, and secretstorage.

### Changed

- `geoqc fix` flags self-intersecting or non-simple lines as `self_intersection`
  for review and leaves their geometry unchanged.
- `geoqc fix` without `--layer` now fixes every layer of a multi-layer input
  into the same GeoPackage and prints one line per layer.
- `geoqc fix` writes a `geoqc_fix_log` layer with one row per touched or
  flagged feature: actions, area before and after, area change, and max shift.
- Road checks report each unconnected endpoint once. `ROAD-DEAD_END` and
  `TOP-NO-DANGLES` on the same endpoint merge into one finding that keeps both
  rule ids in `rule_codes`.
- A road end with no other road within the preset's overshoot/undershoot
  tolerance is now info, not a warning. Info findings no longer count in
  "features with errors" and do not fail the quality gate.
- The CI workflow now runs on Ubuntu and Windows (Python 3.12 and 3.13) and
  includes a core+dev job with no optional extras installed.
- Modular dataset auditing, profile validation, scoring, exports, and legacy wrappers
  now share a single implementation. The historical API entry point re-exports
  the canonical router-based application.
- Disabled checks consistently report `Check not selected by quality profile.`
  Legacy argument and wrapper deprecations are explicitly tested.
- CRS scan baselines and output are now independent of argument ordering, and
  batch discovery rejects unsafe symbolic-link traversal while retaining stable
  per-item messages and aggregate exit-code precedence.
- API errors now carry a safe code, message, and request ID; rate-limit and job
  storage are bounded; queued upload bytes are staged in isolated temporary
  directories; and metrics use fixed status classes plus rate/job-duration data.

### Added

- Built-in geometry, CRS, topology, road-network, and attribute checks are
  registered under the ADR 0006 rule contract (`geoqc.domain.rules.builtin`),
  documented in [docs/rules-catalog.md](docs/rules-catalog.md), and discoverable
  via `geoqc rules list`.
- Repair safety and audit workflow ([ADR 0008](docs/adr/0008-repair-safety-and-audit.md)):
  operations are classified into `SAFE`, `RISKY`, and `UNSAFE` risk tiers with
  explicit approval gates (`--approve-risky`, `--approve-all`), post-repair
  verification, and deterministic repair audit manifests on `geoqc fix`.
- Findings now carry `kind`, `rule_version` and `provenance`. JSON issues add
  `kind`, `rule_version` and `provenance` (`origin`, `source`) after the
  existing keys. GeoPackage issue layers add `kind`, `rule_version`,
  `provenance_origin` and `provenance_source` after the existing columns. The
  HTML report shows kind, rule version and source on each issue. Existing
  fields are unchanged. Values default to `rule_violation`, `1.0.0` and
  built-in/geoqc.
- Unconnected road ends graded info are tagged `contextual_inconsistency`.
- Rule contract in `geoqc.domain.rules`: `FindingKind`, `Tolerance`,
  `Provenance`, `ProvenanceOrigin` and `RuleMetadata` (semver `version`,
  default `1.0.0`). `RuleFinding` and `AuditIssue` gain a `kind` field that
  defaults to `RULE_VIOLATION`, and `AuditIssue` gains `rule_version` and
  `provenance`. `RuleRegistry.register()` accepts optional metadata and
  validates semver; `RuleRegistry.metadata()` reads it back. The `Rule`
  protocol and `AuditIssue.to_dict()` output are unchanged. See ADR 0006.
- Impact summary (affected area/length in metric units) in `geoqc check`, JSON,
  and HTML reports.
- Synthetic recall benchmark suite and accepted QGIS plugin architecture
  decision ([ADR 0007](docs/adr/0007-qgis-plugin.md)).
- `examples/sample_defects.gpkg`, a 120 KB quick-start dataset with known
  self-intersection, sliver, overlap, and disconnected-road defects.
- Typed API configuration; API-key/Bearer authentication; process-local rate
  limiting; request correlation; structured, redacted logs; bounded metrics;
  and asynchronous validation jobs with retention and cleanup.
- Delivery CLI commands for CRS consistency scanning, datum-shift detection,
  axis-order detection, deterministic recursive batch auditing, and atomic
  self-contained HTML reports, with JSON output and stable `0`/`1`/`2`/`3`
  exit codes.

- Public `geoqc.audit_dataset()` workflow with deterministic dataset metadata,
  geometry/CRS/schema/topology/spatial check results, actionable skipped-check
  reasons, normalized issue details, and automatic streaming engine selection.
- `geoqc audit` now consumes the unified workflow while preserving folder and
  recursive discovery, multiprocessing, benchmarking, and exit codes.

- Phase-2 declarative topology rules for boundary matching, line connectivity,
  overshoot/undershoot, allowed geometry types, multipart restrictions, acute
  angles, minimum segment/vertex distances, touch/intersect/cover predicates,
  attribute-driven overlap policies, and precision-grid validation.

- Unified `audit_file`, `audit_geodataframe`, `audit_layers`, and
  `run_quality_workflow` APIs covering geometry, topology, CRS, and attribute
  checks through one versioned result contract.
- Shareable JSON/YAML quality profiles, stable issue fingerprints with optional
  business feature IDs, weighted explainable scoring, quality gates, repair
  plans with conflict detection, atomic issue GeoPackages, and one-call
  JSON/HTML reports.
- `geoqc check` profile-driven CLI workflow with issue/report outputs and
  conventional pass/fail/error exit codes.

- Public `repair_road_network` API with conservative endpoint snapping, full
  intersection noding, and source-feature provenance.
- Public `connect_road_components` API with endpoint-based component detection,
  minimum-length connector planning, and an optional maximum connection distance.
- Safe `geoqc repair-roads` file workflow with attribute preservation, atomic
  GeoPackage output, CRS/layer/size validation, overwrite protection, and an
  optional JSON report.
- Hypothesis property tests in `tests/property` run every registered check on
  dirty geometry: self-intersections, unclosed rings, empty and NaN geometry,
  duplicate vertices, extreme coordinates, and mixed-type layers. Set
  `HYPOTHESIS_PROFILE=ci` for the smaller derandomized CI profile.

### Fixed

- Optional `report` dependencies (`folium`, `branca`, `jinja2`) are now
  lazy-imported inside reporting adapters with an error pointing to
  `pip install "geoqc[report]"`, so core+dev installs collect and run `pytest`
  without optional extras.
- `geoqc check` and `geoqc audit` no longer report a bare PASS on line layers
  run without road checks. The terminal prints `PASS (road checks skipped)`,
  the JSON report adds `"road_checks_skipped": true`, and the HTML report shows
  a note to rerun with `--preset jalan`.
- `geoqc check` on an unsupported format such as `.csv` prints only the
  format error, without the preceding `Preset:` line.
- Default audits now report exact duplicate feature geometry as
  `TOP-NO-DUPLICATE` and all audit CLI paths use the canonical quality gate.

- Road analysis now inspects every `MultiLineString` part instead of only the
  longest part and reports unnoded crossings and T-junctions.

- Overlap and gap checks no longer crash with a GEOS `TopologyException` when a
  layer contains an invalid polygon. Invalid features are skipped there and
  still reported by the geometry checks.

- Duplicate, `must_be_inside`, and `must_cover` checks no longer segfault the
  Python process on a line with only NaN coordinates. Cross-feature checks now
  skip NaN coordinates and buffers that overflow near the float limit, and the
  geometry check reports those features as invalid.
- `must_not_intersect`, `boundary_must_match`, `attribute_overlap`,
  `no_overshoot_undershoot`, and the UTM CRS suggestion no longer raise GEOS
  `TopologyException` on invalid geometry. `must_not_intersect` still reports
  the violation, located at the source feature.
- Topology rules accept empty lines and rings, `GeometryCollection` features,
  empty layers, and lines whose length underflows. `precision_grid` skips
  coordinates it cannot snap.
- The road preset reports each non-line feature as `GEO-UNEXPECTED-TYPE`.
  Before, one stray point aborted the audit with `ValueError`.
- Streaming audits report WKB that fails to parse (unclosed rings, one-point
  lines) as `invalid_geometry` and keep processing the chunk.
- A configured `id_column` that is missing from the data is reported once as a
  critical `ATTR-REQUIRED` finding, and row indexes are used as feature ids.
  Before, the audit raised `ValueError`.
- A self-intersecting polygon is reported only as `GEO-SELF_INTERSECTION`, not
  also as generic invalid geometry or a below-minimum area.
- An `attribute_overlap` rule whose column is missing from the data is skipped
  and reported as a critical `ATTR-REQUIRED` finding instead of raising
  `ValueError` in `audit_geodataframe`.
- The duplicate check no longer raises a GEOS error on collections of collapsed
  rings, the road analyzer skips lines whose buffer overflows near the float
  limit, and `boundary_must_match` skips points, which have no boundary.

### Removed

- Run outputs under `testdata/` (`geoqc_output/`, repaired GeoPackages and their
  report) are no longer tracked in git. The `.gitignore` now covers
  `geoqc_output/`, `*_repaired.gpkg`, `*_report.json`, `*_report.html` and
  `*_issues.gpkg`.

## [0.1.0] - 2026-07-26

### Added

- Initial typed geometry-validation API and clean-architecture project layout.
- CRS, datum-shift, axis-order, attribute, rule-engine, batch, and reporting
  building blocks.
- Intelligent topology repair: minimal-change fixes for self-intersections,
  invalid rings, duplicate vertices, and slivers on a single geometry, plus
  cross-feature overlap resolution (deterministic erase policy) and enclosed-gap
  filling on a coverage. Every result keeps before/after WKT, an action audit
  trail, and shape-shift/area metrics; a stateful `RepairSession` adds
  preview, apply, and undo. New public API `repair_geometry`,
  `repair_geometries`, `open_repair_session`, and `RepairConfig`; a bounded HTTP
  preview endpoint preserves attributes/CRS; and the web client adds
  Preview/Apply/Undo plus repaired-GeoJSON/report downloads. Includes unit and
  integration tests and complete topology-repair/API documentation.
- Lazy GeoParquet scans with column projection, Arrow predicate pushdown,
  bounded readahead, and Streaming Engine compatibility.
- Atomic bounded-memory GeoParquet writer with GeoParquet 1.1 metadata,
  compression/row-group tuning, tests, cross-format benchmark, and usage guide.
- Optional low-overhead, process-local audit benchmarking for runtime, CPU,
  memory, feature/geometry/rule counts, selected engine, chunk size, and worker
  count.
- Self-contained HTML and JSON benchmark reports plus Markdown reports with a
  Mermaid chart.
- CLI benchmark controls, modular no-op recorder, tests, overhead harness, and
  complete benchmark documentation.

- Automatic, resource-aware selection between GeoPandas and the Streaming Engine, with bounded profiling, decision logging, and cross-engine parity tests.
- Memory-aware dataset-level parallel streaming with deterministic aggregation,
  isolated failures, CLI folder audits, progress events, and `1`/`2`/`4`/`8`
  worker benchmark tooling.

- Modular, Arrow-based Streaming Engine with independent readers, iterator,
  processors, and bounded result collectors.
- Chunked GeoPackage, Shapefile, GeoJSON, and GeoParquet support plus parity,
  integration, error-path tests, and a manual memory benchmark.
- `SECURITY.md`, `CODE_OF_CONDUCT.md`, and `CITATION.cff`.
- GitHub issue forms (bug report, feature request), pull request template,
  CI workflow (lint, type check, test, dependency audit across the Python
  matrix and the web client), a PyPI trusted-publishing release workflow,
  and Dependabot configuration for `uv`, `npm`, and GitHub Actions.
- `docs/cli.md`, `docs/api.md`, `docs/faq.md`, and `docs/release-checklist.md`,
  closing every documentation link previously referenced from `README.md`
  and `CONTRIBUTING.md`.
- CI/PyPI/license badges in `README.md`.
- `GEOQC_ENVIRONMENT=production` now disables `/docs`, `/redoc`, and
  `/openapi.json` on the optional API; `GEOQC_LOG_LEVEL` now configures
  logging at API startup. Both were previously documented in `.env.example`
  but unused.
- `apps/web` `npm run check` script (lint + build + test), matching the
  command already referenced by `CONTRIBUTING.md` and `README.md`.

### Changed

- Translated `docs/index.md`, `docs/architecture.md`, `docs/development.md`,
  `docs/roadmap.md`, `docs/datum-shift-detector.md`,
  `docs/axis-order-detector.md`, `docs/batch-processing.md`,
  `docs/html-report.md`, and `docs/adr/*` from Indonesian to English, and
  updated `docs/index.md` / `docs/roadmap.md` to reflect the features
  actually shipped in `0.1.0` instead of a pre-implementation state.
- The FastAPI app now reports `geoqc.__version__` instead of a hardcoded
  literal, so the version is defined in one place
  (`src/geoqc/__init__.py`) and read everywhere else.
- Removed the redundant `License :: OSI Approved :: MIT License` classifier
  from `pyproject.toml` now that the SPDX `license = "MIT"` expression is
  used.

### Removed

- Empty, unused stub files that were shipping as 0-byte modules in the
  built wheel: `src/geoqc/infrastructure/reporting/export.py` and
  `src/geoqc/interfaces/cli/workflow.py`, along with their empty test and
  documentation placeholders.

### Security

- Restricted archive members, upload formats, request sizes, dataset
  complexity, and client-visible exception details.
- The optional API's interactive documentation can now be disabled in
  production via `GEOQC_ENVIRONMENT=production`.

[Unreleased]: https://github.com/nandaisnanda/GeoQC/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/nandaisnanda/GeoQC/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/nandaisnanda/GeoQC/releases/tag/v0.1.0
