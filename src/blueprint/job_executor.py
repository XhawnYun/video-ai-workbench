"""
Phase 2.4.4B: Job Executor — runs Job Plan stages sequentially.

Reads immutable Job Plan + mutable job_state.json.
Uses command_argv from the plan. Never shell=True.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from loguru import logger

from .job_models import STAGE_TYPES, STAGE_DEPENDS
from .job_plan_validator import validate_job_plan
from .job_state import (
    STATE_SCHEMA, build_runtime_state, compute_plan_digest,
    compute_input_integrity,
    write_state_atomic, read_state,
)

ALLOWED_STOP_AFTER = {
    "blueprint_extract", "script_mapping", "storyboard_adapter",
    "retrieval_plan", "asset_binding",
    "bound_render", "manifest_validation",
}

POST_VALIDATORS: dict[str, tuple[str, str, str]] = {
    "blueprint_extract":    ("validate",                      "-i", "reference_blueprint"),
    "script_mapping":       ("validate-mapping",              "-i", "script_mapping"),
    "storyboard_adapter":   ("validate-storyboard-adapter",   "-i", "blueprint_storyboard"),
    "retrieval_plan":       ("validate-retrieval-plan",       "-i", "retrieval_plan"),
    "asset_binding":        ("validate-bound-storyboard",     "-i", "bound_storyboard"),
    "manifest_validation":  ("validate-render-manifest",      "-i", "render_manifest"),
}

FAIL_INJECT_ENV = "VIDEO_AI_FAIL_STAGE_FOR_TEST"
DROP_OUTPUT_ENV = "VIDEO_AI_DROP_STAGE_OUTPUT_FOR_TEST"


def _drop_stage_output_for_test(stage_plan: dict, job_root: Path) -> list[str]:
    """If DROP_OUTPUT_ENV matches this stage, delete declared output files.

    Only deletes files inside job_root. Returns list of deleted paths.
    Called AFTER successful subprocess execution, BEFORE output validation.
    """
    stage_type = stage_plan["stage_type"]
    target = os.environ.get(DROP_OUTPUT_ENV, "")
    if target != stage_type:
        return []

    deleted = []
    for out_val in stage_plan.get("outputs", {}).values():
        if not out_val:
            continue
        op = Path(out_val).resolve()
        if not _check_path_containment(str(op), job_root):
            logger.warning(f"[{DROP_OUTPUT_ENV}] skip: {op} not in job_root")
            continue
        try:
            op.unlink()
            deleted.append(str(op))
            logger.warning(f"[{DROP_OUTPUT_ENV}={stage_type}] deleted: {op}")
        except FileNotFoundError:
            pass
        except OSError as e:
            logger.warning(f"[{DROP_OUTPUT_ENV}] could not delete {op}: {e}")
    return deleted


def _check_path_containment(output_path: str, root: Path) -> bool:
    """True if output_path is inside root. Catches .. escapes and prefix siblings."""
    try:
        Path(output_path).resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _verify_plan_digest(state: dict, plan: dict, state_path: Path) -> bool:
    """Check plan_digest. Returns True if OK, False and writes blocked state if not."""
    stored = state.get("plan_digest", "")
    current = compute_plan_digest(plan)
    if stored and stored != current:
        state["status"] = "blocked"
        state["last_error"] = (
            f"plan_digest mismatch: stored={stored} current={current} — "
            "Job Plan stages/commands may have been tampered with")
        state["updated_at"] = datetime.now(timezone.utc).isoformat()
        write_state_atomic(state, state_path)
        return False
    return True


def run_job(
    plan_path: str | Path,
    stop_after: str = "manifest_validation",
    state_path_override: str | Path | None = None,
    force_new_runtime: bool = False,
) -> dict[str, Any]:
    """Execute a Job Plan up to stop_after (inclusive). Returns final state dict."""
    plan_path = Path(plan_path).resolve()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))

    ok, errors = validate_job_plan(plan)
    if not ok:
        raise RuntimeError("BLOCKED: Job Plan validation FAILED:\n" + "\n".join(errors))

    if stop_after not in ALLOWED_STOP_AFTER:
        raise ValueError(f"stop_after='{stop_after}' not allowed. Use: {sorted(ALLOWED_STOP_AFTER)}")

    job_root = Path(plan["outputs"]["job_root"])
    state_path = Path(state_path_override) if state_path_override else (job_root / "job_state.json")
    log_dir = Path(plan["outputs"]["logs_dir"])
    log_dir.mkdir(parents=True, exist_ok=True)

    # ── Load or create state ──
    existing = read_state(state_path) if not force_new_runtime else None
    if existing:
        if existing.get("job_fingerprint") != plan["job_fingerprint"]:
            raise RuntimeError(
                "BLOCKED: job_fingerprint mismatch — "
                f"state={existing.get('job_fingerprint')} plan={plan['job_fingerprint']}")
        if not _verify_plan_digest(existing, plan, state_path):
            return _blocked_state(plan, plan_path,
                "plan_digest mismatch — Job Plan may have been tampered with")

    state = existing if existing else build_runtime_state(plan, str(plan_path))
    if state["schema_version"] != STATE_SCHEMA:
        state["schema_version"] = STATE_SCHEMA

    if not plan.get("executable"):
        state["status"] = "blocked"
        state["last_error"] = "Job Plan has executable=false"
        state["updated_at"] = datetime.now(timezone.utc).isoformat()
        write_state_atomic(state, state_path)
        return state

    state["status"] = "running"
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    write_state_atomic(state, state_path)

    stop_idx = STAGE_TYPES.index(stop_after)

    for i, stage_plan in enumerate(plan["stages"]):
        st = stage_plan["stage_type"]
        if i > stop_idx:
            break

        stage_state = state["stages"][i]

        if stage_state["status"] == "succeeded":
            state["current_stage"] = st
            continue

        # Security: output paths must be inside job_root
        for out_key, out_val in stage_plan.get("outputs", {}).items():
            if out_val and not _check_path_containment(out_val, job_root):
                state["status"] = "blocked"
                state["last_error"] = (
                    f"output path escapes job_root: {out_val} "
                    f"(job_root={job_root})")
                state["updated_at"] = datetime.now(timezone.utc).isoformat()
                write_state_atomic(state, state_path)
                return state

        # Increment attempt before real execution
        stage_state["attempt"] = stage_state.get("attempt", 0) + 1
        state["updated_at"] = datetime.now(timezone.utc).isoformat()
        write_state_atomic(state, state_path)

        _execute_one_stage(plan, state, i, stage_plan, stage_state,
                           log_dir, state_path)

        # First failure → stop immediately, leave downstream pending
        if stage_state["status"] == "failed":
            state["status"] = "failed"
            state["current_stage"] = st
            state["updated_at"] = datetime.now(timezone.utc).isoformat()
            write_state_atomic(state, state_path)
            return state

    # ── All stages up to stop_idx completed ──
    run_statuses = [s["status"] for s in state["stages"]]
    all_stopped_done = all(
        run_statuses[j] == "succeeded" for j in range(min(stop_idx + 1, len(run_statuses))))
    all_seven_done = all(run_statuses[j] == "succeeded" for j in range(7))
    if all_seven_done:
        state["status"] = "succeeded"
        state["last_error"] = None
    elif all_stopped_done:
        state["status"] = "paused"
        state["last_error"] = None
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    write_state_atomic(state, state_path)
    return state


def resume_job(
    state_path: str | Path,
    stop_after: str = "manifest_validation",
) -> dict[str, Any]:
    """Resume a previously paused or failed job run."""
    state_path = Path(state_path).resolve()
    state = read_state(state_path)
    if state is None:
        raise RuntimeError(f"BLOCKED: state file not found or corrupt: {state_path}")

    plan_path = Path(state["plan_path"])
    if not plan_path.exists():
        raise RuntimeError(f"BLOCKED: plan file not found: {plan_path}")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))

    if state["job_fingerprint"] != plan["job_fingerprint"]:
        raise RuntimeError(
            "BLOCKED: job_fingerprint mismatch — "
            f"state={state['job_fingerprint']} plan={plan['job_fingerprint']}")

    if not _verify_plan_digest(state, plan, state_path):
        raise RuntimeError(
            "BLOCKED: plan_digest mismatch — "
            "Job Plan stages/commands may have been tampered with")

    if not plan.get("executable"):
        raise RuntimeError("BLOCKED: Job Plan has executable=false")

    # ── Input integrity: verify input files haven't changed ──
    stored_ii = state.get("input_integrity", {})
    if stored_ii:
        plan_inputs = plan.get("inputs", {})
        current_ii = compute_input_integrity(
            analysis_report=plan_inputs.get("analysis_report", ""),
            script_input=plan_inputs.get("script_input", ""),
            source_video=plan_inputs.get("source_video") or "",
        )
        for key in ("analysis_report", "script_input"):
            stored_s = (stored_ii.get(key) or {}).get("sha256")
            current_s = (current_ii.get(key) or {}).get("sha256")
            if stored_s and current_s and stored_s != current_s:
                state["status"] = "blocked"
                state["last_error"] = (
                    f"input integrity mismatch: {key} hash changed "
                    f"(stored={stored_s} current={current_s})")
                state["updated_at"] = datetime.now(timezone.utc).isoformat()
                write_state_atomic(state, state_path)
                raise RuntimeError(
                    f"BLOCKED: input integrity mismatch for {key}")

    if stop_after not in ALLOWED_STOP_AFTER:
        raise ValueError(f"stop_after='{stop_after}' not allowed")

    job_root = Path(plan["outputs"]["job_root"])
    log_dir = Path(plan["outputs"]["logs_dir"])
    log_dir.mkdir(parents=True, exist_ok=True)

    stop_idx = STAGE_TYPES.index(stop_after)
    state["status"] = "running"
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    write_state_atomic(state, state_path)

    for i, stage_plan in enumerate(plan["stages"]):
        st = stage_plan["stage_type"]
        if i > stop_idx:
            break

        stage_state = state["stages"][i]

        if stage_state["status"] == "succeeded":
            # Verify output still exists
            all_exist = True
            for out_p in stage_state["output_paths"]:
                if out_p and not Path(out_p).exists():
                    logger.warning(f"Stage {st}: output missing {out_p}, re-running")
                    all_exist = False
                    break
            if all_exist:
                state["current_stage"] = st
                continue
            else:
                stage_state["status"] = "pending"

        if stage_state["status"] in ("pending", "failed"):
            stage_state["attempt"] = stage_state.get("attempt", 0) + 1
            state["updated_at"] = datetime.now(timezone.utc).isoformat()
            write_state_atomic(state, state_path)

            _execute_one_stage(plan, state, i, stage_plan, stage_state,
                               log_dir, state_path)

            if stage_state["status"] == "failed":
                state["status"] = "failed"
                state["current_stage"] = st
                state["updated_at"] = datetime.now(timezone.utc).isoformat()
                write_state_atomic(state, state_path)
                return state

    run_statuses = [s["status"] for s in state["stages"]]
    all_stopped_done = all(
        run_statuses[j] == "succeeded" for j in range(min(stop_idx + 1, len(run_statuses))))
    all_seven_done = all(run_statuses[j] == "succeeded" for j in range(7))
    if all_seven_done:
        state["status"] = "succeeded"
        state["last_error"] = None
    elif all_stopped_done:
        state["status"] = "paused"
        state["last_error"] = None
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    write_state_atomic(state, state_path)
    return state


# ══════════════════════════════════════════════════════════════

def _execute_one_stage(
    plan: dict[str, Any],
    state: dict[str, Any],
    idx: int,
    stage_plan: dict[str, Any],
    stage_state: dict[str, Any],
    log_dir: Path,
    state_path: Path,
) -> None:
    """Execute a single stage. attempt must already be incremented by caller."""
    st = stage_plan["stage_type"]
    attempt = stage_state["attempt"]
    argv = list(stage_state["command_argv"])

    # ── Failure injection (test-only, via env var) ──
    if os.environ.get(FAIL_INJECT_ENV) == st:
        now = datetime.now(timezone.utc).isoformat()
        stage_state["status"] = "failed"
        stage_state["started_at"] = now
        stage_state["finished_at"] = now
        stage_state["exit_code"] = -1
        stage_state["error"] = f"FAILURE_INJECTED: {FAIL_INJECT_ENV}={st}"
        stage_state["stdout_log"] = str(log_dir / f"{stage_state['stage_id']}.attempt_{attempt}.stdout.log")
        stage_state["stderr_log"] = str(log_dir / f"{stage_state['stage_id']}.attempt_{attempt}.stderr.log")
        state["current_stage"] = st
        state["last_error"] = stage_state["error"]
        state["updated_at"] = now
        write_state_atomic(state, state_path)
        logger.warning(f"Stage {st}: FAILURE INJECTED attempt={attempt}")
        return

    # ── Mark running ──
    stage_state["status"] = "running"
    stage_state.pop("error", None)  # Clear previous attempt's transient error
    stage_state["started_at"] = datetime.now(timezone.utc).isoformat()
    state["current_stage"] = st
    state["updated_at"] = stage_state["started_at"]
    write_state_atomic(state, state_path)

    if not argv:
        _fail_stage(stage_state, state, state_path, -3, "command_argv is empty")
        return

    stdout_path = log_dir / f"{stage_state['stage_id']}.attempt_{attempt}.stdout.log"
    stderr_path = log_dir / f"{stage_state['stage_id']}.attempt_{attempt}.stderr.log"

    logger.info(f"Stage {st} attempt={attempt}: {' '.join(argv[:6])}...")
    t0 = time.time()

    try:
        with open(stdout_path, "w", encoding="utf-8") as fo, \
             open(stderr_path, "w", encoding="utf-8") as fe:
            proc = subprocess.run(
                argv, stdout=fo, stderr=fe,
                shell=False,
                cwd=str(Path(argv[1]).parent),
                env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
                check=False, timeout=600,
            )
        exit_code = proc.returncode
    except subprocess.TimeoutExpired:
        _fail_stage(stage_state, state, state_path, -4, "stage timed out after 600s")
        return
    except Exception as e:
        _fail_stage(stage_state, state, state_path, -5, f"subprocess error: {e}")
        return

    elapsed = time.time() - t0
    stage_state["exit_code"] = exit_code
    stage_state["stdout_log"] = str(stdout_path)
    stage_state["stderr_log"] = str(stderr_path)
    stage_state["duration_sec"] = round(elapsed, 1)

    if exit_code != 0:
        _fail_stage(stage_state, state, state_path, exit_code,
                    f"exit_code={exit_code}")
        return

    # ── Test-only: delete output to exercise the missing-output check ──
    job_root = Path(plan["outputs"]["job_root"])
    _drop_stage_output_for_test(stage_plan, job_root)

    # ── Validate output files exist ──
    missing = []
    for out_path in stage_state["output_paths"]:
        if out_path and not Path(out_path).exists():
            missing.append(out_path)
    if missing:
        stage_state["output_exists"] = False
        _fail_postcondition(stage_state, state, state_path,
                           f"output files missing after exit_code=0: {missing}")
        return
    stage_state["output_exists"] = True

    # ── Post-stage validation ──
    if st in POST_VALIDATORS:
        subcmd, flag, output_key = POST_VALIDATORS[st]
        output_path = stage_plan.get("outputs", {}).get(output_key, "")
        if output_path:
            val_argv = [
                sys.executable, argv[1], "blueprint", subcmd, flag, str(output_path),
            ]
            # ── Pass AssetSearchContext to validators (Phase 2.8B) ──
            asc = plan.get("asset_search_context")
            if asc:
                if subcmd == "validate-retrieval-plan":
                    if asc.get("metadata_root"):
                        val_argv.extend(["--asset-metadata-root", str(asc["metadata_root"])])
                    if asc.get("allow_production_fallback") is False:
                        val_argv.append("--no-production-fallback")
            try:
                vproc = subprocess.run(
                    val_argv, capture_output=True, text=False,
                    shell=False, timeout=60,
                    cwd=str(Path(argv[1]).parent),
                    env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
                    check=False,
                )
                vout = (vproc.stdout or b"").decode("utf-8", errors="replace")
                verr = (vproc.stderr or b"").decode("utf-8", errors="replace")
                stage_state["output_validation"] = {
                    "validator": subcmd, "exit_code": vproc.returncode,
                    "stdout": vout[:500], "stderr": verr[:500],
                }
                if vproc.returncode != 0:
                    _fail_postcondition(stage_state, state, state_path,
                                       f"post-stage validator '{subcmd}' failed: {vout[:200]}")
                    return
            except Exception as e:
                _fail_stage(stage_state, state, state_path, -8,
                            f"post-stage validator error: {e}")
                return

    # ── bound_render: additional output validation ──
    if st == "bound_render":
        video_path = stage_plan.get("outputs", {}).get("preview_video", "")
        manifest_path_render = stage_plan.get("outputs", {}).get("render_manifest", "")
        vp = Path(video_path)
        mp = Path(manifest_path_render)

        # MP4 file check
        if not vp.exists() or vp.stat().st_size == 0:
            _fail_postcondition(stage_state, state, state_path,
                               f"MP4 output missing or zero bytes: {video_path}")
            return
        stage_state["rendered_video_path"] = str(vp)
        stage_state["rendered_video_size_bytes"] = vp.stat().st_size

        # Manifest check
        if not mp.exists():
            _fail_postcondition(stage_state, state, state_path,
                               f"manifest missing: {manifest_path_render}")
            return
        try:
            mdata = json.loads(mp.read_text(encoding="utf-8"))
            stage_state["manifest_path"] = str(mp)
            stage_state["render_id"] = mdata.get("render_id", "")
            stage_state["render_fingerprint"] = mdata.get("render_fingerprint", "")
            if mdata.get("placeholder_count", 1) != 0:
                _fail_postcondition(stage_state, state, state_path,
                                   f"manifest placeholder_count != 0")
                return
            if mdata.get("fallback_count", 1) != 0:
                _fail_postcondition(stage_state, state, state_path,
                                   f"manifest fallback_count != 0")
                return
            if mdata.get("binding_integrity", {}).get("protected_field_mutation_count", 1) != 0:
                _fail_postcondition(stage_state, state, state_path,
                                   "manifest protected_field_mutation_count != 0")
                return
        except (json.JSONDecodeError, OSError) as e:
            _fail_postcondition(stage_state, state, state_path,
                               f"manifest read/parse error: {e}")
            return

        # Video probe via CLI
        vp_argv = [sys.executable, argv[1], "video", "probe", "-i", str(vp)]
        try:
            vproc = subprocess.run(vp_argv, capture_output=True, text=False,
                                   shell=False, timeout=30,
                                   cwd=str(Path(argv[1]).parent),
                                   env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
                                   check=False)
            stage_state["output_validation"] = {
                "validator": "video-probe",
                "exit_code": vproc.returncode,
                "stdout": ((vproc.stdout or b"").decode("utf-8", errors="replace"))[:500],
                "stderr": ((vproc.stderr or b"").decode("utf-8", errors="replace"))[:500],
            }
            if vproc.returncode != 0:
                _fail_postcondition(stage_state, state, state_path,
                                   f"video probe failed exit={vproc.returncode}")
                return
        except Exception as e:
            _fail_postcondition(stage_state, state, state_path,
                               f"video probe error: {e}")
            return

    # ── Success ──
    stage_state["status"] = "succeeded"
    stage_state.pop("error", None)  # Ensure no stale error from previous attempts
    stage_state["finished_at"] = datetime.now(timezone.utc).isoformat()
    state["updated_at"] = stage_state["finished_at"]
    state["last_error"] = None
    write_state_atomic(state, state_path)
    logger.info(f"Stage {st}: SUCCEEDED exit=0 in {elapsed:.0f}s")


def _fail_stage(
    stage_state: dict[str, Any],
    state: dict[str, Any],
    state_path: Path,
    exit_code: int,
    error: str,
) -> None:
    stage_state["status"] = "failed"
    stage_state["exit_code"] = exit_code
    stage_state["error"] = error
    stage_state["finished_at"] = datetime.now(timezone.utc).isoformat()
    state["last_error"] = error
    state["updated_at"] = stage_state["finished_at"]
    write_state_atomic(state, state_path)
    logger.error(f"Stage {stage_state['stage_type']}: {error}")


def _fail_postcondition(
    stage_state: dict[str, Any],
    state: dict[str, Any],
    state_path: Path,
    error: str,
) -> None:
    """Mark stage failed for a post-condition violation (output missing,
    validator failed, etc.) while preserving the real subprocess exit_code."""
    stage_state["status"] = "failed"
    stage_state["error"] = error
    stage_state["finished_at"] = datetime.now(timezone.utc).isoformat()
    state["last_error"] = error
    state["updated_at"] = stage_state["finished_at"]
    write_state_atomic(state, state_path)
    logger.error(f"Stage {stage_state['stage_type']}: {error}")


def _blocked_state(plan: dict[str, Any], plan_path: Path, reason: str) -> dict[str, Any]:
    """Return a runtime state for a blocked job. All attempts remain 0."""
    state = build_runtime_state(plan, str(plan_path))
    state["status"] = "blocked"
    state["last_error"] = reason
    return state
