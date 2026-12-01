import pytest

from little_things.acquisition import acquire, canonical_instagram_url, canonical_url
from little_things.schemas import ImportRequest

ALL = ["user_provided", "instagram_link", "fixture"]


@pytest.mark.parametrize("url,expected", [
    ("https://www.instagram.com/reel/C9xYz_Ab-1/?igsh=abc", "https://www.instagram.com/reel/C9xYz_Ab-1/"),
    ("https://instagram.com/reels/C9xYz/", "https://www.instagram.com/reel/C9xYz/"),
    ("https://www.instagram.com/someuser/reel/C9xYz/?utm_source=ig_web", "https://www.instagram.com/reel/C9xYz/"),
    ("https://www.instagram.com/p/ABC123/", "https://www.instagram.com/p/ABC123/"),
    ("https://www.instagram.com/someuser/", None),
    ("https://example.com/reel/ABC/", None),
])
def test_canonical_instagram(url, expected):
    assert canonical_instagram_url(url) == expected


def test_canonical_generic_url():
    assert canonical_url("HTTPS://Example.COM/a/b/?x=1") == "https://example.com/a/b"


def test_bare_instagram_link_is_not_fetched_and_asks_for_content():
    acq = acquire(ImportRequest(source_url="https://www.instagram.com/reel/XYZ/"), ALL)
    assert acq.provider == "instagram_link"
    assert acq.caption is None and acq.needs_user_input


def test_link_plus_caption_uses_user_content():
    acq = acquire(ImportRequest(source_url="https://www.instagram.com/reel/XYZ/?igsh=1",
                                caption="hello"), ALL)
    assert acq.provider == "user_provided"
    assert acq.canonical_url == "https://www.instagram.com/reel/XYZ/"


def test_disallowed_provider_rejected():
    with pytest.raises(PermissionError):
        acquire(ImportRequest(caption="x", provider="fixture"), ["user_provided"])


def test_fixture_provider():
    acq = acquire(ImportRequest(source_url="fixture://r01"), ALL)
    assert "Lucali" in acq.caption


def test_content_hash(tmp_path):
    f = tmp_path / "a.png"
    f.write_bytes(b"abc")
    acq = acquire(ImportRequest(image_paths=[f]), ALL)
    assert acq.content_sha256 == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
