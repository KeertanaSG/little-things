# Open-Source Stack

Goal: a commercially usable MVP with no paid inference, minimal infrastructure and
interchangeable model providers. The whole pipeline runs locally on macOS (Apple Silicon).
Licence details are in [LICENSES.md](LICENSES.md).

## Status legend
**Built**: implemented and tested in this repo. **Planned**: chosen, not yet built.
**Rejected**: excluded by design.

## Extraction pipeline (Milestone 1, built)

| Concern | Choice | Status | Notes |
|---|---|---|---|
| LLM server | Ollama | Built | `llm/ollama.py`: schema-constrained `format`, temperature 0, fixed seed, `top_k=1`, configurable `num_ctx` |
| LLM model | `qwen3:4b-instruct` (Q4_K_M, about 2.5 GB on disk, 3.9 GB resident) | Built | Apache-2.0. Benchmarks in [MODEL_BENCHMARKS.md](MODEL_BENCHMARKS.md) |
| LLM abstraction | `LLMProvider` ABC | Built | Swap to llama.cpp `llama-server`, `mlx_lm.server` or a hosted provider by adding one class |
| Validation | Pydantic v2 | Built | Bounded retries with error feedback (`LT_LLM_MAX_RETRIES`) |
| Anti-hallucination | `grounding.py` (RapidFuzz) | Built | Names, places, dishes, exercises and ingredients absent from the evidence are removed, with a warning |
| Classification | Rules → weighted keywords → LLM | Built | Rules narrow which category schemas the LLM sees. Classification and extraction happen in **one** call |
| Transcription | whisper.cpp (`whisper-cli`, Metal) + `ggml-base` | Built | Runs only when the caption is insufficient. WAV deleted right after |
| Audio/video I/O | FFmpeg (subprocess) | Built | Never linked into our code |
| Frame analysis | OpenCV | Built | Adaptive sampling, HSV-histogram scene detection, dHash + histogram near-duplicate removal |
| OCR | PaddleOCR 3.x, PP-OCRv5 **mobile** det/rec | Built | The server models used 4.5 GB RSS and took 22 s per reel; mobile uses about 1 GB and 4 s |
| Image preprocessing | Pillow / OpenCV | Built | Downscale to 1280 px on the longest side before OCR |
| Duplicates | Canonical URL, SHA-256, normalised title, RapidFuzz, location-aware entity match | Built | `dedup.py`. No vector DB |
| Maps | External search links (OSM, Apple, Google URLs) | Built | No API keys, geocoding calls or tiles. Need user confirmation |
| Metrics | psutil sampler + Ollama `/api/ps` | Built | Latency per stage, tokens, RSS, CPU %, model memory, temp bytes, tier, cost estimate |
| Packaging | uv, Python 3.12 | Built | `uv sync` for core. `uv sync --extra media` adds OCR |

## Cascading tiers (built)

| Tier | Input | Implemented |
|---|---|---|
| 0 | Cached result (same inputs, model and prompt version) | Yes. Local file cache, single-tenant |
| 1 | Caption + user note | Yes |
| 2 | + transcript (video) **or** OCR (screenshots or silent video) | Yes |
| 3 | + both transcript and OCR | Yes. Also triggered when a venue name appears only in the transcript (spelling unverified) |
| 4 | Local VLM | **No.** Evaluate only if Tier 3 accuracy is insufficient. Candidate: Qwen3-VL-4B (Apache-2.0). **Not Qwen2.5-VL-3B, which uses a research licence** |
| 5 | Paid fallback | **No.** `LT_PAID_FALLBACK_ENABLED=false`, no code path |

Every result records `tier` and `tiers_attempted`.

## Application layer (planned, Milestones 5–6)

| Concern | Choice | Notes |
|---|---|---|
| API | FastAPI | Wraps `Pipeline.run()` |
| ORM / migrations | SQLAlchemy 2 + Alembic | |
| Dev DB | SQLite (WAL) + FTS5 | Full-text search over titles, places, dishes and ingredients |
| Prod DB | PostgreSQL, only once concurrency requires it | |
| Jobs | DB-backed queue (`SELECT … FOR UPDATE SKIP LOCKED` on Postgres; a single writer with an atomic `UPDATE … RETURNING` claim on SQLite) | Job claiming is tested separately for each database |
| Auth | Supabase Auth (GoTrue, MIT; can be self-hosted) or another commercially usable option | Decide in Milestone 5 |
| Embedded map (if ever) | MapLibre GL + OSM data | Must respect the OSM tile and Nominatim usage policies, or use a self-hosted or compliant tile provider |
| Semantic dedup (if ever) | `sentence-transformers/all-MiniLM-L6-v2` (Apache-2.0) | Only if fuzzy matching falls short |

## Rejected (by design)

Redis, Celery, Kafka, Kubernetes, Elasticsearch, Pinecone or any vector DB, managed GPU
infrastructure, microservices, paid inference APIs, paid STT, Google Places/paid geocoding,
scraping services.

## Swapping the LLM backend

Implement `LLMProvider.generate_json(system, user, json_schema)` and `health()`, then register
the class in `llm/__init__.py:get_provider`:

- **llama.cpp**: `llama-server` with `--jinja` exposes `/v1/chat/completions`. Pass the schema
  as `response_format: {type: "json_schema", ...}` (grammar-constrained).
- **MLX-LM**: `mlx_lm.server` exposes an OpenAI-compatible endpoint. Check its structured-output
  support before relying on it. Fall back to validation + retry.
- **Hosted**: allowed only behind an explicit flag, with cost tracking, and after approval.
