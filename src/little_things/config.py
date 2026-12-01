"""Runtime configuration. Every value can be overridden via environment or `.env` (prefix LT_)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LT_", env_file=".env", extra="ignore")

    # --- LLM (local by default) ---
    llm_provider: str = "ollama"
    ollama_endpoint: str = "http://localhost:11434"
    llm_model: str = "qwen3:4b-instruct"
    llm_context_length: int = 8192
    llm_max_output_tokens: int = 1024
    llm_temperature: float = 0.0
    llm_seed: int = 42
    llm_timeout_s: float = 120.0
    llm_max_retries: int = Field(2, ge=0, le=5)
    llm_keep_alive: str = "10m"

    # Paid fallback (Tier 5). Not implemented; must stay disabled unless explicitly approved.
    paid_fallback_enabled: bool = False

    # --- Transcription (whisper.cpp) ---
    whisper_cli: str = "whisper-cli"
    whisper_model_path: Path = Path("models/ggml-base.bin")
    whisper_language: str = "auto"
    whisper_threads: int = 4

    # --- Video / OCR ---
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"
    frame_sample_fps: float = 2.0
    frame_scene_threshold: float = 0.35  # 1 - histogram correlation
    frame_max_gap_s: float = 4.0  # keep at least one frame per gap even without a scene change
    frame_dedup_hamming: int = 6  # dHash distance at or below which frames are duplicates
    frame_max_frames: int = 24
    ocr_det_model: str = "PP-OCRv5_mobile_det"
    ocr_rec_model: str = "en_PP-OCRv5_mobile_rec"  # PP-OCRv5_mobile_rec for multilingual
    ocr_min_confidence: float = 0.6

    # --- Pipeline ---
    caption_min_chars_for_sufficiency: int = 40
    completeness_threshold: float = 0.6  # escalate to next tier below this
    rule_confidence_threshold: float = 0.5
    grounding_min_score: int = 80  # rapidfuzz partial_ratio needed to keep an extracted name/place
    cache_enabled: bool = True
    cache_dir: Path = Path(".cache/extractions")
    temp_dir: Path = Path("tmp")
    allowed_providers: list[str] = ["user_provided", "instagram_link", "fixture"]

    # --- Cost model (see docs/COST_ANALYSIS.md) ---
    compute_cost_per_hour_usd: float = 0.0  # 0 on a dev laptop; set to host price when evaluating


@lru_cache
def get_settings() -> Settings:
    return Settings()
