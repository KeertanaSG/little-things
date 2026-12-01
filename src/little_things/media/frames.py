"""Adaptive frame sampling with scene-change detection and near-duplicate removal (OpenCV).

Never decodes-and-analyses every frame: frames are grabbed at an adaptive rate, and only
frames that differ from the last kept frame (or after a max gap) are kept, then deduplicated
by perceptual hash.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

MAX_ANALYSED_FRAMES = 120  # upper bound on frames we compute histograms for


@dataclass
class SampledFrame:
    t: float
    image: np.ndarray  # BGR
    reason: str  # "first" | "scene" | "gap"
    hist: np.ndarray | None = None


def _hist(img: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h = cv2.calcHist([hsv], [0, 1], None, [50, 60], [0, 180, 0, 256])
    return cv2.normalize(h, h).flatten()


def dhash(img: np.ndarray, size: int = 8) -> int:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    small = cv2.resize(gray, (size + 1, size), interpolation=cv2.INTER_AREA)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    return int(sum(1 << i for i, b in enumerate(bits) if b))


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def sample_frames(
    video: Path,
    sample_fps: float = 2.0,
    scene_threshold: float = 0.35,
    max_gap_s: float = 4.0,
    dedup_hamming: int = 6,
    max_frames: int = 24,
) -> list[SampledFrame]:
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise RuntimeError(f"cannot open video {video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    n_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    duration = n_frames / fps if n_frames else 0.0
    # Adaptive: long videos get a lower sampling rate so analysis cost stays bounded.
    eff_fps = min(sample_fps, MAX_ANALYSED_FRAMES / duration) if duration else sample_fps
    step = max(1, round(fps / eff_fps))

    kept: list[SampledFrame] = []
    last_hist: np.ndarray | None = None
    last_t = -1e9
    idx = 0
    while True:
        if idx % step == 0:
            ok, frame = cap.read()
            if not ok:
                break
            t = idx / fps
            h = _hist(frame)
            reason = None
            if last_hist is None:
                reason = "first"
            elif 1 - cv2.compareHist(last_hist, h, cv2.HISTCMP_CORREL) > scene_threshold:
                reason = "scene"
            elif t - last_t >= max_gap_s:
                reason = "gap"
            if reason:
                kept.append(SampledFrame(t=t, image=frame, reason=reason, hist=h))
                last_hist, last_t = h, t
        else:
            if not cap.grab():  # skip without decoding to an image
                break
        idx += 1
    cap.release()

    # Near-duplicate removal (e.g. same text card shown before and after a cut). dHash only
    # sees gradients, so flat frames of different colours collide; require the colour
    # histogram to match as well.
    unique: list[SampledFrame] = []
    sigs: list[tuple[int, np.ndarray]] = []
    for f in kept:
        fh = dhash(f.image)
        dup = any(
            hamming(fh, oh) <= dedup_hamming
            and cv2.compareHist(ohist, f.hist, cv2.HISTCMP_CORREL) > 1 - scene_threshold
            for oh, ohist in sigs
        )
        if not dup:
            unique.append(f)
            sigs.append((fh, f.hist))

    if len(unique) > max_frames:  # evenly thin out, keeping first and last
        idxs = np.linspace(0, len(unique) - 1, max_frames).round().astype(int)
        unique = [unique[i] for i in sorted(set(idxs))]
    return unique
