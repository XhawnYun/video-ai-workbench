"""
Phase 2.4.4A: Job Plan data models.

Immutable data structures for production job plans.
Never executes any stage — only describes what would run.
"""

from __future__ import annotations

import sys
import uuid
import hashlib
import json
from pathlib import Path
from typing import Any

JOB_SCHEMA = "2.4.4a"

# Domains that can be declared via CLI (all accepted as valid input).
DECLARED_DOMAINS = {
    "travel_scenery",
    "short_drama",
    "fitness",
    "product_showcase",
}

# Domains that actually have an asset domain mapping.
# Anything not in this set has executable=false for storyboard_adapter+.
EXECUTABLE_DOMAIN_MAPPING = {
    "travel_scenery": "scenery",
    "short_drama": "short_drama",
    "fitness": "fitness",
}

STAGE_TYPES = [
    "blueprint_extract",
    "script_mapping",
    "storyboard_adapter",
    "retrieval_plan",
    "asset_binding",
    "bound_render",
    "manifest_validation",
]

STAGE_NAMES = {
    "blueprint_extract": "参考蓝图提取",
    "script_mapping": "脚本映射",
    "storyboard_adapter": "蓝图分镜适配",
    "retrieval_plan": "检索计划",
    "asset_binding": "素材绑定",
    "bound_render": "绑定渲染",
    "manifest_validation": "渲染清单验证",
}

STAGE_DEPENDS = {
    "blueprint_extract": [],
    "script_mapping": ["blueprint_extract"],
    "storyboard_adapter": ["script_mapping"],
    "retrieval_plan": ["storyboard_adapter"],
    "asset_binding": ["retrieval_plan"],
    "bound_render": ["asset_binding"],
    "manifest_validation": ["bound_render"],
}

_DEPENDENT_STAGES: dict[str, list[str]] = {
    "blueprint_extract": ["script_mapping", "storyboard_adapter", "retrieval_plan", "asset_binding", "bound_render", "manifest_validation"],
    "script_mapping": ["storyboard_adapter", "retrieval_plan", "asset_binding", "bound_render", "manifest_validation"],
    "storyboard_adapter": ["retrieval_plan", "asset_binding", "bound_render", "manifest_validation"],
    "retrieval_plan": ["asset_binding", "bound_render", "manifest_validation"],
    "asset_binding": ["bound_render", "manifest_validation"],
    "bound_render": ["manifest_validation"],
    "manifest_validation": [],
}


def create_job_id() -> str:
    return "job_" + uuid.uuid4().hex[:12]


def create_job_fingerprint(
    content_domain: str,
    quality_profile: str,
    strict: bool,
    analysis_report: str,
    script_input: str,
    output_root: str,
    source_video: str = "",
    asset_search_context: dict[str, Any] | None = None,
) -> str:
    """Deterministic fingerprint from user-provided inputs only.
    Does NOT include: job_id, created_at, job_root, temp paths, random values.
    """
    payload: dict[str, Any] = {
        "schema": JOB_SCHEMA,
        "content_domain": content_domain,
        "quality_profile": quality_profile,
        "strict_binding": strict,
        "analysis_report": str(Path(analysis_report).resolve()),
        "script_input": str(Path(script_input).resolve()),
        "output_root": str(Path(output_root).resolve()),
        "source_video": str(Path(source_video).resolve()) if source_video else "",
    }
    if asset_search_context is not None:
        payload["asset_search_context"] = asset_search_context
    fp = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return "jfp_" + hashlib.sha256(fp.encode()).hexdigest()[:16]


def make_command_argv(*args: str) -> list[str]:
    """Build a command_argv list using the current Python interpreter
    and the project's run.py absolute path."""
    return [
        sys.executable,
        str(Path(__file__).resolve().parent.parent.parent / "run.py"),
        "blueprint",
        *args,
    ]


def argv_to_command_string(argv: list[str]) -> str:
    """Render an argv list as a PowerShell-friendly command string."""
    parts = [f'"{a}"' if " " in a or "\\" in a else a for a in argv]
    return " ".join(parts)


def build_stage(
    stage_type: str,
    status: str,
    inputs: dict[str, str],
    outputs: dict[str, str],
    depends_on: list[str],
    command_argv: list[str],
    input_ids: list[str],
    expected_output_id: str,
    blocking_reason: str = "",
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "stage_id": f"{stage_type}_stage",
        "stage_type": stage_type,
        "status": status,
        "depends_on": list(depends_on),
        "command": argv_to_command_string(command_argv),
        "command_argv": list(command_argv),
        "inputs": dict(inputs),
        "outputs": dict(outputs),
        "input_ids": list(input_ids),
        "expected_output_id": expected_output_id,
        "can_resume": False,
        "blocking_reason": blocking_reason,
        "warnings": list(warnings or []),
    }


def block_downstream_stages(stages: list[dict], from_stage_type: str, reason: str) -> list[dict]:
    """Mark all downstream stages as blocked."""
    downstream = _DEPENDENT_STAGES.get(from_stage_type, [])
    for s in stages:
        if s["stage_type"] in downstream:
            if s["status"] == "ready":
                s["status"] = "blocked"
                s["blocking_reason"] = reason
    return stages
