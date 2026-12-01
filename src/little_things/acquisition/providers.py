from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse

from ..schemas import AcquiredContent, ImportRequest
from .base import ContentProvider, content_hash

INSTAGRAM_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com", "instagr.am"}
_IG_PATH = re.compile(r"^/(?:[A-Za-z0-9_.]+/)?(reel|reels|p|tv)/([A-Za-z0-9_-]+)")


def canonical_instagram_url(url: str) -> str | None:
    """https://www.instagram.com/reel/<code>/ with tracking params (igsh, utm_*) stripped."""
    try:
        u = urlparse(url.strip())
    except ValueError:
        return None
    if (u.hostname or "").lower() not in INSTAGRAM_HOSTS:
        return None
    m = _IG_PATH.match(u.path)
    if not m:
        return None
    kind, code = m.groups()
    kind = "reel" if kind in {"reel", "reels", "tv"} else "p"
    return f"https://www.instagram.com/{kind}/{code}/"


def canonical_url(url: str | None) -> str | None:
    if not url:
        return None
    ig = canonical_instagram_url(url)
    if ig:
        return ig
    u = urlparse(url.strip())
    if not u.scheme or not u.hostname:
        return None
    return f"{u.scheme.lower()}://{u.hostname.lower()}{u.path.rstrip('/') or '/'}"


class UserProvidedContentProvider(ContentProvider):
    """Caption text, notes, video files and screenshots supplied by the user (share sheet,
    paste, upload). The only provider that yields analysable content in production today."""

    name = "user_provided"

    def can_handle(self, req: ImportRequest) -> bool:
        return bool(req.caption or req.user_note or req.video_path or req.image_paths)

    def acquire(self, req: ImportRequest) -> AcquiredContent:
        for p in ([req.video_path] if req.video_path else []) + req.image_paths:
            if not p.exists():
                raise FileNotFoundError(p)
        return AcquiredContent(
            provider=self.name,
            source_url=req.source_url,
            canonical_url=canonical_url(req.source_url),
            caption=req.caption,
            user_note=req.user_note,
            video_path=req.video_path,
            image_paths=req.image_paths,
            content_sha256=content_hash(req),
        )


class InstagramLinkProvider(ContentProvider):
    """A bare Instagram URL with no accompanying content.

    Deliberately does NOT download or scrape. It records the canonical URL (for dedup and a
    'view original' link) and reports what the user must supply. See CONTENT_ACQUISITION.md.
    """

    name = "instagram_link"

    def can_handle(self, req: ImportRequest) -> bool:
        return bool(req.source_url and canonical_instagram_url(req.source_url))

    def acquire(self, req: ImportRequest) -> AcquiredContent:
        return AcquiredContent(
            provider=self.name,
            source_url=req.source_url,
            canonical_url=canonical_instagram_url(req.source_url or ""),
            notes=[("Instagram content is not fetched automatically (no permitted API for "
                    "third-party reel media/captions).")],
            needs_user_input=["caption text (copy from Instagram)", "or saved video",
                              "or screenshots"],
        )


class FixtureContentProvider(ContentProvider):
    """DEVELOPMENT ONLY. Loads a sample by id from fixtures/eval/samples.jsonl."""

    name = "fixture"

    def __init__(self, path: Path = Path("fixtures/eval/samples.jsonl")):
        self.path = path

    def can_handle(self, req: ImportRequest) -> bool:
        return bool(req.source_url and req.source_url.startswith("fixture://"))

    def acquire(self, req: ImportRequest) -> AcquiredContent:
        sample_id = (req.source_url or "").removeprefix("fixture://")
        for line in self.path.read_text().splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row["id"] == sample_id:
                return AcquiredContent(
                    provider=self.name,
                    source_url=req.source_url,
                    canonical_url=req.source_url,
                    caption=row.get("caption"),
                    user_note=row.get("user_note"),
                    notes=["fixture (synthetic development data)"],
                )
        raise KeyError(f"fixture {sample_id!r} not found in {self.path}")


ALL_PROVIDERS: dict[str, type[ContentProvider]] = {
    p.name: p
    for p in (FixtureContentProvider, UserProvidedContentProvider, InstagramLinkProvider)
}


def acquire(req: ImportRequest, allowed: list[str]) -> AcquiredContent:
    """Pick the first permitted provider that can handle the request (order of ALL_PROVIDERS)."""
    names = [req.provider] if req.provider else list(ALL_PROVIDERS)
    for name in names:
        if name not in allowed:
            if req.provider:
                raise PermissionError(f"provider {name!r} not in LT_ALLOWED_PROVIDERS")
            continue
        provider = ALL_PROVIDERS[name]()
        if provider.can_handle(req):
            return provider.acquire(req)
    raise ValueError("No permitted provider can handle this request (need caption, note, "
                     "video, screenshots, or an Instagram URL).")
