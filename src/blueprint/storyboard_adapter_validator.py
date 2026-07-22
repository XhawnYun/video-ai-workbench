"""
Phase 2.4.2: Storyboard Adapter Validator.

Validates that a blueprint-aware storyboard meets all Phase 2.3 compatibility
requirements and correctly preserves mapped blueprint data.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any


VALID_SHOT_TYPES = {"medium", "wide", "close_up", "detail", "product_show", "text_overlay"}
VALID_CAMERA_MOTIONS = {"static", "pan", "zoom", "tracking", "handheld", "push", "pull"}
VALID_TRANSITIONS = {"cut", "fade", "flash", "slide", "dissolve", "none", "zoom_blur"}
VALID_DOMAINS = {"short_drama", "fitness", "scenery"}


def validate_storyboard_adapter(
    storyboard: dict[str, Any],
    mapping: dict[str, Any] | None = None,
    blueprint: dict[str, Any] | None = None,
) -> tuple[bool, list[str]]:
    """Validate a blueprint-aware storyboard.

    Args:
        storyboard: Storyboard dict.
        mapping: Optional MappedBlueprint dict for cross-validation.
        blueprint: Optional Reference Blueprint dict for cross-validation.

    Returns:
        (passed, errors)
    """
    errors: list[str] = []

    # ── Top-level ──
    if not storyboard.get("blueprint_aware"):
        errors.append("blueprint_aware: must be true for blueprint-aware storyboard")

    _check_field(errors, storyboard, "title", str, "")
    _check_field(errors, storyboard, "shot_count", int, "")
    _check_field(errors, storyboard, "duration_total_sec", (int, float), "")
    _check_field(errors, storyboard, "mapping_id", str, "")
    _check_field(errors, storyboard, "source_blueprint_id", str, "")
    _check_field(errors, storyboard, "adapter_id", str, "")

    asset_domain = storyboard.get("asset_domain", "")
    if not asset_domain or asset_domain.strip() == "":
        errors.append("asset_domain: must be non-empty — empty string is not a valid asset domain")
    elif asset_domain not in VALID_DOMAINS:
        errors.append(f"asset_domain='{asset_domain}': not in supported values {VALID_DOMAINS}")

    total_dur = storyboard.get("duration_total_sec", 0)
    if isinstance(total_dur, (int, float)):
        if total_dur <= 0:
            errors.append("duration_total_sec: must be > 0")
        if math.isnan(total_dur):
            errors.append("duration_total_sec: NaN not allowed")

    # ── Shots ──
    shots: list = storyboard.get("storyboard", [])
    if not isinstance(shots, list) or not shots:
        errors.append("storyboard: must be a non-empty list of shots")
    else:
        # Cross-validate shot count
        if mapping:
            ms_count = len(mapping.get("mapped_slots", []))
            if len(shots) != ms_count:
                errors.append(f"shot count mismatch: storyboard={len(shots)} mapping={ms_count}")

        prev_end = -0.01
        total_from_shots = 0.0

        for i, shot in enumerate(shots):
            pfx = f"storyboard[{i}]."

            # Required fields
            _check_field(errors, shot, "shot_id", int, pfx)
            _check_field(errors, shot, "start_sec", (int, float), pfx)
            _check_field(errors, shot, "end_sec", (int, float), pfx)
            _check_field(errors, shot, "duration_sec", (int, float), pfx)
            _check_field(errors, shot, "visual_query", str, pfx)
            _check_field(errors, shot, "source_evidence", list, pfx)
            _check_field(errors, shot, "confidence", (int, float), pfx)

            start = shot.get("start_sec", 0)
            end = shot.get("end_sec", 0)
            dur = shot.get("duration_sec", 0)

            # Time validation
            if isinstance(start, (int, float)) and isinstance(end, (int, float)):
                if start < 0:
                    errors.append(f"{pfx}start_sec={start}: must be >= 0")
                if end <= start:
                    errors.append(f"{pfx}end_sec={end} <= start_sec={start}")
                if start < prev_end - 0.02:
                    errors.append(f"{pfx}start_sec={start}: time regression from previous end={prev_end:.2f}")
                prev_end = end
                expected_dur = round(end - start, 2)
                if isinstance(dur, (int, float)) and abs(dur - expected_dur) > 0.05:
                    errors.append(f"{pfx}duration_sec={dur} != end-start={expected_dur}")
                total_from_shots += dur

            # Enum validation
            st = shot.get("shot_type", "")
            if st not in VALID_SHOT_TYPES:
                errors.append(f"{pfx}shot_type='{st}': not in {VALID_SHOT_TYPES}")

            cm = shot.get("camera_motion", "")
            if cm not in VALID_CAMERA_MOTIONS:
                errors.append(f"{pfx}camera_motion='{cm}': not in {VALID_CAMERA_MOTIONS}")

            for tf, tname in [("transition_in", shot.get("transition_in", "")),
                              ("transition_out", shot.get("transition_out", ""))]:
                if tname not in VALID_TRANSITIONS:
                    errors.append(f"{pfx}{tf}='{tname}': not in {VALID_TRANSITIONS}")

            # Asset fields must be empty
            for af in ("asset_path", "clip_id", "retrieval_backend"):
                val = shot.get(af, "")
                if val:
                    errors.append(f"{pfx}{af}: must be empty for blueprint-aware storyboard, got '{val}'")

            # visual_query must be non-empty
            vq = shot.get("visual_query", "")
            if not vq:
                errors.append(f"{pfx}visual_query: must be non-empty")

            # NaN checks
            for nf in ("start_sec", "end_sec", "duration_sec", "confidence"):
                val = shot.get(nf)
                if isinstance(val, float):
                    if math.isnan(val):
                        errors.append(f"{pfx}{nf}: NaN not allowed")
                    if math.isinf(val):
                        errors.append(f"{pfx}{nf}: Infinity not allowed")

            # confidence range
            conf = shot.get("confidence", 0)
            if isinstance(conf, (int, float)):
                if conf < 0 or conf > 1:
                    errors.append(f"{pfx}confidence={conf}: must be in [0,1]")

        # Total duration consistency
        if abs(total_from_shots - total_dur) > 0.05:
            errors.append(
                f"duration_total_sec={total_dur} != sum(shot.duration_sec)={total_from_shots:.2f}")

    # ── Cross-validate with mapping ──
    if mapping and isinstance(shots, list):
        ms = mapping.get("mapped_slots", [])
        if len(shots) == len(ms):
            for i, (shot, mslot) in enumerate(zip(shots, ms)):
                pfx = f"storyboard[{i}] vs mapped_slots[{i}]: "
                for f in ("start_sec", "end_sec"):
                    sv = shot.get(f, 0)
                    mv = mslot.get(f, 0)
                    if abs(float(sv or 0) - float(mv or 0)) > 0.02:
                        errors.append(f"{pfx}{f}: storyboard={sv} mapping={mv}")

                # narration text must match
                s_nar = shot.get("narration_text", "")
                m_nar = mslot.get("narration_text", "")
                if s_nar != m_nar:
                    errors.append(f"{pfx}narration_text mismatch")

    # ── Text integrity ──
    if mapping and isinstance(shots, list):
        sb_text = "".join(s.get("narration_text", "") for s in shots)
        ms_text = "".join(s.get("narration_text", "") for s in mapping.get("mapped_slots", []))
        if sb_text != ms_text:
            errors.append(f"narration text integrity: storyboard total differs from mapping")

    # ── Blueprint cross-validation ──
    if blueprint:
        bp_dur = blueprint.get("source", {}).get("duration_sec", 0)
        if isinstance(total_dur, (int, float)) and abs(total_dur - bp_dur) > 0.05:
            errors.append(f"duration_total_sec={total_dur} != blueprint duration={bp_dur}")

    # ── Warnings validation ──
    gw = storyboard.get("generation_warnings", [])
    if not isinstance(gw, list):
        errors.append("generation_warnings: must be a list")

    return len(errors) == 0, errors


# ═══════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════

def _check_field(errors: list[str], data: dict, key: str,
                 expected_type: type | tuple[type, ...], prefix: str) -> None:
    val = data.get(key)
    if not isinstance(val, expected_type):
        errors.append(f"{prefix}{key}: expected {_type_name(expected_type)}, got {type(val).__name__}")


def _type_name(t: type | tuple[type, ...]) -> str:
    if isinstance(t, tuple):
        return " | ".join(x.__name__ for x in t)
    return t.__name__


# ═══════════════════════════════════════════════════════════════
# File-level helpers
# ═══════════════════════════════════════════════════════════════

def validate_adapter_file(
    storyboard_path: str | Path,
    mapping_path: str | Path | None = None,
    blueprint_path: str | Path | None = None,
) -> tuple[bool, list[str]]:
    """Validate a storyboard JSON file, optionally against mapping and blueprint."""
    sp = Path(storyboard_path)
    if not sp.exists():
        return False, [f"Storyboard not found: {sp}"]
    try:
        sb = json.loads(sp.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return False, [f"Invalid JSON: {e}"]

    mapping = None
    if mapping_path:
        mp = Path(mapping_path)
        if mp.exists():
            mapping = json.loads(mp.read_text(encoding="utf-8"))

    blueprint = None
    if blueprint_path:
        bp = Path(blueprint_path)
        if bp.exists():
            blueprint = json.loads(bp.read_text(encoding="utf-8"))

    return validate_storyboard_adapter(sb, mapping, blueprint)
