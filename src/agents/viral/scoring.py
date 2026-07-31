"""
Phase 2.5.2: Viral Analysis Agent — scoring engine.

viral_score = view_score*0.3 + engagement*0.25 + comment_quality*0.2
              + novelty*0.15 + emotion*0.1

Each sub-score is normalized from raw metrics to a 0-100 scale.
"""

from __future__ import annotations

import math
from typing import Any

# Max values used for normalization (empirical defaults for mock data)
MAX_VIEWS = 1_000_000
MAX_LIKES = 100_000
MAX_COMMENTS = 10_000
MAX_SHARES = 5_000
MAX_TREND_SCORE = 10.0


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, val))


def compute_view_score(metrics: dict[str, Any]) -> float:
    """Normalize views to 0-100."""
    views = float(metrics.get("views", 0))
    return _clamp((views / MAX_VIEWS) * 100)


def compute_engagement_score(metrics: dict[str, Any]) -> float:
    """Composite engagement from likes + shares weighted."""
    likes = float(metrics.get("likes", 0))
    shares = float(metrics.get("shares", 0))
    like_score = (likes / MAX_LIKES) * 100
    share_score = (shares / MAX_SHARES) * 100
    return _clamp(like_score * 0.7 + share_score * 0.3)


def compute_comment_quality_score(metrics: dict[str, Any]) -> float:
    """Estimate comment quality from comment count relative to views."""
    comments = float(metrics.get("comments", 0))
    views = float(metrics.get("views", 1))
    ratio = comments / max(views, 1)
    # High comment/view ratio suggests discussion quality
    normalized = (comments / MAX_COMMENTS) * 50 + (ratio * 1000) * 50
    return _clamp(normalized)


def compute_novelty_score(category: str, trend_score: float) -> float:
    """Novelty based on trend score and category diversity hint."""
    ts = float(trend_score)
    # Higher trend score on niche categories gets boost
    base = (ts / MAX_TREND_SCORE) * 100
    niche_boost = 10 if category in ("文旅", "数码") else 0
    return _clamp(base + niche_boost)


def compute_emotion_score(title: str) -> float:
    """Simple keyword-based emotion intensity estimate."""
    emotional_keywords = [
        "震惊", "绝了", "天哪", "必看", "爆火", "刷屏",
        "神作", "封神", "燃爆", "泪目", "笑死", "绝美",
        "太牛", "疯狂", "离谱", "真香", "无敌", "满分",
    ]
    count = sum(1 for kw in emotional_keywords if kw in title)
    base = 30.0
    return _clamp(base + count * 15.0)


def compute_viral_score(
    metrics: dict[str, Any],
    category: str = "",
    title: str = "",
) -> tuple[float, dict[str, float]]:
    """Compute composite viral score and return sub-scores.

    Returns: (viral_score, sub_scores_dict)
    """
    trend_score = float(metrics.get("trend_score", 5.0))

    vs = compute_view_score(metrics)
    eng = compute_engagement_score(metrics)
    cq = compute_comment_quality_score(metrics)
    nov = compute_novelty_score(category, trend_score)
    emo = compute_emotion_score(title)

    viral = (
        vs * 0.30
        + eng * 0.25
        + cq * 0.20
        + nov * 0.15
        + emo * 0.10
    )

    sub_scores = {
        "view_score": round(vs, 1),
        "engagement_score": round(eng, 1),
        "comment_quality_score": round(cq, 1),
        "novelty_score": round(nov, 1),
        "emotion_score": round(emo, 1),
    }
    return round(viral, 1), sub_scores
