"""
Phase 2.5.3: Viral Deconstruction Agent — extractor.

MockExtractor reads ViralReport analyses and produces ViralBlueprint
deconstructions for each content item.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from loguru import logger
from src.db import get_session
from src.agents.trend.models import HotContent

from .models import ViralBlueprint, DeconstructionReport
from .pattern import (
    detect_hook_pattern,
    detect_opening_strategy,
    detect_structure,
    detect_emotion_pattern,
    detect_pain_point,
    detect_copy_formula,
)


class MockExtractor:
    """Rules-based deconstruction from viral analysis results.

    No LLM calls — purely keyword and metric-driven pattern detection.
    """

    def deconstruct_all(self) -> DeconstructionReport:
        """Read all hot_contents with their metrics, produce blueprints."""
        session = get_session()
        try:
            rows = session.query(HotContent).order_by(HotContent.collected_at.desc()).all()
        finally:
            session.close()

        if not rows:
            logger.warning("No hot contents found — run trend collect first")
            return DeconstructionReport(
                generated_at=datetime.now().isoformat(),
                total_deconstructed=0,
            )

        blueprints = []
        for row in rows:
            bp = self._deconstruct_one(row)
            blueprints.append(bp.to_dict())

        report = DeconstructionReport(
            generated_at=datetime.now().isoformat(),
            total_deconstructed=len(blueprints),
            blueprints=blueprints,
        )
        logger.info(f"Deconstructed {len(blueprints)} items")
        return report

    def _deconstruct_one(self, hc: HotContent) -> ViralBlueprint:
        d = hc.to_dict()
        title = d.get("title", "")
        category = d.get("category", "")
        metrics = d.get("metrics", {})

        hook = detect_hook_pattern(title)
        opening = detect_opening_strategy(title, metrics)
        structure = detect_structure(title, category, metrics)
        emotion = detect_emotion_pattern(title, float(metrics.get("trend_score", 5)))
        pain = detect_pain_point(title, category)
        copy_formula = detect_copy_formula(hook, title)
        recommendation = self._build_recommendation(hook, category, structure)

        return ViralBlueprint(
            content_id=hc.id,
            platform=d.get("platform", ""),
            title=title,
            category=category,
            viral_score=float(metrics.get("trend_score", 5)),
            hook_pattern=hook,
            opening_strategy=opening,
            content_structure=structure,
            emotion_pattern=emotion,
            pain_point=pain,
            copy_formula=copy_formula,
            recommendation=recommendation,
            deconstructed_at=datetime.now().isoformat(),
        )

    @staticmethod
    def _build_recommendation(hook: str, category: str, structure: list[str]) -> str:
        return (
            f"参考[{category}]类爆款，使用[{hook}]钩子，"
            f"节奏分为{'→'.join(structure)}。"
            f"建议前3秒匹配钩子类型，中间保持信息密度，结尾强化互动引导。"
        )
