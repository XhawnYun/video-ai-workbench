"""
Phase 2.4.4B: Job Runtime State Validator.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .job_state import STATE_SCHEMA, RUNTIME_STATUSES, STAGE_RUNTIME_STATUSES
from .job_models import STAGE_TYPES


def validate_job_state(state: dict[str, Any]) -> tuple[bool, list[str]]:
    """Validate a runtime state dict. Returns (passed, errors)."""
    errors: list[str] = []

    for f in [
        "schema_version", "runtime_id", "job_id", "job_fingerprint",
        "plan_digest", "plan_path", "input_integrity",
        "created_at", "updated_at",
        "status", "current_stage",
        "stages", "attempt_count", "last_error", "execution_environment",
        "provenance",
    ]:
        if f not in state:
            errors.append(f"missing required field: {f}")

    if state.get("schema_version") != STATE_SCHEMA:
        errors.append(f"schema_version: expected '{STATE_SCHEMA}'")

    rid = state.get("runtime_id", "")
    if not isinstance(rid, str) or not rid.startswith("rt_"):
        errors.append(f"runtime_id format invalid: {rid}")

    jfp = state.get("job_fingerprint", "")
    if not isinstance(jfp, str) or not jfp.startswith("jfp_"):
        errors.append(f"job_fingerprint format invalid: {jfp}")

    pdg = state.get("plan_digest", "")
    if not isinstance(pdg, str) or not pdg.startswith("sha256_") or len(pdg) < 10:
        errors.append(f"plan_digest format invalid: {pdg}")

    # ── input_integrity ──
    ii = state.get("input_integrity", {})
    if not isinstance(ii, dict):
        errors.append("input_integrity must be an object")
    else:
        for key in ("analysis_report", "script_input"):
            entry = ii.get(key, {})
            if not isinstance(entry, dict):
                errors.append(f"input_integrity.{key} must be an object")
            else:
                if not entry.get("path"):
                    errors.append(f"input_integrity.{key}.path is empty")
                sha = entry.get("sha256", "")
                if not isinstance(sha, str) or not sha.startswith("sha256_") or len(sha) < 10:
                    errors.append(f"input_integrity.{key}.sha256 format invalid: {sha[:20]}")
        sv = ii.get("source_video")
        if sv is not None:
            if not isinstance(sv, dict):
                errors.append("input_integrity.source_video must be null or an object")
            else:
                if not sv.get("path"):
                    errors.append("input_integrity.source_video.path is empty")
                sha = sv.get("sha256", "")
                if not isinstance(sha, str) or not sha.startswith("sha256_"):
                    errors.append(f"input_integrity.source_video.sha256 format invalid")

    status = state.get("status", "")
    if status not in RUNTIME_STATUSES:
        errors.append(f"status='{status}' not in {RUNTIME_STATUSES}")

    plan_path = state.get("plan_path", "")
    if plan_path and not Path(plan_path).exists():
        errors.append(f"plan_path file not found: {plan_path}")

    stages = state.get("stages", [])
    if not isinstance(stages, list) or len(stages) != 7:
        errors.append(f"stages: expected 7, got {len(stages)}")

    for i, s in enumerate(stages):
        pfx = f"stages[{i}]"
        for f in [
            "stage_id", "stage_type", "status", "attempt",
            "started_at", "finished_at", "exit_code",
            "command_argv", "stdout_log", "stderr_log",
            "input_paths", "output_paths", "output_exists",
            "output_validation", "error", "duration_sec",
        ]:
            if f not in s:
                errors.append(f"{pfx}: missing field '{f}'")

        st = s.get("stage_type", "")
        if st not in STAGE_TYPES:
            errors.append(f"{pfx}: unknown stage_type '{st}'")

        sstat = s.get("status", "")
        if sstat not in STAGE_RUNTIME_STATUSES:
            errors.append(f"{pfx}: invalid status '{sstat}'")

        if sstat == "succeeded":
            if s.get("exit_code") != 0:
                errors.append(f"{pfx}: status=succeeded but exit_code={s.get('exit_code')}")

    # ── Cross-check with system status ──
    stage_statuses = [s["status"] for s in stages]
    if status == "succeeded" and any(ss not in ("succeeded", "pending") for ss in stage_statuses):
        errors.append("runtime status=succeeded but some stages are not succeeded/pending")
    if status == "paused":
        succeeded_before_pause = False
        for i, ss in enumerate(stage_statuses):
            if ss == "succeeded":
                succeeded_before_pause = True
            elif succeeded_before_pause and ss == "pending":
                pass  # OK: pending after succeeded is fine for paused
            elif ss in ("failed", "blocked"):
                pass  # OK: failed stages may exist
    if status == "blocked" and not state.get("last_error"):
        errors.append("status=blocked but last_error is empty")

    return len(errors) == 0, errors


def validate_job_state_file(state_path: str | Path) -> tuple[bool, list[str]]:
    """Validate a job_state.json file."""
    pp = Path(state_path)
    if not pp.exists():
        return False, [f"State file not found: {pp}"]
    try:
        data = json.loads(pp.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return False, [f"JSON parse error: {e}"]
    return validate_job_state(data)
