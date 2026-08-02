"""
Phase 2.8A: Agent-to-Blueprint Bridge — compiler.

Converts AgentProductionRequest → CompilationResult by:
  1. Synthesising a minimal analysis_report.json
  2. Synthesising a deterministic script.txt
  3. Calling existing Blueprint Stage 1: extract_blueprint()
  4. Calling existing Blueprint Stage 2: map_script_to_blueprint()
  5. Calling existing Blueprint Stage 3: adapt_to_storyboard()
"""
from __future__ import annotations

import hashlib
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from loguru import logger

from .models import (
    AgentProductionRequest,
    CompilationArtifact,
    CompilationResult,
)
from .validator import validate_request, raise_on_invalid


# ── Defaults ──────────────────────────────────────────────────────

DEFAULT_SHOT_TYPES = {"wide", "medium", "close_up", "detail"}
DEFAULT_EMOTIONS = {"curiosity", "interest", "surprise", "satisfaction",
                    "neutral", "trust", "confidence", "frustration", "urgency"}


# ═══════════════════════════════════════════════════════════════════
# Synthesis: analysis_report.json
# ═══════════════════════════════════════════════════════════════════

def _synthesize_analysis_report(
    request: AgentProductionRequest,
    compilation_id: str,
    source_trail: dict[str, list[str]],
) -> dict[str, Any]:
    """Build a minimal analysis_report compatible with Blueprint extractor.

    Only generates fields that the extractor actually reads.
    See: src/blueprint/extractor.py _extract_* functions.
    """
    script = request.script or {}
    strategy = request.strategy or {}
    video = request.video_analysis or {}

    scenes: list[dict] = script.get("scenes", [])
    total_dur = float(script.get("duration", 0))
    avg_dur = total_dur / max(len(scenes), 1)

    # ── meta ───────────────────────────────────────────────────
    meta: dict[str, Any] = {
        "video_path": request.source_video or "",
        "duration_sec": total_dur,
    }
    source_trail.setdefault("meta.duration_sec", []).append("script.duration")

    # ── domain_assignment ───────────────────────────────────────
    da = {
        "domain": request.content_domain,
        "source": "agent_bridge_synthesis",
        "evidence": [f"request.content_domain={request.content_domain}"],
        "confidence": 1.0,
    }
    source_trail.setdefault("domain_assignment.domain", []).append("request.content_domain")

    # ── platform ────────────────────────────────────────────────
    platform_name = request.platform or "douyin"
    source_trail.setdefault("platform.best_platform", []).append(
        f"request.platform={request.platform}" if request.platform else "default:douyin"
    )

    # ── hook ────────────────────────────────────────────────────
    hooks = strategy.get("recommended_hooks", [])
    hook_type = hooks[0] if hooks else _derive_hook_type(script)
    if hook_type.endswith("型"):
        hook_type = hook_type[:-1]  # strip trailing "型" for extractor compat
    source_trail.setdefault("hook.type", []).append(
        f"strategy.recommended_hooks[0]={hook_type}" if hooks
        else f"script.hook={script.get('hook','')[:30]}"
    )

    # ── emotion.summary ─────────────────────────────────────────
    emotion_curve = script.get("emotion_curve", [])
    dominant = emotion_curve[0] if emotion_curve else "curiosity"
    source_trail.setdefault("emotion.summary.dominant_emotion", []).append(
        f"script.emotion_curve[0]={dominant}" if emotion_curve else "default:curiosity"
    )

    # ── editing ─────────────────────────────────────────────────
    editing: dict[str, Any] = {
        "avg_shot_duration_sec": round(avg_dur, 2),
        "shot_count": len(scenes),
        "tempo_variance": _estimate_tempo_variance(scenes, avg_dur),
    }
    source_trail.setdefault("editing.shot_count", []).append("len(script.scenes)")
    source_trail.setdefault("editing.avg_shot_duration_sec", []).append(
        "script.duration / len(scenes)"
    )

    # ── script.structure ────────────────────────────────────────
    struct_hooks = strategy.get("recommended_structure", [])
    structure: dict[str, Any] = {}
    if struct_hooks:
        # Parse "经典三段式: 引入→展开→互动引导" style strings
        structure = _guess_structure_pcts(struct_hooks, total_dur)
    else:
        structure = _default_structure_pcts(len(scenes), total_dur)
    source_trail.setdefault("script.structure", []).append(
        "strategy.recommended_structure" if struct_hooks else "derived_from_scene_count"
    )

    # ── script.segments ─────────────────────────────────────────
    segments = []
    t = 0.0
    for i, s in enumerate(scenes):
        dur = float(s.get("duration_sec", 0))
        nar = str(s.get("narration", ""))
        segments.append({
            "start_sec": round(t, 2),
            "end_sec": round(t + dur, 2),
            "text": nar,
        })
        t += dur
    source_trail.setdefault("script.segments", []).append("script.scenes[*].narration")

    # ── scenes (for timeline_slots) ─────────────────────────────
    extractor_scenes = []
    t2 = 0.0
    for i, s in enumerate(scenes):
        dur = float(s.get("duration_sec", 0))
        st = str(s.get("shot_type", "medium")).strip()
        emotion = str(s.get("emotion", "neutral")).strip()
        extractor_scenes.append({
            "start_sec": round(t2, 2),
            "end_sec": round(t2 + dur, 2),
            "shot_type": st,
            "visual": {"camera_motion": _infer_camera_motion(s)},
            "transition_in": s.get("transition", "cut") if i > 0 else "cut",
            "confidence": 0.8,
        })
        t2 += dur
    source_trail.setdefault("scenes", []).append("script.scenes[*]")

    # ── viral_factors ───────────────────────────────────────────
    vf: dict[str, Any] = {
        "overall_score": script.get("script_score") or None,
        "dimensions": {
            "hook_strength": None,
            "visual_quality": None,
            "audio_appeal": None,
            "pacing": None,
            "information_density": None,
        },
    }
    source_trail.setdefault("viral_factors.overall_score", []).append("script.script_score")

    # ── audio ───────────────────────────────────────────────────
    audio: dict[str, Any] = {"has_bgm": True}
    if video:
        ap = video.get("audio_pattern", {})
        if ap:
            audio["has_bgm"] = ap.get("has_audio", True)
            bpm = ap.get("estimated_bpm")
            if bpm is not None:
                audio["bgm_bpm"] = bpm
    source_trail.setdefault("audio", []).append(
        "video_analysis.audio_pattern" if video else "default"
    )

    # ── Assemble ────────────────────────────────────────────────
    return {
        "meta": meta,
        "domain_assignment": da,
        "content_domain": request.content_domain,
        "platform": {"best_platform": platform_name},
        "hook": {"type": hook_type},
        "emotion": {"summary": {"dominant_emotion": dominant}},
        "editing": editing,
        "script": {
            "structure": structure,
            "segments": segments,
            "language": "zh",
        },
        "scenes": extractor_scenes,
        "viral_factors": vf,
        "audio": audio,
        "compilation_id": compilation_id,
        "synthesized_at": datetime.now(timezone.utc).isoformat(),
    }


def _derive_hook_type(script: dict) -> str:
    hook_text = script.get("hook", "")
    if "？" in hook_text or "为什么" in hook_text:
        return "疑问"
    if "！" in hook_text or "震惊" in hook_text:
        return "情绪"
    return "悬念"


def _infer_camera_motion(scene: dict) -> str:
    vi = str(scene.get("visual_instruction", "")).lower()
    if any(kw in vi for kw in ["推", "push", "zoom in"]):
        return "push"
    if any(kw in vi for kw in ["拉", "pull", "zoom out"]):
        return "pull"
    if any(kw in vi for kw in ["摇", "pan"]):
        return "pan"
    if any(kw in vi for kw in ["跟", "track", "follow"]):
        return "tracking"
    return "static"


def _estimate_tempo_variance(scenes: list[dict], avg: float) -> float:
    if not scenes or avg <= 0:
        return 1.0
    diffs = [abs(float(s.get("duration_sec", 0)) - avg) for s in scenes]
    return round(sum(diffs) / len(diffs) / max(avg, 0.1), 2)


BEAT_ROLES = ["hook", "pain_point", "solution", "social_proof", "cta"]
BEAT_EMOTIONS = ["curiosity", "frustration", "confidence", "trust", "urgency"]
MIN_BEAT_DUR = 0.15  # Must match extractor _extract_story_beats threshold


def _make_structure(n_beats: int, n_scenes: int) -> dict[str, float]:
    """Return per-beat increment dict whose values sum to exactly 1.0.

    Each value is the fraction of total_dur that one beat occupies.
    The extractor's _extract_story_beats computes:
        dur = round(total_dur * role_pct, 2)
        start = previous_end
        end = min(start + dur, total_dur)

    The last beat absorbs any rounding remainder so the sum is exactly 1.0.
    """
    result: dict[str, float] = {}
    weight = 1.0 / max(n_beats, 1)
    for i in range(n_beats):
        role = BEAT_ROLES[i % len(BEAT_ROLES)]
        result[f"{role}_pct"] = round(weight, 4)
    # Absorb rounding remainder into last beat
    last_role = BEAT_ROLES[(n_beats - 1) % len(BEAT_ROLES)]
    running = sum(result.get(f"{BEAT_ROLES[i % len(BEAT_ROLES)]}_pct", 0.0)
                   for i in range(n_beats - 1))
    result[f"{last_role}_pct"] = round(1.0 - running, 4)
    return result


def _choose_beat_count(n_scenes: int, total_dur: float) -> int:
    """Choose number of beats so each beat >= MIN_BEAT_DUR."""
    if total_dur <= 0:
        return 3
    max_beats = max(int(total_dur / MIN_BEAT_DUR), 1)
    # Prefer 5-beat structure if total_dur allows it, else scale down
    for n in [5, 4, 3, 2, 1]:
        if n <= max_beats:
            return n
    return 1


def _default_structure_pcts(n_scenes: int, total: float) -> dict[str, float]:
    """Return structure percentages that sum to 1.0 and respect MIN_BEAT_DUR."""
    n_beats = _choose_beat_count(n_scenes, total)
    return _make_structure(n_beats, n_scenes)


def _guess_structure_pcts(struct_lines: list[str], total: float) -> dict[str, float]:
    """Derive structure percentages from strategy lines, respecting MIN_BEAT_DUR."""
    if not struct_lines:
        return _default_structure_pcts(4, total)
    n_lines = max(len(struct_lines), 3)
    n_beats = _choose_beat_count(n_lines, total)
    return _make_structure(n_beats, max(n_lines, 4))


# ═══════════════════════════════════════════════════════════════════
# Synthesis: script.txt
# ═══════════════════════════════════════════════════════════════════

def _synthesize_script_text(
    request: AgentProductionRequest,
    source_trail: dict[str, list[str]],
) -> str:
    """Build a deterministic script JSON file that parse_script() can read.

    The Blueprint mapper's parse_script() accepts JSON with a
    'storyboard' array where each shot has 'narration_text'.

    Uses JSON format (NOT plain text) so that narration per-scene
    is preserved precisely.
    """
    script = request.script or {}
    scenes: list[dict] = script.get("scenes", [])

    storyboard_shots = []
    for s in scenes:
        nar = str(s.get("narration", ""))
        emotion = str(s.get("emotion", "neutral"))
        storyboard_shots.append({
            "narration_text": nar,
            "subtitle_text": nar[:16] if nar else "",
            "beat_type": emotion,
            "emotion_target": emotion,
            "duration_sec": float(s.get("duration_sec", 0)),
        })

    payload = {
        "title": script.get("title", ""),
        "storyboard": storyboard_shots,
        "generated_by": "agent_blueprint_bridge",
    }

    source_trail.setdefault("script.txt", []).append("script.scenes[*].narration")
    return json.dumps(payload, ensure_ascii=False, indent=2)


# ═══════════════════════════════════════════════════════════════════
# Main compiler
# ═══════════════════════════════════════════════════════════════════

def compile_production_request(
    request: AgentProductionRequest,
    *,
    output_dir: str | Path | None = None,
    dry_run: bool = False,
) -> CompilationResult:
    """Convert an AgentProductionRequest into a CompilationResult.

    Steps:
      1. Validate inputs
      2. Synthesise analysis_report.json
      3. Synthesise script.txt
      4. Stage 1: extract_blueprint()
      5. Stage 2: map_script_to_blueprint()
      6. Stage 3: adapt_to_storyboard()
      7. Assemble CompilationResult

    dry_run=True: execute all validation and synthesis in memory,
    then return result with temporary=True.  No files written.
    """
    raise_on_invalid(request)

    compilation_id = request.compute_compilation_id()
    warnings: list[str] = []
    source_trail: dict[str, list[str]] = {}
    artifacts: list[dict[str, Any]] = []
    errors: list[str] = []

    # ── Apply defaults with warnings ──
    _apply_defaults(request, warnings)

    # ── Step 1: Synthesise analysis report ──
    synthesis = _synthesize_analysis_report(request, compilation_id, source_trail)

    # ── Step 2: Synthesise script text ──
    script_text = _synthesize_script_text(request, source_trail)

    if dry_run:
        return CompilationResult(
            compilation_id=compilation_id,
            request_summary=_request_summary(request),
            artifacts=[],
            warnings=warnings,
            source_trail=source_trail,
            valid=len(errors) == 0,
            errors=errors,
            dry_run=True,
            temporary=True,
        )

    # ── Determine output directory ──
    if output_dir:
        out = Path(output_dir).resolve()
    else:
        from src.db_path import resolve_output_root
        out = resolve_output_root() / "agent_jobs" / compilation_id
    out.mkdir(parents=True, exist_ok=True)

    # ── Write synthesis report ──
    report_path = out / "synthesis_report.json"
    report_path.write_text(json.dumps(synthesis, ensure_ascii=False, indent=2), encoding="utf-8")
    artifacts.append(_make_artifact("synthesis_report.json", report_path, "synthesis",
                                     ["script.scenes[*]", "strategy.*", "request.content_domain"]))

    # ── Write script text ──
    script_path = out / "script.json"
    script_path.write_text(script_text, encoding="utf-8")
    artifacts.append(_make_artifact("script.json", script_path, "synthesis",
                                     ["script.scenes[*].narration"]))

    # ── Write request.json ──
    req_path = out / "request.json"
    req_path.write_text(json.dumps(request.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    artifacts.append(_make_artifact("request.json", req_path, "input", ["request.*"]))

    # ── Stage 1: Blueprint Extract ──
    try:
        from src.blueprint.extractor import extract_blueprint
        bp = extract_blueprint(str(report_path))
        ref_bp_path = out / "reference_blueprint.json"
        bp.save_json(ref_bp_path)
        artifacts.append(_make_artifact("reference_blueprint.json", ref_bp_path,
                                         "stage1_extract", ["synthesis_report.*"]))
    except Exception as e:
        errors.append(f"Stage 1 (extract_blueprint) failed: {type(e).__name__}: {e}")
        return _fail_result(compilation_id, request, artifacts, warnings, source_trail, errors,
                           report_path=str(report_path), script_path_val=str(script_path))

    # ── Stage 2: Script Mapping ──
    mapped_path = out / "mapped_blueprint.json"
    try:
        from src.blueprint.mapper import map_script_to_blueprint
        mbp = map_script_to_blueprint(
            blueprint_path=str(ref_bp_path),
            script_path=str(script_path),
            preserve_unit_boundaries=True,
        )
        mbp.save_json(str(mapped_path))
        artifacts.append(_make_artifact("mapped_blueprint.json", mapped_path,
                                         "stage2_map", ["reference_blueprint", "script.json"]))
    except Exception as e:
        errors.append(f"Stage 2 (map_script_to_blueprint) failed: {type(e).__name__}: {e}")
        return _fail_result(compilation_id, request, artifacts, warnings, source_trail, errors,
                           report_path=str(report_path), script_path_val=str(script_path),
                           ref_bp_path=str(ref_bp_path), mapped_path=None, sb_path=None)

    # ── Stage 3: Storyboard Adapter ──
    sb_path = out / "blueprint_storyboard.json"
    try:
        from src.blueprint.storyboard_adapter import adapt_to_storyboard, save_storyboard
        sb = adapt_to_storyboard(
            mapping_path=str(mapped_path),
            blueprint_path=str(ref_bp_path),
        )
        save_storyboard(sb, str(sb_path))
        artifacts.append(_make_artifact("blueprint_storyboard.json", sb_path,
                                         "stage3_adapter", ["mapped_blueprint", "reference_blueprint"]))
    except Exception as e:
        errors.append(f"Stage 3 (adapt_to_storyboard) failed: {type(e).__name__}: {e}")
        return _fail_result(compilation_id, request, artifacts, warnings, source_trail, errors,
                           report_path=str(report_path), script_path_val=str(script_path),
                           ref_bp_path=str(ref_bp_path), mapped_path=str(mapped_path), sb_path=None)

    # ── Assemble result ──
    result = CompilationResult(
        compilation_id=compilation_id,
        request_summary=_request_summary(request),
        analysis_report_path=str(report_path),
        script_text_path=str(script_path),
        reference_blueprint_path=str(ref_bp_path),
        mapped_blueprint_path=str(mapped_path),
        blueprint_storyboard_path=str(sb_path),
        artifacts=artifacts,
        warnings=warnings,
        source_trail=source_trail,
        valid=True,
        errors=[],
        dry_run=False,
        temporary=False,
    )
    result_path = out / "compilation_result.json"
    result_path.write_text(json.dumps(result.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    logger.info(f"Compilation {compilation_id}: SUCCEEDED ({len(artifacts)} artifacts)")
    return result


def compile_from_files(
    script_path: str | Path,
    *,
    strategy_path: str | Path | None = None,
    video_analysis_path: str | Path | None = None,
    content_domain: str,
    platform: str = "",
    quality_profile: str = "quick_preview",
    source_video: str = "",
    output_dir: str | Path | None = None,
    dry_run: bool = False,
) -> CompilationResult:
    """Convenience entry point: load from JSON files, compile."""
    script = json.loads(Path(script_path).read_text(encoding="utf-8"))
    strategy = None
    if strategy_path:
        strategy = json.loads(Path(strategy_path).read_text(encoding="utf-8"))
    video_analysis = None
    if video_analysis_path:
        video_analysis = json.loads(Path(video_analysis_path).read_text(encoding="utf-8"))

    request = AgentProductionRequest(
        script=script,
        strategy=strategy,
        video_analysis=video_analysis,
        content_domain=content_domain,
        platform=platform,
        quality_profile=quality_profile,
        source_video=source_video,
    )
    return compile_production_request(request, output_dir=output_dir, dry_run=dry_run)


# ═══════════════════════════════════════════════════════════════════
# Helpers
# ═══════════════════════════════════════════════════════════════════

def _apply_defaults(request: AgentProductionRequest, warnings: list[str]) -> None:
    """Fill in safe defaults with warnings for missing optional fields."""
    scenes = request.script.get("scenes", [])
    for i, s in enumerate(scenes):
        if not s.get("emotion"):
            s["emotion"] = "neutral"
        if not s.get("transition"):
            s["transition"] = "cut"
    if not request.platform:
        request.platform = "douyin"
        warnings.append("platform: not provided — defaulting to 'douyin'")
    # Warn about shot_type but don't silently change it
    for i, s in enumerate(scenes):
        st = str(s.get("shot_type", "")).strip()
        if st and st not in {"wide", "medium", "close_up", "detail"}:
            warnings.append(
                f"scenes[{i}].shot_type='{st}': not a standard Agent scene shot_type; "
                f"Blueprint Stage 3 will map it via fallback"
            )


def _request_summary(request: AgentProductionRequest) -> dict[str, Any]:
    return {
        "title": request.script.get("title", ""),
        "scene_count": len(request.script.get("scenes", [])),
        "total_duration": request.script.get("duration", 0),
        "content_domain": request.content_domain,
        "platform": request.platform,
        "has_strategy": request.strategy is not None,
        "has_video_analysis": request.video_analysis is not None,
    }


def _make_artifact(name: str, path: Path, stage: str, source_fields: list[str]) -> dict[str, Any]:
    sha = ""
    try:
        sha = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except Exception:
        pass
    return CompilationArtifact(
        name=name,
        path=str(path.resolve()),
        sha256=sha,
        stage=stage,
        source_fields=list(source_fields),
    ).to_dict()


def _fail_result(
    compilation_id: str,
    request: AgentProductionRequest,
    artifacts: list[dict[str, Any]],
    warnings: list[str],
    source_trail: dict[str, list[str]],
    errors: list[str],
    report_path: str | None = None,
    script_path_val: str | None = None,
    ref_bp_path: str | None = None,
    mapped_path: str | None = None,
    sb_path: str | None = None,
) -> CompilationResult:
    return CompilationResult(
        compilation_id=compilation_id,
        request_summary=_request_summary(request),
        analysis_report_path=report_path,
        script_text_path=script_path_val,
        reference_blueprint_path=ref_bp_path,
        mapped_blueprint_path=mapped_path,
        blueprint_storyboard_path=sb_path,
        artifacts=artifacts,
        warnings=warnings,
        source_trail=source_trail,
        valid=False,
        errors=errors,
    )
