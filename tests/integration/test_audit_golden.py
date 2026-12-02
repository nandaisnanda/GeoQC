"""Golden regression tests ensuring rule registration preserves canonical audit findings."""

from __future__ import annotations

from pathlib import Path

import geoqc
from geoqc.domain.models import DatasetIssue
from geoqc.domain.rules.builtin import build_builtin_rule_registry
from geoqc.infrastructure.gis.profile_loading import load_builtin_preset

SAMPLE_DEFECTS = Path(__file__).parents[2] / "examples" / "sample_defects.gpkg"

GoldenFinding = tuple[str, str, str, str, int | None, int | None, str, str]


def _assert_registered_metadata(issues: tuple[DatasetIssue, ...]) -> None:
    registry = build_builtin_rule_registry()
    for issue in issues:
        assert issue.rule_id is not None
        meta = registry.metadata(issue.rule_id)
        assert issue.rule_version == meta.version


def _signature(issues: tuple[DatasetIssue, ...]) -> list[GoldenFinding]:
    """Extract stable legacy finding fields, ignoring rule metadata additions."""
    return [
        (
            issue.code,
            issue.issue_type,
            issue.severity.value,
            issue.category,
            issue.feature_index,
            issue.related_feature_index,
            issue.title,
            issue.kind.value,
        )
        for issue in issues
    ]


def test_golden_sample_defects_parcels_default() -> None:
    result = geoqc.audit_dataset(SAMPLE_DEFECTS, layer="parcels")

    _assert_registered_metadata(result.issues)
    assert _signature(result.issues) == [
        (
            "GEO-SELF_INTERSECTION",
            "self_intersection",
            "error",
            "geometry",
            1,
            None,
            "Self-intersection",
            "rule_violation",
        ),
    ]


def test_golden_sample_defects_parcels_preset() -> None:
    expected = [
        (
            "GEO-SELF_INTERSECTION",
            "self_intersection",
            "error",
            "geometry",
            1,
            None,
            "Self-intersection",
            "rule_violation",
        ),
        (
            "TOP-NO-OVERLAP",
            "overlap",
            "error",
            "topology",
            0,
            3,
            "Overlapping features",
            "rule_violation",
        ),
    ]

    parcel_result = geoqc.audit_dataset(SAMPLE_DEFECTS, layer="parcels", profile="parcel")
    bidang_result = geoqc.audit_dataset(
        SAMPLE_DEFECTS, layer="parcels", profile=load_builtin_preset("bidang-tanah")
    )

    assert _signature(parcel_result.issues) == expected
    assert _signature(bidang_result.issues) == expected
    _assert_registered_metadata(parcel_result.issues)
    _assert_registered_metadata(bidang_result.issues)


def test_golden_sample_defects_roads_default_and_presets() -> None:
    default_result = geoqc.audit_dataset(SAMPLE_DEFECTS, layer="roads")
    assert _signature(default_result.issues) == []

    road_result = geoqc.audit_dataset(SAMPLE_DEFECTS, layer="roads", profile="road-network")
    assert _signature(road_result.issues) == [
        ("ROAD-DEAD_END", "dead_end", "warning", "network", 1, None, "Dead End", "rule_violation"),
        ("ROAD-DEAD_END", "dead_end", "warning", "network", 3, None, "Dead End", "rule_violation"),
    ]

    jalan_result = geoqc.audit_dataset(
        SAMPLE_DEFECTS, layer="roads", profile=load_builtin_preset("jalan")
    )
    assert _signature(jalan_result.issues) == [
        (
            "ROAD-DEAD_END",
            "dead_end",
            "warning",
            "network",
            1,
            None,
            "Possible undershoot",
            "rule_violation",
        ),
        (
            "ROAD-DEAD_END",
            "dead_end",
            "warning",
            "network",
            3,
            None,
            "Possible undershoot",
            "rule_violation",
        ),
    ]
    _assert_registered_metadata(road_result.issues)
    _assert_registered_metadata(jalan_result.issues)
