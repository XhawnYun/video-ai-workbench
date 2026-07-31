"""
Phase 2.6.1: Script Generation Agent — rewrite.

Applies improvement_points from ScriptEvaluation to enhance the script.
"""

from __future__ import annotations

import copy
from datetime import datetime

from .models import ScriptSchema


def rewrite_script(script: ScriptSchema, evaluation) -> ScriptSchema:
    """Create an improved version of the script based on evaluation feedback.

    Returns a new ScriptSchema with modifications applied.
    """
    ev = evaluation.to_dict() if hasattr(evaluation, 'to_dict') else evaluation
    improvements = ev.get("improvement_points", [])

    rewritten = copy.deepcopy(script)

    for imp in improvements:
        _apply_improvement(rewritten, imp)

    # Record optimization step with full round detail
    prev_score = rewritten.script_score
    new_score = ev.get("overall_score", 0)
    rewritten.script_score = new_score

    rewritten.optimization_history.append({
        "round": len(rewritten.optimization_history) + 1,
        "score_before": prev_score,
        "score_after": new_score,
        "evaluation": dict(ev),
        "improvement_points": list(improvements),
        "action": "rewrite_applied",
        "stopped_early": False,
        "optimized_at": datetime.now().isoformat(),
    })

    return rewritten


def _apply_improvement(script: ScriptSchema, imp: str) -> None:
    """Apply a single improvement suggestion."""
    imp_lower = imp.lower()

    if "钩子" in imp_lower and "短" in imp_lower and len(script.hook) < 15:
        script.hook = script.hook + "——这个方法你一定要试试！"
    elif "钩子" in imp_lower and "长" in imp_lower:
        script.hook = script.hook[:30]

    elif "场景数" in imp_lower and len(script.scenes) < 3:
        # Add a closing CTA scene
        script.scenes.append({
            "scene_id": len(script.scenes) + 1,
            "duration_sec": 2.0,
            "shot_type": "medium",
            "narration": "关注我，每天分享实用技巧！",
            "visual_instruction": "结尾CTA画面",
            "emotion": "trust",
            "transition": "fade",
        })
        script.duration += 2.0
        script.emotion_curve.append("trust")

    elif "节奏" in imp_lower or "时长" in imp_lower:
        # Normalize scene durations
        for s in script.scenes:
            dur = float(s.get("duration_sec", 3))
            if dur < 1.5:
                s["duration_sec"] = 2.0
            elif dur > 5:
                s["duration_sec"] = 4.0
        script.duration = sum(float(s.get("duration_sec",0)) for s in script.scenes)

    elif "情绪" in imp_lower and "单一" in imp_lower:
        if len(script.emotion_curve) >= 2:
            mid = len(script.emotion_curve) // 2
            if script.emotion_curve[mid] == script.emotion_curve[0]:
                script.emotion_curve[mid] = "anticipation"
                if mid < len(script.scenes):
                    script.scenes[mid]["emotion"] = "anticipation"

    elif "信息" in imp_lower or "时长过短" in imp_lower:
        # Expand narration in existing scenes
        for s in script.scenes:
            nar = s.get("narration", "")
            if len(nar) < 20:
                s["narration"] = nar + " 这个细节值得注意"
