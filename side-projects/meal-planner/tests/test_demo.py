"""The demo database builds, and its shopping list adds up across recipes."""

from datetime import date

from mealplan.demo import build_demo
from mealplan.services.planner import Planner
from mealplan.storage.store import Storage


def test_demo_database(tmp_path):
    path = tmp_path / "demo.db"
    build_demo(path, today=date(2026, 12, 23))
    storage = Storage.open(path)
    try:
        planner = Planner(storage)
        report = planner.shopping_list(date(2026, 12, 23))
        assert report.meal_count == 7 and len(planner.recipes()) == 7
        lines = {line.name: line.amount_text for line in report.shopping.to_buy}
        assert lines["garlic"] == "11 cloves"  # 3 + 2 + 4 + 2 from four recipes
        assert lines["milk"] == "2 7/8 cups"  # 1 1/4 cups x 6/4 + 1 cup
        assert "olive oil" in {line.name for line in report.shopping.have}
    finally:
        storage.close()
