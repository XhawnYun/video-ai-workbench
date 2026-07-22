"""
Phase 2.4.0: Blueprint Validator.

Strict validation of ReferenceBlueprint JSON.
Checks schema, time ranges, confidence bounds, NaN/Infinity, evidence lists.
Returns (passed: bool, errors: list[str]).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any


def validate_blueprint(data: dict[str, Any]) -> tuple[bool, list[str]]:
    """Validate a blueprint dict against the 2.4.0 schema.

    Args:
        data: Blueprint dict (from JSON or ReferenceBlueprint.to_dict()).

    Returns:
        (passed, errors) — passed is True only if zero errors.
    """
    errors: list[str] = []

    # ── Top-level ────────────────────────────────────────────
    _check_field(errors, data, "schema_version", str, "")
    if data.get("schema_version") != "2.4.0":
        errors.append(f"schema_version: expected '2.4.0', got '{data.get('schema_version')}'")

    _check_field(errors, data, "blueprint_id", str, "")
    if not data.get("blueprint_id", "").startswith("bp_"):
        errors.append(f"blueprint_id: invalid format '{data.get('blueprint_id')}' — expected 'bp_...'")

    # ── Source ───────────────────────────────────────────────
    source = _get_sub(data, "source", errors)
    if source:
        _check_field(errors, source, "duration_sec", (int, float), "source.")
        dur = source.get("duration_sec", 0)
        if isinstance(dur, (int, float)) and dur <= 0:
            errors.append("source.duration_sec: must be > 0")

    # ── Global structure ─────────────────────────────────────
    gs = _get_sub(data, "global_structure", errors)
    if gs:
        _check_field(errors, gs, "avg_shot_duration", (int, float), "global_structure.")
        _check_field(errors, gs, "estimated_shot_count", int, "global_structure.")

    # ── Story beats ──────────────────────────────────────────
    beats: list = data.get("story_beats", [])
    if not isinstance(beats, list):
        errors.append("story_beats: must be a list")
    else:
        total_dur = source.get("duration_sec", 0) if source else 0
        for i, beat in enumerate(beats):
            prefix = f"story_beats[{i}]."
            _check_field(errors, beat, "beat_id", str, prefix)
            _check_field(errors, beat, "start_sec", (int, float), prefix)
            _check_field(errors, beat, "end_sec", (int, float), prefix)
            _check_field(errors, beat, "confidence", (int, float), prefix)
            _check_field(errors, beat, "source_evidence", list, prefix)
            # Time validation
            start = beat.get("start_sec", 0)
            end = beat.get("end_sec", 0)
            if isinstance(start, (int, float)) and isinstance(end, (int, float)):
                if start < 0:
                    errors.append(f"{prefix}start_sec={start}: must be >= 0")
                if end <= start:
                    errors.append(f"{prefix}end_sec={end} <= start_sec={start}")
                if total_dur > 0 and end > total_dur + 0.1:
                    errors.append(f"{prefix}end_sec={end} exceeds source duration={total_dur}")
                if start < 0 or end <= start:
                    pass  # already reported
            # Confidence bounds
            _check_confidence(errors, beat.get("confidence"), prefix)
            # NaN check
            for field in ("start_sec", "end_sec", "confidence"):
                val = beat.get(field)
                if isinstance(val, float) and math.isnan(val):
                    errors.append(f"{prefix}{field}: NaN not allowed")
                if isinstance(val, float) and math.isinf(val):
                    errors.append(f"{prefix}{field}: Infinity not allowed")

    # ── Timeline slots ───────────────────────────────────────
    slots: list = data.get("timeline_slots", [])
    if not isinstance(slots, list):
        errors.append("timeline_slots: must be a list")
    else:
        total_dur = source.get("duration_sec", 0) if source else 0
        for i, slot in enumerate(slots):
            prefix = f"timeline_slots[{i}]."
            _check_field(errors, slot, "slot_id", str, prefix)
            _check_field(errors, slot, "start_sec", (int, float), prefix)
            _check_field(errors, slot, "end_sec", (int, float), prefix)
            _check_field(errors, slot, "duration_sec", (int, float), prefix)
            _check_field(errors, slot, "confidence", (int, float), prefix)
            _check_field(errors, slot, "source_evidence", list, prefix)
            # Time validation
            start = slot.get("start_sec", 0)
            end = slot.get("end_sec", 0)
            dur_slot = slot.get("duration_sec", 0)
            if isinstance(start, (int, float)) and isinstance(end, (int, float)):
                if start < 0:
                    errors.append(f"{prefix}start_sec={start}: must be >= 0")
                if end <= start:
                    errors.append(f"{prefix}end_sec={end} <= start_sec={start}")
                if total_dur > 0 and end > total_dur + 0.1:
                    errors.append(f"{prefix}end_sec={end} exceeds source duration={total_dur}")
            if isinstance(dur_slot, (int, float)):
                if dur_slot <= 0:
                    errors.append(f"{prefix}duration_sec={dur_slot}: must be > 0 (negative duration)")
                expected_dur = round(end - start, 2) if isinstance(start, (int, float)) and isinstance(end, (int, float)) else None
                if expected_dur is not None and abs(dur_slot - expected_dur) > 0.15:
                    errors.append(
                        f"{prefix}duration_sec={dur_slot} inconsistent with "
                        f"start={start} end={end} (expected ~{expected_dur})"
                    )
            # NaN/Inf
            for field in ("start_sec", "end_sec", "duration_sec", "confidence"):
                val = slot.get(field)
                if isinstance(val, float) and math.isnan(val):
                    errors.append(f"{prefix}{field}: NaN not allowed")
                if isinstance(val, float) and math.isinf(val):
                    errors.append(f"{prefix}{field}: Infinity not allowed")
            # Confidence bounds
            _check_confidence(errors, slot.get("confidence"), prefix)

    # ── Audio blueprint ──────────────────────────────────────
    ab = data.get("audio_blueprint", {})
    if isinstance(ab, dict):
        _check_confidence(errors, ab.get("confidence"), "audio_blueprint.")
        if ab.get("confidence", 0) > 0 and not ab.get("source_evidence"):
            errors.append("audio_blueprint.source_evidence: must not be empty when confidence > 0")

    # ── Subtitle blueprint ───────────────────────────────────
    sb = data.get("subtitle_blueprint", {})
    if isinstance(sb, dict):
        _check_confidence(errors, sb.get("confidence"), "subtitle_blueprint.")
        if sb.get("confidence", 0) > 0 and not sb.get("source_evidence"):
            errors.append("subtitle_blueprint.source_evidence: must not be empty when confidence > 0")

    # ── Quality ──────────────────────────────────────────────
    qm = data.get("quality", {})
    if isinstance(qm, dict):
        for qfield in ("overall_score", "hook_strength", "visual_quality",
                       "audio_appeal", "pacing", "information_density", "fusion_score"):
            val = qm.get(qfield)
            if val is not None:
                if not isinstance(val, (int, float)):
                    errors.append(f"quality.{qfield}: expected number, got {type(val).__name__}")
                elif isinstance(val, float) and math.isnan(val):
                    errors.append(f"quality.{qfield}: NaN not allowed")
                elif isinstance(val, float) and math.isinf(val):
                    errors.append(f"quality.{qfield}: Infinity not allowed")

    # ── Warnings ─────────────────────────────────────────────
    extraction_warnings = data.get("extraction_warnings", [])
    if not isinstance(extraction_warnings, list):
        errors.append("extraction_warnings: must be a list")

    return len(errors) == 0, errors


# ═══════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════

def _get_sub(data: dict, key: str, errors: list[str]) -> dict | None:
    sub = data.get(key)
    if not isinstance(sub, dict):
        errors.append(f"{key}: missing or not a dict")
        return None
    return sub


def _check_field(errors: list[str], data: dict, key: str,
                 expected_type: type | tuple[type, ...], prefix: str) -> None:
    val = data.get(key)
    if val is None and key == "source_evidence":
        errors.append(f"{prefix}{key}: must be a list, got None")
        return
    if not isinstance(val, expected_type):
        errors.append(
            f"{prefix}{key}: expected {_type_name(expected_type)}, "
            f"got {type(val).__name__} = {repr(val)[:60]}"
        )


def _check_confidence(errors: list[str], val: Any, prefix: str) -> None:
    if not isinstance(val, (int, float)):
        errors.append(f"{prefix}confidence: expected number, got {type(val).__name__}")
        return
    if val < 0.0 or val > 1.0:
        errors.append(f"{prefix}confidence={val}: must be in [0, 1]")


def _type_name(t: type | tuple[type, ...]) -> str:
    if isinstance(t, tuple):
        return " | ".join(x.__name__ for x in t)
    return t.__name__


# ═══════════════════════════════════════════════════════════════
# CLI helpers
# ═══════════════════════════════════════════════════════════════

def validate_blueprint_file(path: str | Path) -> tuple[bool, list[str]]:
    """Load a blueprint JSON file and validate it.

    Returns:
        (passed, errors)
    """
    p = Path(path)
    if not p.exists():
        return False, [f"File not found: {p}"]
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return False, [f"Invalid JSON: {e}"]
    return validate_blueprint(data)
