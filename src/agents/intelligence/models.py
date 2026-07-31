"""
Phase 2.5.4: Content Intelligence Agent — models.

ContentStrategy: synthesized content playbook from viral analysis + deconstruction.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class ContentStrategy:
    source_summary: dict[str, int] = field(default_factory=dict)
    target_audience: list[str] = field(default_factory=list)
    user_pain_points: list[str] = field(default_factory=list)
    topic_direction: list[str] = field(default_factory=list)
    recommended_titles: list[str] = field(default_factory=list)
    recommended_hooks: list[str] = field(default_factory=list)
    recommended_structure: list[str] = field(default_factory=list)
    emotion_strategy: list[str] = field(default_factory=list)
    copy_strategy: list[str] = field(default_factory=list)
    generated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
