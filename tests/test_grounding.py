from little_things.grounding import enforce_grounding
from little_things.schemas import Ingredient, LLMExtraction, RecipeDetails, RestaurantDetails


def test_ungrounded_values_removed():
    ex = LLMExtraction(
        categories=["restaurant"],
        restaurant=RestaurantDetails(name="Lucali", city="New York City", dishes=["pizza", "calzone"]),
    )
    warnings = enforce_grounding(ex, "Lucali in Carroll Gardens, NYC. the pizza is unreal")
    assert ex.restaurant.name == "Lucali"
    assert ex.restaurant.city is None  # not expanded from NYC
    assert ex.restaurant.dishes == ["pizza"]
    assert len(warnings) == 2


def test_accents_and_case_tolerated():
    ex = LLMExtraction(categories=["recipe"], recipe=RecipeDetails(
        ingredients=[Ingredient(name="creme fraiche")]))
    enforce_grounding(ex, "add a spoon of Crème Fraîche")
    assert len(ex.recipe.ingredients) == 1
