"""
Phase 2.7: Video Understanding Agent — models.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class VideoBlueprint:
    source_path: str = ""
    duration_sec: float = 0.0
    fps: float = 0.0
    resolution: str = ""

    hook_pattern: str = ""
    shot_structure: list[dict] = field(default_factory=list)
    subtitle_style: str = ""
    audio_pattern: dict = field(default_factory=dict)
    editing_pattern: dict = field(default_factory=dict)
    visual_pattern: dict = field(default_factory=dict)

    opening_3s: dict = field(default_factory=dict)
    analyzed_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
