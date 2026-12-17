"""Property tests ensuring SAFE repairs preserve area and length within tolerance."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st
from shapely.geometry import LineString, Polygon

from geoqc import RepairConfig, RepairRisk, repair_geometry

_SAFE_ONLY_CONFIG = RepairConfig(
    remove_duplicate_vertices=True,
    duplicate_vertex_tolerance=0.0,
    fix_invalid=False,
    remove_slivers=False,
    resolve_overlaps=False,
    fill_gaps=False,
)

_COORD = st.floats(min_value=-10_000.0, max_value=10_000.0, allow_nan=False, allow_infinity=False)
_SPAN = st.floats(min_value=1.0, max_value=1_000.0, allow_nan=False, allow_infinity=False)


@settings(max_examples=40, deadline=None)
@given(x=_COORD, y=_COORD, width=_SPAN, height=_SPAN)
def test_safe_polygon_duplicate_vertex_repair_preserves_area_and_perimeter(
    x: float, y: float, width: float, height: float
) -> None:
    p0 = (x, y)
    p1 = (x + width, y)
    p2 = (x + width, y + height)
    p3 = (x, y + height)
    polygon = Polygon([p0, p0, p1, p1, p2, p3, p0])

    result = repair_geometry(polygon, _SAFE_ONLY_CONFIG)

    assert all(action.risk is RepairRisk.SAFE for action in result.actions)
    assert abs(result.metrics.area_after - result.metrics.area_before) <= 1e-9
    assert result.metrics.shape_shift <= 1e-9


@settings(max_examples=40, deadline=None)
@given(x=_COORD, y=_COORD, dx=_SPAN, dy=_SPAN)
def test_safe_line_duplicate_vertex_repair_preserves_length(
    x: float, y: float, dx: float, dy: float
) -> None:
    p0 = (x, y)
    p1 = (x + dx, y)
    p2 = (x + dx, y + dy)
    line = LineString([p0, p0, p1, p1, p2, p2])

    result = repair_geometry(line, _SAFE_ONLY_CONFIG)

    assert all(action.risk is RepairRisk.SAFE for action in result.actions)
    import shapely

    after = shapely.from_wkt(result.after_wkt)
    assert abs(after.length - line.length) <= 1e-9
    assert result.metrics.shape_shift <= 1e-9
