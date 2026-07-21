"""
Platform suitability analyzer — scores a video's fitness for different short-video platforms.

Analyzes structural and stylistic features to predict which platform the video
would perform best on: Douyin (抖音), Xiaohongshu (小红书), or Kuaishou (快手).

Scoring dimensions:
- duration: optimal video length per platform
- speech_rate: talking speed preference
- subtitle_density: text overlay density
- editing_frequency: cut/transition rhythm

Pure Python — rule-based scoring from platform best-practice heuristics.
"""

from loguru import logger


# ═══════════════════════════════════════════════════════════════
# Platform profiles — optimal ranges per platform
# ═══════════════════════════════════════════════════════════════

_PLATFORM_PROFILES: dict[str, dict] = {
    "douyin": {
        "label": "抖音",
        "duration_opt": (15, 60),        # 15s-60s sweet spot
        "duration_max": 300,              # Up to 5min
        "speech_rate_opt": (4.0, 7.0),   # Fast talkers preferred
        "subtitle_density_opt": (0.3, 0.8),  # Moderate-heavy subtitles
        "editing_freq_opt": (0.3, 1.0),  # Fast cuts (0.3-1.0 cuts/sec)
        "bgm_bpm_opt": (100, 150),        # Energetic BGM
        "emotion_opt": ["excitement", "surprise", "curiosity"],
        "description": "强节奏、快语速、多转场，追求前3秒完播率",
    },
    "xiaohongshu": {
        "label": "小红书",
        "duration_opt": (30, 120),        # 30s-2min
        "duration_max": 600,               # Up to 10min
        "speech_rate_opt": (3.0, 5.5),    # Moderate speech
        "subtitle_density_opt": (0.4, 0.9),  # Heavy subtitles (tutorial style)
        "editing_freq_opt": (0.15, 0.5),  # Moderate cuts
        "bgm_bpm_opt": (70, 120),          # Relaxed/moderate BGM
        "emotion_opt": ["excitement", "sadness", "curiosity"],
        "description": "精致封面+详实内容，用户搜索场景为主，信息密度高",
    },
    "kuaishou": {
        "label": "快手",
        "duration_opt": (10, 45),          # 10-45s
        "duration_max": 180,                # Up to 3min
        "speech_rate_opt": (3.5, 6.5),     # Medium-fast
        "subtitle_density_opt": (0.2, 0.6), # Lighter subtitles
        "editing_freq_opt": (0.2, 0.8),    # Medium-fast cuts
        "bgm_bpm_opt": (90, 140),           # Lively BGM
        "emotion_opt": ["excitement", "anger", "surprise"],
        "description": "接地气、真人出镜、信任感强，老铁文化注重真实感",
    },
}


# ═══════════════════════════════════════════════════════════════
# Scoring helpers
# ═══════════════════════════════════════════════════════════════

def _gaussian_score(value: float, opt_min: float, opt_max: float, sigma_factor: float = 2.0) -> float:
    """Score a value against an optimal range using a smoothed top-hat function.

    Returns 0.0-1.0. Score = 1.0 inside [opt_min, opt_max], tapering outside.
    """
    if opt_min <= value <= opt_max:
        return 1.0

    # Distance from nearest bound, normalized
    dist = min(abs(value - opt_min), abs(value - opt_max))
    sigma = (opt_max - opt_min) / sigma_factor if opt_max > opt_min else 1.0
    sigma = max(sigma, 0.1)

    return max(0.0, 1.0 - (dist / sigma) * 0.5)


def _linear_decay(value: float, opt_min: float, opt_max: float, max_val: float) -> float:
    """Score with linear decay outside optimal range, hard cutoff at max_val."""
    if opt_min <= value <= opt_max:
        return 1.0
    if value > max_val:
        return 0.0

    if value < opt_min:
        return max(0.0, value / opt_min)
    else:
        return max(0.0, 1.0 - (value - opt_max) / (max_val - opt_max))


# ═══════════════════════════════════════════════════════════════
# Top-level API
# ═══════════════════════════════════════════════════════════════

def score_platforms(
    duration_sec: float,
    script_result: dict,
    editing_result: dict,
    audio_result: dict = None,
    emotion_result: dict = None,
) -> dict:
    """Score video suitability for Douyin, Xiaohongshu, and Kuaishou.

    Args:
        duration_sec: Total video duration in seconds.
        script_result: Script analysis dict from script.py.
        editing_result: Editing analysis dict from editing.py.
        audio_result: Audio analysis dict from audio.py (optional).
        emotion_result: Emotion summary dict from emotion.py (optional).

    Returns:
        {
            "douyin": {"score": 0-100, "label": "抖音", "dimensions": {...}, "recommendation": str},
            "xiaohongshu": {...},
            "kuaishou": {...},
            "best_platform": str,
            "best_score": float,
        }
    """
    # ── Extract features ─────────────────────────────────────
    speech_rate = script_result.get("speech_rate_chars_per_sec", 4.0)
    full_text = script_result.get("full_text", "")

    # Subtitle density: chars per second of text
    subtitle_density = len(full_text) / max(duration_sec, 1) / 10  # normalize to ~0-1
    subtitle_density = min(subtitle_density, 1.0)

    # Editing frequency: cuts per second (approx)
    shot_count = editing_result.get("shot_count", 1)
    editing_freq = shot_count / max(duration_sec, 1)

    # BGM BPM
    bpm = audio_result.get("bgm_bpm", 0) if audio_result else 0

    # Dominant emotion
    dominant_emotion = emotion_result.get("dominant_emotion", "neutral") if emotion_result else "neutral"

    # ── Score each platform ──────────────────────────────────
    results: dict[str, dict] = {}

    for platform_key, profile in _PLATFORM_PROFILES.items():
        dims: dict[str, float] = {}

        # Duration
        dims["duration"] = _linear_decay(
            duration_sec,
            profile["duration_opt"][0],
            profile["duration_opt"][1],
            profile["duration_max"],
        )

        # Speech rate
        dims["speech_rate"] = _gaussian_score(
            speech_rate,
            profile["speech_rate_opt"][0],
            profile["speech_rate_opt"][1],
        )

        # Subtitle density
        dims["subtitle_density"] = _gaussian_score(
            subtitle_density,
            profile["subtitle_density_opt"][0],
            profile["subtitle_density_opt"][1],
        )

        # Editing frequency
        dims["editing_frequency"] = _gaussian_score(
            editing_freq,
            profile["editing_freq_opt"][0],
            profile["editing_freq_opt"][1],
        )

        # BGM compatibility
        if bpm > 0:
            dims["bgm_bpm"] = _gaussian_score(
                bpm,
                profile["bgm_bpm_opt"][0],
                profile["bgm_bpm_opt"][1],
            )
        else:
            dims["bgm_bpm"] = 0.5  # neutral for no BGM

        # Emotion match
        dims["emotion_match"] = 0.7 if dominant_emotion in profile["emotion_opt"] else 0.3

        # Weighted aggregate
        weights = {
            "duration": 0.20,
            "speech_rate": 0.20,
            "subtitle_density": 0.15,
            "editing_frequency": 0.25,
            "bgm_bpm": 0.10,
            "emotion_match": 0.10,
        }
        overall = sum(dims[k] * weights.get(k, 0.1) for k in dims) * 100

        # ── Recommendation ──────────────────────────────────
        recommendations = []
        if dims["duration"] < 0.5:
            opt_lo, opt_hi = profile["duration_opt"]
            recommendations.append(f"时长建议调整到{opt_lo}-{opt_hi}秒")
        if dims["editing_frequency"] < 0.4:
            recommendations.append("剪辑节奏偏慢，建议增加转场频率")
        if dims["subtitle_density"] < 0.3:
            recommendations.append("字幕密度偏低，建议增加文字覆盖")
        if dims["speech_rate"] < 0.4:
            recommendations.append("语速偏慢，建议加速口播节奏")

        results[platform_key] = {
            "score": round(overall, 1),
            "label": profile["label"],
            "dimensions": {k: round(v, 2) for k, v in dims.items()},
            "recommendation": "；".join(recommendations) if recommendations else "当前参数匹配良好",
            "profile_description": profile["description"],
        }

    # ── Best platform ────────────────────────────────────────
    best_key = max(results, key=lambda k: results[k]["score"])
    best_score = results[best_key]["score"]

    logger.info(
        f"平台适配: 最佳={_PLATFORM_PROFILES[best_key]['label']}({best_score}), "
        f"抖音={results['douyin']['score']}, "
        f"小红书={results['xiaohongshu']['score']}, "
        f"快手={results['kuaishou']['score']}"
    )

    return {
        "douyin": results["douyin"],
        "xiaohongshu": results["xiaohongshu"],
        "kuaishou": results["kuaishou"],
        "best_platform": best_key,
        "best_score": best_score,
    }


# ═══════════════════════════════════════════════════════════════
# Class-based API
# ═══════════════════════════════════════════════════════════════

class PlatformAnalyzer:
    """Platform suitability analyzer — scores video fitness per platform.

    Usage:
        analyzer = PlatformAnalyzer()
        result = analyzer.analyze(duration_sec, script, editing, audio, emotion)
    """

    def analyze(
        self,
        duration_sec: float,
        script_result: dict,
        editing_result: dict,
        audio_result: dict = None,
        emotion_result: dict = None,
    ) -> dict:
        """Score suitability for douyin, xiaohongshu, kuaishou.

        Returns:
            {douyin, xiaohongshu, kuaishou, best_platform, best_score}
        """
        return score_platforms(
            duration_sec, script_result, editing_result,
            audio_result, emotion_result,
        )
