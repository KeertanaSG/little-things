"""Thin FFmpeg/ffprobe wrappers. FFmpeg is invoked as a separate process (never linked)."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path


class MediaError(RuntimeError):
    pass


@dataclass
class ProbeResult:
    duration_s: float
    has_audio: bool
    has_video: bool
    width: int | None
    height: int | None


def _run(cmd: list[str], timeout: float = 300) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=timeout)
    except FileNotFoundError as e:
        raise MediaError(f"{cmd[0]} not found; install with scripts/setup_local.sh") from e
    except subprocess.CalledProcessError as e:
        raise MediaError(f"{cmd[0]} failed: {e.stderr[-500:]}") from e


def probe(path: Path, ffprobe: str = "ffprobe") -> ProbeResult:
    out = _run([ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)])
    data = json.loads(out.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    return ProbeResult(
        duration_s=float(data.get("format", {}).get("duration", 0) or 0),
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
        has_video=video is not None,
        width=video.get("width") if video else None,
        height=video.get("height") if video else None,
    )


def extract_audio(video: Path, out_wav: Path, ffmpeg: str = "ffmpeg") -> Path:
    """16 kHz mono PCM WAV, the format whisper.cpp expects."""
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    _run([ffmpeg, "-nostdin", "-y", "-loglevel", "error", "-i", str(video),
          "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(out_wav)])
    return out_wav
