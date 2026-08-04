"""
Phase 2.8C1: Agent Job unified service entry.

run_agent_job, inspect_agent_job, resume_agent_job.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import AgentJobResult, AgentStageSnapshot
from src.orchestration.agent_blueprint.compiler import compile_production_request
from src.blueprint.job_planner import plan_job, save_job_plan
from src.blueprint.job_executor import run_job as exec_run_job, resume_job as exec_resume_job


def _get_database_path(asset_search_context):
    if asset_search_context is None:
        return None
    if isinstance(asset_search_context, dict):
        return asset_search_context.get("database_path")
    return getattr(asset_search_context, "database_path", None)


def _resolve_agent_output_root(plan: dict) -> Path:
    outputs = plan.get("outputs")
    if not isinstance(outputs, dict):
        raise ValueError("Invalid Job Plan: outputs must be a dict")
    planner_root_raw = outputs.get("output_root")
    job_root_raw = outputs.get("job_root")
    if not isinstance(planner_root_raw, str) or not planner_root_raw:
        raise ValueError("Invalid Job Plan: outputs.output_root must be non-empty")
    if not isinstance(job_root_raw, str) or not job_root_raw:
        raise ValueError("Invalid Job Plan: outputs.job_root must be non-empty")
    planner_root = Path(planner_root_raw).resolve()
    job_root = Path(job_root_raw).resolve()
    if job_root.parent != planner_root:
        raise ValueError(
            "Invalid Agent Job Plan: outputs.job_root must be directly "
            "contained by outputs.output_root"
        )
    return planner_root.parent


def _load_and_validate_job_plan(job_plan_path: str | Path) -> tuple[Path, dict]:
    jp_path = Path(job_plan_path).resolve()
    if not jp_path.exists():
        raise FileNotFoundError(f"Job plan not found: {jp_path}")
    try:
        plan = json.loads(jp_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid Job Plan JSON: {e}") from e
    if not isinstance(plan, dict):
        raise ValueError("Job Plan JSON is not a dict")
    job_id = plan.get("job_id", "")
    if not isinstance(job_id, str) or not job_id:
        raise ValueError("Job Plan missing valid job_id")
    outputs = plan.get("outputs")
    if not isinstance(outputs, dict):
        raise ValueError("Job Plan missing valid outputs dict")
    if not outputs.get("job_root"):
        raise ValueError("Job Plan missing outputs.job_root")
    stages = plan.get("stages")
    if not isinstance(stages, list):
        raise ValueError("Job Plan stages is not a list")
    for i, s in enumerate(stages):
        if not isinstance(s, dict):
            raise ValueError(f"Job Plan stages[{i}] is not a dict")
        if not s.get("stage_type"):
            raise ValueError(f"Job Plan stages[{i}] missing stage_type")
        if not isinstance(s.get("outputs"), dict):
            raise ValueError(f"Job Plan stages[{i}] missing valid outputs dict")
    return jp_path, plan


def _collect_artifacts(plan: dict, *, compilation=None, agent_root: str | Path) -> dict[str, str]:
    """Unified artifact mapping. Stage outputs override compilation fallbacks."""
    root = Path(agent_root).resolve()
    artifacts: dict[str, str] = {}

    def _set_alias(alias: str, path_val, overwrite: bool = False):
        if not path_val:
            return
        p = Path(path_val).resolve()
        if not p.exists():
            return
        # Path containment check
        try:
            p.relative_to(root)
        except ValueError:
            return
        if alias not in artifacts or overwrite:
            artifacts[alias] = str(p)

    # Layer 1: CompilationResult → fallback only (overwrite=False)
    if compilation is not None:
        comp_map = [
            ("analysis_report_path", "analysis_report"),
            ("script_text_path", "script_text"),
            ("reference_blueprint_path", "reference_blueprint"),
            ("mapped_blueprint_path", "mapped_blueprint"),
            ("blueprint_storyboard_path", "storyboard"),
        ]
        for field, alias in comp_map:
            _set_alias(alias, getattr(compilation, field, None), overwrite=False)
    # Layer 1b: plan inputs
    inputs = plan.get("inputs", {})
    _set_alias("analysis_report", inputs.get("analysis_report"), overwrite=False)
    _set_alias("script_text", inputs.get("script_input"), overwrite=False)

    # Layer 2: Stage outputs → authoritative (overwrite=True)
    stage_aliases = {
        "blueprint_extract.reference_blueprint": "reference_blueprint",
        "script_mapping.script_mapping": "mapped_blueprint",
        "storyboard_adapter.blueprint_storyboard": "storyboard",
        "retrieval_plan.retrieval_plan": "retrieval_plan",
        "asset_binding.bound_storyboard": "bound_storyboard",
        "bound_render.preview_video": "rendered_video",
        "bound_render.render_manifest": "render_manifest",
    }
    for stage in plan.get("stages", []):
        stype = stage.get("stage_type", "")
        for out_key, out_path in stage.get("outputs", {}).items():
            key = f"{stype}.{out_key}"
            alias = stage_aliases.get(key, key)
            _set_alias(alias, out_path, overwrite=True)

    return artifacts


def run_agent_job(
    request,
    *,
    output_root: str | Path,
    asset_search_context: dict[str, Any] | None = None,
) -> AgentJobResult:
    database_path = _get_database_path(asset_search_context)
    if database_path not in (None, ""):
        raise ValueError(
            "AssetSearchContext.database_path is reserved for a future "
            "database retrieval backend and is unsupported by the current "
            "metadata/CLIP retrieval backend"
        )

    output_root = Path(output_root).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []

    # Step 1: Compile
    compile_out = output_root / "compile"
    compilation = compile_production_request(request, output_dir=compile_out)
    if not compilation.valid:
        return AgentJobResult(status="failed", output_root=str(output_root),
                              errors=list(compilation.errors))

    # Step 2: Plan
    try:
        syn_path = Path(compilation.analysis_report_path) if compilation.analysis_report_path else None
        scr_path = Path(compilation.script_text_path) if compilation.script_text_path else None
        if not syn_path or not scr_path:
            return AgentJobResult(status="failed", output_root=str(output_root),
                                  errors=["Compilation succeeded but missing synthesis/script paths"])
        job_plan = plan_job(analysis_report=str(syn_path), script_input=str(scr_path),
                            content_domain=request.content_domain,
                            output_root=str(output_root / "job"),
                            quality_profile=request.quality_profile, strict=True,
                            asset_search_context=asset_search_context)
        plan_path = save_job_plan(job_plan)
    except Exception as e:
        return AgentJobResult(status="failed", output_root=str(output_root),
                              errors=[f"Job planning failed: {type(e).__name__}: {e}"])

    # Step 3: Execute
    plan_path_str = str(plan_path)
    agent_root = str(output_root)
    try:
        state_path = Path(job_plan["outputs"]["job_root"]) / "job_state.json"
        final_state = exec_run_job(plan_path_str, stop_after="manifest_validation",
                                   state_path_override=str(state_path), force_new_runtime=True)
    except Exception as e:
        errors.append(f"Job execution failed: {type(e).__name__}: {e}")
        state = None
        try:
            sp = Path(job_plan["outputs"]["job_root"]) / "job_state.json"
            if sp.exists():
                state = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            pass
        return AgentJobResult(
            job_id=job_plan.get("job_id", ""), status="failed", output_root=agent_root,
            job_plan_path=plan_path_str,
            stage_snapshots=_build_snapshots(job_plan, state),
            artifacts=_collect_artifacts(job_plan, compilation=compilation, agent_root=agent_root),
            errors=errors,
        )

    return _build_result(job_plan, final_state, compilation, plan_path_str, agent_root, errors)


def inspect_agent_job(job_plan_path: str | Path) -> AgentJobResult:
    jp_path, plan = _load_and_validate_job_plan(job_plan_path)
    agent_root = _resolve_agent_output_root(plan)
    outputs = plan.get("outputs", {})
    job_root = outputs.get("job_root", "")
    sp = Path(job_root) / "job_state.json" if job_root else None
    state = None
    if sp and sp.exists():
        try:
            state = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            pass
    return _build_result(plan, state, None, str(jp_path), str(agent_root), [])


def resume_agent_job(job_plan_path: str | Path) -> AgentJobResult:
    jp_path, plan = _load_and_validate_job_plan(job_plan_path)
    agent_root = _resolve_agent_output_root(plan)
    job_root = Path(plan["outputs"]["job_root"])
    state_path = job_root / "job_state.json"
    final_state = exec_resume_job(str(state_path), stop_after="manifest_validation")
    return _build_result(plan, final_state, None, str(jp_path), str(agent_root), [])


def _build_result(plan: dict, state: dict | None, compilation, plan_path: str,
                  output_root: str, errors: list[str]) -> AgentJobResult:
    job_id = plan.get("job_id", "")
    status = state.get("status", "pending") if state else "pending"
    snapshots = _build_snapshots(plan, state)
    artifacts = _collect_artifacts(plan, compilation=compilation, agent_root=output_root)
    return AgentJobResult(
        job_id=job_id, status=status,
        output_root=str(Path(output_root).resolve()),
        job_plan_path=plan_path,
        stage_snapshots=snapshots, artifacts=artifacts, errors=list(errors),
    )


def _build_snapshots(plan: dict, state: dict | None) -> list[dict]:
    snapshots = []
    plan_stages = plan.get("stages", [])
    state_stages = state.get("stages", []) if isinstance(state, dict) else []
    state_by_type = {
        s.get("stage_type"): s
        for s in state_stages
        if isinstance(s, dict) and s.get("stage_type")
    }
    for ps in plan_stages:
        stype = ps["stage_type"]
        ss = state_by_type.get(stype, {})
        snapshots.append(AgentStageSnapshot(
            stage_name=stype,
            status=ss.get("status", ps.get("status", "pending")),
            attempt=ss.get("attempt", 0),
            exit_code=ss.get("exit_code"),
            last_error=ss.get("error") or None,
        ).to_dict())
    return snapshots
