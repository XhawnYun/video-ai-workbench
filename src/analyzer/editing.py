"""
Editing rhythm analysis — shot frequency, rhythm curve, transition detection.

Features:
- Shot count / average duration / tempo variance
- Rhythm curve: shots per 2-second window across the video timeline
- Transition type detection via boundary-frame pixel difference (cut vs dissolve)
- Text overlay detection via morphological edge analysis (no OCR dependency)

Top-level entry:
    analyze_editing(video_path, scenes) → dict
"""

import json
import sys
from pathlib import Path
from typing import Optional

import numpy as np
from loguru import logger


# ═══════════════════════════════════════════════════════════════
# Top-level API
# ═══════════════════════════════════════════════════════════════

def analyze_editing(
    video_path: str | Path,
    scenes: list[dict],
    rhythm_bin_sec: float = 2.0,
) -> dict:
    """Run full editing analysis on a pre-detected scene list.

    Args:
        video_path: Path to video file
        scenes: Scene list from scene.py with start_sec / end_sec / transition_in
        rhythm_bin_sec: Bin width in seconds for the rhythm curve

    Returns:
        {
            "avg_shot_duration_sec": float,
            "shot_count": int,
            "tempo_curve": [float],           # per-shot durations
            "rhythm_curve": [[bin_start, count], ...],  # shots per time window
            "tempo_variance": float,
            "transitions": [{"type": str, "count": int}],
            "text_appearances": [{"time_sec": float, "text": str, "style": str}],
        }
    """
    analyzer = EditingAnalyzer()
    return analyzer.analyze(str(video_path), scenes, rhythm_bin_sec)


# ═══════════════════════════════════════════════════════════════
# Analyzer Class
# ═══════════════════════════════════════════════════════════════

class EditingAnalyzer:
    """Editing dimension analyzer."""

    def analyze(
        self,
        video_path: str | Path,
        scenes: list[dict],
        rhythm_bin_sec: float = 2.0,
    ) -> dict:
        """Analyze editing rhythm and effects.

        Args:
            video_path: Path to video file
            scenes: Scene list from SceneDetector
            rhythm_bin_sec: Bin width for rhythm curve

        Returns:
            {
                "avg_shot_duration_sec": float,
                "shot_count": int,
                "tempo_curve": [float],
                "rhythm_curve": [[float, int], ...],
                "tempo_variance": float,
                "transitions": [{"type": str, "count": int}],
                "text_appearances": [dict],
            }
        """
        logger.info(f"Editing analysis start: {len(scenes)} shots")

        durations = [s["duration_sec"] for s in scenes]
        avg_duration = float(np.mean(durations)) if durations else 0.0
        tempo_variance = float(np.var(durations)) if durations else 0.0

        # Re-detect transitions at boundaries via pixel-diff
        transitions_detected = self._detect_transitions(video_path, scenes)

        # Aggregate transition counts
        transition_counts: dict[str, int] = {}
        for t in transitions_detected:
            transition_counts[t] = transition_counts.get(t, 0) + 1
        transitions = [
            {"type": t, "count": c}
            for t, c in sorted(transition_counts.items(), key=lambda x: -x[1])
        ]

        # Rhythm curve: shots per time window
        rhythm_curve = self._compute_rhythm_curve(scenes, rhythm_bin_sec)

        # Text overlay detection
        text_appearances = self._detect_text_overlays(video_path, scenes)

        result = {
            "avg_shot_duration_sec": round(avg_duration, 2),
            "shot_count": len(scenes),
            "tempo_curve": [round(d, 2) for d in durations],
            "rhythm_curve": rhythm_curve,
            "tempo_variance": round(tempo_variance, 2),
            "transitions": transitions,
            "text_appearances": text_appearances,
        }

        logger.info(f"Editing analysis complete: avg {avg_duration:.1f}s/shot, "
                     f"variance {tempo_variance:.2f}")
        return result

    # ── Rhythm Curve ────────────────────────────────────────────

    @staticmethod
    def _compute_rhythm_curve(
        scenes: list[dict],
        bin_sec: float = 2.0,
    ) -> list[list]:
        """Compute shots per time-window across the video timeline.

        Returns:
            [[bin_start_sec, shot_count_in_window], ...]
        """
        if not scenes:
            return []

        total_duration = max(s.get("end_sec", 0) for s in scenes)
        if total_duration <= 0:
            return []

        num_bins = max(1, int(np.ceil(total_duration / bin_sec)))
        bins = np.zeros(num_bins, dtype=int)

        for scene in scenes:
            start = scene.get("start_sec", 0)
            end = scene.get("end_sec", 0)
            mid = (start + end) / 2
            bin_idx = min(int(mid / bin_sec), num_bins - 1)
            bins[bin_idx] += 1

        return [[round(i * bin_sec, 1), int(b)] for i, b in enumerate(bins)]

    # ── Transition Detection ────────────────────────────────────

    def _detect_transitions(
        self,
        video_path: str | Path,
        scenes: list[dict],
    ) -> list[str]:
        """Re-detect transition types via pixel-difference at boundary frames.

        Falls back to the scene dict's 'transition_in' field when frame
        reading fails.

        Returns:
            List of transition type strings, one per scene.
        """
        import cv2

        cap = cv2.VideoCapture(str(video_path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0

        results: list[str] = []
        for scene in scenes:
            start_sec = scene.get("start_sec", 0)
            frame_num = int(start_sec * fps)

            if frame_num < 2:
                results.append("cut")
                continue

            try:
                cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, frame_num - 2))
                ret1, prev_frame = cap.read()
                cap.set(cv2.CAP_PROP_POS_FRAMES, frame_num)
                ret2, curr_frame = cap.read()

                if not ret1 or not ret2:
                    results.append(scene.get("transition_in", "cut"))
                    continue

                prev_gray = cv2.cvtColor(prev_frame, cv2.COLOR_BGR2GRAY)
                curr_gray = cv2.cvtColor(curr_frame, cv2.COLOR_BGR2GRAY)

                diff = cv2.absdiff(prev_gray, curr_gray)
                mean_diff = float(np.mean(diff))

                if mean_diff < 20:
                    results.append("cut")
                elif mean_diff < 50:
                    results.append("dissolve")
                else:
                    results.append("cut")
            except Exception:
                results.append(scene.get("transition_in", "cut"))

        cap.release()
        return results

    # ── Text Overlay Detection ──────────────────────────────────

    def _detect_text_overlays(
        self, video_path: str | Path, scenes: list[dict]
    ) -> list[dict]:
        """Detect text overlays via morphological edge analysis (no OCR)."""
        import cv2

        appearances: list[dict] = []
        cap = cv2.VideoCapture(str(video_path))

        try:
            for scene in scenes:
                mid_time = scene.get("mid_time_sec", scene["start_sec"])
                cap.set(cv2.CAP_PROP_POS_MSEC, mid_time * 1000)
                ret, frame = cap.read()

                if not ret:
                    continue

                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                edges = cv2.Canny(gray, 50, 150)

                # Scan horizontal / vertical lines (text characteristics)
                h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (40, 1))
                v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 20))

                h_lines = cv2.morphologyEx(edges, cv2.MORPH_OPEN, h_kernel)
                v_lines = cv2.morphologyEx(edges, cv2.MORPH_OPEN, v_kernel)

                text_score = (np.sum(h_lines > 0) + np.sum(v_lines > 0)) / max(
                    gray.shape[0] * gray.shape[1], 1
                )

                if text_score > 0.01:
                    h, w = gray.shape

                    top_region = edges[:h // 4, :]
                    bottom_region = edges[3 * h // 4:, :]

                    top_score = np.sum(top_region > 0) / max(top_region.size, 1)
                    bottom_score = np.sum(bottom_region > 0) / max(bottom_region.size, 1)

                    if top_score > 0.02:
                        style = "title_bold"
                        position = "top"
                    elif bottom_score > 0.02:
                        style = "subtitle"
                        position = "bottom"
                    else:
                        style = "overlay"
                        position = "center"

                    appearances.append({
                        "time_sec": round(mid_time, 2),
                        "text": "[text_region]",
                        "style": style,
                        "position": position,
                        "score": round(text_score, 4),
                    })
        finally:
            cap.release()

        return self._merge_adjacent(appearances)

    @staticmethod
    def _merge_adjacent(appearances: list[dict], gap_sec: float = 2.0) -> list[dict]:
        """Merge temporally adjacent text detections."""
        if len(appearances) <= 1:
            return appearances

        merged = [appearances[0]]
        for curr in appearances[1:]:
            prev = merged[-1]
            if curr["time_sec"] - prev["time_sec"] < gap_sec:
                prev["time_sec"] = round((prev["time_sec"] + curr["time_sec"]) / 2, 2)
            else:
                merged.append(curr)

        return merged


# ═══════════════════════════════════════════════════════════════
# CLI Entry Point
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import argparse

    logger.remove()
    logger.add(
        sys.stderr, level="INFO",
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
        colorize=True,
    )

    parser = argparse.ArgumentParser(description="Video editing rhythm analysis")
    parser.add_argument("--input", "-i", required=True,
                        help="Input video path")
    parser.add_argument("--scenes", "-s", required=True,
                        help="Scene JSON file path (from scene.py output)")
    parser.add_argument("--output", "-o", default=None,
                        help="Output JSON file path (optional)")
    parser.add_argument("--rhythm-bin", type=float, default=2.0,
                        help="Rhythm curve bin width in seconds (default: 2.0)")
    args = parser.parse_args()

    if not Path(args.scenes).exists():
        logger.error(f"找不到场景 JSON 文件：{args.scenes}")
        logger.info("请先运行 scene.py 生成场景 JSON 文件，示例命令：")
        logger.info("  python -m src.analyzer.scene --input {} --output {}",
                    args.input, args.scenes)
        sys.exit(1)

    scenes_data = json.loads(Path(args.scenes).read_text(encoding="utf-8"))
    result = analyze_editing(
        video_path=args.input,
        scenes=scenes_data,
        rhythm_bin_sec=args.rhythm_bin,
    )

    print(json.dumps(result, ensure_ascii=False, indent=2))

    if args.output:
        Path(args.output).write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\nSaved to: {args.output}")
