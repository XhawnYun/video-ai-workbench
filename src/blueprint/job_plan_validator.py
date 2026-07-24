"""
Phase 2.4.4A: Job Plan Validator.

Validates a Job Plan JSON for structural and semantic correctness.
Never executes any stage.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .job_models import (
    JOB_SCHEMA, DECLARED_DOMAINS, EXECUTABLE_DOMAIN_MAPPING,
    STAGE_TYPES, STAGE_DEPENDS,
)

VALID_STATUSES = {"ready", "blocked", "skipped"}
VALID_QUALITY = {"quick_preview", "review", "final"}


def validate_job_plan(plan: dict[str, Any]) -> tuple[bool, list[str]]:
    """Validate a Job Plan. Returns (passed, errors)."""
    errors: list[str] = []

    # ── Top-level required ──
    for f in [
        "schema_version", "job_id", "job_fingerprint", "created_at",
        "mode", "content_domain", "asset_domain", "quality_profile",
        "inputs", "outputs", "stages", "blocking_errors", "warnings",
        "executable", "provenance",
    ]:
        if f not in plan:
            errors.append(f"missing required field: {f}")

    if plan.get("schema_version") != JOB_SCHEMA:
        errors.append(f"schema_version: expected '{JOB_SCHEMA}'")

    # ── Format checks ──
    jid = plan.get("job_id", "")
    if not isinstance(jid, str) or not jid.startswith("job_") or len(jid) < 8:
        errors.append(f"job_id format invalid: {jid}")

    jfp = plan.get("job_fingerprint", "")
    if not isinstance(jfp, str) or not jfp.startswith("jfp_") or len(jfp) < 8:
        errors.append(f"job_fingerprint format invalid: {jfp}")

    # ── mode ──
    if plan.get("mode") != "dry_run":
        errors.append(f"mode must be 'dry_run'")

    # ── content_domain ──
    cd = plan.get("content_domain", "")
    if cd not in DECLARED_DOMAINS:
        errors.append(
            f"content_domain='{cd}' is not a declared domain. "
            f"Declared: {sorted(DECLARED_DOMAINS)}")

    # ── asset_domain: must match mapping if domain is executable ──
    expected_ad = EXECUTABLE_DOMAIN_MAPPING.get(cd, "")
    actual_ad = plan.get("asset_domain")
    if expected_ad:
        # Executable domain: asset_domain must match
        if actual_ad != expected_ad:
            errors.append(
                f"asset_domain='{actual_ad}' does not match "
                f"content_domain='{cd}' → expected '{expected_ad}'")
    else:
        # Non-executable domain (product_showcase): asset_domain must be null/None
        if actual_ad is not None and actual_ad != "":
            errors.append(
                f"asset_domain='{actual_ad}' but content_domain='{cd}' "
                f"has no executable mapping — expected null")

    # ── quality_profile ──
    qp = plan.get("quality_profile", "")
    if qp not in VALID_QUALITY:
        errors.append(f"quality_profile='{qp}' invalid: {VALID_QUALITY}")

    # ── Stages ──
    stages = plan.get("stages", [])
    if not isinstance(stages, list) or len(stages) != 7:
        errors.append(f"stages: expected 7, got {len(stages)}")

    stage_types_seen = []
    for i, s in enumerate(stages):
        pfx = f"stages[{i}]"
        for f in [
            "stage_id", "stage_type", "status", "depends_on",
            "command", "command_argv", "inputs", "outputs", "input_ids",
            "expected_output_id", "can_resume", "blocking_reason", "warnings",
        ]:
            if f not in s:
                errors.append(f"{pfx}: missing field '{f}'")

        st = s.get("stage_type", "")
        if st not in STAGE_TYPES:
            errors.append(f"{pfx}: unknown stage_type '{st}'")
        elif st in stage_types_seen:
            errors.append(f"{pfx}: duplicate stage_type '{st}'")
        else:
            stage_types_seen.append(st)

        status = s.get("status", "")
        if status not in VALID_STATUSES:
            errors.append(f"{pfx}: invalid status '{status}'")
        if status == "success":
            errors.append(f"{pfx}: status='success' not allowed in dry_run")

        # command_argv[0] must be a python executable, [1] must end with run.py
        argv = s.get("command_argv", [])
        if isinstance(argv, list) and len(argv) >= 2:
            if "python" not in Path(argv[0]).name.lower():
                errors.append(f"{pfx}: command_argv[0] doesn't look like python: {argv[0]}")
            if not argv[1].endswith("run.py"):
                errors.append(f"{pfx}: command_argv[1] doesn't end with run.py: {argv[1]}")
        else:
            errors.append(f"{pfx}: command_argv missing or too short")

        if s.get("expected_output_id") != "pending":
            errors.append(f"{pfx}: expected_output_id must be 'pending'")

    # ── Stage order ──
    actual_order = [s.get("stage_type") for s in stages]
    if actual_order != STAGE_TYPES:
        errors.append(f"stage order mismatch: got {actual_order}")

    # ── Downstream consistency ──
    for i, s in enumerate(stages):
        if s["status"] == "blocked":
            for j in range(i + 1, len(stages)):
                downstream = stages[j]
                if downstream["status"] == "ready":
                    # Check if the ready stage depends (directly or transitively)
                    # on the blocked stage
                    dep_chain = _all_upstream(downstream["stage_type"])
                    if s["stage_type"] in dep_chain:
                        errors.append(
                            f"stages[{j}] ({downstream['stage_type']}) is ready "
                            f"but upstream stages[{i}] ({s['stage_type']}) is blocked")

    # ── Stage summary ──
    ss = plan.get("stage_summary", {})
    ready = sum(1 for s in stages if s["status"] == "ready")
    blocked = sum(1 for s in stages if s["status"] == "blocked")
    skipped = sum(1 for s in stages if s["status"] == "skipped")
    if ss.get("ready") != ready:
        errors.append(f"stage_summary.ready={ss.get('ready')} != actual {ready}")
    if ss.get("blocked") != blocked:
        errors.append(f"stage_summary.blocked={ss.get('blocked')} != actual {blocked}")
    if ss.get("skipped") != skipped:
        errors.append(f"stage_summary.skipped={ss.get('skipped')} != actual {skipped}")

    # ── executable consistency ──
    blocking = plan.get("blocking_errors", [])
    exe = plan.get("executable", False)
    if len(blocking) > 0 and exe:
        errors.append("executable=true but blocking_errors is not empty")
    if len(blocking) == 0 and not exe:
        errors.append("executable=false but blocking_errors is empty")
    if exe and blocked > 0:
        errors.append(f"executable=true but {blocked} stages are blocked")
    if not exe and ready == len(stages):
        errors.append("executable=false but all stages are ready")

    return len(errors) == 0, errors


def _all_upstream(stage_type: str) -> set[str]:
    """Return all upstream stage types (transitive closure)."""
    result: set[str] = set()
    direct = STAGE_DEPENDS.get(stage_type, [])
    for d in direct:
        result.add(d)
        result.update(_all_upstream(d))
    return result


def validate_job_plan_file(plan_path: str | Path) -> tuple[bool, list[str]]:
    """Validate a Job Plan JSON file."""
    pp = Path(plan_path)
    if not pp.exists():
        return False, [f"Job plan file not found: {pp}"]
    try:
        data = json.loads(pp.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return False, [f"JSON parse error: {e}"]
    return validate_job_plan(data)
