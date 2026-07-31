"""
Phase 2.6.1: Script Generation Agent — critic.

Scores scripts across hook/structure/emotion/retention dimensions.
"""

from __future__ import annotations

import re
from datetime import datetime

from .models import ScriptEvaluation


def evaluate_script(script) -> ScriptEvaluation:
    """Score a ScriptSchema and return ScriptEvaluation.

    Rules-based, no LLM call. Scores from metrics + heuristics.
    """
    sd = script.to_dict() if hasattr(script, 'to_dict') else script
    improvements: list[str] = []

    # ── Hook score (0-100) ──
    hook = str(sd.get("hook", ""))
    hook_score = _score_hook(hook, improvements)

    # ── Structure score (0-100) ──
    scenes = sd.get("scenes", [])
    structure_score = _score_structure(scenes, improvements)

    # ── Emotion score (0-100) ──
    emotion_curve = sd.get("emotion_curve", [])
    emotion_score = _score_emotion(emotion_curve, improvements)

    # ── Retention risk ──
    dur = float(sd.get("duration", 0))
    retention_risk = _assess_retention(dur, scenes, improvements)

    overall = round(hook_score * 0.35 + structure_score * 0.35 + emotion_score * 0.30, 1)

    return ScriptEvaluation(
        hook_score=round(hook_score, 1),
        structure_score=round(structure_score, 1),
        emotion_score=round(emotion_score, 1),
        retention_risk=retention_risk,
        overall_score=overall,
        improvement_points=improvements,
        evaluated_at=datetime.now().isoformat(),
    )


def _score_hook(hook: str, improvements: list[str]) -> float:
    score = 50.0
    if len(hook) < 5:
        score -= 20
        improvements.append("钩子太短，建议增加到15字以上")
    if len(hook) > 40:
        score -= 10
        improvements.append("钩子过长，建议精简到30字以内")
    if any(kw in hook for kw in ["你知道吗", "为什么", "怎么", "如何"]):
        score += 15
    if any(kw in hook for kw in ["震惊", "天哪", "绝了", "居然"]):
        score += 10
    if re.search(r'\d+', hook):
        score += 10
    if len(hook) >= 15:
        score += 5
    return max(0, min(100, score))


def _score_structure(scenes: list, improvements: list[str]) -> float:
    if not scenes:
        improvements.append("脚本没有场景定义")
        return 10.0
    score = 60.0
    if len(scenes) < 3:
        score -= 25
        improvements.append(f"场景数过少({len(scenes)}), 建议至少3个场景")
    elif len(scenes) >= 4:
        score += 15
    durations = [float(s.get("duration_sec", 0)) for s in scenes]
    if durations:
        avg_dur = sum(durations) / len(durations)
        if avg_dur < 1.5:
            score -= 10
            improvements.append(f"平均镜头时长过短({avg_dur:.1f}s)，节奏可能过快")
        elif avg_dur > 5.0:
            score -= 10
            improvements.append(f"平均镜头时长过长({avg_dur:.1f}s)，观众可能流失")
        else:
            score += 10
    total_dur = sum(durations)
    if total_dur < 6:
        score -= 15
        improvements.append(f"总时长过短({total_dur:.0f}s)，信息密度不足")
    elif 8 <= total_dur <= 20:
        score += 10
    return max(0, min(100, score))


def _score_emotion(curve: list[str], improvements: list[str]) -> float:
    if not curve:
        improvements.append("未定义情绪曲线")
        return 30.0
    score = 55.0
    unique = len(set(curve))
    if unique >= 3:
        score += 20
    elif unique == 1:
        score -= 20
        improvements.append("情绪单一，建议增加情绪变化(好奇→期待→满足)")
    if curve[0] in ("curiosity", "surprise", "wonder"):
        score += 10
    if curve[-1] in ("satisfaction", "inspiration", "trust", "encouragement"):
        score += 10
    return max(0, min(100, score))


def _assess_retention(dur: float, scenes: list, improvements: list[str]) -> str:
    if dur > 20:
        improvements.append("总时长>20s，移动端完播率风险高")
        return "high"
    elif dur < 6:
        improvements.append("总时长<6s，可能无法充分展开内容")
        return "medium"
    else:
        return "low"
