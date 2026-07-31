"""
Phase 2.7: Video Understanding — audio analysis.

Extracts audio rhythm and BGM patterns via MoviePy.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from loguru import logger


def analyze_audio_pattern(video_path: str | Path) -> dict[str, Any]:
    """Analyze audio characteristics of a video file.

    Returns dict with has_audio, estimated_bpm, bgm_type, voice_presence.
    """
    result: dict[str, Any] = {
        "has_audio": False,
        "estimated_bpm": None,
        "bpm_confidence": "none",
        "rhythm_method": "rms_energy_peak_count",
        "bgm_type": "unknown",
        "voice_present": False,
        "audio_events": [],
    }
    try:
        from moviepy.editor import VideoFileClip
        clip = VideoFileClip(str(video_path))
        audio = clip.audio
        if audio is not None and audio.duration and audio.duration > 0:
            result["has_audio"] = True
            result["duration_sec"] = round(audio.duration, 1)
            # Simple RMS-based energy analysis
            try:
                import numpy as np
                # Sample audio energy at 0.5s intervals
                energies = []
                for t in range(0, int(min(audio.duration or 10, 30)), 2):
                    try:
                        frame = audio.get_frame(t)
                        if frame is not None and len(frame) > 0:
                            energies.append(float(np.sqrt(np.mean(np.square(frame)))))
                    except Exception:
                        pass
                if energies:
                    avg_e = sum(energies) / len(energies)
                    peaks = sum(1 for e in energies if e > avg_e * 1.5)
                    result["audio_events"] = [
                        {"time_sec": t * 2, "energy": round(e, 4)}
                        for t, e in enumerate(energies)
                    ]
                    # Heuristic BPM: peaks per minute
                    sample_dur = len(energies) * 2  # samples at 2s intervals
                    if sample_dur > 0:
                        peaks_per_min = (peaks / sample_dur) * 60
                        if 40 <= peaks_per_min <= 240:
                            result["estimated_bpm"] = round(peaks_per_min)
                            result["bpm_confidence"] = "low"
                        else:
                            result["estimated_bpm"] = None
                            result["bpm_confidence"] = "unreliable"
                    if result["estimated_bpm"] is not None and result["estimated_bpm"] > 80:
                        result["bgm_type"] = "high_energy"
                    elif result["estimated_bpm"] is not None and result["estimated_bpm"] > 40:
                        result["bgm_type"] = "moderate"
                    else:
                        result["bgm_type"] = "ambient"
            except Exception:
                pass
        clip.close()
    except Exception as e:
        logger.warning(f"Audio analysis failed: {e}")

    return result


def analyze_opening_audio(video_path: str | Path) -> dict[str, Any]:
    """Analyze the first 3 seconds of audio for hook detection."""
    result = {"has_opening_audio": False, "opening_energy": "silent"}
    try:
        from moviepy.editor import VideoFileClip
        clip = VideoFileClip(str(video_path))
        audio = clip.audio
        if audio is not None:
            try:
                import numpy as np
                frame = audio.get_frame(0.5)
                if frame is not None and len(frame) > 0:
                    energy = float(np.sqrt(np.mean(np.square(frame))))
                    result["has_opening_audio"] = True
                    if energy > 0.1:
                        result["opening_energy"] = "high"
                    elif energy > 0.01:
                        result["opening_energy"] = "moderate"
                    else:
                        result["opening_energy"] = "low"
            except Exception:
                pass
        clip.close()
    except Exception:
        pass
    return result
