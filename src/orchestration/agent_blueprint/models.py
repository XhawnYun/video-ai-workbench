"""
Phase 2.8A: Agent-to-Blueprint Bridge — data models.

AgentProductionRequest, CompilationArtifact, CompilationResult, BridgeValidationError.
All models are JSON-serializable.  Deterministic IDs exclude runtime data.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class AgentProductionRequest:
    """Bridge input — aggregated agent outputs ready for compilation."""

    script: dict[str, Any] = field(default_factory=dict)
    strategy: dict[str, Any] | None = None
    video_analysis: dict[str, Any] | None = None
    content_domain: str = ""
    platform: str = ""
    quality_profile: str = "quick_preview"
    source_video: str = ""

    # ── Deterministic identity ──
    def compute_compilation_id(self) -> str:
        """SHA-256 of the canonicalised business-input dict.

        Excludes: strategy.generated_at, script.generated_at,
                  video_analysis.analyzed_at, source_video absolute path,
                  runtime output directories, DB primary keys.
        """
        canonical = {
            "script_title": self.script.get("title", ""),
            "script_hook": self.script.get("hook", ""),
            "script_duration": self.script.get("duration", 0),
            "script_scene_count": len(self.script.get("scenes", [])),
            "script_scenes": [
                {
                    "scene_id": s.get("scene_id"),
                    "duration_sec": s.get("duration_sec"),
                    "shot_type": s.get("shot_type"),
                    "narration": s.get("narration", ""),
                    "emotion": s.get("emotion", ""),
                    "transition": s.get("transition", "cut"),
                }
                for s in self.script.get("scenes", [])
            ],
            "script_copy_formula": self.script.get("copy_formula", ""),
            "script_emotion_curve": self.script.get("emotion_curve", []),
            "script_pain_point": self.script.get("pain_point", ""),
            "strategy_hooks": (self.strategy or {}).get("recommended_hooks", []),
            "strategy_structure": (self.strategy or {}).get("recommended_structure", []),
            "strategy_copy": (self.strategy or {}).get("copy_strategy", []),
            "strategy_topics": (self.strategy or {}).get("topic_direction", []),
            "strategy_audience": (self.strategy or {}).get("target_audience", []),
            "strategy_emotion": (self.strategy or {}).get("emotion_strategy", []),
            "content_domain": self.content_domain,
            "platform": self.platform,
        }
        payload = json.dumps(canonical, sort_keys=True, ensure_ascii=False)
        return "cmp_" + hashlib.sha256(payload.encode()).hexdigest()[:16]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "AgentProductionRequest":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class CompilationArtifact:
    """A single output file produced during compilation."""

    name: str = ""
    path: str = ""
    sha256: str = ""
    stage: str = ""              # e.g. "synthesis", "stage1_extract", "stage2_map", "stage3_adapter"
    source_fields: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CompilationResult:
    """Bridge output — ready for inspection or hand-off to plan_job()."""

    compilation_id: str = ""
    request_summary: dict[str, Any] = field(default_factory=dict)
    analysis_report_path: str | None = None
    script_text_path: str | None = None
    reference_blueprint_path: str | None = None
    mapped_blueprint_path: str | None = None
    blueprint_storyboard_path: str | None = None
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    source_trail: dict[str, list[str]] = field(default_factory=dict)
    valid: bool = True
    errors: list[str] = field(default_factory=list)
    dry_run: bool = False
    temporary: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "CompilationResult":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


class BridgeValidationError(Exception):
    """Raised when the request fails pre-compilation validation."""
    pass
