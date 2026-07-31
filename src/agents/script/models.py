"""
Phase 2.6: Script Generation Agent — data models.

ScriptSchema represents a complete, executable short-video script.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class Scene:
    scene_id: int
    duration_sec: float
    shot_type: str
    narration: str
    visual_instruction: str
    emotion: str
    transition: str = "cut"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScriptEvaluation:
    hook_score: float = 0.0
    structure_score: float = 0.0
    emotion_score: float = 0.0
    retention_risk: str = ""
    overall_score: float = 0.0
    improvement_points: list[str] = field(default_factory=list)
    evaluated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ScriptSchema:
    title: str = ""
    hook: str = ""
    target_audience: list[str] = field(default_factory=list)
    pain_point: str = ""
    duration: float = 0.0
    scenes: list[dict[str, Any]] = field(default_factory=list)
    voiceover: str = ""
    visual_instruction: str = ""
    editing_instruction: str = ""
    emotion_curve: list[str] = field(default_factory=list)
    copy_formula: str = ""
    source_strategy: str = ""
    source_memories: list[str] = field(default_factory=list)
    generated_at: str = ""
    optimization_history: list[dict[str, Any]] = field(default_factory=list)
    script_score: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
