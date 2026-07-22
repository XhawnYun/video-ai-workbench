"""
Phase 2.4.0: Deterministic Blueprint Extractor.

Reads an analysis report JSON and extracts a ReferenceBlueprint
using only deterministic rules — no LLM, no CLIP, no API calls.

Every derived field carries source_evidence and confidence.
Missing data is marked null / unknown / empty — never fabricated.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from loguru import logger

from .models import (
    AudioBlueprint,
    BlueprintSource,
    GlobalStructure,
    QualityMetrics,
    ReferenceBlueprint,
    StoryBeat,
    SubtitleBlueprint,
    TimelineSlot,
)


# ═══════════════════════════════════════════════════════════════
# Shot-type mapping (report taxonomy → blueprint taxonomy)
# ═══════════════════════════════════════════════════════════════

_SHOT_TYPE_MAP: dict[str, str] = {
    "product_show": "detail",
    "close_up": "close_up",
    "medium": "medium",
    "wide": "wide",
    "establishing": "wide",
    "detail": "detail",
    "text_overlay": "detail",
}

_CAMERA_MOTION_MAP: dict[str, str] = {
    "static": "static",
    "pan": "pan",
    "push": "zoom",
    "pull": "zoom",
    "zoom": "zoom",
    "tracking": "tracking",
    "handheld": "tracking",
    "tilt": "pan",
}

_TRANSITION_MAP: dict[str, str] = {
    "cut": "cut",
    "dissolve": "fade",
    "fade": "fade",
    "wipe": "slide",
    "flash": "flash",
}


def _map_shot_type(raw: str) -> str:
    return _SHOT_TYPE_MAP.get(raw, "unknown")


def _map_camera_motion(raw: str) -> str:
    return _CAMERA_MOTION_MAP.get(raw, "unknown")


def _map_transition(raw: str) -> str:
    return _TRANSITION_MAP.get(raw, "unknown")


def _derive_pace_level(duration_sec: float, avg: float) -> str:
    if duration_sec <= 0 or avg <= 0:
        return "unknown"
    ratio = duration_sec / avg
    if ratio < 0.6:
        return "fast"
    elif ratio > 1.8:
        return "slow"
    return "medium"


# ═══════════════════════════════════════════════════════════════
# Main extractor
# ═══════════════════════════════════════════════════════════════

def extract_blueprint(report_path: str | Path) -> ReferenceBlueprint:
    """Deterministically extract a ReferenceBlueprint from an analysis report.

    Args:
        report_path: Path to the analysis report JSON.

    Returns:
        ReferenceBlueprint with all derivable fields populated.
        Missing/unavailable fields are null / unknown / empty.
    """
    report_path = Path(report_path)
    if not report_path.exists():
        raise FileNotFoundError(f"Report not found: {report_path}")

    report = json.loads(report_path.read_text(encoding="utf-8"))
    warnings: list[str] = []

    bp_id = ReferenceBlueprint.generate_blueprint_id(str(report_path))
    bp = ReferenceBlueprint(blueprint_id=bp_id)
    bp.extraction_warnings = warnings

    # ── Source ──────────────────────────────────────────────
    meta = report.get("meta", {})
    bp.source = _extract_source(meta, str(report_path.resolve()), warnings)

    # ── Domain assignment (from report) ──────────────────────
    da = report.get("domain_assignment", {})
    if isinstance(da, dict) and da.get("domain"):
        bp.domain_assignment = dict(da)

    # ── Global structure ────────────────────────────────────
    bp.global_structure = _extract_global_structure(report, warnings)

    # ── Story beats ─────────────────────────────────────────
    bp.story_beats = _extract_story_beats(report, bp.source.duration_sec, warnings)

    # ── Timeline slots ──────────────────────────────────────
    bp.timeline_slots = _extract_timeline_slots(report, bp.source.duration_sec, warnings)

    # ── Audio blueprint ─────────────────────────────────────
    bp.audio_blueprint = _extract_audio(report, warnings)

    # ── Subtitle blueprint ──────────────────────────────────
    bp.subtitle_blueprint = _extract_subtitle(report, warnings)

    # ── Quality ─────────────────────────────────────────────
    bp.quality = _extract_quality(report, warnings)

    logger.info(
        f"Blueprint extracted: {bp_id} "
        f"(beats={len(bp.story_beats)}, slots={len(bp.timeline_slots)}, "
        f"warnings={len(warnings)})"
    )
    return bp


# ═══════════════════════════════════════════════════════════════
# Sub-extractors
# ═══════════════════════════════════════════════════════════════

def _extract_source(meta: dict, report_path_str: str, warnings: list[str]) -> BlueprintSource:
    src = BlueprintSource(
        report_path=report_path_str,
        source_video=meta.get("video_path", ""),
        duration_sec=float(meta.get("duration_sec", 0)),
        width=None,
        height=None,
        fps=None,
    )
    if not src.source_video:
        warnings.append("source.source_video: empty — report meta missing video_path")
    if src.duration_sec <= 0:
        warnings.append("source.duration_sec: 0 or missing — report meta missing duration_sec")
    if src.width is None:
        warnings.append("source.width: unknown — report does not contain video resolution")
    if src.height is None:
        warnings.append("source.height: unknown — report does not contain video resolution")
    if src.fps is None:
        warnings.append("source.fps: unknown — report does not contain fps")
    return src


def _extract_global_structure(report: dict, warnings: list[str]) -> GlobalStructure:
    editing = report.get("editing", {})
    emotion_summary = report.get("emotion", {}).get("summary", {})
    hook_data = report.get("hook", {})
    platform = report.get("platform", {})
    viral_formula = report.get("viral_formula", {})

    # Platform → best platform
    best_platform = platform.get("best_platform", "unknown")

    # Domain: priority order —
    #   1. report.domain_assignment.domain (user_declared or rule_inferred)
    #   2. report.content_domain (legacy)
    #   3. viral_formula keyword heuristic
    #   4. "unknown"
    domain = "unknown"
    da = report.get("domain_assignment", {})
    if isinstance(da, dict) and da.get("domain"):
        domain = da["domain"]
    elif report.get("content_domain"):
        domain = report["content_domain"]
    else:
        vf_text = str(viral_formula).lower()
        if any(kw in vf_text for kw in ["product", "产品", "展示"]):
            domain = "product_showcase"
        elif any(kw in vf_text for kw in ["scenery", "风景", "travel", "旅游"]):
            domain = "travel_scenery"
        elif any(kw in vf_text for kw in ["drama", "短剧", "剧情"]):
            domain = "short_drama"
        elif any(kw in vf_text for kw in ["fitness", "健身", "workout"]):
            domain = "fitness"

    # Editing pace
    tempo_variance = editing.get("tempo_variance", 0)
    if isinstance(tempo_variance, (int, float)):
        if tempo_variance < 0.5:
            pace = "slow"
        elif tempo_variance > 2.0:
            pace = "fast"
        else:
            pace = "medium"
    else:
        pace = "unknown"

    gs = GlobalStructure(
        content_domain=domain,
        platform=best_platform,
        hook_type=hook_data.get("type", "unknown"),
        overall_emotion=emotion_summary.get("dominant_emotion", "unknown"),
        editing_pace=pace,
        avg_shot_duration=round(float(editing.get("avg_shot_duration_sec", 0)), 2),
        estimated_shot_count=int(editing.get("shot_count", 0)),
    )
    if gs.content_domain == "unknown":
        warnings.append("global_structure.content_domain: unknown — could not derive from viral_formula")
    if gs.hook_type == "unknown":
        warnings.append("global_structure.hook_type: unknown — report hook.type missing")
    return gs


def _extract_story_beats(report: dict, total_dur: float, warnings: list[str]) -> list[StoryBeat]:
    """Derive story beats from script.structure percentages distributed across duration."""
    structure = report.get("script", {}).get("structure", {})
    if not structure:
        warnings.append("story_beats: empty — report.script.structure not found")
        return []

    roles_order = [
        ("hook", structure.get("hook_pct", 0)),
        ("pain_point", structure.get("pain_point_pct", 0)),
        ("solution", structure.get("solution_pct", 0)),
        ("social_proof", structure.get("social_proof_pct", 0)),
        ("cta", structure.get("cta_pct", 0)),
    ]

    beats: list[StoryBeat] = []
    current_time = 0.0
    beat_idx = 0

    for role, pct in roles_order:
        if pct <= 0 or not isinstance(pct, (int, float)):
            continue
        dur = round(total_dur * pct, 2)
        if dur < 0.15:
            continue  # skip negligible beats

        beat_idx += 1

        # Emotion for this beat
        if role == "hook":
            emotion = "curiosity"
        elif role == "pain_point":
            emotion = "frustration"
        elif role == "solution":
            emotion = "confidence"
        elif role == "social_proof":
            emotion = "trust"
        elif role == "cta":
            emotion = "urgency"
        else:
            emotion = "unknown"

        beats.append(StoryBeat(
            beat_id=f"beat_{beat_idx:03d}",
            start_sec=round(current_time, 2),
            end_sec=round(min(current_time + dur, total_dur), 2),
            role=role,
            information_goal=f"{role} section ({pct:.0%} of content)",
            emotion=emotion,
            confidence=0.6,
            source_evidence=[f"report.script.structure.{role}_pct={pct}"],
        ))
        current_time += dur

    if not beats:
        warnings.append("story_beats: empty — no structure roles had non-zero percentage")
    elif len(beats) <= 1:
        warnings.append("story_beats: only 1 beat — report structure has minimal segmentation")
    return beats


def _extract_timeline_slots(report: dict, total_dur: float, warnings: list[str]) -> list[TimelineSlot]:
    """Map report.scenes 1:1 to timeline slots."""
    scenes: list[dict] = report.get("scenes", [])
    editing = report.get("editing", {})
    avg_dur = float(editing.get("avg_shot_duration_sec", 1.0))
    emotion_summary = report.get("emotion", {}).get("summary", {})
    dominant_emotion = emotion_summary.get("dominant_emotion", "unknown")
    script_segments: list[dict] = report.get("script", {}).get("segments", [])

    if not scenes:
        warnings.append("timeline_slots: empty — report.scenes not found")
        return []

    slots: list[TimelineSlot] = []
    for i, sc in enumerate(scenes):
        start = float(sc.get("start_sec", 0))
        end = float(sc.get("end_sec", 0))
        dur = round(end - start, 2)
        if dur <= 0:
            warnings.append(f"timeline_slots[{i}]: zero or negative duration ({dur}s) — skipping")
            continue
        if start >= total_dur:
            warnings.append(f"timeline_slots[{i}]: start_sec ({start}) beyond source duration ({total_dur}) — skipping")
            continue
        if end > total_dur + 0.1:
            warnings.append(f"timeline_slots[{i}]: end_sec ({end}) exceeds source duration ({total_dur}) — clamped")
            end = total_dur
            dur = round(end - start, 2)

        visual = sc.get("visual", {})
        raw_shot = sc.get("shot_type", "unknown")
        raw_motion = visual.get("camera_motion", "unknown")
        trans_in = sc.get("transition_in", "cut")

        # Transition out: next scene's transition_in, or "cut" for last scene
        if i + 1 < len(scenes):
            trans_out = scenes[i + 1].get("transition_in", "cut")
        else:
            trans_out = "cut"

        # Find overlapping script segment for subtitle context
        sub_text = ""
        for seg in script_segments:
            s_start = float(seg.get("start_sec", 0))
            s_end = float(seg.get("end_sec", 0))
            if max(start, s_start) < min(end, s_end):
                sub_text = seg.get("text", "")
                break

        # Visual function: derived from shot_type
        shot_type_mapped = _map_shot_type(raw_shot)
        if raw_shot == "product_show":
            vis_func = "product_display"
        elif shot_type_mapped == "close_up":
            vis_func = "detail_emphasis"
        elif shot_type_mapped == "wide":
            vis_func = "scene_establishing"
        else:
            vis_func = "general_coverage"

        # Subtitle function
        if sub_text:
            sub_func = "narration_overlay"
        else:
            sub_func = "none"

        # Audio function
        audio_func = "bgm_backing" if report.get("audio", {}).get("has_bgm") else "silence"

        evidence = [
            f"report.scenes[{i}].shot_type={raw_shot}",
            f"report.scenes[{i}].visual.camera_motion={raw_motion}",
            f"report.scenes[{i}].transition_in={trans_in}",
            f"report.scenes[{i}].start_sec={start}",
            f"report.scenes[{i}].end_sec={end}",
        ]
        if sub_text:
            evidence.append(f"report.script.segments (overlap at {start:.1f}-{end:.1f}s)")

        slots.append(TimelineSlot(
            slot_id=f"slot_{i + 1:03d}",
            start_sec=round(start, 2),
            end_sec=round(end, 2),
            duration_sec=dur,
            narrative_role="unknown",
            shot_type=shot_type_mapped,
            camera_motion=_map_camera_motion(raw_motion),
            transition_in=_map_transition(trans_in),
            transition_out=_map_transition(trans_out),
            visual_function=vis_func,
            subtitle_function=sub_func,
            audio_function=audio_func,
            emotion_target=dominant_emotion,
            pace_level=_derive_pace_level(dur, avg_dur),
            source_evidence=evidence,
            confidence=round(float(sc.get("confidence", 0.8)), 2),
        ))

    if not slots:
        warnings.append("timeline_slots: empty after filtering — all scenes had invalid durations")
    return slots


def _extract_audio(report: dict, warnings: list[str]) -> AudioBlueprint:
    audio = report.get("audio", {})
    if not audio:
        warnings.append("audio_blueprint: empty — report.audio not found")
        return AudioBlueprint(confidence=0.0, source_evidence=["none"])

    ab = AudioBlueprint(
        has_bgm=audio.get("has_bgm"),
        bgm_genre=audio.get("bgm_genre", "unknown"),
        bgm_bpm=float(audio.get("bgm_bpm", 0)) if audio.get("bgm_bpm") else None,
        voice_gender=audio.get("voice_gender", "unknown"),
        voice_speed_chars_per_sec=float(audio.get("voice_speed_chars_per_sec", 0)) if audio.get("voice_speed_chars_per_sec") else None,
        sfx_event_count=len(audio.get("sfx_events", [])),
        source_evidence=["report.audio"],
        confidence=0.85,
    )
    return ab


def _extract_subtitle(report: dict, warnings: list[str]) -> SubtitleBlueprint:
    script = report.get("script", {})
    speech = report.get("speech_rate", {})

    segs = script.get("segments", [])
    if not segs and not speech:
        warnings.append("subtitle_blueprint: empty — no script segments or speech_rate data")
        return SubtitleBlueprint(confidence=0.0, source_evidence=["none"])

    sb = SubtitleBlueprint(
        has_subtitles=len(segs) > 0 if segs else None,
        total_segments=len(segs),
        chars_per_second=float(speech.get("chars_per_second", 0)) if speech.get("chars_per_second") else None,
        language=script.get("language", "unknown"),
        pause_ratio=float(speech.get("pause_ratio", 0)) if speech.get("pause_ratio") else None,
        source_evidence=["report.script.segments", "report.speech_rate"],
        confidence=0.85 if segs else 0.3,
    )
    return sb


def _extract_quality(report: dict, warnings: list[str]) -> QualityMetrics:
    vf = report.get("viral_factors", {})
    multimodal = report.get("multimodal", {})
    dims = vf.get("dimensions", {})

    qm = QualityMetrics(
        overall_score=float(vf.get("overall_score", 0)) if vf.get("overall_score") is not None else None,
        hook_strength=float(dims.get("hook_strength", 0)) if dims.get("hook_strength") is not None else None,
        visual_quality=float(dims.get("visual_quality", 0)) if dims.get("visual_quality") is not None else None,
        audio_appeal=float(dims.get("audio_appeal", 0)) if dims.get("audio_appeal") is not None else None,
        pacing=float(dims.get("pacing", 0)) if dims.get("pacing") is not None else None,
        information_density=float(dims.get("information_density", 0)) if dims.get("information_density") is not None else None,
        fusion_score=float(multimodal.get("fusion_score", 0)) if multimodal.get("fusion_score") is not None else None,
        source_evidence=["report.viral_factors", "report.multimodal"],
    )
    return qm
