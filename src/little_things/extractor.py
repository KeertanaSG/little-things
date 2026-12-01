"""Stage 3: single-call LLM classification + structured extraction with bounded retries."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from .llm.base import LLMError, LLMProvider, LLMResponse
from .schemas import Category, Evidence, LLMExtraction

PROMPT_VERSION = "2026-12-01.4"

SYSTEM_PROMPT = """You extract structured information from a saved social media post.
The post may be about restaurants/cafés, experiences (places to visit, activities, events),
fitness (workouts, exercises) or recipes. A post can belong to several categories.

Rules:
- Use ONLY information stated in the SOURCE. Never guess, infer or use outside knowledge.
- If a value is not stated, return null (or an empty list). Do not write "unknown" or "N/A".
- Copy names of places, dishes, exercises and ingredients exactly as written.
- Do not expand abbreviations of cities or places (keep "NYC" as "NYC").
- Only fill a category block if the post is actually about that category; otherwise null.
- Eating or drinking at a venue is "restaurant" only. Add "experience" only if the post also
  features a separate non-food activity or attraction.
- If a recipe or other post names a specific restaurant/venue (e.g. "recreated the dish from
  X"), also include that category and fill its block.
- TRANSCRIPT text comes from speech recognition and often misspells names. When CAPTION,
  USER_NOTE or OCR (on-screen text) spell a name differently, use their spelling.
- Put a stated city in the city field even if it appears in a casual phrase ("best views in X").
- missing_information: at most 5 short items.
- List in missing_information the useful facts a reader would want but the source omits
  (e.g. "restaurant address", "ingredient quantities").
- categories must list every category the post is about, most relevant first."""

CATEGORY_GUIDANCE: dict[Category, str] = {
    Category.restaurant: "restaurant: the specific establishment featured. name is the venue, "
    "not the dish. city: the city or borough named in the text (prefer explicit place names "
    "over hashtags), exactly as written. dishes are items shown or recommended. "
    "price_hint: any price stated in the source, copied as written (e.g. '$16', '14 courses for $95'). tips: practical notes stated (e.g. 'cash only').",
    Category.experience: "experience: a place to visit, activity or event that is not primarily "
    "a place to eat. activity_type is a short noun like 'hike' or 'museum'.",
    Category.fitness: "fitness: one entry per exercise in order. sets is an integer; reps keep "
    "the original text (e.g. '8-12', '30s'). Leave sets/reps null if not stated.",
    Category.recipe: "recipe: ingredients with quantity and unit split out when stated; steps "
    "as short imperative sentences in order. Times in minutes only if stated.",
}

BLOCK_FOR = {
    Category.restaurant: "restaurant",
    Category.experience: "experience",
    Category.fitness: "fitness",
    Category.recipe: "recipe",
}


def build_schema(offered: list[Category]) -> dict[str, Any]:
    """JSON schema for LLMExtraction restricted to the offered detail blocks.

    A smaller schema means fewer tokens and less room for a 4B model to wander.
    """
    schema = copy.deepcopy(LLMExtraction.model_json_schema())
    for cat, block in BLOCK_FOR.items():
        if cat not in offered:
            schema["properties"].pop(block, None)
    # Every property required (nullable ones may still be null). Without this, constrained
    # decoding lets the model silently omit fields it could have filled.
    _require_all(schema)
    for d in schema.get("$defs", {}).values():
        _require_all(d)
    return schema


def _require_all(obj: dict[str, Any]) -> None:
    if "properties" in obj:
        obj["required"] = list(obj["properties"].keys())


SOURCE_ORDER = {"caption": 0, "user_note": 1, "ocr": 2, "transcript": 3}


def format_evidence(evidence: list[Evidence]) -> str:
    parts = []
    for ev in sorted(evidence, key=lambda e: SOURCE_ORDER[e.source]):  # stable within source
        ts = ""
        if ev.start_s is not None:
            end = f"-{ev.end_s:.1f}" if ev.end_s is not None else ""
            ts = f" @{ev.start_s:.1f}{end}s"
        parts.append(f"[{ev.source.upper()}{ts}]\n{ev.text.strip()}")
    return "\n\n".join(parts)


@dataclass
class ExtractionAttempt:
    extraction: LLMExtraction | None
    responses: list[LLMResponse] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def extract(
    provider: LLMProvider,
    evidence: list[Evidence],
    offered: list[Category],
    max_retries: int,
) -> ExtractionAttempt:
    schema = build_schema(offered)
    guidance = "\n".join(f"- {CATEGORY_GUIDANCE[c]}" for c in offered)
    system = f"{SYSTEM_PROMPT}\n\nCategory guidance:\n{guidance}"
    base_user = f"SOURCE:\n{format_evidence(evidence)}\n\nReturn JSON matching the schema."

    attempt = ExtractionAttempt(extraction=None)
    user = base_user
    for _ in range(max_retries + 1):
        try:
            resp = provider.generate_json(system, user, schema)
        except LLMError as e:
            attempt.errors.append(str(e))
            raise
        attempt.responses.append(resp)
        try:
            data = json.loads(resp.text)
            attempt.extraction = LLMExtraction.model_validate(data)
            return attempt
        except (json.JSONDecodeError, ValidationError) as e:
            msg = f"invalid output: {str(e)[:400]}"
            attempt.errors.append(msg)
            user = f"{base_user}\n\nYour previous answer was invalid ({msg}). Return valid JSON."
    return attempt
