"""
Phase 2.5.2: Viral Analysis Agent — models.

ViralContentAnalysis: scoring breakdown for a single piece of content.
ViralReport: aggregated analysis results for export.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any


@dataclass
class ViralContentAnalysis:
    """Single content viral analysis result."""
    content_id: int
    platform: str = ""
    title: str = ""
    author: str = ""
    category: str = ""

    # Sub-scores (0-100)
    view_score: float = 0.0
    engagement_score: float = 0.0
    comment_quality_score: float = 0.0
    novelty_score: float = 0.0
    emotion_score: float = 0.0

    # Composite
    viral_score: float = 0.0

    hook_type: str = ""
    structure: str = ""
    emotion: str = ""
    reason: str = ""

    analyzed_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ViralReport:
    """Aggregated viral analysis report."""
    generated_at: str = ""
    total_analyzed: int = 0
    avg_viral_score: float = 0.0
    top_category: str = ""
    top_platform: str = ""
    analyses: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "total_analyzed": self.total_analyzed,
            "avg_viral_score": self.avg_viral_score,
            "top_category": self.top_category,
            "top_platform": self.top_platform,
            "analyses": self.analyses,
        }
