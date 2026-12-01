# Cost Analysis

**Bottom line:** the pipeline has **no per-call fees**. Its cost is the compute time of
whatever machine runs it. On the dev laptop the marginal cost is about $0. In production, cost
per import = seconds of compute × host price per second ÷ imports processed concurrently.
Choosing a host is Milestone 7. The figures below are measurements plus a formula, **not
hosting quotes**.

## 1. Measured resource use per import (Apple M5, 16 GB)

See [MODEL_BENCHMARKS.md](MODEL_BENCHMARKS.md) for method and caveats.

| Import type | Tier | Wall time (p50) | LLM tokens (in/out) | Extra RAM beyond model | Temp disk |
|---|---|---|---|---|---|
| Cached repeat | 0 | under 0.1 s | 0 | negligible | 0 |
| Caption, restaurant or experience | 1 | about 8.5–9 s | about 450 / 160 | about 50 MB | 0 |
| Caption, recipe or workout | 1 | about 14–16 s | about 480 / 275 | about 50 MB | 0 |
| Video, transcript sufficient | 2 | about 10 s | about 520 / 170 | about 400 MB | about 32 KB per second of audio (deleted) |
| Video, transcript + OCR | 3 | about 23 s | about 1,100 / 325 (2 calls) | about 1.0 GB | same |

Fixed footprint: the LLM stays resident at **3.9 GB** (configurable `keep_alive`). whisper.cpp
`base` uses about 150 MB per call. PaddleOCR mobile uses about 1 GB once loaded.
**Minimum practical host: 8 GB RAM. Recommended: 16 GB.**

## 2. Cost formula

```
cost_per_import = (wall_seconds / 3600) × host_price_per_hour / effective_concurrency
```

The pipeline records `metrics.estimated_cost_usd` using `LT_COMPUTE_COST_PER_HOUR_USD`
(default 0) at concurrency 1. Ollama can serve parallel requests (`OLLAMA_NUM_PARALLEL`), and
batching raises throughput below linear. Measure concurrency on the real host.

**Serial throughput per machine** (measured speeds, concurrency 1):

| Mix | Avg seconds/import | Imports per machine-hour |
|---|---|---|
| 100% caption | 11 | about 330 |
| 80% caption / 20% video (Tier 3) | 13.4 | about 270 |
| 50% / 50% | 17 | about 210 |

**Illustrative cost per 1,000 imports** at hypothetical host prices (replace these with real
quotes in Milestone 7):

| Host price/hour (hypothetical) | 100% caption | 80/20 mix | 50/50 mix |
|---|---|---|---|
| $0.10 | $0.31 | $0.37 | $0.47 |
| $0.50 | $1.53 | $1.86 | $2.36 |
| $1.00 | $3.06 | $3.72 | $4.72 |

These assume **Apple-Metal-class speed**. A CPU-only VM will likely be several times slower per
import, which multiplies these numbers proportionally. Whether a CPU VM, an Apple Silicon host
or a small GPU instance is cheapest per import is exactly what Milestone 7 must measure, using
`scripts/benchmark_pipeline.py` on each candidate.

## 3. What drives cost (and the levers)

| Driver | Share of time | Lever |
|---|---|---|
| LLM output tokens | about 90% of Tier 1 | Fewer output fields, e.g. derive `missing_information` in code (−2 s). Category-narrowed schemas (done). A smaller model if accuracy holds |
| Second LLM call on video | about 8 s per video | Merge Tiers 2 and 3 when the caption is thin (see benchmarks) |
| OCR model choice | 22 s → 4 s | Mobile models (done) |
| Cache hits | 100% saved | Same-user re-imports. Cross-user reuse needs rights review (see CONTENT_ACQUISITION.md §4) |
| Idle model memory | 3.9 GB RAM held | `LT_LLM_KEEP_ALIVE` trades RAM for cold-start latency (a few seconds to reload) |

## 4. Other recurring costs (planned components)

| Item | Expected cost | Notes |
|---|---|---|
| Database | $0 on SQLite. Postgres only when concurrency requires it | |
| Auth | $0 self-hosted (GoTrue) or a vendor free tier | Any paid tier needs approval |
| Maps | $0: external search links only | No geocoding or tile usage |
| Storage | Near zero if user media isn't retained | Temp files are deleted per import |
| Paid inference | $0: disabled, not implemented | |
| App stores | Apple Developer Program fee, Google Play one-time fee | Unavoidable for native sharing (Milestone 4). Already a known fixed cost |

## 5. Unknowns that could change this

- Real-world caption length and mix of video vs caption imports.
- Speed on CPU-only hosts.
- How much concurrency Ollama sustains on the chosen host.
- Whether a larger model is needed after the 100-sample evaluation. An 8B model would roughly
  double time and memory.
