"""Pydantic models for inputs, LLM output and pipeline results.

Rule: every field the model cannot ground in the evidence must be null / empty. The pipeline
enforces this after generation (see grounding.py) rather than trusting the prompt alone.
"""

from __future__ import annotations

from enum import Enum, IntEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


class Category(str, Enum):
    restaurant = "restaurant"
    experience = "experience"
    fitness = "fitness"
    recipe = "recipe"


class Tier(IntEnum):
    cache = 0
    caption = 1
    single_media = 2  # transcription OR OCR
    combined = 3  # caption + transcription + OCR
    local_vlm = 4  # not implemented
    paid_fallback = 5  # not implemented, disabled by default


# ---------- Evidence ----------


class Evidence(BaseModel):
    source: Literal["caption", "user_note", "transcript", "ocr"]
    text: str
    start_s: float | None = None
    end_s: float | None = None


# ---------- Category-specific details (what the LLM fills) ----------


class RestaurantDetails(BaseModel):
    name: str | None = Field(None, description="Establishment name exactly as written in the source")
    city: str | None = None
    neighbourhood: str | None = None
    address: str | None = None
    cuisine: str | None = None
    dishes: list[str] = Field(default_factory=list, description="Dishes or drinks mentioned")
    price_hint: str | None = Field(None, description="Price info only if stated, e.g. '$12'")
    tips: list[str] = Field(default_factory=list, description="Practical notes stated in source")


class ExperienceDetails(BaseModel):
    name: str | None = Field(None, description="Venue, attraction or event name as written")
    city: str | None = None
    address: str | None = None
    activity_type: str | None = Field(None, description="e.g. hike, museum, concert, market")
    booking_info: str | None = None
    best_time: str | None = None
    tips: list[str] = Field(default_factory=list, description="Practical notes stated in source")


class Exercise(BaseModel):
    name: str
    sets: int | None = None
    reps: str | None = Field(None, description="Reps as written, e.g. '10' or '8-12'")
    duration: str | None = None


class FitnessDetails(BaseModel):
    workout_name: str | None = None
    target_muscles: list[str] = Field(default_factory=list)
    equipment: list[str] = Field(default_factory=list)
    exercises: list[Exercise] = Field(default_factory=list)
    difficulty: str | None = None


class Ingredient(BaseModel):
    name: str
    quantity: str | None = None
    unit: str | None = None


class RecipeDetails(BaseModel):
    title: str | None = None
    ingredients: list[Ingredient] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    prep_time_minutes: int | None = None
    cook_time_minutes: int | None = None
    servings: int | None = None
    dietary_tags: list[str] = Field(default_factory=list)


DETAIL_MODELS: dict[Category, type[BaseModel]] = {
    Category.restaurant: RestaurantDetails,
    Category.experience: ExperienceDetails,
    Category.fitness: FitnessDetails,
    Category.recipe: RecipeDetails,
}


class LLMExtraction(BaseModel):
    """Single-call classification + extraction output. Detail blocks are null unless relevant."""

    categories: list[Category] = Field(default_factory=list)
    title: str | None = Field(None, description="Short neutral title for the saved item")
    restaurant: RestaurantDetails | None = None
    experience: ExperienceDetails | None = None
    fitness: FitnessDetails | None = None
    recipe: RecipeDetails | None = None
    missing_information: list[str] = Field(
        default_factory=list, description="Fields a user would want that the source does not state"
    )


# ---------- Pipeline I/O ----------


class ImportRequest(BaseModel):
    source_url: str | None = None
    caption: str | None = None
    user_note: str | None = None
    video_path: Path | None = None
    image_paths: list[Path] = Field(default_factory=list)
    provider: str | None = None  # force a ContentProvider by name


class AcquiredContent(BaseModel):
    provider: str
    source_url: str | None = None
    canonical_url: str | None = None
    caption: str | None = None
    user_note: str | None = None
    video_path: Path | None = None
    image_paths: list[Path] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    needs_user_input: list[str] = Field(default_factory=list)
    content_sha256: str | None = None


class RuleClassification(BaseModel):
    scores: dict[Category, float]
    candidates: list[Category]
    confident: bool
    matched_terms: dict[Category, list[str]]


class MapLink(BaseModel):
    label: str
    provider: Literal["openstreetmap", "apple", "google"]
    url: str
    requires_user_confirmation: bool = True


class Metrics(BaseModel):
    total_latency_s: float = 0.0
    stage_latency_s: dict[str, float] = Field(default_factory=dict)
    llm_calls: int = 0
    llm_prompt_tokens: int = 0
    llm_completion_tokens: int = 0
    llm_model: str | None = None
    llm_model_memory_bytes: int | None = None  # as reported by Ollama /api/ps
    llm_model_vram_bytes: int | None = None
    process_peak_rss_bytes: int | None = None
    cpu_percent_mean: float | None = None
    cpu_percent_peak: float | None = None
    temp_storage_peak_bytes: int = 0
    estimated_cost_usd: float = 0.0


class ExtractionResult(BaseModel):
    tier: Tier
    tiers_attempted: list[Tier]
    categories: list[Category]
    classification_method: Literal["rules", "llm", "rules+llm"]
    rule_classification: RuleClassification
    extraction: LLMExtraction | None
    output_valid: bool
    completeness: float
    warnings: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    map_links: list[MapLink] = Field(default_factory=list)
    acquisition: AcquiredContent
    metrics: Metrics = Field(default_factory=Metrics)
    cache_key: str | None = None
