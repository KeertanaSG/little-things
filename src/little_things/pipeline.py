"""Cascading extraction pipeline.

Tier 0  cache hit (same inputs + model + prompt version)
Tier 1  caption / user note only
Tier 2  + one media signal: transcript (video with audio) or OCR (screenshots / silent video)
Tier 3  + both transcript and OCR
Tier 4  local VLM          -- NOT IMPLEMENTED (evaluate only if Tier 3 accuracy is insufficient)
Tier 5  paid fallback      -- NOT IMPLEMENTED, disabled by default

Escalation happens only when the previous tier's completeness is below the threshold and the
needed media is actually present.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
import uuid
from pathlib import Path

from .acquisition import acquire
from .classify import classify_rules
from .config import Settings, get_settings
from .extractor import PROMPT_VERSION, extract
from .grounding import enforce_grounding
from .llm import LLMError, LLMProvider, LLMUnavailable, get_provider
from .maps import build_map_links
from .metrics import ResourceMonitor, timed
from .schemas import (
    AcquiredContent,
    Category,
    Evidence,
    ExtractionResult,
    ImportRequest,
    LLMExtraction,
    Metrics,
    RuleClassification,
    Tier,
)

ALL_CATEGORIES = list(Category)


# ---------- completeness ----------


def _filled(v: object) -> bool:
    return v not in (None, "", [], {})


KEY_FIELDS: dict[Category, list[str | tuple[str, ...]]] = {
    Category.restaurant: ["name", "city", ("cuisine", "dishes")],
    Category.experience: ["name", "city", "activity_type"],
    Category.fitness: ["exercises", ("target_muscles", "workout_name")],
    Category.recipe: ["ingredients", "steps", "title"],
}


def completeness(ex: LLMExtraction | None) -> float:
    """Fraction of key fields filled, averaged over the extracted categories."""
    if ex is None or not ex.categories:
        return 0.0
    per_cat = []
    for cat in ex.categories:
        block = getattr(ex, cat.value)
        if block is None:
            per_cat.append(0.0)
            continue
        fields = KEY_FIELDS[cat]
        hits = sum(
            any(_filled(getattr(block, f)) for f in (k if isinstance(k, tuple) else (k,)))
            for k in fields
        )
        per_cat.append(hits / len(fields))
    return round(sum(per_cat) / len(per_cat), 3)


# ---------- cache ----------


def _cache_key(acq: AcquiredContent, s: Settings) -> str:
    payload = json.dumps({
        "v": PROMPT_VERSION, "model": s.llm_model, "caption": acq.caption,
        "note": acq.user_note, "media": acq.content_sha256,
    }, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def _cache_get(key: str, s: Settings) -> ExtractionResult | None:
    p = s.cache_dir / f"{key}.json"
    if s.cache_enabled and p.exists():
        return ExtractionResult.model_validate_json(p.read_text())
    return None


def _cache_put(result: ExtractionResult, s: Settings) -> None:
    if not (s.cache_enabled and result.cache_key and result.output_valid):
        return
    s.cache_dir.mkdir(parents=True, exist_ok=True)
    (s.cache_dir / f"{result.cache_key}.json").write_text(result.model_dump_json())


# ---------- media stages ----------


def _transcribe(
    video: Path, workdir: Path, s: Settings, warnings: list[str], m: Metrics
) -> list[Evidence]:
    from .media.ffmpeg import MediaError, extract_audio, probe
    from .media.transcribe import transcribe, whisper_available

    ok, detail = whisper_available(s.whisper_cli, s.whisper_model_path)
    if not ok:
        warnings.append(f"transcription skipped: {detail}")
        return []
    try:
        if not probe(video, s.ffprobe_bin).has_audio:
            warnings.append("transcription skipped: video has no audio track")
            return []
        wav = extract_audio(video, workdir / "audio.wav", s.ffmpeg_bin)
        m.temp_storage_peak_bytes = max(m.temp_storage_peak_bytes, _dir_size(workdir))
        try:
            return transcribe(wav, s.whisper_cli, s.whisper_model_path, s.whisper_language,
                              s.whisper_threads)
        finally:
            wav.unlink(missing_ok=True)  # never retain user audio
    except MediaError as e:
        warnings.append(f"transcription failed: {e}")
        return []


def _ocr(acq: AcquiredContent, s: Settings, warnings: list[str]) -> list[Evidence]:
    try:
        import cv2

        from .media.frames import sample_frames
        from .media.ocr import dedupe_ocr, ocr_image
    except ImportError:
        warnings.append("OCR skipped: install the media extra (uv sync --extra media)")
        return []
    frames: list[tuple[float, list]] = []
    try:
        if acq.video_path:
            for f in sample_frames(acq.video_path, s.frame_sample_fps, s.frame_scene_threshold,
                                   s.frame_max_gap_s, s.frame_dedup_hamming, s.frame_max_frames):
                frames.append((round(f.t, 2), ocr_image(
                    f.image, s.ocr_min_confidence, s.ocr_det_model, s.ocr_rec_model)))
        for p in acq.image_paths:
            img = cv2.imread(str(p))
            if img is None:
                warnings.append(f"could not read image {p.name}")
                continue
            frames.append((None, ocr_image(  # type: ignore[arg-type]
                img, s.ocr_min_confidence, s.ocr_det_model, s.ocr_rec_model)))
    except RuntimeError as e:
        warnings.append(f"OCR failed: {e}")
        return []
    return dedupe_ocr(frames)


def _transcript_only_names(ex: LLMExtraction | None, evidence: list[Evidence], min_score: int
                           ) -> list[str]:
    """Venue names that appear only in speech-recognised text (spelling unverified)."""
    if ex is None:
        return []
    from .grounding import is_grounded, normalise

    written = normalise(" ".join(e.text for e in evidence if e.source != "transcript"))
    names = [b.name for b in (ex.restaurant, ex.experience) if b is not None and b.name]
    return [n for n in names if not is_grounded(n, written, min_score)]


def _dir_size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0


# ---------- main entry ----------


class Pipeline:
    def __init__(self, settings: Settings | None = None, provider: LLMProvider | None = None):
        self.s = settings or get_settings()
        self.provider = provider or get_provider(self.s)

    def run(self, req: ImportRequest) -> ExtractionResult:
        t_start = time.perf_counter()
        metrics = Metrics(llm_model=self.s.llm_model)
        warnings: list[str] = []
        with ResourceMonitor() as mon:
            with timed(metrics.stage_latency_s, "acquire"):
                acq = acquire(req, self.s.allowed_providers)
            warnings += [f"needs user input: {x}" for x in acq.needs_user_input]

            key = _cache_key(acq, self.s)
            cached = _cache_get(key, self.s)
            if cached:
                cached.tier = Tier.cache
                cached.tiers_attempted = [Tier.cache]
                cached.metrics = Metrics(total_latency_s=round(time.perf_counter() - t_start, 3))
                return cached

            result = self._cascade(acq, metrics, warnings)
            result.cache_key = key

        metrics.total_latency_s = round(time.perf_counter() - t_start, 3)
        metrics.process_peak_rss_bytes = mon.peak_rss
        metrics.cpu_percent_mean, metrics.cpu_percent_peak = mon.cpu_mean, mon.cpu_peak
        usage = self.provider.resource_usage()
        metrics.llm_model_memory_bytes, metrics.llm_model_vram_bytes = (
            usage.memory_bytes, usage.vram_bytes)
        metrics.estimated_cost_usd = round(
            metrics.total_latency_s / 3600 * self.s.compute_cost_per_hour_usd, 6)
        result.metrics = metrics
        _cache_put(result, self.s)
        return result

    # ---------------------------------------------------------------

    def _cascade(
        self, acq: AcquiredContent, m: Metrics, warnings: list[str]
    ) -> ExtractionResult:
        s = self.s
        evidence: list[Evidence] = []
        if acq.caption and acq.caption.strip():
            evidence.append(Evidence(source="caption", text=acq.caption))
        if acq.user_note and acq.user_note.strip():
            evidence.append(Evidence(source="user_note", text=acq.user_note))

        has_video = acq.video_path is not None
        has_images = bool(acq.image_paths)
        text_len = sum(len(e.text) for e in evidence)

        attempted: list[Tier] = []
        extraction: LLMExtraction | None = None
        rules: RuleClassification = classify_rules("", s.rule_confidence_threshold)
        llm_down = False
        tier = Tier.caption

        def step(t: Tier) -> None:
            nonlocal extraction, rules, llm_down, tier
            attempted.append(t)
            tier = t
            all_text = "\n".join(e.text for e in evidence)
            with timed(m.stage_latency_s, "rules"):
                rules = classify_rules(all_text, s.rule_confidence_threshold)
            if llm_down or not evidence:
                return
            offered = rules.candidates if rules.confident else ALL_CATEGORIES
            try:
                with timed(m.stage_latency_s, "llm"):
                    att = extract(self.provider, evidence, offered, s.llm_max_retries)
            except LLMUnavailable as e:
                llm_down = True
                warnings.append(f"LLM unavailable, rules-only classification: {e}")
                return
            except LLMError as e:
                warnings.append(f"LLM error: {e}")
                return
            m.llm_calls += len(att.responses)
            m.llm_prompt_tokens += sum(r.prompt_tokens for r in att.responses)
            m.llm_completion_tokens += sum(r.completion_tokens for r in att.responses)
            warnings.extend(f"tier {int(t)}: {err}" for err in att.errors)
            if att.extraction is not None:
                extraction = att.extraction

        def sufficient() -> bool:
            if extraction is None or completeness(extraction) < s.completeness_threshold:
                return False
            # Names heard but never seen in writing: worth one OCR pass to verify spelling.
            if has_video and "ocr" not in {e.source for e in evidence}:
                unverified = _transcript_only_names(extraction, evidence, s.grounding_min_score)
                if unverified:
                    warnings.append(f"escalating to OCR to verify transcript-only names: "
                                    f"{unverified}")
                    return False
            return True

        # Tier 1: caption only (skip the LLM call when the caption is clearly too thin
        # and media is available to escalate to).
        if text_len >= s.caption_min_chars_for_sufficiency or not (has_video or has_images):
            step(Tier.caption)

        # Tier 2/3: media, only if needed and present.
        if not sufficient() and (has_video or has_images):
            workdir = s.temp_dir / uuid.uuid4().hex
            workdir.mkdir(parents=True, exist_ok=True)
            try:
                first, second = (("transcript", "ocr") if has_video else ("ocr", None))
                for stage in (first, second):
                    if stage is None or sufficient():
                        break
                    with timed(m.stage_latency_s, stage):
                        new = (_transcribe(acq.video_path, workdir, s, warnings, m)  # type: ignore[arg-type]
                               if stage == "transcript" else _ocr(acq, s, warnings))
                    if not new:
                        continue
                    evidence.extend(new)
                    used_media = {e.source for e in evidence} & {"transcript", "ocr"}
                    step(Tier.combined if len(used_media) == 2 else Tier.single_media)
            finally:
                shutil.rmtree(workdir, ignore_errors=True)

        if not attempted:
            attempted.append(Tier.caption)
        if not evidence:
            warnings.append("no analysable content: provide caption text, video or screenshots")

        # ---- post-processing ----
        output_valid = extraction is not None
        map_links = []
        if extraction is not None:
            # Drop detail blocks for categories the model did not assign.
            for cat in Category:
                if cat not in extraction.categories and getattr(extraction, cat.value):
                    setattr(extraction, cat.value, None)
            # Drop categories the model asserted without any details AND without rule support
            # (small models over-assign, e.g. "experience" for every restaurant visit).
            kept_cats = []
            for cat in extraction.categories:
                block = getattr(extraction, cat.value)
                empty = block is None or not any(_filled(v) for v in block.model_dump().values())
                if empty and rules.scores.get(cat, 0) < s.rule_confidence_threshold:
                    warnings.append(f"category {cat.value!r} dropped: no details, no rule support")
                else:
                    kept_cats.append(cat)
            extraction.categories = kept_cats
            evidence_text = "\n".join(e.text for e in evidence)
            warnings += enforce_grounding(extraction, evidence_text, s.grounding_min_score)
            map_links, map_warn = build_map_links(extraction)
            warnings += map_warn
            categories = extraction.categories
            if rules.confident and not set(rules.candidates) & set(categories):
                warnings.append(f"rules ({[c.value for c in rules.candidates]}) and LLM "
                                f"({[c.value for c in categories]}) disagree")
            method = "rules+llm" if rules.candidates else "llm"
        else:
            categories = rules.candidates
            method = "rules"
        if not categories:
            warnings.append("could not classify content")

        return ExtractionResult(
            tier=tier,
            tiers_attempted=attempted,
            categories=categories,
            classification_method=method,
            rule_classification=rules,
            extraction=extraction,
            output_valid=output_valid,
            completeness=completeness(extraction),
            warnings=warnings,
            evidence=evidence,
            map_links=map_links,
            acquisition=acq,
        )
