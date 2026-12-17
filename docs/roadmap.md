# Roadmap

Each milestone below required an ADR and acceptance criteria before
implementation. Status reflects the `0.2.0` release (Phase 0).

## Phase 0 — Core toolkit (`0.2.0`)

1. **Foundation** — *done.* Clean Architecture layout ([ADR 0001](adr/0001-clean-architecture-monorepo.md)),
   dependency rules, tooling, Ubuntu + Windows CI across Python 3.12 and 3.13,
   and documentation.
2. **Domain & rule contract** — *done.* Terminology, input/output contracts,
   error model, and versioned rule contract (`FindingKind`, `RuleMetadata`,
   `Provenance`, `Tolerance`, semver validation) defined in `domain/`
   ([ADR 0006](adr/0006-rule-contract.md)).
3. **Core QC engine & topology repair** — *done.* Unified `audit_dataset`
   workflow ([ADR 0005](adr/0005-canonical-dataset-audit.md)), geometry
   validation, CRS consistency, datum-shift and axis-order detection,
   declarative topology and attribute rules, road-network analysis and repair
   (`repair_road_network`, `connect_road_components`), non-destructive geometry
   repair (`repair_geometry`, `RepairSession`), Arrow-based streaming engine
   ([ADR 0002](adr/0002-streaming-engine.md)), automatic engine selection
   ([ADR 0003](adr/0003-auto-engine-detection.md)), parallel streaming
   ([ADR 0004](adr/0004-dataset-level-parallel-streaming.md)), lazy GeoParquet
   I/O, and Hypothesis property tests (`tests/property/`).
4. **CLI & Indonesian presets** — *done.* Everyday commands (`check`, `fix`,
   `audit`, `repair-roads`, `presets`) plus advanced delivery commands (`batch`,
   `html-report`, `crs-scan`, `axis-order`, `datum-shift`), packaged Indonesian
   presets (`bidang-tanah`, `kawasan-hutan`, `konsesi-kawasan-hutan`,
   `batas-administrasi`, `jalan`), auto-selected generic presets, multi-layer
   GeoPackage support, impact summaries, `geoqc_output/` artifacts (issue
   GeoPackage, JSON/HTML reports, `geoqc_fix_log`), and deterministic
   `0`/`1`/`2`/`3` exit codes ([docs/cli.md](cli.md)).
5. **Web workflow** — *done for the shipped slice.* The `apps/web` React client
   integrates with `POST /api/geometry/validate` and topology repair
   preview/apply/undo, including loading, error, empty, responsive, and
   dark-mode states.
6. **API production hardening** — *done for process-local deployment.* Typed
   settings, production-safe authentication, bounded identity-aware rate
   limiting, request correlation, one structured error contract, structured
   redacted logs, bounded low-cardinality metrics, hardened uploads, and
   bounded asynchronous validation jobs are implemented. Rate counters, metrics,
   and jobs are non-durable and not shared across workers;
   [deployment guidance](api.md#deployment-guidance) documents replacement with
   shared external services.

## Next phases (*planned*)

1. **QGIS plugin** — *planned.* Processing provider (`check`, `repair` to a new
   file) and background `QgsTask` runner in `apps/qgis-plugin/`, targeting QGIS
   3.44 LTR and QGIS 4.x (Qt6) via a private Python 3.12+ venv subprocess.
   Design accepted in [ADR 0007](adr/0007-qgis-plugin.md).
2. **Dataset profiling** — *planned.* Automated dataset summaries (geometry
   types, CRS, extent, null/attribute distributions, and baseline drift checks)
   prior to rule-based auditing.
3. **AI assistant** — *planned.* Advisory triage, finding explanations, and
   rule/preset recommendations built on structured findings; strictly advisory
   (never suppresses findings or auto-repairs without user approval).
4. **Raster QC** — *planned.* Quality checks for raster datasets (CRS and grid
   alignment, nodata coverage, band statistics, extent/resolution consistency).

## Operational follow-ups (*planned*)

- Additional committed geospatial fixtures for uncommon drivers and malformed
  files, extending the generated datasets already covered by
  `tests/integration/`.
- Durable distributed job, rate-limit, and metrics backends for horizontally
  scaled API deployments.
