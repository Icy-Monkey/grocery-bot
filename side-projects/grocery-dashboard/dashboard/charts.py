"""Hand-built SVG/HTML charts. One series each, so one color (--series-1), no legend.

Mark specs (from the data-viz guidance): columns at most 24px wide with a 4px
rounded data end and a square base on one baseline; recessive grid; a native
hover tooltip (<title>) on a hit target bigger than the mark; a table view
next to every chart (rendered by render.py).
"""

from collections.abc import Sequence
from html import escape

BAR_MAX = 24
RADIUS = 4


def nice_max(value: int) -> int:
    """Round an axis maximum up to 1, 2 or 5 times a power of ten (in cents)."""
    if value <= 0:
        return 100  # an empty chart still gets a $1.00 axis
    magnitude = 1
    while magnitude * 10 <= value:
        magnitude *= 10
    for step in (1, 2, 5, 10):
        if value <= step * magnitude:
            return step * magnitude
    return 10 * magnitude


def column_path(x: float, base: float, width: float, height: float) -> str:
    """A column growing up from `base`, rounded on top, square at the baseline."""
    r = min(RADIUS, height, width / 2)
    top = base - height
    return (
        f"M{x:.1f},{base:.1f} V{top + r:.1f} Q{x:.1f},{top:.1f} {x + r:.1f},{top:.1f} "
        f"H{x + width - r:.1f} Q{x + width:.1f},{top:.1f} {x + width:.1f},{top + r:.1f} "
        f"V{base:.1f} Z"
    )


def column_chart(
    points: Sequence[tuple[str, int, str]],
    money: callable,
    *,
    title: str,
    width: int = 940,
    height: int = 240,
) -> str:
    """A column chart. points = (axis label, cents, tooltip label)."""
    left, right, top, bottom = 56, 8, 12, 28
    plot_w, plot_h = width - left - right, height - top - bottom
    base = top + plot_h
    axis_max = nice_max(max((cents for _, cents, _ in points), default=0))
    band = plot_w / max(len(points), 1)
    bar_w = min(BAR_MAX, band * 0.6)

    parts = [
        f'<svg class="chart" viewBox="0 0 {width} {height}" width="{width}" role="img" '
        f'aria-label="{escape(title)}" preserveAspectRatio="xMidYMid meet">'
    ]
    for fraction in (0, 0.5, 1):  # recessive grid: baseline, middle, top
        y = base - plot_h * fraction
        parts.append(f'<line class="grid" x1="{left}" x2="{width - right}" y1="{y:.1f}" y2="{y:.1f}"/>')
        parts.append(
            f'<text class="axis" x="{left - 8}" y="{y + 4:.1f}" text-anchor="end">'
            f"{escape(money(round(axis_max * fraction)))}</text>"
        )
    for index, (label, cents, tooltip) in enumerate(points):
        x = left + band * index + (band - bar_w) / 2
        bar_h = plot_h * cents / axis_max if axis_max else 0
        tip = escape(f"{tooltip}: {money(cents)}")
        parts.append(f'<g class="mark"><title>{tip}</title>')
        parts.append(  # invisible hit target: the whole band, easier to hover than the bar
            f'<rect class="hit" x="{left + band * index:.1f}" y="{top}" width="{band:.1f}" height="{plot_h}"/>'
        )
        if cents > 0:
            parts.append(f'<path class="bar" d="{column_path(x, base, bar_w, max(bar_h, 1))}"/>')
        parts.append("</g>")
        parts.append(
            f'<text class="axis" x="{x + bar_w / 2:.1f}" y="{height - 8}" text-anchor="middle">'
            f"{escape(label)}</text>"
        )
    parts.append("</svg>")
    return "".join(parts)


def bar_list(rows: Sequence[tuple[str, int]], money: callable) -> str:
    """Horizontal bars, one per named row, biggest first: name, bar, amount."""
    if not rows:
        return '<p class="muted">Nothing yet.</p>'
    biggest = max(cents for _, cents in rows) or 1
    items = []
    for name, cents in rows:
        percent = 100 * cents / biggest
        items.append(
            f'<div class="bar-row" title="{escape(name)}: {escape(money(cents))}">'
            f'<span class="bar-name">{escape(name)}</span>'
            f'<span class="bar-track"><span class="bar-fill" style="width:{percent:.1f}%"></span></span>'
            f'<span class="bar-value">{escape(money(cents))}</span></div>'
        )
    return '<div class="bar-list">' + "".join(items) + "</div>"
