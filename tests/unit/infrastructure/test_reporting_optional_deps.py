"""Verify reporting modules import cleanly without optional report dependencies."""

from __future__ import annotations

import importlib
import sys

import pytest

from geoqc.domain.models import GeographicPoint, QualityReport, QualityReportIssue
from geoqc.domain.rules import Severity

_OPTIONAL_PACKAGES = ("folium", "branca", "branca.element", "jinja2")
_REPORTING_MODULES = (
    "geoqc.infrastructure.reporting",
    "geoqc.infrastructure.reporting.interactive_map",
    "geoqc.infrastructure.reporting.html_report",
    "geoqc.infrastructure.reporting.enterprise_spatial_map",
    "geoqc.infrastructure.reporting.spatial_intelligence_map",
)


def _block_optional_report_deps(monkeypatch: pytest.MonkeyPatch) -> None:
    for module_name in list(sys.modules):
        if any(
            module_name == pkg or module_name.startswith(f"{pkg}.") for pkg in _OPTIONAL_PACKAGES
        ):
            monkeypatch.setitem(sys.modules, module_name, None)
    for pkg in _OPTIONAL_PACKAGES:
        monkeypatch.setitem(sys.modules, pkg, None)
    for module_name in _REPORTING_MODULES:
        monkeypatch.delitem(sys.modules, module_name, raising=False)


def test_reporting_package_imports_without_optional_dependencies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _block_optional_report_deps(monkeypatch)

    reporting = importlib.import_module("geoqc.infrastructure.reporting")
    interactive_map = importlib.import_module("geoqc.infrastructure.reporting.interactive_map")
    html_report = importlib.import_module("geoqc.infrastructure.reporting.html_report")
    enterprise_map = importlib.import_module(
        "geoqc.infrastructure.reporting.enterprise_spatial_map"
    )
    spatial_map = importlib.import_module("geoqc.infrastructure.reporting.spatial_intelligence_map")

    assert reporting.InteractiveMapRenderer is interactive_map.InteractiveMapRenderer
    assert reporting.HtmlReportRenderer is html_report.HtmlReportRenderer
    assert hasattr(enterprise_map, "EnterpriseSpatialMap")
    assert hasattr(spatial_map, "SpatialIntelligenceMap")


def test_interactive_map_render_raises_clear_error_without_folium(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _block_optional_report_deps(monkeypatch)
    interactive_map = importlib.import_module("geoqc.infrastructure.reporting.interactive_map")
    report = QualityReport(
        title="QC",
        dataset_name="parcels.gpkg",
        total_checks=1,
        passed_checks=0,
        issues=(
            QualityReportIssue(
                code="GEO-001",
                title="Self intersection",
                description="Polygon crosses itself.",
                severity=Severity.ERROR,
                category="Geometry",
                recommendation="Repair topology.",
                map_location=GeographicPoint(latitude=-6.1754, longitude=106.8272),
            ),
        ),
    )

    with pytest.raises(ImportError, match=r"geoqc\[report\]"):
        interactive_map.InteractiveMapRenderer().render(report)


def test_html_report_renderer_raises_clear_error_without_jinja2(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _block_optional_report_deps(monkeypatch)
    html_report = importlib.import_module("geoqc.infrastructure.reporting.html_report")

    with pytest.raises(ImportError, match=r"geoqc\[report\]"):
        html_report.HtmlReportRenderer()
