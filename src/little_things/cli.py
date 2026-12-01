"""Command line entry point.

  little-things extract --caption "..." [--url URL] [--video f.mp4] [--image s.png] [--note "..."]
  little-things doctor
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from .config import get_settings
from .schemas import ImportRequest


def _doctor() -> int:
    s = get_settings()
    from .llm import get_provider
    from .media.transcribe import whisper_available

    checks: list[tuple[str, bool, str]] = []
    ok, detail = get_provider(s).health()
    checks.append(("LLM", ok, detail))
    for binary in (s.ffmpeg_bin, s.ffprobe_bin):
        checks.append((binary, bool(shutil.which(binary)), shutil.which(binary) or "not found"))
    ok, detail = whisper_available(s.whisper_cli, s.whisper_model_path)
    checks.append(("whisper.cpp", ok, detail))
    try:
        import cv2  # noqa: F401
        import paddleocr  # noqa: F401

        checks.append(("OCR (opencv+paddleocr)", True, "importable"))
    except ImportError as e:
        checks.append(("OCR (opencv+paddleocr)", False, f"{e} -> uv sync --extra media"))
    checks.append(("paid fallback", not s.paid_fallback_enabled,
                   "disabled" if not s.paid_fallback_enabled else "ENABLED (not implemented)"))
    for name, ok, detail in checks:
        print(f"{'OK ' if ok else 'MISSING'}  {name:<24} {detail}")
    core_ok = checks[0][1]
    print("\nCaption-only (Tier 1) extraction:", "ready" if core_ok else "NOT ready")
    return 0 if core_ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="little-things")
    sub = ap.add_subparsers(dest="cmd", required=True)

    ex = sub.add_parser("extract", help="run the extraction pipeline on user-provided content")
    ex.add_argument("--url", help="original post URL (recorded, not fetched)")
    ex.add_argument("--caption", help="caption text")
    ex.add_argument("--caption-file", type=Path)
    ex.add_argument("--note", help="user's own note")
    ex.add_argument("--video", type=Path)
    ex.add_argument("--image", type=Path, action="append", default=[])
    ex.add_argument("--provider", help="force a content provider")
    ex.add_argument("--no-cache", action="store_true")
    ex.add_argument("--compact", action="store_true", help="omit evidence and rule details")

    sub.add_parser("doctor", help="check local dependencies")

    args = ap.parse_args(argv)
    if args.cmd == "doctor":
        return _doctor()

    from .pipeline import Pipeline

    s = get_settings()
    if args.no_cache:
        s.cache_enabled = False
    caption = args.caption_file.read_text() if args.caption_file else args.caption
    req = ImportRequest(source_url=args.url, caption=caption, user_note=args.note,
                        video_path=args.video, image_paths=args.image, provider=args.provider)
    try:
        result = Pipeline(s).run(req)
    except (ValueError, PermissionError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    exclude = {"evidence", "rule_classification"} if args.compact else None
    print(result.model_dump_json(indent=2, exclude=exclude, exclude_none=args.compact))
    return 0
