"""PaddleOCR wrapper with cross-frame text deduplication."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import numpy as np
from rapidfuzz import fuzz

from ..schemas import Evidence


@dataclass
class OCRLine:
    text: str
    score: float


@lru_cache(maxsize=2)
def _engine(det_model: str, rec_model: str) -> Any:
    # Skip Paddle's network reachability probe of model hosters on every start-up.
    os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    try:
        from paddleocr import PaddleOCR
    except ImportError as e:  # pragma: no cover - depends on optional extra
        raise RuntimeError("PaddleOCR not installed: uv sync --extra media") from e
    # Mobile det/rec models: a fraction of the server models' memory and latency; plenty for
    # large on-screen captions. Override with LT_OCR_DET_MODEL / LT_OCR_REC_MODEL if needed.
    return PaddleOCR(
        text_detection_model_name=det_model,
        text_recognition_model_name=rec_model,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )


def preprocess(img: np.ndarray, max_side: int = 1280) -> np.ndarray:
    """Downscale large frames; OCR accuracy plateaus well below 4K and cost grows fast."""
    import cv2

    h, w = img.shape[:2]
    scale = max_side / max(h, w)
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return img


def ocr_image(
    img: np.ndarray,
    min_conf: float = 0.6,
    det_model: str = "PP-OCRv5_mobile_det",
    rec_model: str = "en_PP-OCRv5_mobile_rec",
) -> list[OCRLine]:
    results = _engine(det_model, rec_model).predict(preprocess(img))
    lines: list[OCRLine] = []
    for res in results:
        data = res.json.get("res", res) if hasattr(res, "json") else res
        for text, score in zip(data.get("rec_texts", []), data.get("rec_scores", []), strict=False):
            if text.strip() and float(score) >= min_conf:
                lines.append(OCRLine(text=text.strip(), score=float(score)))
    return lines


def _norm(s: str) -> str:
    return re.sub(r"\W+", " ", s.casefold()).strip()


def dedupe_ocr(
    frames: list[tuple[float, list[OCRLine]]], similarity: int = 90
) -> list[Evidence]:
    """Collapse text repeated across frames; keep first-seen timestamp, extend end time."""
    seen: list[tuple[str, Evidence]] = []  # (normalised line, evidence it first appeared in)
    out: list[Evidence] = []
    for t, lines in frames:
        new_lines: list[str] = []
        for line in lines:
            n = _norm(line.text)
            if len(n) < 2:
                continue
            match = next((s for s in seen if fuzz.ratio(n, s[0]) >= similarity), None)
            if match:
                match[1].end_s = max(match[1].end_s or t, t)
            else:
                new_lines.append(line.text)
        if new_lines:
            ev = Evidence(source="ocr", text="\n".join(new_lines), start_s=t, end_s=t)
            out.append(ev)
            for line_text in new_lines:
                seen.append((_norm(line_text), ev))
    return out
