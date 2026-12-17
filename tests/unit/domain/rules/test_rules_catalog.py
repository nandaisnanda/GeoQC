"""Verify built-in rule registry, docs/rules-catalog.md parity, and `geoqc rules list`."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from geoqc.domain.rules import Rule, RuleCategory
from geoqc.domain.rules.builtin import (
    ATTRIBUTE_RULE_SPECS,
    BUILTIN_RULE_SPECS,
    CRS_RULE_SPECS,
    GEOMETRY_RULE_SPECS,
    NETWORK_RULE_SPECS,
    TOPOLOGY_RULE_SPECS,
    build_builtin_rule_registry,
)
from geoqc.infrastructure.gis.attribute_rules import ATTRIBUTE_RULE_REGISTRY
from geoqc.infrastructure.gis.crs_rules import CRS_RULE_REGISTRY
from geoqc.infrastructure.gis.geometry_rules import GEOMETRY_RULE_REGISTRY
from geoqc.infrastructure.gis.network_rules import NETWORK_RULE_REGISTRY
from geoqc.infrastructure.gis.topology_registered_rules import TOPOLOGY_RULE_REGISTRY
from geoqc.interfaces.cli.main import app

CATALOG_PATH = Path(__file__).parents[4] / "docs" / "rules-catalog.md"


def _parse_catalog_rows() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for raw_line in CATALOG_PATH.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line.startswith("| `"):
            continue
        cells = [cell.strip().strip("`") for cell in line.strip("|").split("|")]
        rows.append(
            {
                "rule_id": cells[0],
                "legacy_code": cells[1],
                "category": cells[2],
                "finding_kind": cells[3],
                "default_severity": cells[4],
                "version": cells[5],
            }
        )
    return rows


def test_rules_catalog_matches_builtin_registry() -> None:
    catalog_rows = _parse_catalog_rows()
    registry = build_builtin_rule_registry()

    assert len(catalog_rows) == len(registry) == len(BUILTIN_RULE_SPECS)

    catalog_by_id = {row["rule_id"]: row for row in catalog_rows}
    registry_ids = {rule.id for rule in registry}
    assert set(catalog_by_id) == registry_ids

    for rule in registry:
        assert isinstance(rule, Rule)
        meta = registry.metadata(rule.id)
        row = catalog_by_id[rule.id]
        assert row["category"] == rule.category.value
        assert row["default_severity"] == meta.severity.value
        assert row["version"] == meta.version


def test_infrastructure_registries_cover_all_domain_specs() -> None:
    assert {r.id for r in GEOMETRY_RULE_REGISTRY} == {s.id for s in GEOMETRY_RULE_SPECS}
    assert {r.id for r in CRS_RULE_REGISTRY} == {s.id for s in CRS_RULE_SPECS}
    assert {r.id for r in TOPOLOGY_RULE_REGISTRY} == {s.id for s in TOPOLOGY_RULE_SPECS}
    assert {r.id for r in NETWORK_RULE_REGISTRY} == {s.id for s in NETWORK_RULE_SPECS}
    assert {r.id for r in ATTRIBUTE_RULE_REGISTRY} == {s.id for s in ATTRIBUTE_RULE_SPECS}


def test_cli_rules_list_prints_all_registered_rules() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["rules", "list"])
    assert result.exit_code == 0, result.output
    assert "ID" in result.stdout
    assert "VERSION" in result.stdout
    assert "CATEGORY" in result.stdout
    assert "SEVERITY" in result.stdout
    assert "core.geometry.self-intersection" in result.stdout
    assert "core.topology.no-overlap" in result.stdout
    assert "core.crs.missing-crs" in result.stdout
    assert "core.network.dead-end" in result.stdout
    assert "core.attribute.required" in result.stdout

    json_result = runner.invoke(app, ["rules", "list", "--json"])
    assert json_result.exit_code == 0, json_result.output
    payload = json.loads(json_result.stdout)
    assert len(payload) == len(BUILTIN_RULE_SPECS)
    assert all({"id", "version", "category", "severity"} <= set(item) for item in payload)


def test_cli_rules_list_filters_by_category_and_rejects_unknown() -> None:
    runner = CliRunner()
    filtered = runner.invoke(app, ["rules", "list", "--category", "crs", "--json"])
    assert filtered.exit_code == 0, filtered.output
    items = json.loads(filtered.stdout)
    assert len(items) == len(CRS_RULE_SPECS)
    assert {item["category"] for item in items} == {RuleCategory.CRS.value}

    bad = runner.invoke(app, ["rules", "list", "--category", "nonexistent"])
    assert bad.exit_code == 2
