from little_things.classify import classify_rules
from little_things.schemas import Category


def test_recipe_strong_rule():
    r = classify_rules("Ingredients: 2 tbsp butter, 1 cup flour. Preheat oven to 180C.")
    assert r.candidates[0] == Category.recipe and r.confident


def test_fitness_sets_reps():
    r = classify_rules("Leg day: squats 4x10, lunges 3x12, finish with a plank")
    assert Category.fitness in r.candidates and r.confident


def test_hashtag_food_terms_match():
    r = classify_rules("the plain pie is unreal. Cash only, BYOB #nycfood #pizza")
    assert r.candidates == [Category.restaurant]


def test_no_signal():
    r = classify_rules("lol this is so me")
    assert r.candidates == [] and not r.confident
