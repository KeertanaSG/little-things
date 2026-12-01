"""Post-generation guard against invented facts.

Names, places and list items the model returns must appear (fuzzily) in the evidence text.
Anything that does not is nulled/dropped and a warning is recorded. This is deliberately
conservative: "NYC" in the source will not ground "New York City" in the output.
"""

from __future__ import annotations

import re
import unicodedata

from rapidfuzz import fuzz

from .schemas import LLMExtraction

# (block, field) pairs whose string value must be grounded.
SCALAR_FIELDS: list[tuple[str, str]] = [
    ("restaurant", "name"), ("restaurant", "city"), ("restaurant", "neighbourhood"),
    ("restaurant", "address"), ("restaurant", "price_hint"),
    ("experience", "name"), ("experience", "city"), ("experience", "address"),
    ("experience", "booking_info"),
    ("fitness", "workout_name"),
    ("recipe", "title"),
]
# (block, list field, attribute or None) whose items must be grounded.
LIST_FIELDS: list[tuple[str, str, str | None]] = [
    ("restaurant", "dishes", None),
    ("fitness", "exercises", "name"),
    ("fitness", "equipment", None),
    ("recipe", "ingredients", "name"),
]


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^\w\s$€£]", " ", text.casefold())
    return re.sub(r"\s+", " ", text).strip()


def is_grounded(value: str, evidence_norm: str, min_score: int) -> bool:
    v = normalise(value)
    if not v:
        return False
    if v in evidence_norm:
        return True
    return fuzz.partial_ratio(v, evidence_norm) >= min_score


def enforce_grounding(
    extraction: LLMExtraction, evidence_text: str, min_score: int = 80
) -> list[str]:
    """Mutates `extraction` in place; returns warnings."""
    ev = normalise(evidence_text)
    warnings: list[str] = []

    for block_name, field in SCALAR_FIELDS:
        block = getattr(extraction, block_name)
        if block is None:
            continue
        value = getattr(block, field)
        if value and not is_grounded(value, ev, min_score):
            setattr(block, field, None)
            warnings.append(f"ungrounded:{block_name}.{field}={value!r} removed (not in source)")

    for block_name, field, attr in LIST_FIELDS:
        block = getattr(extraction, block_name)
        if block is None:
            continue
        kept = []
        for item in getattr(block, field):
            text = getattr(item, attr) if attr else item
            if text and is_grounded(text, ev, min_score):
                kept.append(item)
            else:
                warnings.append(f"ungrounded:{block_name}.{field} item {text!r} removed")
        setattr(block, field, kept)

    return warnings
