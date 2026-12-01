"""External map *search links* (no geocoding API calls, no keys, no tile usage)."""

from __future__ import annotations

from urllib.parse import quote_plus

from .schemas import LLMExtraction, MapLink


def map_links_for(name: str, city: str) -> list[MapLink]:
    q = quote_plus(f"{name}, {city}")
    label = f"{name}, {city}"
    return [
        MapLink(label=label, provider="openstreetmap",
                url=f"https://www.openstreetmap.org/search?query={q}"),
        MapLink(label=label, provider="apple", url=f"https://maps.apple.com/?q={q}"),
        MapLink(label=label, provider="google",
                url=f"https://www.google.com/maps/search/?api=1&query={q}"),
    ]


def build_map_links(extraction: LLMExtraction) -> tuple[list[MapLink], list[str]]:
    """Only from grounded name + city. Links stay flagged for user confirmation."""
    links: list[MapLink] = []
    warnings: list[str] = []
    for block in (extraction.restaurant, extraction.experience):
        if block is None or not block.name:
            continue
        if block.city:
            links.extend(map_links_for(block.name, block.city))
        else:
            warnings.append(f"map link skipped for {block.name!r}: city not stated in source")
    return links, warnings
