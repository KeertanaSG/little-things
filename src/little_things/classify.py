"""Stage 1+2 of the hybrid classifier: rules and weighted keyword/phrase matching.

The output narrows which category schemas the LLM sees. Rules alone never produce structured
details; they decide which detail blocks to request and serve as a fallback label when no LLM
is reachable.
"""

from __future__ import annotations

import re
from functools import lru_cache

from .schemas import Category, RuleClassification

# (pattern, weight). Patterns are matched case-insensitively on word boundaries.
KEYWORDS: dict[Category, list[tuple[str, float]]] = {
    Category.restaurant: [
        (r"restaurant", 2.0), (r"caf[eé]s?", 2.0), (r"coffee shop", 2.0), (r"bistro", 2.0),
        (r"brunch", 1.5), (r"menu", 1.0), (r"reservations?", 1.0), (r"bakery", 1.5),
        (r"omakase", 2.0), (r"tasting menu", 2.0), (r"food spot", 2.0), (r"must[- ]try", 1.0),
        (r"best \w+ in", 1.0), (r"pizzeria", 2.0), (r"ramen shop", 2.0), (r"bar", 0.5),
        (r"dined?", 1.0), (r"ordered", 1.0), (r"happy hour", 1.5), (r"michelin", 2.0),
        (r"hidden gem", 0.8), (r"eatery", 2.0), (r"foodie", 1.0),
        (r"\w*(?:food|eats)", 1.0), (r"tried", 0.5), (r"byob", 2.0), (r"cash only", 1.5),
        (r"pizza|tacos?|sushi|ramen|burgers?|dumplings?|croissants?|matcha|latte|espresso",
         0.8),
        (r"queue|line (?:starts|was|out)", 1.0), (r"worth the (?:wait|hype)", 1.0),
        (r"spot", 0.5), (r"dessert|gelato|pastr(?:y|ies)", 0.6),
    ],
    Category.experience: [
        (r"things to do", 2.5), (r"hike|hiking|trail", 2.0), (r"museum", 2.0),
        (r"exhibit(ion)?", 1.5), (r"concert", 2.0), (r"festival", 2.0), (r"tickets?", 1.0),
        (r"tour", 1.0), (r"day trip", 2.0), (r"viewpoint|lookout", 1.5), (r"beach", 1.0),
        (r"market", 0.8), (r"waterfall", 1.5), (r"bucket list", 1.5), (r"pop[- ]up", 1.0),
        (r"gallery", 1.5), (r"kayak(ing)?|snorkel(ing)?|surf(ing)?", 1.5), (r"itinerary", 1.5),
        (r"weekend in", 1.5), (r"date idea", 1.5),
    ],
    Category.fitness: [
        (r"workout", 2.5), (r"exercises?", 1.5), (r"reps?", 1.5), (r"sets?", 0.8),
        (r"squats?", 2.0), (r"deadlifts?", 2.0), (r"glutes?", 1.5), (r"core", 1.0),
        (r"abs", 1.5), (r"hiit", 2.0), (r"pilates", 2.0), (r"yoga", 1.5), (r"mobility", 1.5),
        (r"stretch(es|ing)?", 1.0), (r"dumbbells?|kettlebells?|barbell", 2.0),
        (r"lunges?", 2.0), (r"push[- ]?ups?|pull[- ]?ups?", 2.0), (r"gym", 1.5),
        (r"cardio", 1.5), (r"plank", 1.5), (r"hypertrophy", 2.0),
    ],
    Category.recipe: [
        (r"recipe", 3.0), (r"ingredients?", 2.5), (r"tbsp|tsp|tablespoons?|teaspoons?", 2.0),
        (r"cups?", 0.8), (r"grams?|\d+\s?g\b", 0.8), (r"preheat", 2.0), (r"bake|baked", 1.0),
        (r"simmer", 1.5), (r"saut[eé]", 1.5), (r"whisk", 1.5), (r"stir", 1.0),
        (r"oven", 1.0), (r"air fryer", 1.5), (r"meal prep", 2.0), (r"marinate", 1.5),
        (r"serves \d+", 2.0), (r"homemade", 1.0), (r"chop(ped)?|dice(d)?|mince(d)?", 1.0),
    ],
}

# Hand-written rules that override keyword scores for very strong signals.
STRONG_RULES: list[tuple[re.Pattern[str], Category]] = [
    (re.compile(r"\bingredients?\s*[:\-]", re.IGNORECASE), Category.recipe),
    (re.compile(r"\b\d+\s*x\s*\d+\b|\b\d+\s*sets?\s+of\s+\d+", re.IGNORECASE), Category.fitness),
]

SCORE_SATURATION = 5.0  # raw score at which a category is treated as fully supported


@lru_cache
def _compiled() -> dict[Category, list[tuple[re.Pattern[str], float, str]]]:
    return {
        cat: [(re.compile(rf"\b(?:{p})\b", re.IGNORECASE), w, p) for p, w in pats]
        for cat, pats in KEYWORDS.items()
    }


def classify_rules(text: str, threshold: float = 0.5) -> RuleClassification:
    text = text.replace("#", " ")  # make hashtags matchable on word boundaries
    scores: dict[Category, float] = {}
    matched: dict[Category, list[str]] = {}
    for cat, pats in _compiled().items():
        raw = 0.0
        hits: list[str] = []
        for rx, weight, _ in pats:
            found = rx.findall(text)
            if found:
                # diminishing returns for repeated matches of the same pattern
                raw += weight * min(len(found), 3) ** 0.5
                m = rx.search(text)
                hits.append(m.group(0).lower() if m else "")
        scores[cat] = round(min(raw / SCORE_SATURATION, 1.0), 3)
        matched[cat] = hits

    for rx, cat in STRONG_RULES:
        if rx.search(text):
            scores[cat] = max(scores[cat], 0.9)
            matched[cat].append(f"rule:{rx.pattern}")

    candidates = sorted((c for c, s in scores.items() if s >= threshold), key=lambda c: -scores[c])
    ranked = sorted(scores.values(), reverse=True)
    # Confident = exactly one clear winner, or every candidate well above threshold.
    confident = bool(candidates) and (
        (len(candidates) == 1 and ranked[0] - ranked[1] >= 0.3)
        or all(scores[c] >= 0.8 for c in candidates)
    )
    return RuleClassification(
        scores=scores, candidates=candidates, confident=confident, matched_terms=matched
    )
