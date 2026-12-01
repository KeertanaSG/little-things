# Dependency & Licence Inventory

Last reviewed: 2026-12-01. Versions are those installed by `uv sync --extra media` on macOS
arm64. Regenerate the Python list with the snippet at the bottom. **Not legal advice.** Have
counsel confirm before distribution.

Risk column: **OK** = permissive, no action; **Note** = obligations to meet; **Watch** =
restriction that affects some deployment models; **Block** = not commercially usable.

## Models

| Model | Used for | Licence | Risk | Notes |
|---|---|---|---|---|
| Qwen3-4B-Instruct-2507 (`qwen3:4b-instruct`) | Extraction | Apache-2.0 | OK | Keep the licence and NOTICE with redistributed weights |
| Whisper `ggml-base` (OpenAI weights, converted by ggml-org) | Transcription | MIT | OK | |
| PP-OCRv5 mobile det / en rec | OCR | Apache-2.0 | OK | Downloaded by PaddleX on first use into `~/.paddlex`. Pre-bake into the image for production |
| Qwen3-VL-4B-Instruct | Tier 4 candidate (not used) | Apache-2.0 | OK | Check the model card before use |
| **Qwen2.5-VL-3B-Instruct** | Suggested in the spec (not used) | **Qwen Research License** | **Block** | Non-commercial. Don't use. Some mirrors mislabel it Apache-2.0 |
| `llama3` (already on this machine) | Not used | Meta Llama 3 Community License | Watch | 700M MAU cap, attribution and acceptable-use policy. Don't make it the default |
| all-MiniLM-L6-v2 | Possible semantic dedup (not used) | Apache-2.0 | OK | |

## Native tools (invoked as separate processes)

| Tool | Version | Licence | Risk | Notes |
|---|---|---|---|---|
| Ollama | 0.33.3 | MIT | OK | |
| whisper.cpp / ggml | 1.9.6 | MIT | OK | |
| FFmpeg (Homebrew build) | 9.1 | **GPL-3.0-or-later** (built with GPL codecs such as x264) | Note | Fine to run server-side as a subprocess. If you ever **ship** FFmpeg in a distributed binary (e.g. inside the mobile app), use an LGPL build without GPL components, and meet the LGPL relinking and source obligations |
| SQLite | system | Public domain | OK | Planned |
| PostgreSQL | — | PostgreSQL License | OK | Planned |

## Python packages (direct)

| Package | Version | Licence | Risk |
|---|---|---|---|
| pydantic / pydantic-core / pydantic-settings | 2.14.4 / 2.50.5 / 2.16.3 | MIT | OK |
| httpx | 0.29.0 | BSD-3-Clause | OK |
| rapidfuzz | 3.14.6 | MIT | OK |
| psutil | 7.2.2 | BSD-3-Clause | OK |
| opencv-contrib-python | 4.10.0.84 | Apache-2.0 (the wheel bundles FFmpeg libs under LGPL) | Note |
| pillow | 13.0.0 | MIT-CMU (HPND) | OK |
| numpy | 2.5.5 | BSD-3-Clause and others (all permissive) | OK |
| paddleocr / paddlex / paddlepaddle | 3.4.1 / 3.4.3 / 3.3.1 | Apache-2.0 | OK |
| pytest, ruff (dev only) | 9.2.0, 0.17.6 | MIT | OK |

## Python packages (transitive, flagged)

| Package | Licence | Risk | Notes |
|---|---|---|---|
| certifi, tqdm | MPL-2.0 | Note | File-level copyleft. No obligation unless we modify their files |
| crc32c | LGPL-2.0+ | Note | Pulled in by PaddleX. Dynamic import is fine for server use |
| python-bidi | LGPL | Note | Pulled in by PaddleX. Same as above |
| modelscope, huggingface_hub, aistudio_sdk, bce-python-sdk | Apache-2.0 | Note | PaddleX model-download clients. They make network calls to model hosts on first use. Pre-download the models and set `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True` (done in `media/ocr.py`) |

Everything else in the environment (about 60 packages) is MIT, BSD, Apache-2.0, PSF, 0BSD,
MIT-0, Unlicense or Zlib.

## Planned (Milestones 5–7)

| Component | Licence | Risk |
|---|---|---|
| FastAPI, SQLAlchemy, Alembic | MIT | OK |
| Supabase Auth (GoTrue) | MIT (self-hosted). Hosted Supabase is a paid service with a free tier | Note: a paid dependency needs approval |
| MapLibre GL JS | BSD-3-Clause | OK |
| OpenStreetMap data | ODbL | Note: attribution, and share-alike for derived databases |
| OSM tiles / Nominatim | Usage policies (no heavy use, 1 req/s, no bulk geocoding) | Watch: self-host or use a compliant provider |

## Regenerating the Python list

```bash
uv run python - <<'EOF'
from importlib.metadata import distributions
for d in sorted(distributions(), key=lambda d: d.metadata["Name"].lower()):
    m = d.metadata
    lic = m.get("License-Expression") or "; ".join(
        c.split("::")[-1].strip() for c in (m.get_all("Classifier") or []) if c.startswith("License ::"))
    print(f'{m["Name"]}|{d.version}|{lic}')
EOF
```
