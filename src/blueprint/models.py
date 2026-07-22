"""
Phase 2.4.0: Reference Blueprint data models.

Purely deterministic — no LLM, no CLIP, no external API calls.
All fields derived from analysis report JSON with source_evidence + confidence.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# ═══════════════════════════════════════════════════════════════
# Leaf models
# ═══════════════════════════════════════════════════════════════

@dataclass
class BlueprintSource:
    report_path: str = ""
    source_video: str = ""
    duration_sec: float = 0.0
    width: int | None = None
    height: int | None = None
    fps: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_path": self.report_path,
            "source_video": self.source_video,
            "duration_sec": self.duration_sec,
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
        }


@dataclass
class GlobalStructure:
    content_domain: str = "unknown"
    platform: str = "unknown"
    hook_type: str = "unknown"
    overall_emotion: str = "unknown"
    editing_pace: str = "unknown"
    avg_shot_duration: float = 0.0
    estimated_shot_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "content_domain": self.content_domain,
            "platform": self.platform,
            "hook_type": self.hook_type,
            "overall_emotion": self.overall_emotion,
            "editing_pace": self.editing_pace,
            "avg_shot_duration": self.avg_shot_duration,
            "estimated_shot_count": self.estimated_shot_count,
        }


@dataclass
class StoryBeat:
    beat_id: str = ""
    start_sec: float = 0.0
    end_sec: float = 0.0
    role: str = "unknown"
    information_goal: str = ""
    emotion: str = "unknown"
    confidence: float = 0.0
    source_evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "beat_id": self.beat_id,
            "start_sec": self.start_sec,
            "end_sec": self.end_sec,
            "role": self.role,
            "information_goal": self.information_goal,
            "emotion": self.emotion,
            "confidence": self.confidence,
            "source_evidence": self.source_evidence,
        }


@dataclass
class TimelineSlot:
    slot_id: str = ""
    start_sec: float = 0.0
    end_sec: float = 0.0
    duration_sec: float = 0.0
    narrative_role: str = "unknown"
    shot_type: str = "unknown"
    camera_motion: str = "unknown"
    transition_in: str = "unknown"
    transition_out: str = "unknown"
    visual_function: str = ""
    subtitle_function: str = ""
    audio_function: str = ""
    emotion_target: str = "unknown"
    pace_level: str = "unknown"
    source_evidence: list[str] = field(default_factory=list)
    confidence: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "slot_id": self.slot_id,
            "start_sec": self.start_sec,
            "end_sec": self.end_sec,
            "duration_sec": self.duration_sec,
            "narrative_role": self.narrative_role,
            "shot_type": self.shot_type,
            "camera_motion": self.camera_motion,
            "transition_in": self.transition_in,
            "transition_out": self.transition_out,
            "visual_function": self.visual_function,
            "subtitle_function": self.subtitle_function,
            "audio_function": self.audio_function,
            "emotion_target": self.emotion_target,
            "pace_level": self.pace_level,
            "source_evidence": self.source_evidence,
            "confidence": self.confidence,
        }


@dataclass
class AudioBlueprint:
    has_bgm: bool | None = None
    bgm_genre: str = "unknown"
    bgm_bpm: float | None = None
    voice_gender: str = "unknown"
    voice_speed_chars_per_sec: float | None = None
    sfx_event_count: int = 0
    source_evidence: list[str] = field(default_factory=list)
    confidence: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "has_bgm": self.has_bgm,
            "bgm_genre": self.bgm_genre,
            "bgm_bpm": self.bgm_bpm,
            "voice_gender": self.voice_gender,
            "voice_speed_chars_per_sec": self.voice_speed_chars_per_sec,
            "sfx_event_count": self.sfx_event_count,
            "source_evidence": self.source_evidence,
            "confidence": self.confidence,
        }


@dataclass
class SubtitleBlueprint:
    has_subtitles: bool | None = None
    total_segments: int = 0
    chars_per_second: float | None = None
    language: str = "unknown"
    pause_ratio: float | None = None
    source_evidence: list[str] = field(default_factory=list)
    confidence: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "has_subtitles": self.has_subtitles,
            "total_segments": self.total_segments,
            "chars_per_second": self.chars_per_second,
            "language": self.language,
            "pause_ratio": self.pause_ratio,
            "source_evidence": self.source_evidence,
            "confidence": self.confidence,
        }


@dataclass
class QualityMetrics:
    overall_score: float | None = None
    hook_strength: float | None = None
    visual_quality: float | None = None
    audio_appeal: float | None = None
    pacing: float | None = None
    information_density: float | None = None
    fusion_score: float | None = None
    source_evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "overall_score": self.overall_score,
            "hook_strength": self.hook_strength,
            "visual_quality": self.visual_quality,
            "audio_appeal": self.audio_appeal,
            "pacing": self.pacing,
            "information_density": self.information_density,
            "fusion_score": self.fusion_score,
            "source_evidence": self.source_evidence,
        }


# ═══════════════════════════════════════════════════════════════
# Top-level Blueprint
# ═══════════════════════════════════════════════════════════════

@dataclass
class ReferenceBlueprint:
    schema_version: str = "2.4.0"
    blueprint_id: str = ""
    source: BlueprintSource = field(default_factory=BlueprintSource)
    global_structure: GlobalStructure = field(default_factory=GlobalStructure)
    story_beats: list[StoryBeat] = field(default_factory=list)
    timeline_slots: list[TimelineSlot] = field(default_factory=list)
    audio_blueprint: AudioBlueprint = field(default_factory=AudioBlueprint)
    subtitle_blueprint: SubtitleBlueprint = field(default_factory=SubtitleBlueprint)
    quality: QualityMetrics = field(default_factory=QualityMetrics)
    domain_assignment: dict[str, Any] | None = None
    extraction_warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "schema_version": self.schema_version,
            "blueprint_id": self.blueprint_id,
            "source": self.source.to_dict(),
            "global_structure": self.global_structure.to_dict(),
            "story_beats": [b.to_dict() for b in self.story_beats],
            "timeline_slots": [s.to_dict() for s in self.timeline_slots],
            "audio_blueprint": self.audio_blueprint.to_dict(),
            "subtitle_blueprint": self.subtitle_blueprint.to_dict(),
            "quality": self.quality.to_dict(),
            "extraction_warnings": self.extraction_warnings,
        }
        if self.domain_assignment:
            d["domain_assignment"] = self.domain_assignment
        return d

    def save_json(self, path: str | Path) -> None:
        """Write blueprint to JSON file."""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def generate_blueprint_id(report_path: str) -> str:
        """Deterministic blueprint ID from report path + content hash."""
        try:
            raw = Path(report_path).read_text(encoding="utf-8")
            h = hashlib.sha1(raw.encode()).hexdigest()[:12]
        except Exception:
            h = uuid.uuid4().hex[:12]
        return f"bp_{h}"
