"""
Phase 2.8A: Agent-to-Blueprint Bridge — CLI entry points.

Registered in run.py under the 'agent-job' top-level command.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .models import AgentProductionRequest, CompilationResult
from .compiler import compile_from_files
from .validator import validate_request


def _print_and_exit(obj: CompilationResult | dict, exit_code: int = 0) -> None:
    """Print JSON to stdout and exit."""
    if isinstance(obj, CompilationResult):
        obj = obj.to_dict()
    print(json.dumps(obj, ensure_ascii=False, indent=2))
    sys.exit(exit_code)


def cmd_agent_job_compile(args) -> None:
    """agent-job compile — convert Agent outputs to Blueprint storyboard."""
    # ── Load script ──
    script_path = Path(args.script)
    if not script_path.exists():
        print(f"[ERROR] Script file not found: {script_path}", file=sys.stderr)
        sys.exit(2)
    try:
        script = json.loads(script_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"[ERROR] Invalid JSON in script file: {e}", file=sys.stderr)
        sys.exit(2)

    # ── Quick pre-validation ──
    from .models import BridgeValidationError
    temp_req = AgentProductionRequest(
        script=script,
        content_domain=args.content_domain,
    )
    valid, errs = validate_request(temp_req)
    if not valid:
        print(f"[ERROR] Input validation failed:", file=sys.stderr)
        for e in errs:
            print(f"  - {e}", file=sys.stderr)
        sys.exit(1)

    # ── Compile ──
    try:
        result = compile_from_files(
            script_path=args.script,
            strategy_path=args.strategy,
            video_analysis_path=getattr(args, "video_analysis", None),
            content_domain=args.content_domain,
            platform=getattr(args, "platform", "") or "",
            quality_profile=getattr(args, "quality", "quick_preview") or "quick_preview",
            output_dir=args.output if hasattr(args, "output") and args.output else None,
            dry_run=args.dry_run,
        )
    except BridgeValidationError as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"[ERROR] Compilation failed: {e}", file=sys.stderr)
        sys.exit(3)

    if not result.valid:
        print(f"[ERROR] Compilation produced errors:", file=sys.stderr)
        for err in result.errors:
            print(f"  - {err}", file=sys.stderr)
        sys.exit(3)

    if result.dry_run:
        print("[DRY-RUN] Compilation would succeed with the following plan:")
        _print_and_exit(result)
    else:
        print(f"[OK] Compilation {result.compilation_id} complete")
        print(f"  Blueprint storyboard: {result.blueprint_storyboard_path}")
        print(f"  Artifacts: {len(result.artifacts)}")
        sys.exit(0)


def cmd_agent_job_inspect(args) -> None:
    """agent-job inspect — print CompilationResult summary."""
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"[ERROR] File not found: {input_path}", file=sys.stderr)
        sys.exit(2)

    try:
        data = json.loads(input_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"[ERROR] Invalid JSON: {e}", file=sys.stderr)
        sys.exit(2)

    print(f"Compilation ID:        {data.get('compilation_id', '?')}")
    print(f"Valid:                 {data.get('valid', False)}")
    print(f"Artifacts:             {len(data.get('artifacts', []))}")
    print(f"Warnings:              {len(data.get('warnings', []))}")
    print(f"Errors:                {len(data.get('errors', []))}")
    req = data.get("request_summary", {})
    print(f"Title:                 {req.get('title', '?')}")
    print(f"Scenes:                {req.get('scene_count', '?')}")
    print(f"Total Duration:        {req.get('total_duration', '?')}s")
    print(f"Content Domain:        {req.get('content_domain', '?')}")
    print(f"Platform:              {req.get('platform', '?')}")
    print(f"Source trail keys:     {len(data.get('source_trail', {}))}")

    for a in data.get("artifacts", []):
        print(f"  [{a.get('stage','?')}] {a.get('name','?')}  sha256={a.get('sha256','?')[:12]}")

    if data.get("warnings"):
        print(f"\nWarnings:")
        for w in data["warnings"]:
            print(f"  - {w}")
    if data.get("errors"):
        print(f"\nErrors:")
        for e in data["errors"]:
            print(f"  - {e}")

    sys.exit(0)


def cmd_agent_job_validate(args) -> None:
    """agent-job validate — verify compilation result or storyboard."""
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"[ERROR] File not found: {input_path}", file=sys.stderr)
        sys.exit(2)

    try:
        data = json.loads(input_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"[ERROR] Invalid JSON: {e}", file=sys.stderr)
        sys.exit(2)

    # If it's a CompilationResult, validate the result
    if "compilation_id" in data and "blueprint_storyboard_path" in data:
        from .validator import validate_compilation
        result = CompilationResult.from_dict(data)
        ok, errs = validate_compilation(result)
    else:
        # Assume it's a storyboard — check basic structure
        ok, errs = _validate_storyboard_structure(data)

    if ok:
        print("Validation: PASS")
        sys.exit(0)
    else:
        print("Validation: FAIL")
        for e in errs:
            print(f"  - {e}")
        sys.exit(1)


def _validate_storyboard_structure(data: dict) -> tuple[bool, list[str]]:
    """Lightweight storyboard structure check."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return False, ["not a JSON object"]
    storyboard = data.get("storyboard", data.get("shots", []))
    if not storyboard:
        errors.append("storyboard: empty or missing")
    else:
        for i, s in enumerate(storyboard):
            if not s.get("shot_id") and not s.get("scene_id"):
                errors.append(f"storyboard[{i}]: missing shot_id or scene_id")
            if not s.get("narration") and not s.get("narration_text"):
                errors.append(f"storyboard[{i}]: missing narration")
            dur = s.get("duration_sec", s.get("duration", 0))
            if float(dur) <= 0:
                errors.append(f"storyboard[{i}]: duration_sec <= 0")
    return len(errors) == 0, errors


# External registration helper — called from run.py
def register_agent_job_commands(subparsers) -> None:
    """Register agent-job subcommands on the given subparsers object."""
    import argparse

    p_aj = subparsers.add_parser("agent-job", help="Agent-to-Blueprint Bridge")
    p_aj_sub = p_aj.add_subparsers(dest="action")

    # compile
    p_compile = p_aj_sub.add_parser("compile", help="Compile Agent outputs to Blueprint storyboard")
    p_compile.add_argument("--script", "-s", required=True, help="ScriptSchema JSON path")
    p_compile.add_argument("--strategy", default=None, help="ContentStrategy JSON path (optional)")
    p_compile.add_argument("--video-analysis", default=None, help="VideoBlueprint JSON path (optional)")
    p_compile.add_argument("--content-domain", required=True,
                           choices=["travel_scenery", "short_drama", "fitness", "product_showcase"],
                           help="Content domain")
    p_compile.add_argument("--platform", default=None, help="Target platform (douyin/xiaohongshu)")
    p_compile.add_argument("--quality", default="quick_preview",
                           choices=["quick_preview", "review", "final"],
                           help="Quality profile")
    p_compile.add_argument("--output", "-o", default=None, help="Output directory")
    p_compile.add_argument("--dry-run", action="store_true", help="Validate only, no file writes")
    p_compile.set_defaults(func=cmd_agent_job_compile)

    # inspect
    p_inspect = p_aj_sub.add_parser("inspect", help="Inspect a CompilationResult")
    p_inspect.add_argument("--input", "-i", required=True, help="CompilationResult JSON path")
    p_inspect.set_defaults(func=cmd_agent_job_inspect)

    # validate
    p_validate = p_aj_sub.add_parser("validate", help="Validate compilation or storyboard")
    p_validate.add_argument("--input", "-i", required=True, help="CompilationResult or storyboard JSON path")
    p_validate.set_defaults(func=cmd_agent_job_validate)
