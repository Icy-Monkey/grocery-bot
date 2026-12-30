"""Make a demo database with recipes and a planned week, to try the app.

    python3 -m mealplan.demo demo.db
    python3 -m mealplan --db demo.db
"""

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

from mealplan.core.weeks import week_start
from mealplan.services.planner import Planner, RecipeForm
from mealplan.storage.store import Storage

RECIPES = [
    RecipeForm(
        "Weeknight Chili", "6",
        "1 lb ground beef\n1 onion, diced\n3 cloves garlic, minced\n2 (15 oz) cans kidney beans, drained\n"
        "1 (28 oz) can crushed tomatoes\n2 tbsp chili powder\n1 tsp ground cumin\nsalt to taste\n"
        "1 cup shredded cheddar, for serving",
        "Brown the beef with the onion in a big pot.\nAdd the garlic and spices and stir for a minute.\n"
        "Add the beans and tomatoes and simmer for 30 minutes.\nTop with cheddar.",
        "House favorite",
    ),
    RecipeForm(
        "Sheet-Pan Chicken and Vegetables", "4",
        "1 1/2 lb chicken thighs\n1 lb baby potatoes, halved\n2 cups broccoli florets\n3 tbsp olive oil\n"
        "1 tsp garlic powder\n1 tsp paprika\nsalt to taste\nblack pepper to taste",
        "Heat the oven to 425°F.\nToss everything with the oil and spices on a sheet pan.\n"
        "Roast 35 to 40 minutes, until the chicken is cooked through.",
        "",
    ),
    RecipeForm(
        "Fluffy Pancakes", "4",
        "1 1/2 cups all-purpose flour\n2 tbsp sugar\n2 tsp baking powder\n1/2 tsp salt\n1 1/4 cups milk\n"
        "1 egg\n3 tbsp butter, melted",
        "Whisk the dry ingredients.\nWhisk the milk, egg and butter, then stir into the dry mix.\n"
        "Cook 1/4-cup scoops on a hot, buttered pan until bubbles form, then flip.",
        "",
    ),
    RecipeForm(
        "Veggie Stir-Fry", "3",
        "1 (14 oz) package firm tofu, cubed\n2 cups broccoli florets\n1 red bell pepper, sliced\n"
        "2 carrots, thinly sliced\n3 tbsp soy sauce\n1 tbsp sesame oil\n2 cloves garlic, minced\n"
        "1 tbsp grated ginger\n1 cup jasmine rice",
        "Cook the rice.\nFry the tofu in the sesame oil until golden, then set aside.\n"
        "Stir-fry the vegetables with the garlic and ginger, add the tofu and soy sauce, and serve over rice.",
        "",
    ),
    RecipeForm(
        "Overnight Oats", "2",
        "1 cup rolled oats\n1 cup milk\n1/2 cup Greek yogurt\n2 tbsp maple syrup\n1 cup berries",
        "Stir everything except the berries together in a jar.\nRefrigerate overnight; top with berries.",
        "",
    ),
    RecipeForm(
        "Spaghetti with Tomato Sauce", "4",
        "1 lb spaghetti\n2 tbsp olive oil\n4 cloves garlic, sliced\n1 (28 oz) can whole tomatoes\n"
        "1/2 tsp red pepper flakes\nfresh basil for garnish\n1/2 cup grated parmesan",
        "Cook the pasta.\nWarm the garlic in the oil, add the tomatoes and pepper flakes, crush and simmer 15 minutes.\n"
        "Toss with the pasta; top with basil and parmesan.",
        "",
    ),
    RecipeForm(
        "Garlic Butter Salmon", "2",
        "2 salmon fillets\n2 tbsp butter\n2 cloves garlic, minced\n1 lemon\n200 g green beans",
        "Sear the salmon skin-side down for 4 minutes, flip, add the butter and garlic and baste for 2 minutes.\n"
        "Steam the green beans. Squeeze the lemon over everything.",
        "",
    ),
]

# (days after Monday, recipe number, servings)
PLAN = [(0, 0, 6), (1, 3, 3), (2, 5, 4), (3, 1, 4), (4, 6, 2), (5, 2, 6), (6, 4, 2)]


def build_demo(path: Path, today: date) -> None:
    storage = Storage.open(path)
    try:
        planner = Planner(storage)
        ids = [planner.save_recipe(form) for form in RECIPES]
        monday = week_start(today)
        for offset, recipe_number, servings in PLAN:
            planner.plan_meal((monday + timedelta(days=offset)).isoformat(), str(ids[recipe_number]), str(servings))
        planner.add_to_pantry("olive oil")
    finally:
        storage.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Make a demo database for the meal planner.")
    parser.add_argument("path", type=Path, help="where to create it, e.g. demo.db")
    args = parser.parse_args()
    if args.path.exists():
        sys.exit(f"{args.path} already exists. Pick a new file name (this never overwrites anything).")
    build_demo(args.path, date.today())
    print(f"Made {args.path}. Run: python3 -m mealplan --db {args.path}")


if __name__ == "__main__":
    main()
