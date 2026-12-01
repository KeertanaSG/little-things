"""ContentProvider abstraction.

A provider turns an ImportRequest into AcquiredContent. Providers must only use content the
user supplied or content obtained through a permitted, documented channel. None of the
built-in providers fetch anything from Instagram. See docs/CONTENT_ACQUISITION.md.
"""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from pathlib import Path

from ..schemas import AcquiredContent, ImportRequest


class ContentProvider(ABC):
    name: str

    @abstractmethod
    def can_handle(self, req: ImportRequest) -> bool: ...

    @abstractmethod
    def acquire(self, req: ImportRequest) -> AcquiredContent: ...


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def content_hash(req: ImportRequest) -> str | None:
    """Hash of media bytes if present (for exact-duplicate detection)."""
    paths = ([req.video_path] if req.video_path else []) + list(req.image_paths)
    if not paths:
        return None
    if len(paths) == 1:
        return sha256_file(paths[0])
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(sha256_file(p).encode())
    return h.hexdigest()
