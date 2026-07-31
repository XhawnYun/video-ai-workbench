"""
Phase 2.7: Video Understanding — vision analysis.

Shot boundary detection and visual pattern extraction via OpenCV.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from loguru import logger


def analyze_shots(video_path: str | Path, fps: float = 30.0, total_frames: int = 0) -> list[dict]:
    """Detect shot boundaries using frame-difference heuristics.

    Returns list of {start_sec, end_sec, duration_sec, shot_type}.
    Falls back to uniform segmentation if OpenCV is unavailable.
    """
    try:
        return _cv2_shot_detect(video_path, fps, total_frames)
    except Exception as e:
        logger.warning(f"OpenCV shot detection failed: {e}, using uniform segmentation")
        return _uniform_segments(fps, total_frames)


def _cv2_shot_detect(video_path: str, fps: float, total_frames: int) -> list[dict]:
    import cv2
    import numpy as np

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return _uniform_segments(fps, total_frames)

    shots = []
    prev_hist = None
    shot_start = 0.0
    threshold = 0.45  # histogram correlation threshold for shot boundary

    frame_idx = 0
    while True:
        ret, frame = cap.read()
        if not ret:
            break

        # Sample every 3rd frame for performance
        if frame_idx % 3 != 0:
            frame_idx += 1
            continue

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        hist = cv2.calcHist([gray], [0], None, [64], [0, 256])
        hist = cv2.normalize(hist, hist).flatten()

        if prev_hist is not None:
            corr = cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL)
            if corr < threshold:
                end_sec = frame_idx / max(fps, 1)
                dur = end_sec - shot_start
                if dur >= 0.5:  # minimum shot duration
                    shots.append({
                        "start_sec": round(shot_start, 1),
                        "end_sec": round(end_sec, 1),
                        "duration_sec": round(dur, 1),
                        "shot_type": _guess_shot_type(frame),
                    })
                shot_start = end_sec

        prev_hist = hist
        frame_idx += 1

    cap.release()

    # Final shot
    end_sec = total_frames / max(fps, 1) if total_frames > 0 else shot_start + 3
    dur = end_sec - shot_start
    if dur >= 0.3:
        shots.append({
            "start_sec": round(shot_start, 1),
            "end_sec": round(end_sec, 1),
            "duration_sec": round(dur, 1),
            "shot_type": "medium",
        })

    return shots if shots else _uniform_segments(fps, total_frames)


def _guess_shot_type(frame) -> str:
    """Heuristic shot type from frame composition."""
    import numpy as np
    h, w = frame.shape[:2]
    # Simple heuristic based on edge density
    gray = frame if len(frame.shape) == 2 else frame[:, :, 0]
    edges = gray[::4, ::4].std()
    if edges > 60:
        return "close_up"
    elif edges > 35:
        return "medium"
    return "wide"


def _uniform_segments(fps: float, total_frames: int) -> list[dict]:
    """Fallback: split video into uniform ~3s segments."""
    fps = max(fps, 1)
    total_dur = total_frames / fps if total_frames > 0 else 10.0
    seg_dur = 3.0
    shots = []
    t = 0.0
    while t < total_dur:
        dur = min(seg_dur, total_dur - t)
        shots.append({
            "start_sec": round(t, 1),
            "end_sec": round(t + dur, 1),
            "duration_sec": round(dur, 1),
            "shot_type": "medium",
        })
        t += dur
    return shots


def analyze_visual_pattern(shots: list[dict]) -> dict[str, Any]:
    """Derive visual pattern from shot analysis."""
    if not shots:
        return {"dominant_shot_type": "unknown", "avg_shot_duration": 0, "total_shots": 0}
    types = [s.get("shot_type", "medium") for s in shots]
    durs = [s.get("duration_sec", 0) for s in shots]
    from collections import Counter
    return {
        "dominant_shot_type": Counter(types).most_common(1)[0][0],
        "avg_shot_duration": round(sum(durs) / len(durs), 1),
        "total_shots": len(shots),
        "shot_type_distribution": dict(Counter(types)),
    }
