"""주간 리포트 그림용 단순 꺾은선 SVG (표준 라이브러리만, SPEC F18).

Notion 초안의 관심도 그림에 쓴다. 값 축은 네이버 데이터랩 검색어 트렌드 지수이며,
조회수 · 구독자 같은 채널 숫자는 그리지 않는다. 글꼴은 맥 한글 글꼴을 먼저 쓴다.
"""

from __future__ import annotations

from xml.sax.saxutils import escape

WIDTH = 900
HEIGHT = 360
FONT = "Apple SD Gothic Neo, sans-serif"
_LEFT = 70.0
_RIGHT = 40.0
_TOP = 70.0
_BOTTOM = 60.0
_COLOR_LINE = "#2563EB"
_COLOR_AXIS = "#9CA3AF"
_COLOR_TEXT = "#111827"
_COLOR_MUTED = "#6B7280"


def line_chart_svg(points: list[tuple[str, float]], title: str, source: str) -> str:
    """날짜별 값을 꺾은선 SVG 문자열로 그린다.

    Args:
        points: (날짜 문자열, 값) 목록. 날짜 순서대로 들어온다고 가정한다.
        title: 그림 맨 위 제목.
        source: 출처 문구(오른쪽 아래에 작게 쓴다).

    Returns:
        독립 실행 가능한 SVG 문서 문자열.

    Raises:
        ValueError: points 가 비었을 때.
    """
    if not points:
        raise ValueError("points 가 비었다 — 그림을 그릴 수 없다")
    count = len(points)
    values = [value for _, value in points]
    low, high = min(values), max(values)
    if high == low:
        low, high = low - 1.0, high + 1.0
    plot_w = WIDTH - _LEFT - _RIGHT
    plot_h = HEIGHT - _TOP - _BOTTOM
    axis_y = _TOP + plot_h

    coords: list[tuple[float, float]] = []
    for index, (_, value) in enumerate(points):
        x = _LEFT + plot_w / 2 if count == 1 else _LEFT + plot_w * index / (count - 1)
        y = _TOP + plot_h * (high - value) / (high - low)
        coords.append((x, y))

    parts: list[str] = [
        (f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
        f'viewBox="0 0 {WIDTH} {HEIGHT}" font-family="{FONT}">'),
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="#FFFFFF"/>',
        (f'<text x="{_LEFT:.0f}" y="36" font-size="22" font-weight="bold" fill="{_COLOR_TEXT}">'
        f"{escape(title)}</text>"),
        (f'<line x1="{_LEFT:.0f}" y1="{_TOP:.0f}" x2="{_LEFT:.0f}" y2="{axis_y:.0f}" '
        f'stroke="{_COLOR_AXIS}"/>'),
        (f'<line x1="{_LEFT:.0f}" y1="{axis_y:.0f}" x2="{WIDTH - _RIGHT:.0f}" y2="{axis_y:.0f}" '
        f'stroke="{_COLOR_AXIS}"/>'),
    ]
    for label_value, y in ((high, _TOP), ((high + low) / 2, _TOP + plot_h / 2), (low, axis_y)):
        parts.append(
            f'<text x="{_LEFT - 10:.0f}" y="{y + 5:.1f}" font-size="13" text-anchor="end" '
            f'fill="{_COLOR_MUTED}">{label_value:.0f}</text>'
        )
    if count > 1:
        line = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
        parts.append(f'<polyline points="{line}" fill="none" stroke="{_COLOR_LINE}" stroke-width="3"/>')
    last_x, last_y = coords[-1]
    parts.append(f'<circle cx="{last_x:.1f}" cy="{last_y:.1f}" r="5" fill="{_COLOR_LINE}"/>')
    first_x, _ = coords[0]
    parts.append(
        f'<text x="{first_x:.1f}" y="{axis_y + 24:.0f}" font-size="13" text-anchor="start" '
        f'fill="{_COLOR_MUTED}">{escape(points[0][0])}</text>'
    )
    if count > 1:
        parts.append(
            f'<text x="{last_x:.1f}" y="{axis_y + 24:.0f}" font-size="13" text-anchor="end" '
            f'fill="{_COLOR_MUTED}">{escape(points[-1][0])}</text>'
        )
    parts.append(
        f'<text x="{WIDTH - 20}" y="{HEIGHT - 14}" font-size="12" text-anchor="end" '
        f'fill="{_COLOR_MUTED}">{escape(source)}</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts)
