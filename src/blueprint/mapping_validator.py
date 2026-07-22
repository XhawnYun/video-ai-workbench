"""
Phase 2.4.1: Mapping Validator.

Strict validation of MappedBlueprint JSON against the 2.4.1 schema.
Checks slot count, time boundaries, capacity ratios, unit coverage, NaN/Inf.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any


def validate_mapping(data: dict[str, Any],
                     blueprint: dict[str, Any] | None = None) -> tuple[bool, list[str]]:
    """Validate a MappedBlueprint dict.

    Args:
        data: MappedBlueprint dict.
        blueprint: Optional Reference Blueprint dict for cross-validation (slot count, times).

    Returns:
        (passed, errors)
    """
    errors: list[str] = []

    # ── Top-level ──
    if data.get("schema_version") != "2.4.1":
        errors.append(f"schema_version: expected '2.4.1', got '{data.get('schema_version')}'")

    _check_field(errors, data, "mapping_id", str, "")
    _check_field(errors, data, "source_blueprint_id", str, "")
    if not str(data.get("mapping_id", "")).startswith("map_"):
        errors.append(f"mapping_id: invalid format '{data.get('mapping_id')}' — expected 'map_...'")

    # ── Mapping policy ──
    policy = data.get("mapping_policy", {})
    if isinstance(policy, dict):
        _check_nan_inf(errors, policy.get("chars_per_second"), "mapping_policy.chars_per_second")
        _check_nan_inf(errors, policy.get("target_duration_sec"), "mapping_policy.target_duration_sec")
        cps = policy.get("chars_per_second", 0)
        if isinstance(cps, (int, float)) and cps <= 0:
            errors.append("mapping_policy.chars_per_second: must be > 0")

    # ── Mapped slots ──
    slots: list = data.get("mapped_slots", [])
    if not isinstance(slots, list):
        errors.append("mapped_slots: must be a list")
    else:
        prev_end = -1.0
        for i, slot in enumerate(slots):
            prefix = f"mapped_slots[{i}]."
            _check_field(errors, slot, "slot_id", str, prefix)
            _check_field(errors, slot, "start_sec", (int, float), prefix)
            _check_field(errors, slot, "end_sec", (int, float), prefix)
            _check_field(errors, slot, "duration_sec", (int, float), prefix)
            _check_field(errors, slot, "capacity_ratio", (int, float), prefix)
            _check_field(errors, slot, "confidence", (int, float), prefix)
            _check_field(errors, slot, "source_evidence", list, prefix)
            _check_field(errors, slot, "source_unit_ids", list, prefix)

            start = slot.get("start_sec", 0)
            end = slot.get("end_sec", 0)
            dur = slot.get("duration_sec", 0)

            if isinstance(start, (int, float)) and isinstance(end, (int, float)):
                if start < 0:
                    errors.append(f"{prefix}start_sec={start}: must be >= 0")
                if end <= start:
                    errors.append(f"{prefix}end_sec={end} <= start_sec={start}")
                if start < prev_end - 0.05:
                    errors.append(f"{prefix}start_sec={start} < previous end={prev_end:.2f} — slot order regression")
                prev_end = end
                expected_dur = round(end - start, 2)
                if isinstance(dur, (int, float)) and abs(dur - expected_dur) > 0.15:
                    errors.append(
                        f"{prefix}duration_sec={dur} inconsistent with start={start} end={end}")

            # Capacity ratio
            cr = slot.get("capacity_ratio", 0)
            if isinstance(cr, (int, float)):
                if cr > 1.15:
                    errors.append(f"{prefix}capacity_ratio={cr:.2f}: exceeds 1.15 limit")
                if math.isnan(cr):
                    errors.append(f"{prefix}capacity_ratio: NaN not allowed")
                if math.isinf(cr):
                    errors.append(f"{prefix}capacity_ratio: Infinity not allowed")

            # NaN/Inf on all numeric fields
            for f in ("start_sec", "end_sec", "duration_sec", "capacity_ratio",
                      "estimated_speech_duration_sec", "slot_capacity_chars", "confidence"):
                v = slot.get(f)
                if isinstance(v, float):
                    if math.isnan(v):
                        errors.append(f"{prefix}{f}: NaN not allowed")
                    if math.isinf(v):
                        errors.append(f"{prefix}{f}: Infinity not allowed")

            _check_confidence(errors, slot.get("confidence"), prefix)

    # ── Cross-validate with blueprint ──
    if blueprint:
        bp_slots = blueprint.get("timeline_slots", [])
        if len(slots) != len(bp_slots):
            errors.append(
                f"slot count mismatch: mapped={len(slots)} blueprint={len(bp_slots)}")
        else:
            for i, (ms, bs) in enumerate(zip(slots, bp_slots)):
                for f in ("slot_id", "start_sec", "end_sec", "duration_sec",
                          "shot_type", "camera_motion", "transition_in", "transition_out",
                          "visual_function", "audio_function", "emotion_target"):
                    mv = ms.get(f)
                    bv = bs.get(f)
                    if mv != bv and f in ("start_sec", "end_sec"):
                        if abs(float(mv or 0) - float(bv or 0)) > 0.05:
                            errors.append(f"mapped_slots[{i}].{f}={mv} != blueprint={bv}")

    # ── Script units ──
    units: list = data.get("script_units", [])
    all_unit_ids = set()
    if isinstance(units, list):
        for i, u in enumerate(units):
            prefix = f"script_units[{i}]."
            uid = u.get("unit_id", "")
            if uid:
                if uid in all_unit_ids:
                    errors.append(f"{prefix}unit_id={uid}: duplicate")
                all_unit_ids.add(uid)
            _check_field(errors, u, "text", str, prefix)
            _check_field(errors, u, "confidence", (int, float), prefix)
            _check_confidence(errors, u.get("confidence"), prefix)
    else:
        errors.append("script_units: must be a list")

    # ── Cross-validate unit references ──
    referenced_ids: set[str] = set()
    for slot in slots:
        for uid in slot.get("source_unit_ids", []):
            referenced_ids.add(str(uid))
    unmapped = data.get("unmapped_units", [])
    unmapped_ids = {str(u.get("unit_id", "")) for u in unmapped}

    # Every unit must be either mapped or unmapped
    for uid in all_unit_ids:
        if uid not in referenced_ids and uid not in unmapped_ids:
            errors.append(f"unit {uid}: not mapped and not in unmapped_units — text silently lost")

    # Every referenced unit must exist
    for uid in referenced_ids:
        if uid not in all_unit_ids:
            errors.append(f"source_unit_ids references non-existent unit: {uid}")

    # ── Unmapped units ──
    if unmapped:
        unmapped_chars = sum(len(str(u.get("text", ""))) for u in unmapped)
        errors.append(
            f"unmapped_units: {len(unmapped)} units ({unmapped_chars} chars) not mapped — "
            f"script exceeds blueprint capacity"
        )

    # ── Text integrity: all script text must be accounted for ──
    mapped_text = "".join(s.get("narration_text", "") for s in slots)
    unmapped_text = "".join(str(u.get("text", "")) for u in unmapped)
    script_text = "".join(str(u.get("text", "")) for u in units)
    accounted = mapped_text + unmapped_text
    if accounted != script_text:
        # Try removing spaces
        if accounted.replace(" ", "") != script_text.replace(" ", ""):
            errors.append(
                f"text integrity: accounted text ({len(accounted)} chars) "
                f"!= script text ({len(script_text)} chars) — {len(script_text) - len(accounted)} chars unaccounted"
            )

    # ── Quality ──
    q = data.get("quality", {})
    if isinstance(q, dict):
        for f in ("max_capacity_ratio", "avg_capacity_ratio"):
            v = q.get(f)
            if isinstance(v, float) and math.isnan(v):
                errors.append(f"quality.{f}: NaN not allowed")

    # ── Warnings ──
    mw = data.get("mapping_warnings", [])
    if not isinstance(mw, list):
        errors.append("mapping_warnings: must be a list")

    return len(errors) == 0, errors


# ═══════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════

def _check_field(errors: list[str], data: dict, key: str,
                 expected_type: type | tuple[type, ...], prefix: str) -> None:
    val = data.get(key)
    if not isinstance(val, expected_type):
        errors.append(
            f"{prefix}{key}: expected {_type_name(expected_type)}, got {type(val).__name__}"
        )


def _check_confidence(errors: list[str], val: Any, prefix: str) -> None:
    if not isinstance(val, (int, float)):
        return
    if val < 0.0 or val > 1.0:
        errors.append(f"{prefix}confidence={val}: must be in [0, 1]")


def _check_nan_inf(errors: list[str], val: Any, path: str) -> None:
    if isinstance(val, float):
        if math.isnan(val):
            errors.append(f"{path}: NaN not allowed")
        if math.isinf(val):
            errors.append(f"{path}: Infinity not allowed")


def _type_name(t: type | tuple[type, ...]) -> str:
    if isinstance(t, tuple):
        return " | ".join(x.__name__ for x in t)
    return t.__name__


# ═══════════════════════════════════════════════════════════════
# File-level helpers
# ═══════════════════════════════════════════════════════════════

def validate_mapping_file(mapping_path: str | Path,
                          blueprint_path: str | Path | None = None) -> tuple[bool, list[str]]:
    """Validate a MappedBlueprint JSON file, optionally against a blueprint."""
    mp = Path(mapping_path)
    if not mp.exists():
        return False, [f"File not found: {mp}"]
    try:
        data = json.loads(mp.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return False, [f"Invalid JSON: {e}"]

    bp = None
    if blueprint_path:
        bp_path = Path(blueprint_path)
        if bp_path.exists():
            bp = json.loads(bp_path.read_text(encoding="utf-8"))

    return validate_mapping(data, bp)
