"""
Phase 2.8A: Agent-to-Blueprint Bridge — input validation.
"""
from __future__ import annotations

from typing import Any

from .models import AgentProductionRequest, BridgeValidationError

# Scene shot_type values accepted from Agent Script generation
VALID_AGENT_SHOT_TYPES = {"wide", "medium", "close_up", "detail"}

# Declared domains (must match Blueprint job_models.DECLARED_DOMAINS)
DECLARED_DOMAINS = {"travel_scenery", "short_drama", "fitness", "product_showcase"}

# Duration tolerance for sum(scene durations) vs script.duration
DURATION_TOLERANCE_SEC = 0.05


def validate_request(request: AgentProductionRequest) -> tuple[bool, list[str]]:
    """Validate an AgentProductionRequest before compilation.

    Returns (valid, errors).  Does not raise — errors are collected.
    """
    errors: list[str] = []
    script = request.script or {}

    # ── Script must exist ──
    if not script:
        errors.append("script: is empty or null")
        return False, errors

    # ── Title must be present ──
    title = (script.get("title") or "").strip()
    if not title:
        errors.append("script.title: is empty")

    # ── Scenes must exist ──
    scenes: list[dict] = script.get("scenes", [])
    if not scenes:
        errors.append("script.scenes: is empty")
        return False, errors

    # ── Duration must be positive ──
    total_duration = float(script.get("duration", 0))
    if total_duration <= 0:
        errors.append(f"script.duration: must be > 0, got {total_duration}")

    # ── Per-scene validation ──
    seen_ids: set[int] = set()
    cumulative = 0.0
    for i, s in enumerate(scenes):
        sid = s.get("scene_id")
        if sid is None:
            errors.append(f"scenes[{i}].scene_id: missing")
        else:
            try:
                sid_int = int(sid)
                if sid_int in seen_ids:
                    errors.append(f"scenes[{i}].scene_id={sid_int}: duplicate")
                seen_ids.add(sid_int)
                if i > 0 and sid_int <= max(seen_ids - {sid_int}, default=0):
                    # Accept but warn — non-monotonic IDs may be intentional
                    pass
            except (ValueError, TypeError):
                errors.append(f"scenes[{i}].scene_id={sid}: not a valid integer")

        dur = float(s.get("duration_sec", 0))
        if dur <= 0:
            errors.append(f"scenes[{i}].duration_sec: must be > 0, got {dur}")
        cumulative += dur

        shot_type = str(s.get("shot_type", "")).strip()
        if shot_type and shot_type not in VALID_AGENT_SHOT_TYPES:
            errors.append(
                f"scenes[{i}].shot_type='{shot_type}': not in "
                f"{sorted(VALID_AGENT_SHOT_TYPES)}"
            )

    # ── Duration sum match ──
    if total_duration > 0 and abs(cumulative - total_duration) > DURATION_TOLERANCE_SEC:
        errors.append(
            f"script.duration={total_duration} does not match "
            f"sum(scene.duration_sec)={cumulative:.3f} "
            f"(delta={abs(cumulative - total_duration):.3f}s, tolerance={DURATION_TOLERANCE_SEC}s)"
        )

    # ── content_domain ──
    if not request.content_domain:
        errors.append("content_domain: is empty")
    elif request.content_domain not in DECLARED_DOMAINS:
        errors.append(
            f"content_domain='{request.content_domain}': not in {sorted(DECLARED_DOMAINS)}"
        )

    return len(errors) == 0, errors


def validate_compilation(result) -> tuple[bool, list[str]]:
    """Validate a CompilationResult against Blueprint expectations."""
    from .models import CompilationResult
    errors: list[str] = []

    if not result.compilation_id:
        errors.append("compilation_id: missing")
    if not result.blueprint_storyboard_path:
        errors.append("blueprint_storyboard_path: missing — Stage 3 did not produce output")
    if not result.valid:
        errors.append("compilation marked invalid")
    if result.errors:
        errors.extend(f"compilation error: {e}" for e in result.errors)

    return len(errors) == 0, errors


def raise_on_invalid(request: AgentProductionRequest) -> None:
    """Validate and raise BridgeValidationError on failure."""
    valid, errors = validate_request(request)
    if not valid:
        raise BridgeValidationError(
            "AgentProductionRequest validation failed:\n" + "\n".join(f"  - {e}" for e in errors)
        )
