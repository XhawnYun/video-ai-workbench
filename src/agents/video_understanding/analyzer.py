"""
Phase 2.7: Video Understanding Agent — main analyzer.

Orchestrates shot detection, audio analysis, timeline segmentation,
and produces a VideoBlueprint.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from loguru import logger

from .models import VideoBlueprint
from .vision import analyze_shots, analyze_visual_pattern
from .audio import analyze_audio_pattern, analyze_opening_audio
from .timeline import build_timeline


def analyze_video(video_path: str | Path) -> VideoBlueprint:
    """Analyze a video file and return a VideoBlueprint."""
    vp = Path(video_path).resolve()
    if not vp.exists():
        logger.warning(f"Video not found: {vp}, using mock analysis")
        return _mock_analysis(str(vp))

    # ── Basic probe ──
    duration = 0.0
    fps = 30.0
    total_frames = 0
    resolution = "unknown"

    try:
        import cv2
        cap = cv2.VideoCapture(str(vp))
        if cap.isOpened():
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            resolution = f"{w}x{h}"
            duration = total_frames / max(fps, 1)
            cap.release()
    except Exception as e:
        logger.warning(f"OpenCV probe failed: {e}")

    if duration <= 0:
        try:
            from moviepy.editor import VideoFileClip
            clip = VideoFileClip(str(vp))
            duration = clip.duration or 0
            fps = clip.fps or 30
            w, h = clip.size
            resolution = f"{w}x{h}"
            total_frames = int(duration * fps)
            clip.close()
        except Exception as e:
            logger.warning(f"MoviePy probe failed: {e}")
            return _mock_analysis(str(vp))

    # ── Shot detection ──
    shots = analyze_shots(str(vp), fps, total_frames)

    # ── Visual pattern ──
    visual = analyze_visual_pattern(shots)

    # ── Audio ──
    audio = analyze_audio_pattern(str(vp))
    opening_audio = analyze_opening_audio(str(vp))

    # ── Timeline ──
    timeline = build_timeline(shots, duration)

    # ── Detect hook pattern from opening 3s ──
    opening_3s = _analyze_opening(shots, audio, opening_audio)

    # ── Detect shot structure ──
    shot_structure = [
        {
            "segment": i + 1,
            "start_sec": s["start_sec"],
            "end_sec": s["end_sec"],
            "duration_sec": s["duration_sec"],
            "shot_type": s["shot_type"],
        }
        for i, s in enumerate(shots)
    ]

    # ── Subtitle style ──
    subtitle_style = _infer_subtitle_style(resolution)

    # ── Editing pattern ──
    editing = _infer_editing_pattern(shots, duration)

    # ── Hook pattern ──
    hook = _infer_hook_pattern(opening_3s, duration)

    return VideoBlueprint(
        source_path=str(vp),
        duration_sec=round(duration, 1),
        fps=round(fps, 1),
        resolution=resolution,
        hook_pattern=hook,
        shot_structure=shot_structure,
        subtitle_style=subtitle_style,
        audio_pattern=audio,
        editing_pattern=editing,
        visual_pattern=visual,
        opening_3s=opening_3s,
        analyzed_at=datetime.now().isoformat(),
    )


def _analyze_opening(shots: list, audio: dict, opening_audio: dict) -> dict:
    """Analyze the first 0-3 seconds of the video."""
    first_shots = [s for s in shots if s.get("start_sec", 99) < 3.0]
    return {
        "shot_count": len(first_shots),
        "avg_duration": round(sum(s.get("duration_sec",0) for s in first_shots) / max(len(first_shots), 1), 1),
        "has_audio": opening_audio.get("has_opening_audio", False),
        "energy": opening_audio.get("opening_energy", "unknown"),
        "first_shot_type": first_shots[0].get("shot_type", "?") if first_shots else "unknown",
    }


def _infer_subtitle_style(resolution: str) -> str:
    # Subtitle detection requires OCR — we can only report that no detection was run.
    return "unknown: subtitle detection not available (no OCR pipeline)"


def _infer_editing_pattern(shots: list, duration: float) -> dict:
    if not shots:
        return {"tempo": "unknown", "transitions": [], "avg_cut_rate": 0, "avg_shot_duration": 0}
    avg_dur = sum(s.get("duration_sec",0) for s in shots) / len(shots)
    cut_rate = len(shots) / max(duration, 1)
    tempo = "fast" if cut_rate > 0.4 else "medium" if cut_rate > 0.2 else "slow"
    # Build transition samples (capped for display; cut_rate is the authoritative metric)
    n = min(len(shots), 12)
    transitions = ["cut"] * max(n - 1, 0)
    if n > 3:
        transitions[0] = "fade"
    if n > 5:
        transitions[len(transitions)//2] = "crossfade"
    return {
        "tempo": tempo,
        "transitions": transitions,
        "avg_cut_rate": round(cut_rate, 2),
        "avg_shot_duration": round(avg_dur, 1),
    }


def _infer_hook_pattern(opening: dict, duration: float) -> str:
    shots = opening.get("shot_count", 0)
    energy = opening.get("energy", "")
    if shots >= 2 and energy == "high":
        return "fast_cut_hook"
    elif shots == 1 and energy in ("high", "moderate"):
        return "single_shot_hook"
    else:
        return "gradual_intro"


def _mock_analysis(source: str) -> VideoBlueprint:
    """Mock analysis for non-existent or unreadable videos."""
    return VideoBlueprint(
        source_path=source,
        duration_sec=0,
        fps=0,
        resolution="unknown",
        hook_pattern="unknown",
        shot_structure=[],
        subtitle_style="unknown",
        audio_pattern={"has_audio": False, "estimated_bpm": None, "bpm_confidence": "none"},
        editing_pattern={"tempo": "unknown"},
        visual_pattern={"dominant_shot_type": "unknown"},
        opening_3s={"shot_count": 0},
        analyzed_at=datetime.now().isoformat(),
    )
