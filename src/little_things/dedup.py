"""Duplicate detection without a vector DB: URL, content hash, normalised title, fuzzy entity."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from rapidfuzz import fuzz

from .grounding import normalise

_STOP = {"the", "a", "an", "and", "of", "in", "at", "best", "my", "this", "with", "for", "to"}


def normalise_title(title: str) -> str:
    words = [w for w in normalise(title).split() if w not in _STOP]
    return " ".join(words)


@dataclass
class Fingerprint:
    item_id: str
    canonical_url: str | None = None
    content_sha256: str | None = None
    title: str | None = None
    entity_name: str | None = None  # restaurant / experience name
    city: str | None = None


@dataclass
class DuplicateMatch:
    item_id: str
    reason: Literal["canonical_url", "content_hash", "title", "entity"]
    score: float


def find_duplicates(
    candidate: Fingerprint,
    existing: list[Fingerprint],
    title_threshold: int = 92,
    entity_threshold: int = 88,
) -> list[DuplicateMatch]:
    matches: list[DuplicateMatch] = []
    c_title = normalise_title(candidate.title) if candidate.title else ""
    c_entity = normalise_title(candidate.entity_name) if candidate.entity_name else ""
    c_city = normalise(candidate.city) if candidate.city else ""
    for e in existing:
        if candidate.canonical_url and candidate.canonical_url == e.canonical_url:
            matches.append(DuplicateMatch(e.item_id, "canonical_url", 100.0))
            continue
        if candidate.content_sha256 and candidate.content_sha256 == e.content_sha256:
            matches.append(DuplicateMatch(e.item_id, "content_hash", 100.0))
            continue
        # Location-aware entity match: same name is only a duplicate in the same city.
        if c_entity and e.entity_name:
            same_city = bool(c_city and e.city and fuzz.ratio(c_city, normalise(e.city)) >= 90)
            score = fuzz.token_sort_ratio(c_entity, normalise_title(e.entity_name))
            if same_city and score >= entity_threshold:
                matches.append(DuplicateMatch(e.item_id, "entity", float(score)))
                continue
        if c_title and e.title and len(c_title) >= 8:
            score = fuzz.token_set_ratio(c_title, normalise_title(e.title))
            if score >= title_threshold:
                matches.append(DuplicateMatch(e.item_id, "title", float(score)))
    return sorted(matches, key=lambda m: -m.score)

