"""
Emotion curve analyzer — maps script text + scene timing to an emotion timeline.

Generates a second-by-second emotion curve with 7 emotion categories:
curiosity, surprise, anxiety, anger, excitement, sadness, neutral

Pure Python — no ML dependencies. Uses keyword matching + segment-type
heuristics calibrated on short-video script patterns.

Output:
    emotion_curve: [{"sec": float, "emotion": str, "intensity": float}, ...]
"""

from typing import Optional

from loguru import logger


# ═══════════════════════════════════════════════════════════════
# Emotion keyword lexicons (Chinese)
# ═══════════════════════════════════════════════════════════════

_EMOTION_LEXICON: dict[str, list[str]] = {
    "curiosity": [
        "你知道吗", "秘密", "发现", "原来", "竟然", "想不到", "揭晓", "真相",
        "背后", "不为人知", "揭秘", "曝光", "内幕", "隐藏", "为什么",
        "怎么做到的", "到底", "究竟是什么", "原来如此", "不可思议",
    ],
    "surprise": [
        "天哪", "居然", "震惊", "意外", "突然", "没想", "反转", "惊讶",
        "简直", "太夸张", "难以置信", "惊呆", "懵了", "没想到",
        "居然还", "出乎意料", "大跌眼镜", "神反转",
    ],
    "anxiety": [
        "担心", "焦虑", "害怕", "紧张", "危机", "风险", "警告", "小心",
        "注意", "千万别", "亏了", "踩坑", "避坑", "别被骗", "陷阱",
        "损失的", "错过了", "再不", "就要", "紧迫",
    ],
    "anger": [
        "愤怒", "生气", "讨厌", "可恨", "骗子", "差评", "避雷",
        "垃圾", "坑人", "无良", "曝光", "举报", "恶心", "太过分",
        "忍不了", "气死", "凭什么",
    ],
    "excitement": [
        "太棒", "激动", "厉害", "牛", "绝了", "强", "爆", "爽",
        "起飞", "真香", "神器", "好用", "太强了", "爱了",
        "必入", "冲", "赶紧", "收藏", "点赞", "绝绝子",
    ],
    "sadness": [
        "难过", "遗憾", "可惜", "伤心", "泪", "悲剧", "损失",
        "失去了", "再也", "回不去", "怀念", "曾经的", "如果",
        "心酸", "不容易", "扎心",
    ],
}

# Intensity modifiers — boost or dampen emotion strength
_INTENSITY_MODIFIERS: dict[str, float] = {
    "非常": 0.20, "极其": 0.25, "超级": 0.20, "特别": 0.15,
    "真的": 0.10, "太": 0.15, "好": 0.05, "有点": -0.10,
    "稍微": -0.15, "可能": -0.10, "也许": -0.10,
}

# Segment-type → default emotion mapping (fallback when no keyword hit)
_SEGMENT_EMOTION_MAP: dict[str, str] = {
    "hook": "curiosity",
    "pain_point": "anxiety",
    "solution": "excitement",
    "social_proof": "excitement",
    "cta": "excitement",
}


def _detect_emotion(text: str, seg_type: str = "") -> tuple[str, float]:
    """Detect the dominant emotion in a text segment.

    Returns:
        (emotion_name, intensity 0.0-1.0)
    """
    best_emotion = "neutral"
    best_score = 0.0

    for emotion, keywords in _EMOTION_LEXICON.items():
        hits = sum(1 for kw in keywords if kw in text)
        if hits == 0:
            continue
        # Score: hit count weighted by keyword specificity (longer = more specific)
        score = hits * 0.25
        # Boost for longer keyword matches
        for kw in keywords:
            if kw in text and len(kw) >= 4:
                score += 0.08
        score = min(score, 1.0)

        if score > best_score:
            best_score = score
            best_emotion = emotion

    # Apply intensity modifiers
    for modifier, delta in _INTENSITY_MODIFIERS.items():
        if modifier in text:
            best_score = max(0.0, min(1.0, best_score + delta))

    # Fallback: segment-type heuristic
    if best_emotion == "neutral" and seg_type in _SEGMENT_EMOTION_MAP:
        best_emotion = _SEGMENT_EMOTION_MAP[seg_type]
        best_score = 0.35

    # Ensure minimum intensity for non-neutral
    if best_emotion != "neutral" and best_score < 0.15:
        best_score = 0.15

    return best_emotion, round(best_score, 2)


# ═══════════════════════════════════════════════════════════════
# Top-level API
# ═══════════════════════════════════════════════════════════════

def analyze_emotion(
    script_result: dict,
    editing_result: dict,
    duration_sec: Optional[float] = None,
    resolution_sec: float = 1.0,
) -> list[dict]:
    """Generate an emotion curve along the video timeline.

    Args:
        script_result: Script analysis dict from script.py.
        editing_result: Editing analysis dict from editing.py.
        duration_sec: Total video duration (auto-detected if None).
        resolution_sec: Sample interval for the emotion curve (default 1.0s).

    Returns:
        [
            {"sec": 0.0, "emotion": "curiosity", "intensity": 0.91},
            {"sec": 1.0, "emotion": "curiosity", "intensity": 0.85},
            ...
        ]
    """
    segments = script_result.get("segments", [])
    full_text = script_result.get("full_text", "")

    # Determine duration
    if duration_sec is None:
        if segments:
            duration_sec = max(
                s.get("start_sec", 0) + s.get("duration_sec", 2.0)
                for s in segments
            )
        else:
            # Fallback from editing
            shot_count = editing_result.get("shot_count", 1)
            avg_dur = editing_result.get("avg_shot_duration_sec", 3.0)
            duration_sec = shot_count * avg_dur
    duration_sec = max(duration_sec or 1.0, 1.0)

    curve: list[dict] = []

    if segments:
        # Segment-driven curve: each segment gets a uniform emotion
        for seg in segments:
            seg_start = seg.get("start_sec", 0)
            seg_dur = seg.get("duration_sec", 2.0)
            seg_type = seg.get("type", "")
            seg_text = seg.get("text", "")

            emotion, intensity = _detect_emotion(seg_text, seg_type)

            t = seg_start
            while t < seg_start + seg_dur:
                curve.append({
                    "sec": round(t, 1),
                    "emotion": emotion,
                    "intensity": intensity,
                })
                t += resolution_sec
    else:
        # Text-only mode: slide a window across the full text timeline
        if not full_text:
            # Generate a flat neutral curve
            t = 0.0
            while t < duration_sec:
                curve.append({
                    "sec": round(t, 1),
                    "emotion": "neutral",
                    "intensity": 0.1,
                })
                t += resolution_sec
            logger.info("无文本数据，生成平坦情绪曲线")
            return curve

        chars_per_sec = len(full_text) / max(duration_sec, 1.0)
        window_chars = int(chars_per_sec * resolution_sec * 2)

        t = 0.0
        while t < duration_sec:
            char_pos = int(t * chars_per_sec)
            window = full_text[char_pos:char_pos + max(window_chars, 5)]

            if window.strip():
                emotion, intensity = _detect_emotion(window, "")
            else:
                emotion, intensity = "neutral", 0.05

            curve.append({
                "sec": round(t, 1),
                "emotion": emotion,
                "intensity": intensity,
            })
            t += resolution_sec

    logger.info(
        f"情绪曲线生成: {len(curve)} 个采样点, "
        f"主要情绪: {_dominant_emotion(curve)}, "
        f"平均强度: {_avg_intensity(curve):.2f}"
    )
    return curve


def _dominant_emotion(curve: list[dict]) -> str:
    """Return the most frequent non-neutral emotion."""
    from collections import Counter
    counts = Counter(p["emotion"] for p in curve if p["emotion"] != "neutral")
    return counts.most_common(1)[0][0] if counts else "neutral"


def _avg_intensity(curve: list[dict]) -> float:
    if not curve:
        return 0.0
    return sum(p["intensity"] for p in curve) / len(curve)


# ═══════════════════════════════════════════════════════════════
# Backward-compat API (used by multimodal fusion)
# ═══════════════════════════════════════════════════════════════

def summarize_emotion(curve: list[dict]) -> dict:
    """Summarize an emotion curve into compact statistics.

    Returns:
        {
            "dominant_emotion": str,
            "avg_intensity": float,
            "peak_emotion": str,
            "peak_intensity": float,
            "peak_sec": float,
            "emotion_diversity": int,
            "distribution": {...},
        }
    """
    if not curve:
        return {
            "dominant_emotion": "neutral",
            "avg_intensity": 0.0,
            "peak_emotion": "neutral",
            "peak_intensity": 0.0,
            "peak_sec": 0.0,
            "emotion_diversity": 0,
            "distribution": {},
        }

    from collections import Counter
    counts = Counter(p["emotion"] for p in curve)
    dist = {k: round(v / len(curve), 2) for k, v in counts.items()}

    peak = max(curve, key=lambda p: p["intensity"])

    return {
        "dominant_emotion": _dominant_emotion(curve),
        "avg_intensity": round(_avg_intensity(curve), 2),
        "peak_emotion": peak["emotion"],
        "peak_intensity": peak["intensity"],
        "peak_sec": peak["sec"],
        "emotion_diversity": len([k for k in counts if k != "neutral"]),
        "distribution": dist,
    }


# ═══════════════════════════════════════════════════════════════
# Class-based API
# ═══════════════════════════════════════════════════════════════

class EmotionAnalyzer:
    """Emotion curve analyzer — generates a second-by-second emotion timeline.

    Usage:
        analyzer = EmotionAnalyzer()
        curve = analyzer.analyze(script_result, editing_result, duration_sec)
    """

    def analyze(
        self,
        script_result: dict,
        editing_result: dict,
        duration_sec: float = None,
        resolution_sec: float = 1.0,
    ) -> list[dict]:
        """Generate emotion curve along the video timeline.

        Args:
            script_result: Script analysis dict from script.py.
            editing_result: Editing analysis dict from editing.py.
            duration_sec: Total duration (auto-detected if None).
            resolution_sec: Sample interval in seconds.

        Returns:
            [{"sec": float, "emotion": str, "intensity": float}, ...]
        """
        return analyze_emotion(script_result, editing_result, duration_sec, resolution_sec)

    def summarize(self, curve: list[dict]) -> dict:
        """Summarize an emotion curve into statistics.

        Returns:
            {dominant_emotion, avg_intensity, peak_emotion, peak_intensity,
             peak_sec, emotion_diversity, distribution}
        """
        return summarize_emotion(curve)
