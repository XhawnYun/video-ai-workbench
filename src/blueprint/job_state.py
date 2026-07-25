"""
Phase 2.4.4B: Job Runtime State.

Separate from the immutable Job Plan. Written to <job_root>/job_state.json.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import uuid
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STATE_SCHEMA = "2.4.4b"

RUNTIME_STATUSES = {"pending", "running", "paused", "failed", "succeeded", "blocked"}
STAGE_RUNTIME_STATUSES = {"pending", "running", "succeeded", "failed", "blocked", "skipped"}


def create_runtime_id() -> str:
    return "rt_" + uuid.uuid4().hex[:12]


def compute_plan_digest(job_plan: dict[str, Any]) -> str:
    """SHA-256 digest of the full canonical Job Plan JSON.

    Covers all stages, command_argv, depends_on, inputs, outputs.
    Does NOT include job_id or created_at (execution-instance fields).
    """
    canonical = {
        "schema_version": job_plan.get("schema_version"),
        "mode": job_plan.get("mode"),
        "content_domain": job_plan.get("content_domain"),
        "asset_domain": job_plan.get("asset_domain"),
        "quality_profile": job_plan.get("quality_profile"),
        "strict_binding": job_plan.get("strict_binding"),
        "inputs": job_plan.get("inputs"),
        "stages": [
            {
                "stage_type": s["stage_type"],
                "command_argv": s.get("command_argv", []),
                "depends_on": s.get("depends_on", []),
                "inputs": s.get("inputs", {}),
                "outputs": s.get("outputs", {}),
            }
            for s in job_plan.get("stages", [])
        ],
    }
    payload = json.dumps(canonical, sort_keys=True, ensure_ascii=False)
    return "sha256_" + hashlib.sha256(payload.encode()).hexdigest()[:16]


def compute_file_sha256(path: str | Path) -> str | None:
    """Compute SHA-256 of a file. Returns 'sha256_<64hex>' or None on failure."""
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return "sha256_" + h.hexdigest()
    except (OSError, IOError):
        return None


def compute_input_integrity(
    analysis_report: str,
    script_input: str,
    source_video: str = "",
) -> dict[str, Any]:
    """Compute SHA-256 hashes for all input files."""
    result: dict[str, Any] = {
        "analysis_report": {
            "path": str(Path(analysis_report).resolve()),
            "sha256": compute_file_sha256(analysis_report),
        },
        "script_input": {
            "path": str(Path(script_input).resolve()),
            "sha256": compute_file_sha256(script_input),
        },
        "source_video": None,
    }
    if source_video:
        svp = Path(source_video).resolve()
        result["source_video"] = {
            "path": str(svp),
            "sha256": compute_file_sha256(str(svp)),
        }
    return result


def build_initial_stage_state(stage: dict[str, Any]) -> dict[str, Any]:
    """Create initial runtime state for one stage from the Job Plan."""
    return {
        "stage_id": stage["stage_id"],
        "stage_type": stage["stage_type"],
        "status": "pending",
        "attempt": 0,
        "started_at": None,
        "finished_at": None,
        "exit_code": None,
        "command_argv": list(stage.get("command_argv", [])),
        "stdout_log": None,
        "stderr_log": None,
        "input_paths": list(stage.get("input_ids", [])),
        "output_paths": [str(v) for v in stage.get("outputs", {}).values()],
        "output_exists": None,
        "output_validation": None,
        "error": None,
        "duration_sec": None,
    }


def build_runtime_state(
    job_plan: dict[str, Any],
    plan_path: str,
    runtime_id: str | None = None,
) -> dict[str, Any]:
    """Create initial runtime state from a Job Plan."""
    now = datetime.now(timezone.utc).isoformat()
    rid = runtime_id or create_runtime_id()
    plan_inputs = job_plan.get("inputs", {})
    return {
        "schema_version": STATE_SCHEMA,
        "runtime_id": rid,
        "job_id": job_plan["job_id"],
        "job_fingerprint": job_plan["job_fingerprint"],
        "plan_digest": compute_plan_digest(job_plan),
        "plan_path": str(Path(plan_path).resolve()),
        "input_integrity": compute_input_integrity(
            analysis_report=plan_inputs.get("analysis_report", ""),
            script_input=plan_inputs.get("script_input", ""),
            source_video=plan_inputs.get("source_video") or "",
        ),
        "created_at": now,
        "updated_at": now,
        "status": "pending",
        "current_stage": None,
        "stages": [build_initial_stage_state(s) for s in job_plan["stages"]],
        "attempt_count": 1,
        "last_error": None,
        "execution_environment": {
            "python_executable": sys.executable,
            "platform": platform.platform(),
            "hostname": platform.node(),
        },
        "provenance": {
            "generator": "job_state_builder",
            "schema_version": STATE_SCHEMA,
        },
    }


def write_state_atomic(state: dict[str, Any], state_path: Path) -> None:
    """Write state atomically: partial → fsync → rename."""
    partial = state_path.with_suffix(".partial.json")
    data = json.dumps(state, ensure_ascii=False, indent=2, default=str)
    with open(partial, "w", encoding="utf-8") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if state_path.exists():
        state_path.unlink()
    shutil.move(str(partial), str(state_path))


def read_state(state_path: Path) -> dict[str, Any] | None:
    """Read runtime state, returning None if the file is missing or broken."""
    if not state_path.exists():
        return None
    try:
        return json.loads(state_path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
    except (json.JSONDecodeError, OSError):
        return None
