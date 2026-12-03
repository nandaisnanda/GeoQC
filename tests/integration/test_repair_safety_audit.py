"""Integration tests for non-destructive repair, approval flags, and manifest reproducibility."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from typer.testing import CliRunner

import geoqc
from geoqc.infrastructure.gis.repair_audit import file_sha256, manifest_path_for
from geoqc.interfaces.cli.main import app

SAMPLE_DEFECTS = Path(__file__).parents[2] / "examples" / "sample_defects.gpkg"
RUNNER = CliRunner()


def test_fix_sample_defects_writes_reproducible_verified_manifest(tmp_path: Path) -> None:
    source = tmp_path / "sample_defects.gpkg"
    shutil.copyfile(SAMPLE_DEFECTS, source)
    source_sha_before = file_sha256(source)

    out1 = tmp_path / "run1" / "fixed.gpkg"
    out2 = tmp_path / "run2" / "fixed.gpkg"

    r1 = RUNNER.invoke(app, ["fix", str(source), str(out1), "--layer", "parcels"])
    r2 = RUNNER.invoke(app, ["fix", str(source), str(out2), "--layer", "parcels"])

    assert r1.exit_code == 0, r1.output
    assert r2.exit_code == 0, r2.output
    # Source file is never modified.
    assert file_sha256(source) == source_sha_before

    m1_path = manifest_path_for(out1)
    m2_path = manifest_path_for(out2)
    assert m1_path.exists()
    assert m2_path.exists()

    # Manifest is byte-for-byte reproducible across two independent runs.
    assert m1_path.read_bytes() == m2_path.read_bytes()

    manifest = json.loads(m1_path.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "1.0"
    assert manifest["geoqc_version"] == geoqc.__version__
    assert manifest["input_fingerprint"]["sha256"] == source_sha_before
    assert manifest["input_fingerprint"]["feature_count"] > 0
    assert manifest["rules"]
    assert all("rule_id" in r and "version" in r for r in manifest["rules"])
    assert manifest["verification"]["passed"] is True
    assert manifest["succeeded"] is True
    assert manifest["verification"]["unchanged_feature_count"] >= 1
    assert manifest["manifest_sha256"]

    # High-risk overlap operation was refused without per-operation ID approval.
    overlap_ops = [op for op in manifest["operations"] if op["operation_kind"] == "overlap_removal"]
    assert overlap_ops
    assert all(op["risk"] == "high_risk" for op in overlap_ops)
    assert all(op["approval_status"] == "refused" and not op["applied"] for op in overlap_ops)


def test_fix_cli_approval_flags_gate_high_risk_operations(tmp_path: Path) -> None:
    source = tmp_path / "sample_defects.gpkg"
    shutil.copyfile(SAMPLE_DEFECTS, source)

    # First run with --approve-all-review: HIGH_RISK overlap must STILL be refused.
    out_review = tmp_path / "review" / "fixed.gpkg"
    res_review = RUNNER.invoke(
        app,
        ["fix", str(source), str(out_review), "--layer", "parcels", "--approve-all-review"],
    )
    assert res_review.exit_code == 0, res_review.output
    review_manifest = json.loads(manifest_path_for(out_review).read_text(encoding="utf-8"))
    overlap_ops = [
        op for op in review_manifest["operations"] if op["operation_kind"] == "overlap_removal"
    ]
    assert overlap_ops
    assert all(op["approval_status"] == "refused" and not op["applied"] for op in overlap_ops)

    # Now approve the specific HIGH_RISK operation ID via --approve.
    op_id = overlap_ops[0]["operation_id"]
    out_approved = tmp_path / "approved" / "fixed.gpkg"
    res_approved = RUNNER.invoke(
        app,
        ["fix", str(source), str(out_approved), "--layer", "parcels", "--approve", op_id],
    )
    assert res_approved.exit_code == 0, res_approved.output
    approved_manifest = json.loads(manifest_path_for(out_approved).read_text(encoding="utf-8"))
    approved_overlap = [op for op in approved_manifest["operations"] if op["operation_id"] == op_id]
    assert len(approved_overlap) == 1
    assert approved_overlap[0]["approval_status"] == "approved"
    assert approved_overlap[0]["applied"] is True


def test_fix_cli_refuses_in_place_overwrite(tmp_path: Path) -> None:
    source = tmp_path / "sample_defects.gpkg"
    shutil.copyfile(SAMPLE_DEFECTS, source)
    before = file_sha256(source)

    result = RUNNER.invoke(app, ["fix", str(source), str(source), "--overwrite"])
    assert result.exit_code == 2
    assert file_sha256(source) == before
