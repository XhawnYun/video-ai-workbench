"""
Phase 2.6: Script Generation Agent — scene templates.

Category-specific scene blueprints for short-video structure.
"""

SCENE_TEMPLATES: dict[str, list[dict]] = {
    "科技": [
        {"shot_type": "close_up", "duration": 1.5, "emotion": "curiosity",
         "narration_pattern": "你还在用{problem}吗？", "visual": "手机/电脑屏幕特写"},
        {"shot_type": "medium", "duration": 3.0, "emotion": "surprise",
         "narration_pattern": "其实{fact}，99%的人都不知道", "visual": "对比画面/数据图表"},
        {"shot_type": "wide", "duration": 4.0, "emotion": "satisfaction",
         "narration_pattern": "试试{method}，效率提升{percent}%", "visual": "操作演示"},
        {"shot_type": "close_up", "duration": 2.0, "emotion": "trust",
         "narration_pattern": "收藏这个视频，以后用得上", "visual": "结果展示+CTA"},
    ],
    "旅行": [
        {"shot_type": "wide", "duration": 2.0, "emotion": "wonder",
         "narration_pattern": "{place}，一个来了就不想走的地方", "visual": "航拍全景"},
        {"shot_type": "medium", "duration": 3.5, "emotion": "joy",
         "narration_pattern": "从{start}出发，{duration}到达", "visual": "路线标注+景点"},
        {"shot_type": "close_up", "duration": 2.5, "emotion": "desire",
         "narration_pattern": "人均只要{budget}，吃住全包", "visual": "美食/住宿实拍"},
        {"shot_type": "wide", "duration": 2.0, "emotion": "inspiration",
         "narration_pattern": "这个周末就出发吧！", "visual": "日落/星空+CTA"},
    ],
    "美食": [
        {"shot_type": "close_up", "duration": 1.5, "emotion": "hunger",
         "narration_pattern": "一口下去，{description}", "visual": "食物特写慢镜头"},
        {"shot_type": "medium", "duration": 3.0, "emotion": "anticipation",
         "narration_pattern": "先{step1}，再{step2}", "visual": "制作过程"},
        {"shot_type": "close_up", "duration": 2.0, "emotion": "satisfaction",
         "narration_pattern": "看这个{detail}，绝了", "visual": "成品展示+细节"},
        {"shot_type": "medium", "duration": 1.5, "emotion": "warmth",
         "narration_pattern": "学会了记得交作业！", "visual": "分享+CTA"},
    ],
    "健身": [
        {"shot_type": "medium", "duration": 1.5, "emotion": "frustration",
         "narration_pattern": "练了{time}还没效果？可能这个动作做错了", "visual": "错误示范"},
        {"shot_type": "wide", "duration": 3.0, "emotion": "focus",
         "narration_pattern": "记住三个要点：{points}", "visual": "正确动作分解"},
        {"shot_type": "close_up", "duration": 2.0, "emotion": "confidence",
         "narration_pattern": "坚持{period}，你会看到变化", "visual": "对比效果"},
        {"shot_type": "medium", "duration": 1.5, "emotion": "encouragement",
         "narration_pattern": "点个赞，明天继续练！", "visual": "结束+CTA"},
    ],
}

# Default template for categories without specific templates
DEFAULT_TEMPLATE = [
    {"shot_type": "wide", "duration": 2.0, "emotion": "curiosity",
     "narration_pattern": "{hook_opening}", "visual": "开篇场景"},
    {"shot_type": "medium", "duration": 4.0, "emotion": "interest",
     "narration_pattern": "{main_content}", "visual": "主要内容"},
    {"shot_type": "close_up", "duration": 2.5, "emotion": "surprise",
     "narration_pattern": "{key_insight}", "visual": "亮点特写"},
    {"shot_type": "wide", "duration": 1.5, "emotion": "satisfaction",
     "narration_pattern": "关注我，每天一个{category}小技巧", "visual": "结尾CTA"},
]

HOOK_OPENINGS: dict[str, str] = {
    "疑问型": "你知道吗？{topic}其实可以很简单",
    "利益型": "学会这个{method}，轻松省下{budget}",
    "对比型": "{product_a} vs {product_b}，实测差距有多大？",
    "悬念型": "接下来我要说的，可能会改变你的认知",
    "故事型": "{time}前，我发现了一个惊人的秘密",
    "情绪型": "天哪！这个{thing}也太好用了吧！",
}

TRANSITIONS = ["cut", "fade", "slide_left", "zoom_blur", "flash", "crossfade"]
