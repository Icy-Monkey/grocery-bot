"""Tests for dashboard/charts.py."""

import pytest

from dashboard.charts import bar_list, column_chart, column_path, nice_max


def dollars(cents: int) -> str:
    return f"${cents // 100}.{cents % 100:02d}"


@pytest.mark.parametrize(
    "value, expected", [(0, 100), (1, 1), (7, 10), (101, 200), (250, 500), (999, 1000), (1000, 1000), (1001, 2000)]
)
def test_nice_max(value, expected):
    assert nice_max(value) == expected


def test_column_path_is_square_at_the_base_and_rounded_on_top():
    path = column_path(10, 100, 20, 50)

    assert path.startswith("M10.0,100.0 V54.0 Q10.0,50.0 14.0,50.0")
    assert path.endswith("V100.0 Z")


def test_tiny_columns_never_overshoot_their_height():
    import re

    path = column_path(0, 100, 20, 1)

    ys = [float(y) for y in re.findall(r",(-?[\d.]+)", path)] + [float(v) for v in re.findall(r"V(-?[\d.]+)", path)]
    assert min(ys) == 99.0  # the rounding radius shrinks so nothing pokes above the 1px column


def test_column_chart_has_one_mark_per_point_with_tooltips():
    svg = column_chart([("Dec 1", 1234, "Week of Dec 1"), ("Dec 8", 0, "Week of Dec 8")],
                       dollars, title="Spending")

    assert svg.count('class="mark"') == 2
    assert svg.count('class="bar"') == 1  # zero weeks draw no bar
    assert "<title>Week of Dec 1: $12.34</title>" in svg
    assert 'aria-label="Spending"' in svg


def test_bars_are_never_wider_than_24px():
    svg = column_chart([("a", 100, "a")], dollars, title="t")
    width = float(svg.split('class="bar" d="M')[1].split()[0].split(",")[0])
    end = svg.split(" H")[1].split()[0]
    assert float(end) + 4 - width <= 24  # H target + radius - start


def test_labels_are_escaped():
    svg = column_chart([("<b>", 100, "<script>")], dollars, title="<x>")
    html = bar_list([("<img src=x>", 100)], dollars)

    assert "<script>" not in svg and "<b>" not in svg and "<img" not in html
    assert "&lt;script&gt;" in svg and "&lt;img src=x&gt;" in html
