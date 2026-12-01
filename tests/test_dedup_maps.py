from little_things.dedup import Fingerprint, find_duplicates
from little_things.maps import build_map_links
from little_things.schemas import LLMExtraction, RestaurantDetails


def test_duplicate_reasons():
    existing = [
        Fingerprint("a", canonical_url="https://www.instagram.com/reel/X/"),
        Fingerprint("b", content_sha256="h1"),
        Fingerprint("c", entity_name="Copper Kettle Cafe", city="Portland"),
        Fingerprint("d", entity_name="Copper Kettle Cafe", city="Denver"),
    ]
    m = find_duplicates(Fingerprint("new", canonical_url="https://www.instagram.com/reel/X/"), existing)
    assert [x.reason for x in m] == ["canonical_url"]
    m = find_duplicates(Fingerprint("new", content_sha256="h1"), existing)
    assert m[0].item_id == "b"
    m = find_duplicates(Fingerprint("new", entity_name="The Copper Kettle Café", city="portland"), existing)
    assert [x.item_id for x in m] == ["c"]  # same name in Denver is a different place


def test_map_links_need_name_and_city():
    ex = LLMExtraction(categories=["restaurant"], restaurant=RestaurantDetails(name="Lucali"))
    links, warns = build_map_links(ex)
    assert links == [] and warns
    ex.restaurant.city = "Brooklyn"
    links, _ = build_map_links(ex)
    assert {link.provider for link in links} == {"openstreetmap", "apple", "google"}
    assert all(link.requires_user_confirmation for link in links)
    assert "Lucali%2C+Brooklyn" in links[0].url
