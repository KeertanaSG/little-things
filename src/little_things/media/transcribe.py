"""Local transcription via the whisper.cpp CLI (Metal-accelerated on Apple Silicon)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from ..schemas import Evidence
from .ffmpeg import MediaError


def whisper_available(cli: str, model_path: Path) -> tuple[bool, str]:
    if not shutil.which(cli):
        return False, f"{cli} not on PATH (brew install whisper-cpp)"
    if not model_path.exists():
        return False, f"whisper model missing at {model_path} (scripts/setup_local.sh)"
    return True, f"{cli} with {model_path.name}"


def transcribe(
    wav: Path, cli: str, model_path: Path, language: str = "auto", threads: int = 4,
    timeout: float = 600,
) -> list[Evidence]:
    prefix = wav.with_suffix("")
    out_json = prefix.with_suffix(".json")
    cmd = [cli, "-m", str(model_path), "-f", str(wav), "-l", language, "-t", str(threads),
           "-oj", "-of", str(prefix), "-np"]
    try:
        subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=timeout)
        data = json.loads(out_json.read_text())
    except FileNotFoundError as e:
        raise MediaError(f"{cli} not found") from e
    except subprocess.CalledProcessError as e:
        raise MediaError(f"whisper.cpp failed: {e.stderr[-500:]}") from e
    finally:
        out_json.unlink(missing_ok=True)

    segments = []
    for seg in data.get("transcription", []):
        text = seg.get("text", "").strip()
        if not text or text in {"[BLANK_AUDIO]", "[Music]", "(music)"}:
            continue
        off = seg.get("offsets", {})
        segments.append(Evidence(
            source="transcript", text=text,
            start_s=off.get("from", 0) / 1000, end_s=off.get("to", 0) / 1000,
        ))
    return segments
