"""주간 그림 SVG 테스트 (SPEC F18)."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from pipeline.svgchart import line_chart_svg

SVG_NS = "{http://www.w3.org/2000/svg}"


def test_svgchart_valid_xml_contains_source() -> None:
    points = [("2026-11-30", 42.0), ("2026-12-07", 55.5), ("2026-12-14", 38.2)]
    svg = line_chart_svg(points, "등산 관심도", "네이버 데이터랩 검색어 트렌드")
    root = ET.fromstring(svg)
    assert root.tag == f"{SVG_NS}svg"
    assert root.get("width") == "900" and root.get("height") == "360"
    texts = "".join(root.itertext())
    assert "네이버 데이터랩 검색어 트렌드" in texts
    assert "2026-11-30" in texts and "2026-12-14" in texts
    assert root.find(f"{SVG_NS}polyline") is not None
    assert "Apple SD Gothic Neo" in svg


def test_svgchart_single_point_is_valid() -> None:
    svg = line_chart_svg([("2026-12-14", 10.0)], "등산 관심도", "출처")
    root = ET.fromstring(svg)
    assert root.find(f"{SVG_NS}polyline") is None
    assert root.find(f"{SVG_NS}circle") is not None


def test_svgchart_flat_series_does_not_divide_by_zero() -> None:
    svg = line_chart_svg([("2026-12-01", 5.0), ("2026-12-02", 5.0)], "제목", "출처")
    ET.fromstring(svg)


def test_svgchart_escapes_special_characters() -> None:
    svg = line_chart_svg([("2026-12-01", 1.0), ("2026-12-02", 2.0)], "A < B & C", "출처 <x>")
    root = ET.fromstring(svg)
    assert "A < B & C" in "".join(root.itertext())


def test_svgchart_empty_points_raises_value_error() -> None:
    with pytest.raises(ValueError):
        line_chart_svg([], "제목", "출처")
