"""
Phase 2.5.2: Viral Analysis Agent — analyzer.

MockAnalyzer reads hot_contents from the database, scores each item,
and produces ViralContentAnalysis results.
"""

from __future__ import annotations

import random
from datetime import datetime
from typing import Any

from loguru import logger
from src.db import get_session
from src.agents.trend.models import HotContent

from .models import ViralContentAnalysis, ViralReport
from .scoring import compute_viral_score

HOOK_TYPES = ["疑问型", "利益型", "对比型", "悬念型", "故事型"]
STRUCTURES = ["三段式", "倒叙", "并列", "递进", "单一高潮"]
EMOTIONS = ["好奇", "震惊", "感动", "欢乐", "紧迫", "羡慕", "满足"]


class MockAnalyzer:
    """Analyzes hot content using the base scoring model.

    Provides deterministic scoring from metrics, with mock hook/structure/emotion
    assignments. No LLM calls, no external API.
    """

    def analyze_all(self) -> ViralReport:
        """Read all hot_contents, score each, return a ViralReport."""
        session = get_session()
        try:
            rows = session.query(HotContent).order_by(HotContent.collected_at.desc()).all()
        finally:
            session.close()

        if not rows:
            logger.warning("No hot contents found in database — run trend collect first")
            return ViralReport(
                generated_at=datetime.now().isoformat(),
                total_analyzed=0,
                analyses=[],
            )

        analyses = []
        for row in rows:
            analysis = self._analyze_one(row)
            analyses.append(analysis.to_dict())

        avg_score = sum(a["viral_score"] for a in analyses) / len(analyses) if analyses else 0
        top_cat = self._top_key(analyses, "category")
        top_plat = self._top_key(analyses, "platform")

        report = ViralReport(
            generated_at=datetime.now().isoformat(),
            total_analyzed=len(analyses),
            avg_viral_score=round(avg_score, 1),
            top_category=top_cat,
            top_platform=top_plat,
            analyses=analyses,
        )
        logger.info(f"Analyzed {len(analyses)} items, avg viral={avg_score:.1f}")
        return report

    def _analyze_one(self, hc: HotContent) -> ViralContentAnalysis:
        """Score a single HotContent row."""
        d = hc.to_dict()
        metrics = d.get("metrics", {})
        title = d.get("title", "")
        category = d.get("category", "")

        viral, sub_scores = compute_viral_score(metrics, category, title)

        return ViralContentAnalysis(
            content_id=hc.id,
            platform=d.get("platform", ""),
            title=title,
            author=d.get("author", ""),
            category=category,
            view_score=sub_scores["view_score"],
            engagement_score=sub_scores["engagement_score"],
            comment_quality_score=sub_scores["comment_quality_score"],
            novelty_score=sub_scores["novelty_score"],
            emotion_score=sub_scores["emotion_score"],
            viral_score=viral,
            hook_type=random.choice(HOOK_TYPES),
            structure=random.choice(STRUCTURES),
            emotion=random.choice(EMOTIONS),
            reason=self._build_reason(viral, sub_scores, category),
            analyzed_at=datetime.now().isoformat(),
        )

    @staticmethod
    def _build_reason(viral: float, subs: dict[str, float], category: str) -> str:
        top_dim = max(subs, key=lambda k: subs[k])  # type: ignore[arg-type]
        dim_names = {
            "view_score": "播放量",
            "engagement_score": "互动率",
            "comment_quality_score": "评论质量",
            "novelty_score": "新颖度",
            "emotion_score": "情绪强度",
        }
        return (
            f"viral={viral:.1f} 领域={category} "
            f"最强维度={dim_names.get(top_dim, top_dim)}({subs[top_dim]:.0f})"
        )

    @staticmethod
    def _top_key(items: list[dict[str, Any]], key: str) -> str:
        counts: dict[str, int] = {}
        for item in items:
            val = str(item.get(key, "")).strip()
            if val:
                counts[val] = counts.get(val, 0) + 1
        return max(counts, key=lambda k: counts[k]) if counts else ""
