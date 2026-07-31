"""
Phase 2.5.3: Viral Deconstruction Agent — pattern analysis.

Rules-based engine that maps metrics, scores, and titles to
deconstruction insights without LLM calls.
"""

from __future__ import annotations

from typing import Any

# ── Hook pattern detection ──
HOOK_KEYWORDS: dict[str, list[str]] = {
    "疑问型": ["为什么", "怎么", "如何", "是什么"],
    "利益型": ["免费", "省下", "白嫖", "福利", "薅羊毛"],
    "对比型": ["vs", "对比", "差别", "区别", "测评"],
    "悬念型": ["结尾", "最后", "反转", "没想到", "居然"],
    "故事型": ["经历", "故事", "回忆", "那天", "当年"],
    "情绪型": ["震惊", "泪目", "笑死", "天哪", "绝了", "感动"],
}


def detect_hook_pattern(title: str) -> str:
    for hook_type, keywords in HOOK_KEYWORDS.items():
        for kw in keywords:
            if kw in title:
                return hook_type
    return "悬念型"  # default


# ── Opening strategy ──
def detect_opening_strategy(title: str, metrics: dict[str, Any]) -> str:
    views = metrics.get("views", 0)
    if views > 200000:
        return "黄金3秒——高播放验证了开篇吸引力"
    if any(kw in title for kw in ["震惊", "居然", "没想到"]):
        return "反常识开篇——用意外制造好奇"
    if any(kw in title for kw in ["为什么", "怎么", "教程"]):
        return "痛点提问——直击用户困惑"
    return "悬念铺垫——逐步揭示信息"


# ── Content structure ──
def detect_structure(title: str, category: str, metrics: dict[str, Any]) -> list[str]:
    structures = ["引入(2s)"]
    comment_ratio = metrics.get("comments", 0) / max(metrics.get("views", 1), 1)

    if category in ("科技", "数码"):
        structures.append("参数对比/演示(8s)")
        structures.append("实测验证(6s)")
    elif category in ("旅行", "文旅"):
        structures.append("场景呈现(6s)")
        structures.append("沉浸体验(8s)")
    elif category in ("美食", "健身"):
        structures.append("过程展示(6s)")
        structures.append("成果对比(6s)")
    else:
        structures.append("内容展开(8s)")
        structures.append("亮点放大(6s)")

    if comment_ratio > 0.01:
        structures.append("互动引导(4s)")  # high comment engagement
    else:
        structures.append("总结收尾(3s)")

    return structures


# ── Emotion pattern ──
def detect_emotion_pattern(title: str, viral_score: float) -> list[str]:
    emotions = []
    if any(kw in title for kw in ["震惊", "绝了", "天哪", "居然", "反转"]):
        emotions.append("开篇: 惊讶/好奇")
    elif any(kw in title for kw in ["感动", "泪目", "温暖"]):
        emotions.append("开篇: 温情/感动")
    else:
        emotions.append("开篇: 中性/好奇")

    if viral_score > 60:
        emotions.append("中段: 期待递增")
    if viral_score > 80:
        emotions.append("结尾: 满足感/分享冲动")

    return emotions


# ── Pain point detection ──
def detect_pain_point(title: str, category: str) -> str:
    pain_map: dict[str, str] = {
        "科技": "信息过载，需要简化的选购指南",
        "数码": "新品太多，不知道哪个值得买",
        "旅行": "想去但不知道怎么安排行程",
        "文旅": "跟风打卡却深度体验不足",
        "美食": "想吃但不会做/找不到好店",
        "健身": "坚持不下来，看不到效果",
    }
    if any(kw in title for kw in ["省钱", "免费", "便宜", "性价比"]):
        return "消费决策焦虑——想要好东西但不想花冤枉钱"
    if any(kw in title for kw in ["教程", "技巧", "方法"]):
        return "技能焦虑——想学会但缺乏系统指导"
    return pain_map.get(category, "信息需求——想了解但缺乏可靠来源")


# ── Copy formula ──
def detect_copy_formula(hook_type: str, title: str) -> str:
    formulas: dict[str, str] = {
        "疑问型": "提问+解法暗示+行动号召",
        "利益型": "承诺利益+限时感+具体路径",
        "对比型": "A vs B悬念+实测数据+结论推荐",
        "悬念型": "悬念标题+信息递进+结尾反转",
        "故事型": "人物引入+冲突展开+感悟收尾",
        "情绪型": "情绪标题+高能量开头+共鸣收尾",
    }
    return formulas.get(hook_type, "悬念标题+信息递进+行动号召")
