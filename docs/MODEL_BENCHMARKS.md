# Model Benchmarks

Reproduce with `uv run python scripts/benchmark_pipeline.py --repeat 2`. The raw results are in
`benchmarks/results/benchmark_20261201T164002Z.json`.

## Setup

| | |
|---|---|
| Date | 2026-12-01 |
| Hardware | Apple M5, 16 GB unified memory (dev laptop) |
| LLM | `qwen3:4b-instruct` (Qwen3-4B-Instruct-2507, Q4_K_M) via Ollama 0.33.3, Metal |
| Settings | temperature 0, seed 42, top_k 1, num_ctx 8192, max 1024 output tokens, prompt `2026-12-01.4` |
| Dataset | `fixtures/eval/samples.jsonl`: **20 synthetic captions** (5 per category, including sparse and multilabel cases), each run twice |

> **Caveat:** 20 synthetic captions written by the developer don't meet Milestone 2, which
> calls for 100 real samples, 25 per category. Treat these numbers as a smoke-level baseline,
> not as evidence of production accuracy. Real captions are messier: slang, multiple languages,
> emoji-only posts, and long hashtag blocks.

## Results: Tier 1 (caption only)

| Metric | Value |
|---|---|
| Valid structured output (first or retried attempt) | **100%** (40/40) |
| Determinism (repeat runs with identical output and token counts) | **100%** (20/20 pairs) |
| Category precision / recall / F1 | 1.00 / 0.91 / **0.95** |
| Field-level accuracy | **0.90** |
| Hallucination rate (fields that must be null but were filled) | **0.00** (0 of 20 checks) |
| Mean completeness | 0.91 |
| Latency p50 / p95 | **9.3 s / 17.4 s** |
| Tokens per import (prompt / completion) | 464 / 218 |
| LLM calls per import | 1.0 |
| Model memory (Ollama resident, all on GPU) | 3.86 GB |
| Pipeline process peak RSS (excluding Ollama) | 54 MB |

Latency follows output length:

| Category | p50 latency | Mean completion tokens |
|---|---|---|
| Experience | 8.4 s | 158 |
| Restaurant | 8.9 s | 165 |
| Fitness | 14.0 s | 270 |
| Recipe | 15.5 s | 279 |

Generation speed is about 24 tokens/s on this machine. Recipe and workout lists dominate the
cost.

### Remaining errors

| Sample | Issue | Assessment |
|---|---|---|
| c03 | Missed `fitness` on a "high protein meal prep" recipe | The label is debatable. Product decision: should meal prep also count as fitness? |
| c05 | Missed `restaurant` for "recreated the dish from Harbor House Kitchen" | A real multilabel miss. The prompt rule added for this didn't fix it. Fix candidates: a rule-based signal ("from <Proper Noun> in <City>"), or a larger model |
| r03 | Put "Shinjuku" in city instead of neighbourhood | Acceptable. Both fields would feed the same map search |
| r04 | No dish for "best tacos in town" | Minor |
| r05 | No cuisine inferred from "Sushi Bar" / omakase | Intended: the prompt forbids inference |

### Tuning history (same 20 samples)

| Change | Field accuracy | Notes |
|---|---|---|
| Initial | — | Nested fields were skipped and the summary ran away |
| Every schema field required | 0.77 | Constrained decoding had let the model omit optional fields |
| Removed `summary` (Ollama ignores `maxLength`; greedy decoding looped until the token limit) | 0.77 | Fixed truncated JSON. Latency fell from 17 s to 9 s on restaurant posts |
| Price and city guidance, scoring uses token-set match, one label fixed | 0.89–0.90 | |

## Results: Tiers 2–3 (video)

These numbers come from **one** synthetic reel: 12 s, three text cards plus text-to-speech
narration, and a thin caption ("you NEED to try this 😍"). Treat them as indicative only.

| Stage | Time (warm) | Notes |
|---|---|---|
| FFmpeg audio extraction + whisper.cpp `base` (Metal) | 0.6–0.9 s | First-ever run took 14.6 s (Metal warm-up) |
| Frame sampling + PaddleOCR PP-OCRv5 **mobile** (3 unique frames) | 3.8 s | First run 7.4 s (model load) |
| Same, with PaddleOCR **server** models (default) | 21.8 s | Peak RSS 4.5 GB. **Rejected** |
| LLM, 2 calls (Tier 2, then Tier 3) | 16.5–18.5 s | |
| **Total, Tier 3** | **about 23 s** | Pipeline peak RSS about 1.0 GB (Paddle), plus the 3.9 GB model |
| Temp storage | 382 KB WAV | Deleted right after transcription |

Quality finding: whisper heard "Veracruz **Takeria**", "**meagre** taco" and "**orchata**". With
OCR evidence, and the rule that written sources win on spelling, the final output is fully
correct: "Veracruz Taqueria", "Migas taco", "horchata", "Austin, TX". This is why a venue name
that appears only in the transcript triggers an OCR pass even when completeness looks
sufficient.

## Not yet measured

- Accuracy on 100 real samples (Milestone 2). This is the main gap.
- Multilingual captions and audio. `ggml-base` is multilingual, but quality is unmeasured.
- Alternative models. Per the spec, benchmark these only if accuracy proves insufficient.
  Candidates: `gemma3:4b` (check the Gemma terms first), `qwen3:8b` for quality, and a 1.7B
  model for speed. Compare with `--models a,b`.
- GPU utilisation. It isn't sampled because macOS requires `sudo powermetrics`.
- CPU-only hosts. Every number here uses Apple Metal. A CPU-only cloud VM will be several times
  slower; measure in Milestone 7.

## Optimisations identified, not yet done

1. **Video imports make two LLM calls** (Tier 2, then Tier 3), about 8 s extra. When the caption
   is thin, a video is present and OCR is cheap, run transcript and OCR together and call the
   LLM once.
2. Shorter outputs: drop `missing_information` from the LLM schema and derive it from null
   fields in code. That saves about 40–60 tokens (about 2 s).
3. Category-specific prompts cut prompt tokens when the rules are confident (already done).
   Measure how often the rules are confident on real data.
