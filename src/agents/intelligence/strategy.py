"""
Phase 2.5.4: Content Intelligence Agent — strategy synthesizer.

Converts aggregate insights into an actionable ContentStrategy.
"""

from __future__ import annotations

from datetime import datetime

from .models import ContentStrategy

# ── Audience templates by category ──
AUDIENCE_MAP: dict[str, dict[str, list[str]]] = {
    "科技": {
        "audience": ["25-40岁职场人群", "数码爱好者", "技术从业者"],
        "topics": ["效率工具", "AI应用", "硬件测评", "软件技巧"],
    },
    "旅行": {
        "audience": ["18-35岁年轻群体", "自由行爱好者", "摄影爱好者"],
        "topics": ["小众景点", "旅行攻略", "住宿测评", "拍照机位"],
    },
    "文旅": {
        "audience": ["25-45岁城市中产", "文化爱好者", "亲子家庭"],
        "topics": ["古镇探店", "非遗体验", "季节限定", "文化故事"],
    },
    "美食": {
        "audience": ["18-35岁吃货群体", "厨房新手", "探店爱好者"],
        "topics": ["隐藏小店", "懒人食谱", "地域美食", "减脂餐"],
    },
    "健身": {
        "audience": ["20-35岁健身人群", "减脂塑形需求者", "运动新手"],
        "topics": ["居家训练", "饮食搭配", "动作纠错", "装备测评"],
    },
    "数码": {
        "audience": ["20-35岁极客", "数码发烧友", "购机决策者"],
        "topics": ["新品首发", "性价比横评", "使用技巧", "避坑指南"],
    },
}

TITLE_TEMPLATES = [
    "「{topic}」3个你不知道的技巧",
    "用了{product}才知道，原来{benefit}这么简单",
    "{category}人必看！{count}个{adjective}的{thing}",
    "别再{action}了！试试这个{method}",
    "从0到1，手把手教你{topic}",
    "实测{count}款{product}，结果出乎意料",
    "为什么你的{thing}总是{problem}？答案在这里",
]

HOOK_TEMPLATES = [
    "🎯 开头直击痛点：「你是不是也遇到过{problem}？」",
    "📊 数据开场：「{percent}%的人都不知道这个方法」",
    "😱 反常识：「{fact}？其实真相是...」",
    "🎬 场景代入：「想象一下{scenario}...」",
    "🔍 悬念揭秘：「接下来我要说的，可能会颠覆你的认知」",
]


def synthesize_strategy(
    insights: dict,
    viral_data: dict,
    decon_data: dict,
) -> ContentStrategy:
    """Convert aggregate insights into a ContentStrategy."""
    now = datetime.now().isoformat()

    source_count = insights.get("source_count", 0)
    if source_count == 0:
        return ContentStrategy(
            source_summary={"viral_items": 0, "deconstructed_items": 0},
            generated_at=now,
        )

    # ── Determine top category ──
    top_cats = insights.get("top_categories", [])
    primary_cat = top_cats[0][0] if top_cats else "科技"
    cat_template = AUDIENCE_MAP.get(primary_cat, AUDIENCE_MAP["科技"])

    # ── Target audience ──
    target_audience = list(cat_template["audience"])

    # ── User pain points ──
    user_pain_points = [pp[0] for pp in insights.get("top_pain_points", [])[:3]]
    if not user_pain_points:
        user_pain_points = ["信息过载需要简化决策", "技能焦虑缺乏系统指导"]

    # ── Topic direction ──
    topic_direction = list(cat_template["topics"])
    # Add one more from second category if available
    if len(top_cats) > 1:
        cat2 = top_cats[1][0]
        t2 = AUDIENCE_MAP.get(cat2, {})
        extra = [t for t in t2.get("topics", []) if t not in topic_direction]
        if extra:
            topic_direction.append(extra[0])

    # ── Recommended titles ──
    recommended_titles = [
        tpl.format(
            topic=topic_direction[0] if topic_direction else primary_cat,
            product=primary_cat + "推荐",
            benefit="效率提升",
            category=primary_cat,
            count=3,
            adjective="好用",
            thing="工具",
            action="踩坑",
            method="方法",
            problem="不好用",
        )
        for tpl in TITLE_TEMPLATES[:4]
    ]

    # ── Recommended hooks ──
    top_hooks = insights.get("top_hooks", [])
    recommended_hooks = [h[0] for h in top_hooks[:2]] if top_hooks else ["悬念型", "疑问型"]
    hook_examples = [
        tpl.format(problem=user_pain_points[0] if user_pain_points else "效率低",
                   percent=90, fact="你以为的常识", scenario="忙碌的早晨")
        for tpl in HOOK_TEMPLATES[:3]
    ]

    # ── Recommended structure ──
    top_structures = insights.get("top_structures", [])
    recommended_structure = [
        f"经典三段式: {top_structures[0][0]}" if top_structures else "引入→展开→互动引导",
        "前3秒钩子 → 15秒信息递进 → 结尾CTA",
        "痛点提问 → 方法展示 → 成果验证 → 互动引导",
    ]

    # ── Emotion strategy ──
    top_emotions = [e[0] for e in insights.get("top_emotions", [])[:4]]
    emotion_strategy = [
        f"开篇情绪: {top_emotions[0] if top_emotions else '好奇/惊讶'}",
        f"中段情绪: {top_emotions[1] if len(top_emotions) > 1 else '期待递增'}",
        f"结尾情绪: {top_emotions[2] if len(top_emotions) > 2 else '满足感/分享冲动'}",
        "策略: 情绪曲线呈V形，开篇高点抓住注意力，中段平稳递进，结尾再次拉升",
    ]

    # ── Copy strategy ──
    top_formulas = insights.get("top_copy_formulas", [])
    copy_strategy = [
        f"主公式: {top_formulas[0][0]}" if top_formulas else "悬念标题+信息递进+行动号召",
        "标题: 15字以内，包含数字或情绪词",
        "前3秒: 必须回答'我为什么要看下去'",
        "中段: 每5秒一个信息点，保持密度",
        "结尾: 明确行动号召（点赞/收藏/关注）",
    ]

    return ContentStrategy(
        source_summary={
            "viral_items": viral_data.get("total_analyzed", 0),
            "deconstructed_items": decon_data.get("total_deconstructed", 0),
        },
        target_audience=target_audience,
        user_pain_points=user_pain_points,
        topic_direction=topic_direction,
        recommended_titles=recommended_titles,
        recommended_hooks=[f"{recommended_hooks[0]}型", f"{recommended_hooks[1] if len(recommended_hooks)>1 else '疑问'}型"],
        recommended_structure=recommended_structure,
        emotion_strategy=emotion_strategy,
        copy_strategy=copy_strategy,
        generated_at=now,
    )
