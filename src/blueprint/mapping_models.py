"""
Phase 2.4.1: Mapped Blueprint data models.

Represents the result of mapping script text onto Reference Blueprint timeline slots.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ScriptUnit:
    """A single unit of script text — one sentence or segment."""
    unit_id: str = ""
    text: str = ""
    char_count: int = 0
    estimated_duration_sec: float = 0.0
    semantic_role: str = "unknown"
    emotion: str = "unknown"
    source_evidence: list[str] = field(default_factory=list)
    confidence: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "unit_id": self.unit_id,
            "text": self.text,
            "char_count": self.char_count,
            "estimated_duration_sec": self.estimated_duration_sec,
            "semantic_role": self.semantic_role,
            "emotion": self.emotion,
            "source_evidence": self.source_evidence,
            "confidence": self.confidence,
        }


@dataclass
class MappedSlot:
    """A blueprint timeline slot with script text mapped in."""
    slot_id: str = ""
    start_sec: float = 0.0
    end_sec: float = 0.0
    duration_sec: float = 0.0
    source_unit_ids: list[str] = field(default_factory=list)
    narration_text: str = ""
    subtitle_text: str = ""
    narration_char_count: int = 0
    estimated_speech_duration_sec: float = 0.0
    slot_capacity_chars: float = 0.0
    capacity_ratio: float = 0.0
    narrative_role: str = "unknown"
    shot_type: str = "unknown"
    camera_motion: str = "unknown"
    transition_in: str = "unknown"
    transition_out: str = "unknown"
    visual_function: str = ""
    audio_function: str = ""
    emotion_target: str = "unknown"
    source_evidence: list[str] = field(default_factory=list)
    confidence: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "slot_id": self.slot_id,
            "start_sec": self.start_sec,
            "end_sec": self.end_sec,
            "duration_sec": self.duration_sec,
            "source_unit_ids": self.source_unit_ids,
            "narration_text": self.narration_text,
            "subtitle_text": self.subtitle_text,
            "narration_char_count": self.narration_char_count,
            "estimated_speech_duration_sec": self.estimated_speech_duration_sec,
            "slot_capacity_chars": self.slot_capacity_chars,
            "capacity_ratio": self.capacity_ratio,
            "narrative_role": self.narrative_role,
            "shot_type": self.shot_type,
            "camera_motion": self.camera_motion,
            "transition_in": self.transition_in,
            "transition_out": self.transition_out,
            "visual_function": self.visual_function,
            "audio_function": self.audio_function,
            "emotion_target": self.emotion_target,
            "source_evidence": self.source_evidence,
            "confidence": self.confidence,
        }


@dataclass
class SourceScriptMeta:
    path: str = ""
    title: str = ""
    total_chars: int = 0
    estimated_duration_sec: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "title": self.title,
            "total_chars": self.total_chars,
            "estimated_duration_sec": self.estimated_duration_sec,
        }


@dataclass
class MappingPolicy:
    mode: str = "deterministic"
    target_duration_sec: float = 0.0
    slot_count: int = 0
    chars_per_second: float = 3.8
    chars_per_second_source: str = "default"
    mapper_algorithm_version: str = "2.4.1.1"
    duration_tolerance_sec: float = 0.2
    source_evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "target_duration_sec": self.target_duration_sec,
            "slot_count": self.slot_count,
            "chars_per_second": self.chars_per_second,
            "chars_per_second_source": self.chars_per_second_source,
            "mapper_algorithm_version": self.mapper_algorithm_version,
            "duration_tolerance_sec": self.duration_tolerance_sec,
            "source_evidence": self.source_evidence,
        }


@dataclass
class MappingQuality:
    slots_with_narration: int = 0
    empty_narration_slots: int = 0
    slots_over_capacity: int = 0
    max_capacity_ratio: float = 0.0
    avg_capacity_ratio: float = 0.0
    total_narration_chars: int = 0
    total_script_chars: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "slots_with_narration": self.slots_with_narration,
            "empty_narration_slots": self.empty_narration_slots,
            "slots_over_capacity": self.slots_over_capacity,
            "max_capacity_ratio": self.max_capacity_ratio,
            "avg_capacity_ratio": self.avg_capacity_ratio,
            "total_narration_chars": self.total_narration_chars,
            "total_script_chars": self.total_script_chars,
        }


@dataclass
class MappedBlueprint:
    schema_version: str = "2.4.1"
    mapping_id: str = ""
    source_blueprint_id: str = ""
    source_script: SourceScriptMeta = field(default_factory=SourceScriptMeta)
    mapping_policy: MappingPolicy = field(default_factory=MappingPolicy)
    script_units: list[ScriptUnit] = field(default_factory=list)
    mapped_slots: list[MappedSlot] = field(default_factory=list)
    unmapped_units: list[ScriptUnit] = field(default_factory=list)
    mapping_warnings: list[str] = field(default_factory=list)
    quality: MappingQuality = field(default_factory=MappingQuality)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "mapping_id": self.mapping_id,
            "source_blueprint_id": self.source_blueprint_id,
            "source_script": self.source_script.to_dict(),
            "mapping_policy": self.mapping_policy.to_dict(),
            "script_units": [u.to_dict() for u in self.script_units],
            "mapped_slots": [s.to_dict() for s in self.mapped_slots],
            "unmapped_units": [u.to_dict() for u in self.unmapped_units],
            "mapping_warnings": self.mapping_warnings,
            "quality": self.quality.to_dict(),
        }

    def save_json(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def generate_mapping_id(blueprint_id: str, script_text: str,
                            chars_per_second: float = 3.8,
                            duration_tolerance_sec: float = 0.2,
                            algorithm_version: str = "2.4.1.1") -> str:
        """Deterministic mapping ID from canonical payload of all result-affecting inputs.

        Uses sort_keys for deterministic JSON serialization. Any change to blueprint,
        script, effective cps, tolerance, or algorithm version produces a different ID.
        Does NOT include: output path, timestamp, random, OS info.
        """
        import hashlib, json
        payload = {
            "algorithm_version": algorithm_version,
            "capacity_fail_ratio": 1.15,
            "capacity_warn_ratio": 1.0,
            "chars_per_second": chars_per_second,
            "duration_tolerance_sec": duration_tolerance_sec,
            "normalized_script": script_text,
            "schema_version": "2.4.1",
            "source_blueprint_id": blueprint_id,
            "split_policy_version": "zh_punctuation_v1",
        }
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        h = hashlib.sha1(canonical.encode()).hexdigest()[:12]
        return f"map_{h}"
