# little-things

Local, open-source extraction pipeline that turns saved social posts into structured items:
**restaurants & cafés, experiences, fitness, recipes**. No paid APIs. Runs on a Mac.

This is **Milestone 1** (standalone pipeline). There is no API server or mobile app yet.

> **Read first:** [docs/CONTENT_ACQUISITION.md](docs/CONTENT_ACQUISITION.md). Instagram reels
> can't be imported automatically from a URL by any permitted means. The pipeline works on
> content the user supplies: caption text, a note, a video file or screenshots.

## Quick start

```bash
scripts/setup_local.sh            # Ollama + qwen3:4b-instruct + Python env (caption tier)
scripts/setup_local.sh --media    # + whisper.cpp + PaddleOCR (video/screenshot tiers)
uv run little-things doctor

uv run little-things extract --compact \
  --url "https://www.instagram.com/reel/ABC123/?igsh=x" \
  --caption "Finally tried Lucali in Carroll Gardens, Brooklyn 🍕 plain pie is unreal. Cash only, BYOB"

uv run little-things extract --caption "you need to try this" --video reel.mp4
uv run little-things extract --image screenshot1.png --image screenshot2.png
```

## How it works

```
ImportRequest ─► ContentProvider (user_provided | instagram_link | fixture)
             ─► Tier 0 cache? ─► Tier 1 caption ─► (insufficient & media present)
             ─► Tier 2 transcript or OCR ─► Tier 3 both ─► grounding check ─► map links
```

- **Hybrid classification:** regex rules and weighted keywords decide which category schemas
  the LLM sees. The LLM then classifies *and* extracts in a single schema-constrained call.
- **No invented facts:** names, places, dishes, exercises and ingredients that aren't present
  in the evidence are removed, with a warning. Unknown values stay `null`.
- **Escalation:** media stages run only when the caption is too thin or incomplete, or when a
  venue name was only *heard* (speech recognition misspells names, so OCR verifies them).
- Every result reports `tier`, `tiers_attempted`, `completeness`, `warnings`, evidence with
  timestamps, and metrics (latency per stage, tokens, memory, CPU, temp bytes, cost estimate).

## Development

```bash
uv run pytest                                   # 35 tests. No Ollama needed (scripted LLM double)
uv run python scripts/benchmark_pipeline.py     # needs Ollama. Writes benchmarks/results/*.json
```

## Docs

| | |
|---|---|
| [OPEN_SOURCE_STACK.md](docs/OPEN_SOURCE_STACK.md) | What's built, what's planned, what's rejected |
| [CONTENT_ACQUISITION.md](docs/CONTENT_ACQUISITION.md) | Feasibility blocker, permitted inputs, provider rules |
| [MODEL_BENCHMARKS.md](docs/MODEL_BENCHMARKS.md) | Accuracy, latency and memory measurements |
| [COST_ANALYSIS.md](docs/COST_ANALYSIS.md) | Per-import resource use and cost model |
| [LICENSES.md](docs/LICENSES.md) | Dependency and model licences, commercial-use flags |
