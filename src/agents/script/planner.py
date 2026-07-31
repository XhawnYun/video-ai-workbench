"""
Phase 2.6: Script Generation Agent — scene planner.

Structures scenes with timing, narration, and visual instructions
based on strategy + memory patterns.
"""

from __future__ import annotations

from .templates import (
    SCENE_TEMPLATES, DEFAULT_TEMPLATE, HOOK_OPENINGS, TRANSITIONS,
)
from .models import Scene


def plan_scenes(
    strategy: dict,
    memories: list[dict],
    category: str = "科技",
    hook_type: str = "悬念型",
) -> tuple[list[Scene], list[str]]:
    """Create a scene plan from strategy and memory patterns.

    Returns (scenes, emotion_curve).
    """
    templates = SCENE_TEMPLATES.get(category, DEFAULT_TEMPLATE)
    scenes: list[Scene] = []
    emotion_curve: list[str] = []

    # Fill template values from strategy context
    topic = (strategy.get("topic_direction", [category]) or [category])[0]
    pain = (strategy.get("user_pain_points", ["信息焦虑"]) or ["信息焦虑"])[0]
    titles = strategy.get("recommended_titles", []) or [f"{category}必看"]
    hooks = strategy.get("recommended_hooks", []) or [hook_type]

    # Build context dict for narration interpolation
    ctx = {
        "category": category,
        "topic": topic,
        "problem": pain,
        "place": topic,
        "start": "市中心",
        "duration": "30分钟",
        "budget": "500元",
        "description": "惊艳",
        "step1": "准备",
        "step2": "操作",
        "detail": "细节",
        "time": "三天前",
        "period": "一周",
        "fact": "这个技巧可以省下一半时间",
        "method": "这个方法",
        "percent": "80",
        "points": "姿势/呼吸/频率",
        "product_a": "方法A",
        "product_b": "方法B",
        "hook_opening": hook_type,
        "main_content": f"关于{topic}的核心技巧",
        "key_insight": f"关键在于{pain}的解决方案",
        "thing": topic,
        "name": topic,
    }

    # Override with memory insights where available
    for mem in memories[:3]:
        if mem.get("pain_point"):
            ctx["problem"] = mem["pain_point"]
        if mem.get("recommendation"):
            ctx["key_insight"] = mem["recommendation"][:60]

    total_dur = 0.0
    for i, tmpl in enumerate(templates):
        narration = tmpl["narration_pattern"].format(**ctx)
        scene = Scene(
            scene_id=i + 1,
            duration_sec=round(tmpl["duration"], 1),
            shot_type=tmpl["shot_type"],
            narration=narration,
            visual_instruction=tmpl["visual"].format(**ctx) if "{" in tmpl["visual"] else tmpl["visual"],
            emotion=tmpl["emotion"],
            transition=TRANSITIONS[i % len(TRANSITIONS)] if i > 0 else "none",
        )
        scenes.append(scene)
        total_dur += scene.duration_sec
        emotion_curve.append(f"{scene.emotion}")

    return scenes, emotion_curve


def build_voiceover(scenes: list[Scene]) -> str:
    """Concatenate scene narrations into a full voiceover script."""
    lines = []
    for scene in scenes:
        lines.append(f"[Scene {scene.scene_id}] ({scene.emotion}) {scene.narration}")
    return "\n\n".join(lines)
