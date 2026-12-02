# 0008: Repair safety classification, verification, and audit manifest

Status: Accepted

## Context

GeoQC repairs geometry defects non-destructively into a new output file, but
repair operations had no uniform three-tier risk gate (`SAFE`,
`REVIEW_REQUIRED`, `HIGH_RISK`), no automated post-repair rule verification,
and no deterministic run manifest recording what was approved, applied, and
verified.

## Decision

1. **Three-tier repair risk classification (`RepairRisk`)**:
   - `SAFE`: lossless, shape-preserving cleanup (duplicate-vertex removal).
     Runs automatically without explicit approval.
   - `REVIEW_REQUIRED`: geometry-altering repairs (endpoint snapping, ring
     repair, self-intersection `make_valid`, line splitting/noding). Refused
     unless `--approve-all-review` or per-operation `--approve <id>` is passed.
   - `HIGH_RISK`: destructive or semantic-changing repairs (gap filling,
     overlap removal, sliver removal, CRS reassignment, feature deletion).
     Always refused unless explicitly approved by per-operation ID via
     `--approve <id>`; `--approve-all-review` never unlocks `HIGH_RISK`.
   - Existing `RepairRisk` members (`REVIEW`, `DANGEROUS`, `NOT_REPAIRABLE`)
     remain for backward compatibility with `DatasetIssue` and existing callers.

2. **Non-destructive execution**:
   - Source files are never modified in place. Output must target a different
     path (`output.resolve() != source.resolve()`) and is written atomically
     via a temporary file.

3. **Post-repair verification**:
   - After writing a repaired dataset, the executor re-runs the same rules on
     the output and records before/after finding counts per rule, newly
     introduced findings, and the count of unchanged features (by canonical
     geometry hash).
   - A repair run is marked `succeeded = true` only when verification passes
     (no newly introduced error/critical findings).

4. **Deterministic audit manifest**:
   - Every verified repair writes a JSON manifest (`schema_version = "1.0"`)
     next to the output containing: input fingerprint (file SHA-256 + feature
     count), `geoqc` version, rule IDs and versions, parameters, repair
     operations with risk and approval status, and verification results.
   - Hashed/deterministic sections contain no timestamps, so two runs on the
     same input and options produce byte-identical manifests.

## Consequences

- Every repair action is auditable, reproducible, and gated by explicit user
  consent proportional to risk.
- Domain models (`RepairRisk`, approval policy, verification summary, and
  manifest schema) remain pure Python with zero GIS dependencies.
