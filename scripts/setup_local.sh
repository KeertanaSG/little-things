#!/usr/bin/env bash
# Local, zero-paid-dependency setup for macOS (Apple Silicon preferred).
#   scripts/setup_local.sh            # core: Tier 1 (caption) extraction
#   scripts/setup_local.sh --media    # + whisper.cpp, OCR (Tier 2/3)
set -euo pipefail
cd "$(dirname "$0")/.."

MEDIA=0
[[ "${1:-}" == "--media" ]] && MEDIA=1
MODEL="${LT_LLM_MODEL:-qwen3:4b-instruct}"
WHISPER_MODEL="${WHISPER_MODEL:-base}"   # tiny | base | small (multilingual); *.en for English-only

need() { command -v "$1" >/dev/null 2>&1; }
say() { printf '\n==> %s\n' "$*"; }

need brew || { echo "Homebrew is required: https://brew.sh"; exit 1; }

say "Python toolchain (uv)"
need uv || brew install uv

say "FFmpeg"
need ffmpeg || brew install ffmpeg

say "Ollama"
need ollama || brew install ollama
if ! curl -sf http://localhost:11434/api/tags >/dev/null; then
  echo "Starting Ollama in the background (brew services)…"
  brew services start ollama
  for _ in {1..20}; do curl -sf http://localhost:11434/api/tags >/dev/null && break; sleep 1; done
fi
say "Pulling $MODEL (~2.5 GB, Apache-2.0)"
ollama pull "$MODEL"

say "Python environment"
if [[ $MEDIA == 1 ]]; then
  uv sync --extra media
else
  uv sync
fi

if [[ $MEDIA == 1 ]]; then
  say "whisper.cpp"
  need whisper-cli || brew install whisper-cpp
  mkdir -p models
  f="models/ggml-${WHISPER_MODEL}.bin"
  if [[ ! -f "$f" ]]; then
    say "Downloading Whisper $WHISPER_MODEL model (MIT)"
    curl -fL --progress-bar -o "$f" \
      "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-${WHISPER_MODEL}.bin"
  fi
  echo "PaddleOCR mobile models download on first OCR call to ~/.paddlex/official_models."
fi

[[ -f .env ]] || cp .env.example .env

say "Health check"
uv run little-things doctor || true
