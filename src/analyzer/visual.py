"""
Visual analysis — camera motion, composition, color style.

Features:
- Optical flow for camera motion inference (push/pull/pan/tilt/static/handheld)
- Composition analysis (center/rule_of_thirds/symmetric) with OpenCV saliency
- Color analysis (K-means dominant colors, saturation, brightness, color temp, contrast)
- Adjustable frame sampling interval for performance with long videos

Top-level entry:
    analyze_scenes(video_path, scenes, sample_interval=0.5) → list[dict]
    analyze_full_video(video_path, **kwargs) → list[dict]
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

def analyze_scenes(
    video_path: str | Path,
    scenes: list[dict],
    sample_interval: float = 0.5,
) -> list[dict]:
    """Batch visual analysis for a pre-detected scene list.

    Args:
        video_path: Path to video file
        scenes: Scene list with start_sec / end_sec per entry (from detect_scenes)
        sample_interval: Frame sampling interval in seconds (smaller = finer but slower)

    Returns:
        [{ "camera_motion": str, "composition": str,
           "dominant_colors": [str], "subject_position": str,
           "brightness": float, "saturation": float,
           "color_temp": str, "contrast": float }, ...]
    """
    analyzer = VisualAnalyzer(sample_interval=sample_interval)
    return analyzer.analyze_scene_list(str(video_path), scenes)


def analyze_full_video(
    video_path: str | Path,
    threshold: float = 30.0,
    min_scene_duration: float = 0.5,
    sample_interval: float = 0.5,
) -> list[dict]:
    """One-stop pipeline: scene detection + visual analysis.

    Automatically calls scene.detect_scenes then runs visual analysis,
    returning merged dicts with both scene timing and visual features.

    Args:
        video_path: Path to video file
        threshold: Scene detection threshold
        min_scene_duration: Minimum scene length in seconds
        sample_interval: Visual analysis frame sampling interval in seconds

    Returns:
        [{ "scene_id", "start_sec", "end_sec", "duration_sec",
           "mid_time_sec", "shot_type", "transition_in",
           "camera_motion", "composition", "dominant_colors",
           "subject_position", "brightness", "saturation",
           "color_temp", "contrast" }, ...]
    """
    from .scene import detect_scenes

    video_path = str(video_path)
    logger.info(f"Full-pipeline analysis: {Path(video_path).name}")

    scenes = detect_scenes(
        video_path,
        threshold=threshold,
        min_scene_duration=min_scene_duration,
    )

    if not scenes:
        logger.warning("No scenes detected")
        return []

    visual_results = analyze_scenes(video_path, scenes, sample_interval)

    merged = []
    for scene, vis in zip(scenes, visual_results):
        merged.append({**scene, **vis})

    logger.info(f"Full-pipeline analysis complete: {len(merged)} scenes")
    return merged


# ═══════════════════════════════════════════════════════════════
# Analyzer Class
# ═══════════════════════════════════════════════════════════════

class VisualAnalyzer:
    """Visual dimension analyzer."""

    def __init__(self, sample_interval: float = 0.5):
        self.sample_interval = sample_interval

    # ── Public Methods ──────────────────────────────────────────

    def analyze_scene(
        self,
        video_path: str | Path,
        start_sec: float,
        end_sec: float,
    ) -> dict:
        """Analyze visual features of a single scene.

        Returns:
            {
                "camera_motion": str,       # static / pan / tilt / push / pull / handheld
                "composition": str,          # center / rule_of_thirds / symmetric / off_center
                "dominant_colors": [str],    # ["#1a1a2e", "#e94560", ...] top-3
                "subject_position": str,     # center / left_third / right_third / top_third / bottom_third
                "brightness": float,         # 0-1
                "saturation": float,         # 0-1
                "color_temp": str,           # warm / cool / neutral
                "contrast": float,           # RMS contrast normalized
            }
        """
        import cv2

        cap = cv2.VideoCapture(str(video_path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0

        frames = []
        t = start_sec
        while t <= end_sec + self.sample_interval * 0.5:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ret, frame = cap.read()
            if ret:
                frames.append(frame)
            t += self.sample_interval

        cap.release()

        if not frames:
            return self._empty_result()

        mid_idx = len(frames) // 2
        mid_frame = frames[mid_idx]

        return {
            "camera_motion": self._analyze_motion(frames),
            "composition": self._analyze_composition(mid_frame),
            "dominant_colors": self._extract_dominant_colors(mid_frame),
            "subject_position": self._analyze_subject_position(mid_frame),
            "brightness": self._analyze_brightness(mid_frame),
            "saturation": self._analyze_saturation(mid_frame),
            "color_temp": self._analyze_color_temp(mid_frame),
            "contrast": self._analyze_contrast(mid_frame),
        }

    def analyze_scene_list(
        self,
        video_path: str,
        scenes: list[dict],
    ) -> list[dict]:
        """Batch-analyze a list of scenes.

        Args:
            video_path: Path to video file
            scenes: [{"start_sec": float, "end_sec": float}, ...]

        Returns:
            [{camera_motion, composition, dominant_colors, ...}, ...]
        """
        results = []
        for i, scene in enumerate(scenes):
            logger.info(f"  Visual analysis [{i + 1}/{len(scenes)}]: "
                        f"{scene['start_sec']:.1f}s - {scene['end_sec']:.1f}s")
            vis = self.analyze_scene(video_path, scene["start_sec"], scene["end_sec"])
            results.append(vis)
        return results

    # ── Camera Motion ───────────────────────────────────────────

    def _analyze_motion(self, frames: list[np.ndarray]) -> str:
        """Infer camera motion type via optical flow analysis."""
        import cv2

        if len(frames) < 2:
            return "static"

        prev_gray = cv2.cvtColor(frames[0], cv2.COLOR_BGR2GRAY)

        total_mag_x = 0.0
        total_mag_y = 0.0
        count = 0

        for frame in frames[1:]:
            curr_gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            flow = cv2.calcOpticalFlowFarneback(
                prev_gray, curr_gray, None, 0.5, 3, 15, 3, 5, 1.2, 0
            )

            total_mag_x += np.mean(np.abs(flow[..., 0]))
            total_mag_y += np.mean(np.abs(flow[..., 1]))
            count += 1
            prev_gray = curr_gray

        avg_mag_x = total_mag_x / max(count, 1)
        avg_mag_y = total_mag_y / max(count, 1)

        if avg_mag_x < 0.3 and avg_mag_y < 0.3:
            return "static"
        elif avg_mag_y > avg_mag_x * 1.5:
            return "tilt"
        elif avg_mag_x > avg_mag_y * 1.5:
            return "pan"
        elif avg_mag_x > 1.0 and avg_mag_y > 1.0:
            # Global motion direction: outward expansion = push, inward = pull
            center_flow = flow[flow.shape[0] // 3:2 * flow.shape[0] // 3,
                               flow.shape[1] // 3:2 * flow.shape[1] // 3]
            radial = np.mean(center_flow[..., 0] * np.sign(
                np.arange(center_flow.shape[1]) - center_flow.shape[1] // 2
            ))
            return "push" if radial > 0 else "pull"
        elif avg_mag_x > 0.5 or avg_mag_y > 0.5:
            return "handheld"
        else:
            return "static"

    # ── Composition ─────────────────────────────────────────────

    def _analyze_composition(self, frame: np.ndarray) -> str:
        """Analyze composition type, preferring saliency-based detection."""
        import cv2

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape

        saliency_map = self._compute_saliency(frame, gray)

        if saliency_map is not None:
            edges = cv2.Canny(saliency_map, 30, 100)
        else:
            edges = cv2.Canny(gray, 50, 150)

        # Center region weight
        cx, cy = w // 2, h // 2
        center_region = edges[cy - h // 6:cy + h // 6, cx - w // 6:cx + w // 6]
        center_weight = np.sum(center_region > 0) / max(np.sum(edges > 0), 1)

        # Rule-of-thirds intersection points check
        third_pts = [
            edges[h // 3 - 10:h // 3 + 10, w // 3 - 10:w // 3 + 10],
            edges[h // 3 - 10:h // 3 + 10, 2 * w // 3 - 10:2 * w // 3 + 10],
            edges[2 * h // 3 - 10:2 * h // 3 + 10, w // 3 - 10:w // 3 + 10],
            edges[2 * h // 3 - 10:2 * h // 3 + 10, 2 * w // 3 - 10:2 * w // 3 + 10],
        ]
        third_weight = sum(np.sum(t > 0) for t in third_pts) / max(np.sum(edges > 0), 1)

        # Symmetry (left-right mirror)
        left = gray[:, :w // 2]
        right = cv2.flip(gray[:, w // 2:], 1)
        min_w = min(left.shape[1], right.shape[1])
        symmetry = 1.0 - np.mean(np.abs(
            left[:, :min_w].astype(float) - right[:, :min_w].astype(float)
        )) / 255.0

        if symmetry > 0.85:
            return "symmetric"
        elif third_weight > 0.4:
            return "rule_of_thirds"
        elif center_weight > 0.5:
            return "center"
        else:
            return "off_center"

    def _analyze_subject_position(self, frame: np.ndarray) -> str:
        """Locate subject position based on saliency map.

        Returns: center / left_third / right_third / top_third / bottom_third
        """
        import cv2

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        h, w = gray.shape

        saliency_map = self._compute_saliency(frame, gray)

        if saliency_map is None:
            # Fallback: use edge density center
            edges = cv2.Canny(gray, 50, 150)
            saliency_map = edges.astype(np.uint8)

        # Divide frame into 3×3 grid, compute saliency mass per cell
        cell_h, cell_w = h // 3, w // 3
        weights = np.zeros((3, 3))
        for row in range(3):
            for col in range(3):
                r0, r1 = row * cell_h, min((row + 1) * cell_h, h)
                c0, c1 = col * cell_w, min((col + 1) * cell_w, w)
                weights[row, col] = np.sum(saliency_map[r0:r1, c0:c1])

        # Find the cell with highest saliency
        max_row, max_col = np.unravel_index(np.argmax(weights), weights.shape)

        # Map to position labels
        col_labels = {0: "left_third", 1: "center", 2: "right_third"}
        row_labels = {0: "top_third", 1: "center", 2: "bottom_third"}

        col_label = col_labels[max_col]
        row_label = row_labels[max_row]

        if col_label == "center" and row_label == "center":
            return "center"
        elif col_label != "center":
            return col_label
        else:
            return row_label

    @staticmethod
    def _compute_saliency(frame: np.ndarray, gray: np.ndarray) -> np.ndarray | None:
        """Compute saliency map using OpenCV saliency module.

        Prefers StaticSaliencyFineGrained, falls back to
        StaticSaliencySpectralResidual. Returns None if neither is available.
        """
        import cv2

        try:
            saliency = cv2.saliency.StaticSaliencyFineGrained_create()
            success, saliency_map = saliency.computeSaliency(frame)
            if success:
                return (saliency_map * 255).astype(np.uint8)
        except Exception:
            pass

        try:
            saliency = cv2.saliency.StaticSaliencySpectralResidual_create()
            success, saliency_map = saliency.computeSaliency(gray)
            if success:
                return (saliency_map * 255).astype(np.uint8)
        except Exception:
            pass

        return None

    # ── Color Analysis ──────────────────────────────────────────

    def _extract_dominant_colors(
        self, frame: np.ndarray, n_colors: int = 3
    ) -> list[str]:
        """Extract dominant colors via K-means clustering, returning #hex strings."""
        import cv2

        h, w = frame.shape[:2]
        # Resize to max 120px wide for speed
        max_w = 120
        if w > max_w:
            scale = max_w / w
            small = cv2.resize(frame, (max_w, int(h * scale)))
        else:
            small = frame

        pixels = small.reshape(-1, 3).astype(np.float32)

        # Uniform subsample (max 5000 pixels)
        if len(pixels) > 5000:
            step = len(pixels) // 5000
            pixels = pixels[::step]

        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
        _, labels, centers = cv2.kmeans(
            pixels, n_colors, None, criteria, 10, cv2.KMEANS_RANDOM_CENTERS
        )

        # Sort by cluster size (descending)
        label_counts = np.bincount(labels.flatten())
        sorted_indices = np.argsort(-label_counts)

        colors = []
        for idx in sorted_indices:
            b, g, r = centers[idx].astype(int)
            colors.append(f"#{r:02x}{g:02x}{b:02x}")

        return colors

    @staticmethod
    def _analyze_brightness(frame: np.ndarray) -> float:
        import cv2
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        return round(float(np.mean(gray) / 255.0), 3)

    @staticmethod
    def _analyze_saturation(frame: np.ndarray) -> float:
        import cv2
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        return round(float(np.mean(hsv[:, :, 1]) / 255.0), 3)

    @staticmethod
    def _analyze_color_temp(frame: np.ndarray) -> str:
        b_mean = np.mean(frame[:, :, 0])
        r_mean = np.mean(frame[:, :, 2])
        ratio = r_mean / max(b_mean, 1)
        if ratio > 1.15:
            return "warm"
        elif ratio < 0.85:
            return "cool"
        else:
            return "neutral"

    @staticmethod
    def _analyze_contrast(frame: np.ndarray) -> float:
        import cv2
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(float)
        rms = np.sqrt(np.mean((gray - np.mean(gray)) ** 2))
        return round(float(rms / 128.0), 3)

    @staticmethod
    def _empty_result() -> dict:
        return {
            "camera_motion": "static",
            "composition": "center",
            "dominant_colors": [],
            "subject_position": "center",
            "brightness": 0.5,
            "saturation": 0.5,
            "color_temp": "neutral",
            "contrast": 0.5,
        }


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

    parser = argparse.ArgumentParser(description="Video visual analysis")
    parser.add_argument("--input", "-i", required=True,
                        help="Input video path")
    parser.add_argument("--scenes", "-s", default=None,
                        help="Scene JSON file path (from scene.py output, optional)")
    parser.add_argument("--output", "-o", default=None,
                        help="Output JSON file path (optional)")
    parser.add_argument("--sample-interval", type=float, default=0.5,
                        help="Frame sampling interval in seconds (default: 0.5)")
    parser.add_argument("--threshold", "-t", type=float, default=30.0,
                        help="Scene detection threshold (only used when --scenes not provided)")
    parser.add_argument("--min-duration", "-m", type=float, default=0.5,
                        help="Minimum scene duration in seconds (only used when --scenes not provided)")
    args = parser.parse_args()

    if args.scenes:
        scenes_data = json.loads(Path(args.scenes).read_text(encoding="utf-8"))
        results = analyze_scenes(
            video_path=args.input,
            scenes=scenes_data,
            sample_interval=args.sample_interval,
        )
    else:
        results = analyze_full_video(
            video_path=args.input,
            threshold=args.threshold,
            min_scene_duration=args.min_duration,
            sample_interval=args.sample_interval,
        )

    print(json.dumps(results, ensure_ascii=False, indent=2))

    if args.output:
        Path(args.output).write_text(
            json.dumps(results, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\nSaved to: {args.output}")
