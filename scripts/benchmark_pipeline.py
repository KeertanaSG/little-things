#!/usr/bin/env python3
"""Benchmark the extraction pipeline against labelled samples.

  uv run python scripts/benchmark_pipeline.py                      # default model
  uv run python scripts/benchmark_pipeline.py --models qwen3:4b-instruct,gemma3:4b
  uv run python scripts/benchmark_pipeline.py --limit 5 --repeat 2

Samples are JSONL rows: {"id", "caption"?, "user_note"?, "video"?, "images"?, "expected": {
"categories": [...], "fields": {"block.field": value}, "null_fields": [...]}}. Media paths are
relative to fixtures/eval/.

Reports per model: output validity, category precision/recall (multilabel), field-level
accuracy, hallucination rate on fields that must be null, latency p50/p95, tokens, memory,
tier distribution. Writes JSON to benchmarks/results/ and prints a Markdown table.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rapidfuzz import fuzz

from little_things.config import Settings
from little_things.grounding import normalise
from little_things.pipeline import Pipeline
from little_things.schemas import ExtractionResult, ImportRequest

MATCH = 85  # fuzzy score counted as a correct string field


def get_path(result: ExtractionResult, dotted: str):
    if result.extraction is None:
        return None
    block, field = dotted.split(".")
    obj = getattr(result.extraction, block, None)
    return None if obj is None else getattr(obj, field, None)


def _item_text(x) -> str:
    if isinstance(x, str):
        return x
    return getattr(x, "name", None) or str(x)


def score_field(pred, expected) -> float:
    """1/0 for scalars; recall of expected items for lists (empty expected -> 1 if pred empty)."""
    if isinstance(expected, list):
        pred_items = [normalise(_item_text(p)) for p in (pred or [])]
        if not expected:
            return 1.0 if not pred_items else 0.0
        hits = sum(
            any(fuzz.partial_ratio(normalise(e), p) >= MATCH for p in pred_items)
            for e in expected
        )
        return hits / len(expected)
    if pred is None:
        return 0.0
    if isinstance(expected, (int, float)):
        return 1.0 if pred == expected else 0.0
    # token_set_ratio: "42 Elm Street" matches "42 Elm Street, Portland"
    return 1.0 if fuzz.token_set_ratio(normalise(str(expected)), normalise(str(pred))) >= MATCH else 0.0


def pct(xs: list[float], q: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))], 3)


def run_model(model: str, samples: list[dict], repeat: int) -> dict:
    s = Settings(llm_model=model, cache_enabled=False)
    pipe = Pipeline(s)
    ok, detail = pipe.provider.health()
    if not ok:
        return {"model": model, "error": detail}

    rows = []
    tp = fp = fn = 0
    for sample in samples:
        for _ in range(repeat):
            base = ROOT / "fixtures/eval"
            req = ImportRequest(
                caption=sample.get("caption"),
                user_note=sample.get("user_note"),
                video_path=base / sample["video"] if sample.get("video") else None,
                image_paths=[base / p for p in sample.get("images", [])],
            )
            t0 = time.perf_counter()
            res = pipe.run(req)
            wall = time.perf_counter() - t0
            exp = sample["expected"]
            exp_cats = set(exp["categories"])
            got = {c.value for c in res.categories}
            tp += len(got & exp_cats)
            fp += len(got - exp_cats)
            fn += len(exp_cats - got)
            field_scores = {k: score_field(get_path(res, k), v) for k, v in exp["fields"].items()}
            halluc = [k for k in exp.get("null_fields", []) if get_path(res, k) not in (None, [])]
            rows.append({
                "id": sample["id"],
                "valid": res.output_valid,
                "expected_categories": sorted(exp_cats),
                "categories": sorted(got),
                "field_scores": field_scores,
                "hallucinated_fields": halluc,
                "null_fields_checked": len(exp.get("null_fields", [])),
                "completeness": res.completeness,
                "tier": int(res.tier),
                "latency_s": round(wall, 3),
                "llm_calls": res.metrics.llm_calls,
                "prompt_tokens": res.metrics.llm_prompt_tokens,
                "completion_tokens": res.metrics.llm_completion_tokens,
                "peak_rss": res.metrics.process_peak_rss_bytes,
                "model_mem": res.metrics.llm_model_memory_bytes,
                "cpu_mean": res.metrics.cpu_percent_mean,
                "warnings": res.warnings,
            })
            print(f"  {sample['id']}: cats={sorted(got)} fields="
                  f"{statistics.mean(field_scores.values()) if field_scores else 1:.2f} "
                  f"{wall:.1f}s", file=sys.stderr)

    lat = [r["latency_s"] for r in rows]
    all_field_scores = [v for r in rows for v in r["field_scores"].values()]
    null_checked = sum(r["null_fields_checked"] for r in rows)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {
        "model": model,
        "samples": len(rows),
        "validity_rate": round(sum(r["valid"] for r in rows) / len(rows), 3),
        "category_precision": round(precision, 3),
        "category_recall": round(recall, 3),
        "category_f1": round(2 * precision * recall / (precision + recall), 3)
        if precision + recall else 0.0,
        "field_accuracy": round(statistics.mean(all_field_scores), 3) if all_field_scores else None,
        "hallucination_rate": round(sum(len(r["hallucinated_fields"]) for r in rows)
                                    / null_checked, 3) if null_checked else None,
        "mean_completeness": round(statistics.mean(r["completeness"] for r in rows), 3),
        "latency_p50_s": pct(lat, 0.5),
        "latency_p95_s": pct(lat, 0.95),
        "mean_prompt_tokens": round(statistics.mean(r["prompt_tokens"] for r in rows)),
        "mean_completion_tokens": round(statistics.mean(r["completion_tokens"] for r in rows)),
        "mean_llm_calls": round(statistics.mean(r["llm_calls"] for r in rows), 2),
        "model_memory_gb": round(max((r["model_mem"] or 0) for r in rows) / 1e9, 2),
        "pipeline_peak_rss_mb": round(max((r["peak_rss"] or 0) for r in rows) / 1e6),
        "mean_cpu_percent": round(statistics.mean(r["cpu_mean"] or 0 for r in rows), 1),
        "tiers": {str(t): sum(r["tier"] == t for r in rows) for t in sorted({r["tier"] for r in rows})},
        "rows": rows,
    }


def markdown(summaries: list[dict]) -> str:
    cols = ["model", "samples", "validity_rate", "category_f1", "category_precision",
            "category_recall", "field_accuracy", "hallucination_rate", "latency_p50_s",
            "latency_p95_s", "mean_completion_tokens", "model_memory_gb"]
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for s in summaries:
        out.append("| " + " | ".join(str(s.get(c, s.get("error", ""))) for c in cols) + " |")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=Path, default=ROOT / "fixtures/eval/samples.jsonl")
    ap.add_argument("--models", default=None, help="comma-separated Ollama model tags")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--repeat", type=int, default=1, help="runs per sample (determinism check)")
    ap.add_argument("--out", type=Path, default=ROOT / "benchmarks/results")
    args = ap.parse_args()

    samples = [json.loads(line) for line in args.samples.read_text().splitlines() if line.strip()]
    samples = samples[: args.limit] if args.limit else samples
    models = args.models.split(",") if args.models else [Settings().llm_model]

    summaries = []
    for model in models:
        print(f"== {model} ({len(samples)} samples x{args.repeat})", file=sys.stderr)
        summaries.append(run_model(model, samples, args.repeat))

    args.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = args.out / f"benchmark_{stamp}.json"
    path.write_text(json.dumps(summaries, indent=2, default=str))
    print(markdown(summaries))
    print(f"\nFull results: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
