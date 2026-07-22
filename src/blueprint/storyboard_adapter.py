"""
Phase 2.4.2: Mapped Blueprint → Blueprint-aware Storyboard Adapter.

Converts a MappedBlueprint JSON into a Storyboard JSON compatible with
the existing Phase 2.3 pipeline (inspect, lint, edit).

Deterministic only — no LLM, no asset search, no video generation.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from loguru import logger


# ═══════════════════════════════════════════════════════════════
# Constants
# ═══════════════════════════════════════════════════════════════

ADAPTER_VERSION = "2.4.2.0"

# Domain mapping: reference domain → production asset_domain
# Only domains with full production support (CLI enum, pipeline domain_path,
# asset directory, CLIP index) are mapped.
DOMAIN_MAP: dict[str, str] = {
    "travel_scenery": "scenery",
    "short_drama": "short_drama",
    "fitness": "fitness",
}

# Supported shot_type enums (from existing storyboard/storyboard.py)
VALID_SHOT_TYPES = {"medium", "wide", "close_up", "detail", "product_show", "text_overlay"}

# Supported camera_motion enums
VALID_CAMERA_MOTIONS = {"static", "pan", "zoom", "tracking", "handheld", "push", "pull"}

# Supported transition enums
VALID_TRANSITIONS = {"cut", "fade", "flash", "slide", "dissolve", "none", "zoom_blur"}

# visual_function → required_tags mapping
VISUAL_FUNC_TAG_MAP: dict[str, list[str]] = {
    "product_display": ["product", "close_up"],
    "detail_emphasis": ["close_up", "detail"],
    "scene_establishing": ["wide", "environment"],
    "general_coverage": ["broll"],
    "narration_overlay": ["broll"],
}

# shot_type → supplementary tags
SHOT_TYPE_TAG_MAP: dict[str, list[str]] = {
    "close_up": ["close_up"],
    "medium": ["medium"],
    "wide": ["wide", "environment"],
    "detail": ["detail", "close_up"],
    "product_show": ["product"],
}

# Standard forbidden tags (safety rules from production modes)
DEFAULT_FORBIDDEN_TAGS = ["fitness", "gym", "workout", "train", "training",
                          "muscle", "test", "low_quality", "wrong_domain"]


# ═══════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════

def _generate_visual_query(narration: str, visual_function: str,
                           shot_type: str, emotion: str,
                           domain: str) -> str:
    """Deterministic visual_query from mapped slot fields. No LLM."""
    # Extract keywords from narration (first 2-3 content words)
    kw_parts = []
    if narration:
        # Remove punctuation, split into words
        cleaned = re.sub(r"[，。！？、；：\s]", "", narration)
        # Take up to 3 representative chars as keywords
        if len(cleaned) >= 2:
            kw_parts.append(cleaned[:2])
        if len(cleaned) >= 4:
            kw_parts.append(cleaned[2:4])
        if len(cleaned) >= 6:
            kw_parts.append(cleaned[4:6])

    # Build template
    parts = []
    if kw_parts:
        parts.append("".join(kw_parts[:2]))  # keywords
    if visual_function and visual_function != "unknown":
        vf_short = visual_function.replace("_", " ")
        parts.append(vf_short)
    if shot_type and shot_type != "unknown":
        parts.append(shot_type)
    if emotion and emotion != "unknown":
        parts.append(emotion)
    if domain and domain != "product_showcase":
        parts.append(domain)

    if not parts:
        return "generic scenery broll"

    return ", ".join(parts)


def _generate_required_tags(visual_function: str, shot_type: str) -> list[str]:
    """Deterministic required_tags from visual_function + shot_type."""
    tags = []
    if visual_function in VISUAL_FUNC_TAG_MAP:
        tags.extend(VISUAL_FUNC_TAG_MAP[visual_function])
    if shot_type in SHOT_TYPE_TAG_MAP:
        for t in SHOT_TYPE_TAG_MAP[shot_type]:
            if t not in tags:
                tags.append(t)
    if not tags:
        tags = ["broll"]
    return tags[:4]  # max 4 tags


def _map_shot_type(raw: str) -> str:
    """Map blueprint shot_type to supported enum."""
    if raw in VALID_SHOT_TYPES:
        return raw
    # Fallback mappings
    fallback = {"establishing": "wide", "tracking": "medium"}
    return fallback.get(raw, "medium")


def _map_camera_motion(raw: str) -> str:
    """Map blueprint camera_motion to supported enum."""
    if raw in VALID_CAMERA_MOTIONS:
        return raw
    fallback = {"push": "zoom", "pull": "zoom", "pan": "pan"}
    return fallback.get(raw, "static")


def _map_transition(raw: str) -> str:
    """Map blueprint transition to supported enum."""
    if raw in VALID_TRANSITIONS:
        return raw
    return "cut"


def _derive_motion_effect(shot_type: str, camera_motion: str, duration: float) -> str:
    """Deterministic motion_effect from shot attributes."""
    if duration < 1.0:
        return "none"  # too short for motion
    if shot_type == "close_up":
        return "slow_zoom_in"
    if camera_motion == "static":
        if duration > 3.0:
            return "slow_zoom_in"
    if camera_motion in ("pan", "tracking"):
        return "slight_pan_left"
    return "none"


def _derive_beat_type(narrative_role: str, unit_roles: list[str]) -> str:
    """Derive beat_type from narrative role or unit semantic roles."""
    if narrative_role and narrative_role != "unknown":
        return narrative_role
    if unit_roles:
        for r in unit_roles:
            if r and r != "unknown":
                return r
    return ""


# ═══════════════════════════════════════════════════════════════
# Main adapter
# ═══════════════════════════════════════════════════════════════

def adapt_to_storyboard(
    mapping_path: str | Path,
    blueprint_path: str | Path,
) -> dict[str, Any]:
    """Convert a MappedBlueprint JSON into a Phase 2.3-compatible Storyboard dict.

    Args:
        mapping_path: Path to MappedBlueprint JSON (2.4.1).
        blueprint_path: Path to Reference Blueprint JSON (2.4.0).

    Returns:
        Storyboard dict ready to save as JSON.

    Raises:
        RuntimeError: If unmapped_units is non-empty (BLOCKED).
        FileNotFoundError: If mapping or blueprint file not found.
    """
    mapping_path = Path(mapping_path)
    blueprint_path = Path(blueprint_path)

    mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
    bp = json.loads(blueprint_path.read_text(encoding="utf-8"))

    warnings: list[str] = []

    # ── Gate: unmapped units must be empty ──
    unmapped = mapping.get("unmapped_units", [])
    if unmapped:
        unmapped_chars = sum(len(u.get("text", "")) for u in unmapped)
        raise RuntimeError(
            f"BLOCKED: {len(unmapped)} unmapped units ({unmapped_chars} chars) — "
            f"script exceeds blueprint capacity. Cannot generate storyboard."
        )

    # ── Source data ──
    mapped_slots: list[dict] = mapping.get("mapped_slots", [])
    units: list[dict] = mapping.get("script_units", [])
    bp_domain = bp.get("global_structure", {}).get("content_domain", "unknown")
    bp_duration = bp.get("source", {}).get("duration_sec", 0)
    mapping_id = mapping.get("mapping_id", "")
    bp_id = mapping.get("source_blueprint_id", "")
    policy = mapping.get("mapping_policy", {})

    # ── Domain mapping ──
    asset_domain = DOMAIN_MAP.get(bp_domain, "")
    if bp_domain not in DOMAIN_MAP:
        raise RuntimeError(
            f"BLOCKED: unknown reference domain '{bp_domain}' — "
            f"cannot map to supported asset_domain. "
            f"Supported reference domains: {list(DOMAIN_MAP.keys())}"
        )
    if not asset_domain:
        raise RuntimeError(
            f"BLOCKED: domain '{bp_domain}' maps to empty asset_domain — "
            f"empty string is not a valid asset domain"
        )

    # ── Build unit role lookup ──
    unit_role_map: dict[str, str] = {}
    for u in units:
        unit_role_map[u.get("unit_id", "")] = u.get("semantic_role", "unknown")

    # ── Build shots ──
    shots: list[dict] = []
    total_dur = 0.0
    for i, slot in enumerate(mapped_slots):
        sid = slot.get("slot_id", f"slot_{i+1:03d}")
        start = slot.get("start_sec", 0)
        end = slot.get("end_sec", 0)
        dur = slot.get("duration_sec", 0)
        narration = slot.get("narration_text", "")
        subtitle = slot.get("subtitle_text", narration)
        visual_func = slot.get("visual_function", "")
        raw_shot_type = slot.get("shot_type", "medium")
        raw_camera = slot.get("camera_motion", "static")
        raw_trans_in = slot.get("transition_in", "cut")
        raw_trans_out = slot.get("transition_out", "cut")
        emotion = slot.get("emotion_target", "unknown")
        narrative_role = slot.get("narrative_role", "unknown")
        unit_ids = slot.get("source_unit_ids", [])

        # Normalize enums
        shot_type = _map_shot_type(raw_shot_type)
        camera_motion = _map_camera_motion(raw_camera)
        trans_in = _map_transition(raw_trans_in)
        trans_out = _map_transition(raw_trans_out)

        # Derive fields
        unit_roles = [unit_role_map.get(uid, "unknown") for uid in unit_ids]
        beat_type = _derive_beat_type(narrative_role, unit_roles)
        visual_query = _generate_visual_query(narration, visual_func, shot_type, emotion, bp_domain)
        req_tags = _generate_required_tags(visual_func, shot_type)
        motion = _derive_motion_effect(shot_type, camera_motion, dur)
        is_silent = (narration == "")

        shot = {
            "shot_id": i + 1,
            "start_sec": round(start, 2),
            "end_sec": round(end, 2),
            "duration_sec": dur,
            "narration_text": narration,
            "subtitle_text": subtitle,
            "display_subtitle": subtitle,
            "shot_type": shot_type,
            "camera_motion": camera_motion,
            "transition_in": trans_in,
            "transition_out": trans_out,
            "transition_duration": 0.25,
            "motion_effect": motion,
            "visual_function": visual_func,
            "audio_function": slot.get("audio_function", ""),
            "emotion_target": emotion,
            "beat_type": beat_type,
            "visual_query": visual_query,
            "required_tags": req_tags,
            "forbidden_tags": DEFAULT_FORBIDDEN_TAGS.copy(),
            "allow_hard_subtitle": False,
            "scene_description": narration[:30] if narration else "",
            "overlay_text": "",
            "subtitle_style": "bold_bottom",
            "keywords_for_asset_search": list(set(req_tags))[:4],
            # Asset fields — all null for blueprint-aware
            "asset_path": "",
            "asset_fallback": "",
            "asset_start_sec": 0.0,
            "asset_end_sec": 0.0,
            "asset_media_type": "",
            "asset_score": 0.0,
            "asset_reason": "",
            "asset_category": "",
            "asset_muted": True,
            "clip_id": "",
            "retrieval_backend": "",
            "visual_tags": [],
            # Blueprint metadata
            "is_silent_slot": is_silent,
            "mapping_source_slot_id": sid,
            "mapping_source_unit_ids": unit_ids,
            "source_evidence": slot.get("source_evidence", []),
            "confidence": slot.get("confidence", 0.0),
        }
        shots.append(shot)
        total_dur += dur

    # ── Compute adapter_id ──
    canonical = json.dumps({
        "adapter_version": ADAPTER_VERSION,
        "mapping_id": mapping_id,
    }, sort_keys=True, separators=(",", ":"))
    adapter_id = "sb_" + hashlib.sha1(canonical.encode()).hexdigest()[:12]

    # ── Top-level storyboard ──
    storyboard = {
        "title": mapping.get("source_script", {}).get("title", "Blueprint Storyboard"),
        "shot_count": len(shots),
        "duration_total_sec": round(total_dur, 2),
        "global_style": "blueprint_aware",
        "global_bgm": "",
        "asset_domain": asset_domain,
        # Blueprint metadata
        "source_blueprint_id": bp_id,
        "mapping_id": mapping_id,
        "adapter_id": adapter_id,
        "adapter_version": ADAPTER_VERSION,
        "blueprint_schema_version": bp.get("schema_version", ""),
        "mapping_schema_version": mapping.get("schema_version", ""),
        "blueprint_aware": True,
        "source_report_path": bp.get("source", {}).get("report_path", None),
        "source_video": bp.get("source", {}).get("source_video", None),
        "mapping_policy": policy,
        "generation_warnings": warnings,
        "storyboard": shots,
    }

    silence_count = sum(1 for s in shots if s["is_silent_slot"])
    logger.info(
        f"Storyboard adapted: {adapter_id} "
        f"(shots={len(shots)}, silent={silence_count}, "
        f"domain={asset_domain or 'generic'}, warnings={len(warnings)})"
    )

    return storyboard


def save_storyboard(storyboard: dict, output_path: str | Path) -> str:
    """Save storyboard dict to JSON file. Returns the path."""
    p = Path(output_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps(storyboard, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return str(p)
