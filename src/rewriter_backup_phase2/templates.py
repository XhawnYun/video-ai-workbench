"""
模板库 — 文案模板、分镜模板、滤镜预设、BGM 推荐。

职责：
    1. 提供按领域（nick）分类的文案模板
    2. 提供按情绪/节奏的分镜模板
    3. 滤镜预设和 BGM 推荐映射表
    4. 同义词替换词典（LLM 不可用时的降级方案）
    5. 各平台（抖音/小红书）的差异化模板参数

输入：领域标签 + 风格标签
输出：模板字符串 / 参数配置 dict

所有模板均为只读常量，不包含业务逻辑。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from loguru import logger


# ═══════════════════════════════════════════════════════════════════════════
# 1. 文案模板（按领域分类）
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class ScriptTemplate:
    """单条文案模板。

    Attributes:
        name: 模板名称.
        nick: 适用领域.
        hook_pattern: 钩子句式（包含 {topic} / {number} / {emotion} 占位符）.
        pain_point_pattern: 痛点句式.
        solution_pattern: 方案句式.
        cta_pattern: 行动号召句式.
        tone: 语气标签.
        example: 完整示例文案.
    """

    name: str
    nick: str = "通用"
    hook_pattern: str = ""
    pain_point_pattern: str = ""
    solution_pattern: str = ""
    cta_pattern: str = ""
    tone: str = "口语化"
    example: str = ""


# ── 内置模板库 ──────────────────────────────────────────────────

BUILTIN_SCRIPT_TEMPLATES: list[ScriptTemplate] = [
    # ── 科技数码 ──
    ScriptTemplate(
        name="悬念揭秘",
        nick="科技数码",
        hook_pattern="你知道吗？{number}%的人都在用错{topic}！",
        pain_point_pattern="每次{topic}的时候，你是不是也{emotion}？",
        solution_pattern="其实只需要一个{adj}的{tool}，就能彻底{result}。",
        cta_pattern="赶紧点赞收藏，评论区告诉我你的{topic}心得！",
        tone="口语化",
        example="你知道吗？90%的人都在用错手机充电方式！每次充电的时候，你是不是也觉得电池越来越不耐用？其实只需要一个简单的设置，就能让电池寿命延长一倍。赶紧点赞收藏，评论区告诉我你的手机续航！",
    ),
    ScriptTemplate(
        name="数字冲击",
        nick="科技数码",
        hook_pattern="{number}个{topic}神器，第{num}个直接封神！",
        pain_point_pattern="你是不是还在用{old_way}？太浪费{topic}了！",
        solution_pattern="试试这{number}个{tool}，效率直接翻{multiplier}倍。",
        cta_pattern="关注我，每天分享{topic}干货！",
        tone="冲击感",
        example="3个办公神器，第2个直接封神！你是不是还在用传统方式做PPT？太浪费时间了！试试这3个工具，效率直接翻3倍。关注我，每天分享办公干货！",
    ),
    ScriptTemplate(
        name="对比实测",
        nick="科技数码",
        hook_pattern="{product_a} vs {product_b}，实测差距有多大？",
        pain_point_pattern="花了{price}买{product_a}，结果{problem}？",
        solution_pattern="实测{product_b}在{dimension}上完全碾压。",
        cta_pattern="你觉得哪个更值？评论区告诉我！",
        tone="专业感",
        example="iPhone 16 vs 小米15，实测差距有多大？花了一万买iPhone，结果续航还不如三千的安卓？实测小米15在续航和快充上完全碾压。你觉得哪个更值？评论区告诉我！",
    ),
    ScriptTemplate(
        name="避坑指南",
        nick="科技数码",
        hook_pattern="千万别买这{number}种{topic}！我已经踩坑了！",
        pain_point_pattern="看起来不错，买回来才发现{problem}。",
        solution_pattern="真正好用的{topic}，应该满足{criteria}这{num}点。",
        cta_pattern="转发给要买{topic}的朋友，省下冤枉钱！",
        tone="分享感",
        example="千万别买这3种机械键盘！我已经踩坑了！看起来颜值高，买回来才发现键帽打油、轴体弹簧音。真正好用的机械键盘，应该满足热插拔、PBT键帽、Gasket结构这3点。转发给要买键盘的朋友，省下冤枉钱！",
    ),

    # ── 美食 ──
    ScriptTemplate(
        name="隐藏吃法",
        nick="美食",
        hook_pattern="原来{topic}还能这样吃！{number}年白吃了！",
        pain_point_pattern="你是不是只知道{topic}的{common_way}？太亏了！",
        solution_pattern="试试这个{adj}做法，{texture}到爆！",
        cta_pattern="学会的评论区扣1，没学会的收藏多看几遍！",
        tone="口语化",
        example="原来泡面还能这样吃！20年白吃了！你是不是只知道泡面用开水泡？太亏了！试试这个炒泡面的做法，Q弹到爆！学会的评论区扣1，没学会的收藏多看几遍！",
    ),

    # ── 美妆 ──
    ScriptTemplate(
        name="妆前妆后",
        nick="美妆",
        hook_pattern="{topic}前后对比，这真的是同一个人？",
        pain_point_pattern="你是不是也觉得{topic}特别难？每次都{problem}？",
        solution_pattern="掌握这{number}个技巧，{topic}直接开挂。",
        cta_pattern="你最喜欢哪个步骤？评论区告诉我！",
        tone="共鸣感",
        example="画眉前后对比，这真的是同一个人？你是不是也觉得画眉特别难？每次都画成蜡笔小新？掌握这3个技巧，画眉直接开挂。你最喜欢哪个步骤？评论区告诉我！",
    ),
]

# ── 同义词替换词典（LLM 降级方案）───────────────────────────────

SYNONYM_MAP: dict[str, str] = {
    # 动词
    "问题": "痛点", "解决": "搞定", "方法": "技巧", "发现": "察觉",
    "提升": "增强", "效率": "效能", "工作": "办公", "时间": "精力",
    "学习": "掌握", "分享": "公开", "使用": "运用", "选择": "挑选",
    # 形容词
    "好用": "实用", "厉害": "强大", "简单": "轻松", "快速": "极速",
    "免费": "零成本", "必备": "刚需", "重要": "关键", "完美": "极致",
    # 名词
    "产品": "工具", "推荐": "安利", "技巧": "窍门", "神器": "利器",
    "教程": "指南", "干货": "精华", "福利": "惊喜", "赚钱": "变现",
    # 短语
    "你知道吗": "告诉你个秘密",
    "千万别": "一定别",
    "赶紧": "马上",
}

# ── 降级模板句式（无 LLM 时拼装用）─────────────────────────────

FALLBACK_SENTENCE_TEMPLATES: dict[str, list[str]] = {
    "hook": [
        "你知道吗？{hook}！",
        "别再{problem}了，这个方法真的香！",
        "我用了{number}{unit}才发现，原来这么简单！",
        "{number}%的人都不知道的隐藏技巧！",
        "告诉你个秘密：{hook}！",
    ],
    "pain_point": [
        "每次{action}的时候，你是不是也{emotion}？",
        "你是不是也有这样的困扰：{problem}？",
        "说实话，{problem}这个问题困扰我很久了。",
        "最让人崩溃的是{problem}！",
    ],
    "solution": [
        "其实只需要一个{adj}的方法，就能彻底{result}。",
        "用了这个{tool}之后，我的{metric}直接起飞。",
        "这个方法的核心在于把{complex}拆解成{simple}。",
        "秘诀就是{secret}，真的超级简单。",
    ],
    "social_proof": [
        "我已经{experience}了，效果真的太明显了！",
        "身边的朋友都在用，反馈超级好！",
        "数据说话：{number}%的用户表示{result}。",
        "你看，这是{evidence}，是不是完全不一样？",
    ],
    "cta": [
        "赶紧点赞收藏，下次用得到！",
        "评论区告诉我你的想法，我们下期见！",
        "关注我，每天分享一个{topic}干货！",
        "觉得有用的双击屏幕，让更多人看到！",
    ],
}


# ═══════════════════════════════════════════════════════════════════════════
# 2. 分镜模板（按景别 / 情绪分类）
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class ShotPreset:
    """单条分镜预设。

    Attributes:
        name: 预设名称.
        shot_type: 景别.
        camera_motion: 运镜建议.
        composition: 构图建议.
        suggested_duration_range: 建议时长范围 (min, max) 秒.
        emotion_fit: 适合的情绪标签.
        filter_preset: 推荐滤镜.
        description: 使用场景描述.
    """

    name: str
    shot_type: str = "medium"
    camera_motion: str = "static"
    composition: str = "center"
    suggested_duration_range: tuple[float, float] = (2.0, 5.0)
    emotion_fit: list[str] = field(default_factory=list)
    filter_preset: str = "natural"
    description: str = ""


BUILTIN_SHOT_PRESETS: list[ShotPreset] = [
    ShotPreset(
        name="hook_opening",
        shot_type="close_up",
        camera_motion="zoom_in",
        composition="center",
        suggested_duration_range=(2.0, 4.0),
        emotion_fit=["surprise", "curiosity", "urgency"],
        filter_preset="warm_vivid",
        description="开头钩子：人物特写 + 缓慢推近，制造紧迫感和好奇心",
    ),
    ShotPreset(
        name="pain_point_relatable",
        shot_type="medium",
        camera_motion="handheld",
        composition="rule_of_thirds",
        suggested_duration_range=(3.0, 6.0),
        emotion_fit=["frustration", "empathy", "sadness"],
        filter_preset="desaturated_film",
        description="痛点共鸣：中景手持镜头，去饱和色调，营造真实感",
    ),
    ShotPreset(
        name="solution_reveal",
        shot_type="product_show",
        camera_motion="tracking",
        composition="center",
        suggested_duration_range=(3.0, 8.0),
        emotion_fit=["confidence", "trust", "excitement"],
        filter_preset="natural",
        description="方案展示：产品特写 + 环绕运镜，自然色调凸显产品",
    ),
    ShotPreset(
        name="social_proof_demo",
        shot_type="medium",
        camera_motion="static",
        composition="rule_of_thirds",
        suggested_duration_range=(3.0, 6.0),
        emotion_fit=["trust", "satisfaction", "happiness"],
        filter_preset="warm_vivid",
        description="社交证明：中景固定机位，暖色调展示使用场景/数据",
    ),
    ShotPreset(
        name="cta_closing",
        shot_type="close_up",
        camera_motion="zoom_out",
        composition="center",
        suggested_duration_range=(2.0, 4.0),
        emotion_fit=["enthusiasm", "urgency", "friendly"],
        filter_preset="warm_vivid",
        description="CTA 结尾：人物特写 + 缓慢拉远，温暖色调，号召行动",
    ),
    ShotPreset(
        name="transition_bridge",
        shot_type="wide",
        camera_motion="pan_right",
        composition="leading_lines",
        suggested_duration_range=(1.0, 2.0),
        emotion_fit=["neutral", "calm"],
        filter_preset="natural",
        description="过渡桥段：全景右摇，引导视线到下一场景",
    ),
    ShotPreset(
        name="text_overlay_info",
        shot_type="text_overlay",
        camera_motion="static",
        composition="center",
        suggested_duration_range=(2.0, 4.0),
        emotion_fit=["neutral", "authoritative"],
        filter_preset="cool_moody",
        description="文字信息页：纯色背景 + 大字标题，冷色调专业感",
    ),
]

# ── 景别 → 默认参数映射 ────────────────────────────────────────

SHOT_TYPE_DEFAULTS: dict[str, dict[str, Any]] = {
    "close_up": {
        "camera_motion": "static",
        "composition": "center",
        "suggested_duration": 3.0,
        "description": "人物/产品特写镜头",
    },
    "medium": {
        "camera_motion": "static",
        "composition": "rule_of_thirds",
        "suggested_duration": 4.0,
        "description": "中景展示",
    },
    "wide": {
        "camera_motion": "pan_right",
        "composition": "leading_lines",
        "suggested_duration": 3.0,
        "description": "全景/背景展示",
    },
    "product_show": {
        "camera_motion": "tracking",
        "composition": "center",
        "suggested_duration": 5.0,
        "description": "产品细节展示",
    },
    "text_overlay": {
        "camera_motion": "static",
        "composition": "center",
        "suggested_duration": 3.0,
        "description": "文字信息页",
    },
}


# ═══════════════════════════════════════════════════════════════════════════
# 3. 滤镜预设
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class FilterPreset:
    """滤镜预设参数。

    Attributes:
        name: 预设名称（用作 filter_preset 字段值）.
        display_name: 显示名称.
        color_temp: 色温倾向.
        saturation_boost: 饱和度调整 (-1.0 to 1.0).
        contrast_boost: 对比度调整 (-1.0 to 1.0).
        brightness_boost: 亮度调整 (-1.0 to 1.0).
        vignette: 暗角强度 (0.0 to 1.0).
        description: 适用场景.
    """

    name: str
    display_name: str = ""
    color_temp: str = "neutral"
    saturation_boost: float = 0.0
    contrast_boost: float = 0.0
    brightness_boost: float = 0.0
    vignette: float = 0.0
    description: str = ""


BUILTIN_FILTER_PRESETS: list[FilterPreset] = [
    FilterPreset(
        name="natural",
        display_name="自然",
        description="不做额外调色，保留素材原始观感",
    ),
    FilterPreset(
        name="warm_vivid",
        display_name="暖色调鲜艳",
        color_temp="warm",
        saturation_boost=0.2,
        contrast_boost=0.1,
        description="适合美食、生活类内容，画面温暖有食欲",
    ),
    FilterPreset(
        name="cool_moody",
        display_name="冷色调氛围",
        color_temp="cool",
        saturation_boost=-0.1,
        contrast_boost=0.2,
        vignette=0.3,
        description="适合科技、悬疑类内容，营造冷峻专业感",
    ),
    FilterPreset(
        name="desaturated_film",
        display_name="低饱和胶片",
        saturation_boost=-0.3,
        contrast_boost=0.15,
        vignette=0.2,
        description="适合痛点、叙事段落，降低色彩干扰突出情绪",
    ),
    FilterPreset(
        name="high_contrast",
        display_name="高对比冲击",
        contrast_boost=0.4,
        saturation_boost=0.1,
        brightness_boost=-0.05,
        description="适合快节奏、冲击感强的钩子段落",
    ),
    FilterPreset(
        name="soft_dream",
        display_name="柔光梦幻",
        brightness_boost=0.15,
        saturation_boost=-0.1,
        contrast_boost=-0.1,
        description="适合美妆、情感类内容，柔化皮肤质感",
    ),
]


# ═══════════════════════════════════════════════════════════════════════════
# 4. BGM 推荐映射
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class BGMRecommendation:
    """BGM 推荐条目。

    Attributes:
        mood: 情绪标签.
        genre: 音乐风格.
        tempo_bpm: 节拍速度.
        suggested_path: 推荐文件路径（相对项目根）.
        volume: 推荐音量 0.0-1.0.
        description: 适用场景描述.
    """

    mood: str
    genre: str = ""
    tempo_bpm: int = 120
    suggested_path: str = ""
    volume: float = 0.3
    description: str = ""


BGM_MOOD_MAP: dict[str, BGMRecommendation] = {
    "energetic": BGMRecommendation(
        mood="energetic",
        genre="electronic",
        tempo_bpm=140,
        suggested_path="assets/bgm/energetic_electronic.wav",
        volume=0.25,
        description="高能量电子乐，适合钩子/高潮段落",
    ),
    "curiosity": BGMRecommendation(
        mood="curiosity",
        genre="ambient",
        tempo_bpm=100,
        suggested_path="assets/bgm/curiosity_ambient.wav",
        volume=0.20,
        description="氛围音乐，营造悬念和好奇心",
    ),
    "emotional": BGMRecommendation(
        mood="emotional",
        genre="piano",
        tempo_bpm=80,
        suggested_path="assets/bgm/emotional_piano.wav",
        volume=0.30,
        description="钢琴抒情，适合痛点/共鸣段落",
    ),
    "upbeat": BGMRecommendation(
        mood="upbeat",
        genre="pop",
        tempo_bpm=125,
        suggested_path="assets/bgm/upbeat_pop.wav",
        volume=0.28,
        description="轻快流行，适合方案展示、社交证明",
    ),
    "urgent": BGMRecommendation(
        mood="urgent",
        genre="drums",
        tempo_bpm=150,
        suggested_path="assets/bgm/urgent_drums.wav",
        volume=0.22,
        description="急促鼓点，适合限时/紧迫感 CTA",
    ),
    "neutral": BGMRecommendation(
        mood="neutral",
        genre="lofi",
        tempo_bpm=90,
        suggested_path="assets/bgm/neutral_lofi.wav",
        volume=0.20,
        description="Lo-fi 背景，适合过渡/信息段落",
    ),
    "inspirational": BGMRecommendation(
        mood="inspirational",
        genre="orchestral",
        tempo_bpm=110,
        suggested_path="assets/bgm/inspirational_orchestral.wav",
        volume=0.30,
        description="管弦乐，适合结尾升华/品牌展示",
    ),
}


# ═══════════════════════════════════════════════════════════════════════════
# 5. 音效推荐映射
# ═══════════════════════════════════════════════════════════════════════════

TRANSITION_SFX_MAP: dict[str, str] = {
    "cut": "assets/sfx/transition_whoosh_01.wav",
    "dissolve": "assets/sfx/transition_soft_01.wav",
    "wipe": "assets/sfx/transition_swipe_01.wav",
    "zoom_blur": "assets/sfx/transition_zoom_01.wav",
}

EMOTION_SFX_MAP: dict[str, str] = {
    "surprise": "assets/sfx/surprise_ding.wav",
    "curiosity": "assets/sfx/curiosity_rise.wav",
    "frustration": "assets/sfx/frustration_glitch.wav",
    "excitement": "assets/sfx/excitement_pop.wav",
    "satisfaction": "assets/sfx/satisfaction_chime.wav",
    "urgency": "assets/sfx/urgency_tick.wav",
}


# ═══════════════════════════════════════════════════════════════════════════
# 6. 平台差异化参数
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class PlatformParams:
    """平台差异化参数。

    Attributes:
        platform: 平台名称 ('douyin' / 'xiaohongshu').
        aspect_ratio: 画面比例.
        max_duration_sec: 平台最大时长.
        optimal_duration_range: 最优时长范围 (min, max) 秒.
        subtitle_position: 字幕位置偏好.
        subtitle_style: 字幕样式标签.
        hook_window_sec: 黄金开头窗口（秒）.
        recommended_hashtag_count: 推荐话题标签数.
    """

    platform: str
    aspect_ratio: str = "9:16"
    max_duration_sec: float = 300.0
    optimal_duration_range: tuple[float, float] = (15.0, 60.0)
    subtitle_position: str = "bottom_center"
    subtitle_style: str = "pop_bold"
    hook_window_sec: float = 3.0
    recommended_hashtag_count: int = 5


PLATFORM_PARAMS: dict[str, PlatformParams] = {
    "douyin": PlatformParams(
        platform="douyin",
        aspect_ratio="9:16",
        max_duration_sec=300.0,
        optimal_duration_range=(15.0, 60.0),
        subtitle_position="bottom_center",
        subtitle_style="pop_bold",
        hook_window_sec=3.0,
        recommended_hashtag_count=5,
    ),
    "xiaohongshu": PlatformParams(
        platform="xiaohongshu",
        aspect_ratio="3:4",
        max_duration_sec=600.0,
        optimal_duration_range=(30.0, 90.0),
        subtitle_position="bottom_center",
        subtitle_style="clean_minimal",
        hook_window_sec=3.0,
        recommended_hashtag_count=8,
    ),
}


# ═══════════════════════════════════════════════════════════════════════════
# 7. 模板查询函数
# ═══════════════════════════════════════════════════════════════════════════

def get_script_templates(nick: str = "") -> list[ScriptTemplate]:
    """获取指定领域的文案模板。

    Args:
        nick: 领域标签。为空则返回全部.

    Returns:
        匹配的模板列表.
    """
    if not nick:
        return BUILTIN_SCRIPT_TEMPLATES
    return [t for t in BUILTIN_SCRIPT_TEMPLATES if t.nick == nick]


def get_shot_preset(emotion: str = "", shot_type: str = "") -> Optional[ShotPreset]:
    """根据情绪或景别查找最匹配的分镜预设。

    Args:
        emotion: 目标情绪标签.
        shot_type: 景别.

    Returns:
        最佳匹配的 ShotPreset，无匹配则返回 None.
    """
    best: Optional[ShotPreset] = None
    best_score = -1

    for preset in BUILTIN_SHOT_PRESETS:
        score = 0
        if emotion and emotion in preset.emotion_fit:
            score += 2
        if shot_type and preset.shot_type == shot_type:
            score += 1
        if score > best_score:
            best_score = score
            best = preset

    return best


def get_filter_preset(name: str) -> Optional[FilterPreset]:
    """按名称查找滤镜预设。

    Args:
        name: 滤镜名称.

    Returns:
        FilterPreset 或 None.
    """
    for fp in BUILTIN_FILTER_PRESETS:
        if fp.name == name:
            return fp
    return None


def get_bgm_for_mood(mood: str) -> Optional[BGMRecommendation]:
    """根据情绪标签获取 BGM 推荐。

    Args:
        mood: 情绪标签.

    Returns:
        BGMRecommendation 或 None.
    """
    return BGM_MOOD_MAP.get(mood)


def get_sfx_for_emotion(emotion: str) -> str:
    """根据情绪标签获取音效路径。

    Args:
        emotion: 情绪标签.

    Returns:
        音效文件路径，无匹配则返回空字符串.
    """
    return EMOTION_SFX_MAP.get(emotion, "")


def get_sfx_for_transition(transition_type: str) -> str:
    """根据转场类型获取音效路径。

    Args:
        transition_type: 转场类型.

    Returns:
        音效文件路径，无匹配则返回空字符串.
    """
    return TRANSITION_SFX_MAP.get(transition_type, "")


def get_platform_params(platform: str) -> PlatformParams:
    """获取平台差异化参数。

    Args:
        platform: 平台标识 ('douyin' / 'xiaohongshu').

    Returns:
        PlatformParams，未知平台返回 douyin 默认值.
    """
    return PLATFORM_PARAMS.get(platform, PLATFORM_PARAMS["douyin"])


def get_synonym(text: str) -> str:
    """查找同义词替换。

    Args:
        text: 原词.

    Returns:
        同义词，未找到则返回原词.
    """
    return SYNONYM_MAP.get(text, text)


def apply_synonym_rewrite(text: str) -> str:
    """应用同义词替换到整段文本（LLM 降级方案）。

    Args:
        text: 原始文本.

    Returns:
        替换后的文本.
    """
    result = text
    for old, new in SYNONYM_MAP.items():
        if old in result:
            result = result.replace(old, new)
    if result == text:
        logger.debug("同义词替换: 无匹配词，返回原文")
    else:
        logger.info(f"同义词替换: {len(text)} → {len(result)} chars")
    return result
