import shutil
import subprocess

import pytest

from little_things.media.ocr import OCRLine, dedupe_ocr

needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")


def test_ocr_dedup_across_frames():
    frames = [
        (0.0, [OCRLine("BEST TACOS IN AUSTIN", 0.99), OCRLine("@foodie", 0.9)]),
        (1.0, [OCRLine("Best tacos in Austin!", 0.95)]),  # repeat -> merged
        (3.0, [OCRLine("Veracruz Taqueria", 0.97)]),
    ]
    ev = dedupe_ocr(frames)
    assert [e.text for e in ev] == ["BEST TACOS IN AUSTIN\n@foodie", "Veracruz Taqueria"]
    assert ev[0].start_s == 0.0 and ev[0].end_s == 1.0
    assert ev[1].start_s == 3.0


@pytest.fixture
def three_scene_video(tmp_path):
    """red 3s, red 3s (no change), blue 3s at 10 fps."""
    out = tmp_path / "v.mp4"
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", "color=c=red:s=160x284:d=6:r=10",
         "-f", "lavfi", "-i", "color=c=blue:s=160x284:d=3:r=10",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=9",
         "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]",
         "-map", "[v]", "-map", "2:a", "-shortest", "-pix_fmt", "yuv420p", str(out)],
        check=True,
    )
    return out


@needs_ffmpeg
def test_probe_and_audio_extraction(three_scene_video, tmp_path):
    from little_things.media.ffmpeg import extract_audio, probe

    p = probe(three_scene_video)
    assert p.has_audio and p.has_video and 8 < p.duration_s < 10
    wav = extract_audio(three_scene_video, tmp_path / "a.wav")
    assert wav.stat().st_size > 16000 * 2 * 8  # ~9 s of 16 kHz mono s16


@needs_ffmpeg
def test_scene_detection_and_dedup(three_scene_video):
    pytest.importorskip("cv2")
    from little_things.media.frames import sample_frames

    frames = sample_frames(three_scene_video, sample_fps=2, max_gap_s=2.5)
    reasons = [f.reason for f in frames]
    assert reasons[0] == "first"
    assert "scene" in reasons
    # red "gap" frames are near-duplicates of the first frame and must be removed
    assert len(frames) == 2
    assert frames[1].t == pytest.approx(6.0, abs=0.6)
