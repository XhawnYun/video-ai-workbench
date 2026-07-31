"""
Phase 2.6: Script Generation Agent — generator.

Orchestrates: load strategy → search memory → apply templates → generate script.
"""

from __future__ import annotations

import random
from datetime import datetime
from pathlib import Path
from typing import Any

from loguru import logger

from .models import Scene, ScriptSchema
from .planner import plan_scenes, build_voiceover
from .templates import HOOK_OPENINGS, TRANSITIONS


def generate_script(
    strategy_data: dict[str, Any] | None = None,
    memory_results: list[dict[str, Any]] | None = None,
    category: str | None = None,
    hook_type: str | None = None,
) -> ScriptSchema | None:
    """Generate a complete ScriptSchema from strategy + memory + templates.

    Returns None if insufficient input data.
    """
    strategy = strategy_data or {}
    memories = memory_results or []

    # Determine category from strategy or memory
    if not category:
        cats = strategy.get("topic_direction", [])
        if not cats and memories:
            cats = [m.get("category", "科技") for m in memories[:1]]
        category = cats[0] if cats else "科技"

    # Determine hook type
    if not hook_type:
        hooks = strategy.get("recommended_hooks", [])
        if not hooks and memories:
            hooks = [m.get("hook_pattern", "悬念型") for m in memories[:1]]
        hook_type = hooks[0] if hooks else "悬念型"
        if hook_type.endswith("型"):
            pass  # already formatted
        elif "型" not in hook_type:
            hook_type = hook_type + "型" if not hook_type.endswith("型") else hook_type

    # Generate scenes
    scenes, emotion_curve = plan_scenes(strategy, memories, category, hook_type)

    # Build voiceover
    voiceover = build_voiceover(scenes)

    # Build title
    titles = strategy.get("recommended_titles", [])
    title = titles[0] if titles else f"「{category}」{hook_type}钩子·短视频脚本"

    # Build hook opening text
    hook_opening = HOOK_OPENINGS.get(hook_type, HOOK_OPENINGS["悬念型"])
    hook_text = hook_opening.format(
        topic=category, method="这个方法", budget="500",
        product_a="A", product_b="B", time="三天前", thing=category,
    )

    # Build editing instruction
    total_dur = sum(s.duration_sec for s in scenes)
    editing = (
        f"总时长: {total_dur:.0f}秒 | "
        f"节奏: {category}类标准 | "
        f"转场: {'→'.join(s.transition for s in scenes if s.transition != 'none')} | "
        f"字幕: 底部半透明底+白字 | "
        f"BGM: {category}类推荐BGM"
    )

    return ScriptSchema(
        title=title,
        hook=hook_text,
        target_audience=strategy.get("target_audience", []) or [f"{category}爱好者"],
        pain_point=(strategy.get("user_pain_points", []) or ["信息焦虑"])[0],
        duration=round(total_dur, 1),
        scenes=[s.to_dict() for s in scenes],
        voiceover=voiceover,
        visual_instruction=f"每个镜头匹配对应场景，保持{category}类视觉风格一致性",
        editing_instruction=editing,
        emotion_curve=emotion_curve,
        copy_formula=strategy.get("copy_strategy", [""])[0] if strategy.get("copy_strategy") else "",
        source_strategy="intelligence_report",
        source_memories=[m.get("title", "")[:40] for m in memories[:3]],
        generated_at=datetime.now().isoformat(),
    )
