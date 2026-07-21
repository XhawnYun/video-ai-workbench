"""
Scene detection & shot analysis — PySceneDetect-based video scene segmentation.

Features:
- Adaptive content-aware scene detection (ContentDetector / AdaptiveDetector)
- Shot type classification (close-up / medium / wide / product_show / text_overlay)
- Transition type detection (hard cut / dissolve)
- Keyframe timestamp extraction

Top-level entry:
    detect_scenes(video_path) → list[dict]
"""

import json
from pathlib import Path
from typing import Optional

import numpy as np
from loguru import logger


def detect_scenes(
    video_path: str | Path,
    threshold: float = 30.0,
    min_scene_duration: float = 0.5,
) -> list[dict]:
    """Detect all scene boundaries in a video.

    Thin wrapper around SceneDetector for simple function-level usage.

    Args:
        video_path: Path to video file
        threshold: ContentDetector threshold (default 30.0, lower = more sensitive)
        min_scene_duration: Minimum scene length in seconds, shorter scenes are filtered out

    Returns:
        [{ "scene_id": int, "start_sec": float, "end_sec": float,
           "duration_sec": float, "mid_time_sec": float,
           "shot_type": str, "transition_in": str, "confidence": float }, ...]
    """
    detector = SceneDetector(
        threshold=threshold,
        min_scene_duration=min_scene_duration,
    )
    return detector.detect(str(video_path))


class SceneDetector:
    """Video scene detection & shot analysis."""

    def __init__(
        self,
        threshold: float = 30.0,
        min_scene_duration: float = 0.5,
    ):
        self.threshold = threshold
        self.min_scene_duration = min_scene_duration

    def detect(self, video_path: str | Path) -> list[dict]:
        """Detect all scenes/shots in a video.

        Args:
            video_path: Path to video file

        Returns:
            [{ "scene_id": int, "start_sec": float, "end_sec": float,
               "duration_sec": float, "mid_time_sec": float,
               "shot_type": str, "transition_in": str, "confidence": float }, ...]
        """
        import cv2
        from scenedetect import open_video, SceneManager
        from scenedetect.detectors import ContentDetector

        video_path = str(video_path)
        logger.info(f"Scene detection start: {Path(video_path).name}")

        video = open_video(video_path)
        scene_manager = SceneManager()
        scene_manager.add_detector(
            ContentDetector(threshold=self.threshold)
        )

        try:
            scene_manager.detect_scenes(video)
        except Exception:
            # Fallback: use AdaptiveDetector
            from scenedetect.detectors import AdaptiveDetector
            logger.info("ContentDetector failed, falling back to AdaptiveDetector")
            scene_manager.clear_detectors()
            scene_manager.add_detector(AdaptiveDetector())
            scene_manager.detect_scenes(video)

        scene_list = scene_manager.get_scene_list()

        # If no scene cuts detected, treat entire video as a single scene
        if not scene_list:
            logger.warning("No scene cuts detected, treating entire video as one scene")
            cap = cv2.VideoCapture(video_path)
            fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            total_duration = total_frames / fps if fps > 0 else 0
            cap.release()
            # Build virtual FrameTimecode pair
            from scenedetect import FrameTimecode
            scene_list = [
                (FrameTimecode(0, fps), FrameTimecode(max(1, total_frames), fps))
            ]

        # Get FPS for frame-number to time conversion
        cap = cv2.VideoCapture(video_path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0

        scenes = []
        for i, (start_frame, end_frame) in enumerate(scene_list):
            start_sec = (
                start_frame.get_seconds() if hasattr(start_frame, 'get_seconds')
                else start_frame / fps
            )
            end_sec = (
                end_frame.get_seconds() if hasattr(end_frame, 'get_seconds')
                else end_frame / fps
            )
            duration = end_sec - start_sec

            # Filter out scenes that are too short
            if duration < self.min_scene_duration:
                continue

            mid_time_sec = round((start_sec + end_sec) / 2, 2)

            # Extract mid-frame for shot classification
            mid_frame_num = (
                start_frame.get_frames() + end_frame.get_frames()
            ) // 2 if hasattr(start_frame, 'get_frames') else int(
                (start_sec + end_sec) / 2 * fps
            )
            cap.set(cv2.CAP_PROP_POS_FRAMES, mid_frame_num)
            ret, keyframe = cap.read()

            shot_type = "medium"
            if ret and keyframe is not None:
                shot_type = self._classify_shot(keyframe)

            trans_in = self._detect_transition(cap, start_frame, start_sec, fps)

            scenes.append({
                "scene_id": i + 1,
                "start_sec": round(start_sec, 3),
                "end_sec": round(end_sec, 3),
                "duration_sec": round(duration, 3),
                "mid_time_sec": mid_time_sec,
                "shot_type": shot_type,
                "transition_in": trans_in,
                "confidence": 1.0,
            })

        cap.release()
        logger.info(f"Scene detection complete: {len(scenes)} shots")
        return scenes

    # ── Shot Classification ─────────────────────────────────────

    def _classify_shot(self, frame: np.ndarray) -> str:
        """Classify shot type based on frame features."""
        import cv2

        if frame is None:
            return "unknown"

        gray = self._to_gray(frame)
        h, w = gray.shape

        # Detect heavy text presence (high-contrast edge-dense regions)
        edges = cv2.Canny(gray, 50, 150)
        text_density = np.sum(edges > 0) / (h * w)
        if text_density > 0.15:
            return "text_overlay"

        # Laplacian variance → image detail richness
        laplacian_var = cv2.Laplacian(gray, cv2.CV_64F).var()

        # Subject ratio estimation based on edge density center concentration
        center_region = gray[h // 4:3 * h // 4, w // 4:3 * w // 4]
        center_edges = cv2.Canny(center_region, 50, 150)
        edge_concentration = np.sum(center_edges > 0) / max(np.sum(edges > 0), 1)

        if edge_concentration > 0.6 and laplacian_var > 200:
            return "close_up"
        elif laplacian_var < 50:
            return "wide"
        elif laplacian_var < 100:
            return "medium"
        else:
            return "product_show"

    # ── Transition Detection ────────────────────────────────────

    def _detect_transition(
        self, cap, start_frame, start_sec: float, fps: float
    ) -> str:
        """Detect transition type between scenes (hard cut / dissolve)."""
        import cv2

        try:
            frame_num = (
                start_frame.get_frames() if hasattr(start_frame, 'get_frames')
                else int(start_sec * fps)
            )

            if frame_num < 2:
                return "cut"

            cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, frame_num - 2))
            ret1, prev_frame = cap.read()
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_num)
            ret2, curr_frame = cap.read()

            if not ret1 or not ret2:
                return "cut"

            prev_gray = self._to_gray(prev_frame)
            curr_gray = self._to_gray(curr_frame)

            diff = cv2.absdiff(prev_gray, curr_gray)
            mean_diff = np.mean(diff)

            if mean_diff < 20:
                return "cut"
            elif mean_diff < 50:
                return "dissolve"
            else:
                return "cut"
        except Exception:
            return "cut"

    @staticmethod
    def _to_gray(frame: np.ndarray) -> np.ndarray:
        import cv2
        if len(frame.shape) == 3:
            return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        return frame


# ═══════════════════════════════════════════════════════════════
# CLI Entry Point
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import sys
    import argparse

    logger.remove()
    logger.add(sys.stderr, level="INFO",
               format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
               colorize=True)

    parser = argparse.ArgumentParser(description="Video scene detection")
    parser.add_argument("--input", "-i", required=True,
                        help="Input video path")
    parser.add_argument("--threshold", "-t", type=float, default=30.0,
                        help="ContentDetector threshold (default: 30.0)")
    parser.add_argument("--min-duration", "-m", type=float, default=0.5,
                        help="Minimum scene duration in seconds (default: 0.5)")
    parser.add_argument("--output", "-o", default=None,
                        help="Output JSON file path (optional)")
    args = parser.parse_args()

    if not Path(args.input).exists():
        logger.error(f"找不到视频文件：{args.input}")
        sys.exit(1)

    scenes = detect_scenes(
        video_path=args.input,
        threshold=args.threshold,
        min_scene_duration=args.min_duration,
    )

    print(json.dumps(scenes, ensure_ascii=False, indent=2))

    if args.output:
        Path(args.output).write_text(
            json.dumps(scenes, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\nSaved to: {args.output}")
