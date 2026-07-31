"""
Phase 2.5.3: Viral Deconstruction Agent — models.

ViralBlueprint: reverse-engineered formula from a viral content item.
DeconstructionReport: aggregated export of all deconstructions.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any


@dataclass
class ViralBlueprint:
    content_id: int
    platform: str = ""
    title: str = ""
    category: str = ""
    viral_score: float = 0.0

    hook_pattern: str = ""
    opening_strategy: str = ""
    content_structure: list[str] = field(default_factory=list)
    emotion_pattern: list[str] = field(default_factory=list)
    pain_point: str = ""
    copy_formula: str = ""
    recommendation: str = ""

    deconstructed_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DeconstructionReport:
    generated_at: str = ""
    total_deconstructed: int = 0
    blueprints: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "total_deconstructed": self.total_deconstructed,
            "blueprints": self.blueprints,
        }
