"""
Phase 2.4.4A: Job Planner — generates a dry-run production Job Plan.

Never executes any stage. Only validates inputs and builds the plan.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from loguru import logger

from .job_models import (
    JOB_SCHEMA, DECLARED_DOMAINS, EXECUTABLE_DOMAIN_MAPPING,
    STAGE_TYPES, STAGE_DEPENDS,
    create_job_id, create_job_fingerprint,
    build_stage, block_downstream_stages, make_command_argv,
)


def plan_job(
    analysis_report: str,
    script_input: str,
    content_domain: str,
    output_root: str,
    quality_profile: str = "quick_preview",
    strict: bool = True,
    source_video: str = "",
    *,
    asset_search_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate a dry-run Job Plan. Never executes any stage."""
    errors: list[str] = []
    warnings: list[str] = []

    report_path = Path(analysis_report).resolve()
    script_path = Path(script_input).resolve()
    output_path = Path(output_root).resolve()
    source_video_path = Path(source_video).resolve() if source_video else None

    # ── Input existence ──
    report_exists = report_path.exists() and report_path.is_file()
    script_exists = script_path.exists() and script_path.is_file()
    if not report_exists:
        errors.append(f"analysis_report not found: {report_path}")
    if not script_exists:
        errors.append(f"script_input not found: {script_path}")
    if source_video_path and not source_video_path.exists():
        errors.append(f"source_video not found: {source_video_path}")

    # ── Reject unsupported database_path ──
    if asset_search_context and asset_search_context.get("database_path"):
        errors.append(
            "asset_search_context.database_path: reserved for a future database "
            "retrieval backend and not supported by the current metadata/CLIP backend"
        )

    # ── content_domain ──
    domain_declared = content_domain in DECLARED_DOMAINS
    asset_domain = EXECUTABLE_DOMAIN_MAPPING.get(content_domain, "")
    domain_mapped = bool(asset_domain)

    if not domain_declared:
        errors.append(
            f"content_domain='{content_domain}' not a declared domain. "
            f"Declared: {sorted(DECLARED_DOMAINS)}")
    elif not domain_mapped:
        # product_showcase: declared but no asset mapping
        errors.append(
            f"content_domain='{content_domain}' has no executable domain mapping. "
            f"storyboard_adapter and downstream stages will be blocked.")

    # ── quality_profile ──
    valid_quality = {"quick_preview", "review", "final"}
    if quality_profile not in valid_quality:
        errors.append(f"quality_profile='{quality_profile}' invalid. Must be {valid_quality}")
        # Not blocking plan creation — just block all stages

    # ── output_root ──
    try:
        output_path.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        errors.append(f"output_root not writable: {e}")

    # ── Build identity ──
    job_id = create_job_id()
    job_fingerprint = create_job_fingerprint(
        content_domain=content_domain,
        quality_profile=quality_profile,
        strict=strict,
        analysis_report=str(report_path),
        script_input=str(script_path),
        output_root=str(output_path),
        source_video=str(source_video_path) if source_video_path else "",
        asset_search_context=asset_search_context,
    )

    job_root = output_path / job_id
    bp_dir = job_root / "blueprints"
    sb_dir = job_root / "storyboards"
    ret_dir = job_root / "retrieval"
    vid_dir = job_root / "videos"
    man_dir = job_root / "manifests"
    log_dir = job_root / "logs"

    ref_bp = bp_dir / "reference_blueprint.json"
    script_map = bp_dir / "script_mapping.json"
    bp_sb = sb_dir / "blueprint_storyboard.json"
    ret_plan = ret_dir / "retrieval_plan.json"
    bound_sb = sb_dir / "bound_storyboard.json"
    preview_video = vid_dir / "preview.mp4"
    render_manifest = man_dir / "render_manifest.json"

    # ── Determine stage-level blocking ──
    s1_blocked = not report_exists
    s2_blocked = not script_exists
    s3_blocked = not domain_mapped
    quality_blocked = quality_profile not in valid_quality

    # ── Build stages ──
    stages: list[dict] = []

    # Stage 1: blueprint_extract
    s1_status = "ready" if not s1_blocked else "blocked"
    s1_reason = ""
    if s1_blocked:
        s1_reason = f"analysis_report not found: {report_path}"
    elif quality_blocked:
        s1_reason = f"invalid quality_profile: '{quality_profile}'"
        s1_status = "blocked"

    stages.append(build_stage(
        stage_type="blueprint_extract",
        status=s1_status,
        inputs={"analysis_report": str(report_path)},
        outputs={"reference_blueprint": str(ref_bp)},
        depends_on=STAGE_DEPENDS["blueprint_extract"],
        command_argv=make_command_argv("extract", "-r", str(report_path), "-o", str(ref_bp)),
        input_ids=[str(report_path)],
        expected_output_id="pending",
        blocking_reason=s1_reason,
    ))

    # Stage 2: script_mapping
    s2_status = "ready"
    s2_reason = ""
    if s1_status == "blocked":
        s2_status = "blocked"
        s2_reason = "upstream stage blueprint_extract is blocked"
    elif s2_blocked:
        s2_status = "blocked"
        s2_reason = f"script_input not found: {script_path}"

    stages.append(build_stage(
        stage_type="script_mapping",
        status=s2_status,
        inputs={"reference_blueprint": str(ref_bp), "script_input": str(script_path)},
        outputs={"script_mapping": str(script_map)},
        depends_on=STAGE_DEPENDS["script_mapping"],
        command_argv=make_command_argv("map-script", "-b", str(ref_bp), "-s", str(script_path), "-o", str(script_map)),
        input_ids=[str(ref_bp), str(script_path)],
        expected_output_id="pending",
        blocking_reason=s2_reason,
    ))

    # Stage 3: storyboard_adapter
    s3_status = "ready"
    s3_reason = ""
    if s2_status == "blocked":
        s3_status = "blocked"
        s3_reason = "upstream stage script_mapping is blocked"
    elif s3_blocked:
        s3_status = "blocked"
        s3_reason = f"content_domain='{content_domain}' has no executable domain mapping"

    stages.append(build_stage(
        stage_type="storyboard_adapter",
        status=s3_status,
        inputs={"script_mapping": str(script_map), "reference_blueprint": str(ref_bp)},
        outputs={"blueprint_storyboard": str(bp_sb)},
        depends_on=STAGE_DEPENDS["storyboard_adapter"],
        command_argv=make_command_argv("to-storyboard", "-m", str(script_map), "-b", str(ref_bp), "-o", str(bp_sb)),
        input_ids=[str(script_map), str(ref_bp)],
        expected_output_id="pending",
        blocking_reason=s3_reason,
    ))

    # Stage 4: retrieval_plan
    db_context_unsupported = bool(
        asset_search_context and asset_search_context.get("database_path")
    )
    s4_status = "ready" if s3_status == "ready" else "blocked"
    if s4_status == "ready" and db_context_unsupported:
        s4_status = "blocked"
    s4_reason = ""
    if s4_status == "blocked":
        if db_context_unsupported:
            s4_reason = (
                "asset_search_context.database_path is reserved for a future "
                "database retrieval backend and is unsupported by the current "
                "metadata/CLIP backend"
            )
        else:
            s4_reason = f"upstream stage {STAGE_DEPENDS['retrieval_plan'][0]} is blocked"

    ret_argv = make_command_argv("retrieval-dry-run", "-s", str(bp_sb), "--top-k", "5", "-o", str(ret_plan))
    if asset_search_context and not db_context_unsupported:
        asc = asset_search_context
        if asc.get("asset_root"):
            ret_argv.extend(["--asset-root", str(asc["asset_root"])])
        if asc.get("metadata_root"):
            ret_argv.extend(["--asset-metadata-root", str(asc["metadata_root"])])
        if asc.get("allow_production_fallback") is False:
            ret_argv.append("--no-production-fallback")

    stages.append(build_stage(
        stage_type="retrieval_plan",
        status=s4_status,
        inputs={"blueprint_storyboard": str(bp_sb)},
        outputs={"retrieval_plan": str(ret_plan)},
        depends_on=STAGE_DEPENDS["retrieval_plan"],
        command_argv=ret_argv,
        input_ids=[str(bp_sb)],
        expected_output_id="pending",
        blocking_reason=s4_reason,
    ))

    # Stage 5: asset_binding
    s5_status = "ready" if s3_status == "ready" else "blocked"
    s5_reason = f"upstream stage storyboard_adapter is blocked" if s5_status == "blocked" else ""
    bind_argv = make_command_argv("bind-assets", "-s", str(bp_sb), "-p", str(ret_plan), "-o", str(bound_sb))
    if strict:
        bind_argv.append("--strict")

    stages.append(build_stage(
        stage_type="asset_binding",
        status=s5_status,
        inputs={"blueprint_storyboard": str(bp_sb), "retrieval_plan": str(ret_plan)},
        outputs={"bound_storyboard": str(bound_sb)},
        depends_on=STAGE_DEPENDS["asset_binding"],
        command_argv=bind_argv,
        input_ids=[str(bp_sb), str(ret_plan)],
        expected_output_id="pending",
        blocking_reason=s5_reason,
    ))

    # Stage 6: bound_render
    s6_status = "ready" if s3_status == "ready" else "blocked"
    s6_reason = f"upstream stage storyboard_adapter is blocked" if s6_status == "blocked" else ""

    stages.append(build_stage(
        stage_type="bound_render",
        status=s6_status,
        inputs={
            "bound_storyboard": str(bound_sb),
            "retrieval_plan": str(ret_plan),
            "source_storyboard": str(bp_sb),
        },
        outputs={"preview_video": str(preview_video), "render_manifest": str(render_manifest)},
        depends_on=STAGE_DEPENDS["bound_render"],
        command_argv=make_command_argv(
            "render-bound",
            "--bound-storyboard", str(bound_sb),
            "--output", str(preview_video),
            "--quality", quality_profile,
            "--manifest", str(render_manifest),
            "--retrieval-plan", str(ret_plan),
            "--source-storyboard", str(bp_sb),
        ),
        input_ids=[str(bound_sb), str(ret_plan), str(bp_sb)],
        expected_output_id="pending",
        blocking_reason=s6_reason,
    ))

    # Stage 7: manifest_validation
    s7_status = "ready" if s3_status == "ready" else "blocked"
    s7_reason = f"upstream stage storyboard_adapter is blocked" if s7_status == "blocked" else ""

    stages.append(build_stage(
        stage_type="manifest_validation",
        status=s7_status,
        inputs={"render_manifest": str(render_manifest)},
        outputs={},
        depends_on=STAGE_DEPENDS["manifest_validation"],
        command_argv=make_command_argv("validate-render-manifest", "-i", str(render_manifest)),
        input_ids=[str(render_manifest)],
        expected_output_id="pending",
        blocking_reason=s7_reason,
    ))

    # ── Cascade: if any upstream stage is blocked, downstream follows ──
    if s1_status == "blocked":
        stages = block_downstream_stages(stages, "blueprint_extract",
                                         "upstream stage blueprint_extract is blocked")
    if s2_status == "blocked" and s1_status == "ready":
        # Only cascade from script_mapping if blueprint_extract was not already blocking
        stages = block_downstream_stages(stages, "script_mapping",
                                         "upstream stage script_mapping is blocked")

    # ── Assemble ──
    ready_count = sum(1 for s in stages if s["status"] == "ready")
    blocked_count = sum(1 for s in stages if s["status"] == "blocked")
    executable = len(errors) == 0

    job_plan: dict[str, Any] = {
        "schema_version": JOB_SCHEMA,
        "job_id": job_id,
        "job_fingerprint": job_fingerprint,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "dry_run",
        "content_domain": content_domain,
        "asset_domain": asset_domain or None,
        "quality_profile": quality_profile,
        "strict_binding": strict,
        "inputs": {
            "analysis_report": str(report_path),
            "script_input": str(script_path),
            "content_domain": content_domain,
            "output_root": str(output_path),
            "quality_profile": quality_profile,
            "strict_binding": strict,
            "source_video": str(source_video_path) if source_video_path else None,
        },
        "outputs": {
            "output_root": str(output_path),
            "job_root": str(job_root),
            "job_plan_path": str(job_root / "job_plan.json"),
            "blueprints_dir": str(bp_dir),
            "storyboards_dir": str(sb_dir),
            "retrieval_dir": str(ret_dir),
            "videos_dir": str(vid_dir),
            "manifests_dir": str(man_dir),
            "logs_dir": str(log_dir),
        },
        "stages": stages,
        "stage_summary": {
            "total": len(stages),
            "ready": ready_count,
            "blocked": blocked_count,
            "skipped": 0,
        },
        "blocking_errors": errors,
        "warnings": warnings,
        "executable": executable,
        "asset_search_context": asset_search_context,
        "provenance": {
            "generator": "job_planner",
            "schema_version": JOB_SCHEMA,
            "python_executable": sys.executable,
        },
    }

    return job_plan


def save_job_plan(job_plan: dict[str, Any]) -> Path:
    """Write job plan to <job_root>/job_plan.json, creating parent dirs."""
    plan_path = Path(job_plan["outputs"]["job_plan_path"])
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    plan_path.write_text(json.dumps(job_plan, ensure_ascii=False, indent=2), encoding="utf-8")

    for d in [
        job_plan["outputs"]["blueprints_dir"],
        job_plan["outputs"]["storyboards_dir"],
        job_plan["outputs"]["retrieval_dir"],
        job_plan["outputs"]["videos_dir"],
        job_plan["outputs"]["manifests_dir"],
        job_plan["outputs"]["logs_dir"],
    ]:
        Path(d).mkdir(parents=True, exist_ok=True)

    logger.info(f"Job plan saved: {plan_path}")
    return plan_path
