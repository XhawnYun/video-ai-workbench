"""
文案重写引擎 — 纯规则驱动，不依赖 LLM。

职责：
    1. 读取 report dict，提取 hook / emotion / speech / structure 等特征
    2. 根据规则引擎匹配改写策略
    3. 使用可扩展的段模板库生成 5 段式口播文案
    4. 输出 RewriteResult（含 segments + storyboard）

核心规则（按优先级）：
    - hook=情绪型        → "太好了，XX终于拍明白了" 模板族
    - speech_density=高  → 快节奏短句旁白，多感叹号
    - emotion=excitement → 叠加 震惊/反转/夸张/吐槽 语气词
    - hook=数字型        → 数字冲击模板族
    - hook=反差型        → "你以为...其实..." 模板族

扩展点：
    - register_template(): 运行时刻注册新段模板
    - register_rule(): 运行时刻注册新改写规则
    - LLMAdapter (协议类): 未来无缝接入 Claude/OpenAI

输入：report dict
输出：RewriteResult

Usage:
    rewriter = TextRewriter()
    result = rewriter.rewrite(report_dict)
    print(result.title, result.hook, len(result.segments))
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Protocol

from loguru import logger

from .models import ExplosivePoint, RewriteResult, RewriteSegment, StoryboardScene


# ═══════════════════════════════════════════════════════════════════════════
# 常量
# ═══════════════════════════════════════════════════════════════════════════

# 五段式结构默认时长分配（秒）
DEFAULT_SEGMENT_DURATIONS: dict[str, float] = {
    "hook": 3.0,
    "pain_point": 6.0,
    "solution": 12.0,
    "social_proof": 6.0,
    "cta": 3.0,
}

# 快节奏时长分配（压缩版）
FAST_PACED_DURATIONS: dict[str, float] = {
    "hook": 2.0,
    "pain_point": 4.0,
    "solution": 7.0,
    "social_proof": 3.0,
    "cta": 2.0,
}

# 默认语速（字/秒）
DEFAULT_SPEECH_RATE: float = 5.0

# 快语速（字/秒）
FAST_SPEECH_RATE: float = 7.0

# 最大标题字数
MAX_TITLE_CHARS: int = 20

# 最大钩子字数
MAX_HOOK_CHARS: int = 40


# ═══════════════════════════════════════════════════════════════════════════
# LLM 适配器协议（未来扩展点）
# ═══════════════════════════════════════════════════════════════════════════

class LLMAdapter(Protocol):
    """LLM 适配器协议 — 未来接入 Claude / OpenAI 时实现此接口。

    定义了 TextRewriter 与外部 LLM 的契约：
    - generate(prompt) → str
    """

    def generate(self, prompt: str, system_prompt: str = "") -> str:
        """调用 LLM 生成改写文案。

        Args:
            prompt: 用户 prompt。
            system_prompt: 系统级指令。

        Returns:
            LLM 生成的文本。
        """
        ...


# ═══════════════════════════════════════════════════════════════════════════
# 改写规则
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class RewriteRule:
    """单条改写规则。

    每条规则包含一个 condition 函数（判断是否触发）和一个
    apply 函数（修改 RewriteContext 中的策略参数）。

    Attributes:
        name: 规则名称（日志用）。
        priority: 优先级，数字越大越先执行。
        condition: 条件函数，签名 (report: dict) -> bool。
        apply: 应用函数，签名 (ctx: RewriteContext, report: dict) -> None。
        enabled: 是否启用。
    """

    name: str
    priority: int
    condition: Callable[[dict[str, Any]], bool]
    apply: Callable[["RewriteContext", dict[str, Any]], None]
    enabled: bool = True


# ═══════════════════════════════════════════════════════════════════════════
# 段模板
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class SegmentTemplate:
    """单段文案模板。

    Attributes:
        name: 模板名称。
        purpose: 结构角色 — 'hook' / 'pain_point' / 'solution' / 'social_proof' / 'cta'。
        texts: 候选文案列表，随机选取一条。
        emotion: 默认情绪标签。
        tone_tags: 语气标签集合，用于叠加风格修饰。
    """

    name: str
    purpose: str
    texts: list[str] = field(default_factory=list)
    emotion: str = "neutral"
    tone_tags: set[str] = field(default_factory=set)


# ═══════════════════════════════════════════════════════════════════════════
# RewriteContext — 在规则间传递改写策略
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class RewriteContext:
    """改写上下文 — 规则引擎填充，模板渲染时消费。

    Attributes:
        hook_type: 钩子类型标签（如 '情绪型' / '数字型' / '反差型'）。
        speech_density: 语音密度 ('very_high' / 'high' / 'normal' / 'low')。
        dominant_emotion: 主导情绪 ('curiosity' / 'excitement' / 'anxiety' / ...)。
        pace: 节奏模式 ('fast' / 'normal' / 'slow')。
        style_tags: 叠加的风格标签集合。
        tone_modifiers: 语气修饰词列表（追加到文案中的感叹词/语气词）。
        title_template: 标题模板占位字符串。
        hook_template: 钩子模板占位字符串。
        keywords: 可插入文案的关键词列表。
        is_emotional_hook: 是否为情绪型钩子。
        is_fast_paced: 是否快节奏。
        is_excitement_mode: 是否兴奋模式。
    """

    hook_type: str = ""
    speech_density: str = "normal"
    dominant_emotion: str = "neutral"
    pace: str = "normal"
    style_tags: set[str] = field(default_factory=set)
    tone_modifiers: list[str] = field(default_factory=list)
    title_template: str = ""
    hook_template: str = ""
    keywords: list[str] = field(default_factory=list)
    is_emotional_hook: bool = False
    is_fast_paced: bool = False
    is_excitement_mode: bool = False


# ═══════════════════════════════════════════════════════════════════════════
# 内置段模板库
# ═══════════════════════════════════════════════════════════════════════════

# ── Hook 模板（按钩子类型）───────────────────────────────────────

HOOK_TEMPLATES: dict[str, list[SegmentTemplate]] = {
    "情绪型": [
        SegmentTemplate(
            name="情绪型-共鸣式",
            purpose="hook",
            texts=[
                "太好了，{topic}终于有人拍明白了！",
                "看到这条视频，我直接破防了！{topic}真的太真实了！",
                "这条视频把我看哭了，{topic}原来可以这样！",
                "姐妹们！{topic}这件事情我必须说清楚！",
            ],
            emotion="curiosity",
            tone_tags={"共鸣", "真实"},
        ),
    ],
    "数字型": [
        SegmentTemplate(
            name="数字型-冲击式",
            purpose="hook",
            texts=[
                "{number}%的人都在用错{topic}！你中招了吗？",
                "{number}个{topic}方法，第{num}个直接封神！",
                "我用{number}{unit}总结出的{topic}经验，全在这里了！",
                "告诉你一个秘密：{topic}只需要{number}步！",
            ],
            emotion="curiosity",
            tone_tags={"冲击", "数字"},
        ),
    ],
    "反差型": [
        SegmentTemplate(
            name="反差型-反转式",
            purpose="hook",
            texts=[
                "你以为{topic}很{adj_good}？其实{adj_bad}到离谱！",
                "千万别再{topic}了！我踩过的坑你一定要避开！",
                "看起来{topic}很简单？90%的人都做错了！",
                "都说{topic}好，但我用了{time}后发现完全不是那么回事！",
            ],
            emotion="surprise",
            tone_tags={"反转", "警示"},
        ),
    ],
    "悬念型": [
        SegmentTemplate(
            name="悬念型-揭秘式",
            purpose="hook",
            texts=[
                "你知道吗？{topic}的秘密我终于发现了！",
                "为什么你的{topic}总是{problem}？原因在这里！",
                "揭秘{topic}背后的真相，看完你就懂了！",
                "我研究了{time}才发现，{topic}原来要这样做！",
            ],
            emotion="curiosity",
            tone_tags={"悬念", "揭秘"},
        ),
    ],
    "利益型": [
        SegmentTemplate(
            name="利益型-价值式",
            purpose="hook",
            texts=[
                "学会{topic}，让你的{metric}直接翻倍！",
                "用了{topic}之后，我的{metric}提升了{number}%！",
                "这个{topic}方法，帮我省下了{amount}！",
                "免费分享一个{topic}神器，好用到哭！",
            ],
            emotion="excitement",
            tone_tags={"利益", "实用"},
        ),
    ],
    "痛点型": [
        SegmentTemplate(
            name="痛点型-共鸣式",
            purpose="hook",
            texts=[
                "你是不是也有{topic}的困扰？我真的忍很久了！",
                "每次{topic}都{problem}？你不是一个人！",
                "说实话，{topic}这个问题困扰我{time}了！",
                "我敢说，{ratio}的人都在为{topic}头疼！",
            ],
            emotion="anxiety",
            tone_tags={"痛点", "共鸣"},
        ),
    ],
}

# ── Pain Point 模板 ──────────────────────────────────────────────

PAIN_POINT_TEMPLATES: list[SegmentTemplate] = [
    SegmentTemplate(
        name="痛点-焦虑共鸣",
        purpose="pain_point",
        texts=[
            "每次{topic}的时候，你是不是也{emotion_word}？",
            "最让人崩溃的是{topic}的时候{problem}！",
            "说实话，{topic}这个问题真的困扰我很久了。",
            "你是不是也经历过：{topic}做了一整天，结果{problem}？",
            "我曾经也和你一样，{topic}总是{problem}，真的太痛苦了！",
        ],
        emotion="anxiety",
        tone_tags={"共鸣", "真实"},
    ),
]

# ── Solution 模板 ────────────────────────────────────────────────

SOLUTION_TEMPLATES: list[SegmentTemplate] = [
    SegmentTemplate(
        name="方案-方法论",
        purpose="solution",
        texts=[
            "其实解决{topic}的方法很简单，只需要{tool_or_method}！",
            "我用了{tool_or_method}之后，{topic}的效率直接翻倍！",
            "这个方法的核心在于{core_idea}，真的超级简单。",
            "秘诀就是：{secret}。很多人不知道！",
            "记住这{steps}步：{step1}、{step2}、{step3}。",
        ],
        emotion="confidence",
        tone_tags={"方法", "实用"},
    ),
]

# ── Social Proof 模板 ────────────────────────────────────────────

SOCIAL_PROOF_TEMPLATES: list[SegmentTemplate] = [
    SegmentTemplate(
        name="证明-体验背书",
        purpose="social_proof",
        texts=[
            "我已经用这个方法{time}了，效果真的肉眼可见！",
            "你看，这是{evidence}，是不是和之前完全不一样了？",
            "说实话，身边的{people}都在用，反馈真的好！",
            "我不是瞎说，数据证明{metric}提升了{percent}%！",
            "自从用了这个方法，我再也没有{old_problem}过！",
        ],
        emotion="trust",
        tone_tags={"背书", "可信"},
    ),
]

# ── CTA 模板 ─────────────────────────────────────────────────────

CTA_TEMPLATES: list[SegmentTemplate] = [
    SegmentTemplate(
        name="CTA-互动引导",
        purpose="cta",
        texts=[
            "赶紧点赞收藏，下次用得到！评论区告诉我你的{topic}体验！",
            "关注我，每天分享一个{topic}干货，错过就找不到了！",
            "学会的评论区扣1，没学会的收藏多看几遍！",
            "你觉得{topic}最重要的是什么？评论区聊起来！",
            "转发给你身边也在为{topic}头疼的朋友，省下冤枉钱！",
        ],
        emotion="enthusiasm",
        tone_tags={"互动", "转化"},
    ),
]


# ═══════════════════════════════════════════════════════════════════════════
# 语气修饰器 — 快节奏 / excitement 模式下的追加词汇
# ═══════════════════════════════════════════════════════════════════════════

# 快节奏旁白特征：短句、多感叹号、少连接词
FAST_PACED_MODIFIERS: list[str] = [
    "注意！", "记住！", "关键是！", "重点来了！", "听好！", "千万别眨眼！",
    "真的！", "绝了！", "天哪！", "太强了！",
]

# excitement 模式的语气词库
EXCITEMENT_MODIFIERS: list[str] = [
    "震惊！", "反转来了！", "太夸张了吧！", "我真的会谢！",
    "离谱！", "不敢相信！", "直接封神！", "好用到哭！",
    "这也太绝了！", "服了！", "必须冲！", "赶紧码住！",
]

# 吐槽风格修饰
ROAST_MODIFIERS: list[str] = [
    "救命！", "我真的无语了！", "求求了！", "真不是我说！",
    "太真实了！", "谁懂啊！", "蚌埠住了！", "破防了！",
]


# ═══════════════════════════════════════════════════════════════════════════
# TextRewriter — 主类
# ═══════════════════════════════════════════════════════════════════════════

class TextRewriter:
    """纯规则文案重写引擎。

    工作流程：
        1. _analyze_report()    — 提取 hook_type / emotion / speech_density 等
        2. _apply_rules()       — 按优先级执行改写规则，填充 RewriteContext
        3. _generate_segments() — 根据 context 选择模板，生成 5 段文案
        4. _assemble_result()   — 组装 RewriteResult（含 storyboard）

    扩展方式：
        - register_rule()      — 注册自定义改写规则
        - register_template()  — 注册自定义段模板
        - set_llm_adapter()    — 接入 LLM（未来）

    Usage:
        rewriter = TextRewriter()
        result = rewriter.rewrite(report_dict)
    """

    def __init__(self) -> None:
        """初始化重写器，加载内置规则和模板."""
        # 规则注册表
        self._rules: list[RewriteRule] = self._build_default_rules()

        # 段模板注册表 {purpose: [SegmentTemplate, ...]}
        self._templates: dict[str, list[SegmentTemplate]] = {
            "hook": [],
            "pain_point": list(PAIN_POINT_TEMPLATES),
            "solution": list(SOLUTION_TEMPLATES),
            "social_proof": list(SOCIAL_PROOF_TEMPLATES),
            "cta": list(CTA_TEMPLATES),
        }
        # 初始化 hook 模板
        for hook_type, tmpls in HOOK_TEMPLATES.items():
            self._templates["hook"].extend(tmpls)

        # LLM 适配器（未来扩展）
        self._llm: Optional[LLMAdapter] = None

        # 随机种子（可固定用于测试）
        self._rng = random.Random()

        logger.info(
            f"TextRewriter 初始化: {len(self._rules)} 规则, "
            f"{sum(len(v) for v in self._templates.values())} 段模板"
        )

    # ── 公共入口 ──────────────────────────────────────────────────

    def rewrite(self, report: dict[str, Any]) -> RewriteResult:
        """主入口：根据 report 生成 RewriteResult。

        Args:
            report: analyzer 输出的完整 report 字典。

        Returns:
            RewriteResult: 含 5 段文案 + storyboard + 元数据。
        """
        logger.info("开始规则引擎文案重写...")

        # Step 1: 提取特征
        features = self._analyze_report(report)

        # Step 2: 应用规则
        ctx = RewriteContext()
        self._apply_rules(ctx, report, features)

        # Step 3: 生成分段
        segments = self._generate_segments(report, ctx, features)

        # Step 4: 组装结果
        result = self._assemble_result(report, ctx, segments, features)

        logger.info(
            f"文案重写完成: title='{result.title}', "
            f"hook='{result.hook[:30]}...', "
            f"{len(result.segments)} 段, style='{result.style}'"
        )
        return result

    def rewrite_to_dict(self, report: dict[str, Any]) -> dict[str, Any]:
        """rewrite() 的便捷包装，直接返回 dict。

        Args:
            report: 分析报告字典。

        Returns:
            RewriteResult.to_dict() 输出。
        """
        return self.rewrite(report).to_dict()

    # ── LLM 扩展接口 ──────────────────────────────────────────────

    def set_llm_adapter(self, adapter: LLMAdapter) -> None:
        """设置 LLM 适配器，启用 AI 增强模式。

        设置后，rewrite() 会在模板生成的基础上，
        通过 adapter.generate() 对文案进行润色。

        Args:
            adapter: 实现 LLMAdapter 协议的对象。
        """
        self._llm = adapter
        logger.info(f"LLM 适配器已设置: {type(adapter).__name__}")

    def rewrite_with_llm(
        self,
        report: dict[str, Any],
        adapter: Optional[LLMAdapter] = None,
    ) -> RewriteResult:
        """使用 LLM 进行改写（先规则生成框架，再 LLM 润色）。

        Args:
            report: 分析报告字典。
            adapter: LLM 适配器，None 则使用已设置的。

        Returns:
            RewriteResult。
        """
        llm = adapter or self._llm
        if llm is None:
            logger.warning("未设置 LLM 适配器，回退到纯规则模式")
            return self.rewrite(report)

        # 先规则生成
        base_result = self.rewrite(report)

        # 构建润色 prompt
        prompt = self._build_polish_prompt(base_result)

        try:
            polished_text = llm.generate(
                prompt=prompt,
                system_prompt="你是短视频文案润色专家。保持原意，增强口语感和节奏感。",
            )
            # 用润色文本更新 segments
            self._apply_polished_text(base_result, polished_text)
            base_result.metadata["llm_polished"] = True
            logger.info("LLM 润色完成")
        except Exception as exc:
            logger.warning(f"LLM 润色失败，保留规则生成结果: {exc}")
            base_result.metadata["llm_polished"] = False
            base_result.metadata["llm_error"] = str(exc)

        return base_result

    # ── 规则注册 ──────────────────────────────────────────────────

    def register_rule(self, rule: RewriteRule) -> None:
        """注册一条自定义改写规则。

        Args:
            rule: RewriteRule 实例。
        """
        self._rules.append(rule)
        self._rules.sort(key=lambda r: r.priority, reverse=True)
        logger.info(f"已注册规则: [{rule.name}] priority={rule.priority}")

    def register_template(self, template: SegmentTemplate) -> None:
        """注册一个自定义段模板。

        Args:
            template: SegmentTemplate 实例。
        """
        purpose = template.purpose
        if purpose not in self._templates:
            self._templates[purpose] = []
        self._templates[purpose].append(template)
        logger.info(f"已注册模板: [{template.name}] → purpose={purpose}")

    # ═══════════════════════════════════════════════════════════════
    # Step 1: 特征提取
    # ═══════════════════════════════════════════════════════════════

    def _analyze_report(self, report: dict[str, Any]) -> dict[str, Any]:
        """从 report 各字段提取改写所需的结构化特征。

        Args:
            report: 分析报告字典。

        Returns:
            特征字典，包含 hook_type / dominant_emotion / speech_density 等。
        """
        features: dict[str, Any] = {}

        # ── Hook 类型 ──
        hook = report.get("hook", {})
        features["hook_type"] = str(hook.get("type", "")) if isinstance(hook, dict) else ""
        features["hook_score"] = float(hook.get("score", 0)) if isinstance(hook, dict) else 0.0

        # ── 情绪 ──
        emotion = report.get("emotion", {})
        emotion_summary = emotion.get("summary", {}) if isinstance(emotion, dict) else {}
        features["dominant_emotion"] = str(
            emotion_summary.get("dominant_emotion", "neutral")
        )
        features["emotion_diversity"] = float(
            emotion_summary.get("emotion_diversity", 0)
        )

        # ── 语速/密度 ──
        speech = report.get("speech_rate", {})
        if isinstance(speech, dict):
            features["speech_density"] = str(speech.get("speech_density", "normal"))
            features["chars_per_second"] = float(speech.get("chars_per_second", DEFAULT_SPEECH_RATE))
        else:
            features["speech_density"] = "normal"
            features["chars_per_second"] = DEFAULT_SPEECH_RATE

        # ── 剪辑节奏 ──
        editing = report.get("editing", {})
        if isinstance(editing, dict):
            features["avg_shot_duration"] = float(editing.get("avg_shot_duration_sec", 3.0))
            features["shot_count"] = int(editing.get("shot_count", 0))
        else:
            features["avg_shot_duration"] = 3.0
            features["shot_count"] = 0

        # ── 结构分布 ──
        script = report.get("script", {})
        if isinstance(script, dict):
            features["structure"] = script.get("structure", {})
            features["original_text"] = str(script.get("full_text", ""))
            features["keywords"] = self._extract_keywords_list(script)
        else:
            features["structure"] = {}
            features["original_text"] = ""
            features["keywords"] = []

        # ── 爆款评分 ──
        viral = report.get("viral_factors", {})
        features["viral_score"] = float(viral.get("overall_score", 0)) if isinstance(viral, dict) else 0.0

        # ── 平台 ──
        platform = report.get("platform", {})
        features["best_platform"] = str(platform.get("best_platform", "")) if isinstance(platform, dict) else ""

        # ── 视频时长 ──
        meta = report.get("meta", {})
        features["duration_sec"] = float(meta.get("duration_sec", 30.0)) if isinstance(meta, dict) else 30.0
        features["video_name"] = str(meta.get("video_name", "")) if isinstance(meta, dict) else ""

        logger.debug(
            f"特征提取: hook='{features['hook_type']}', "
            f"emotion='{features['dominant_emotion']}', "
            f"density='{features['speech_density']}', "
            f"dur={features['duration_sec']:.0f}s"
        )

        return features

    @staticmethod
    def _extract_keywords_list(script: dict[str, Any]) -> list[str]:
        """从 script 中提取关键词列表。

        Args:
            script: report.script 字典。

        Returns:
            关键词字符串列表。
        """
        top_kw = script.get("top_keywords", [])
        if not top_kw:
            return []
        keywords: list[str] = []
        for item in top_kw[:5]:
            if isinstance(item, (list, tuple)) and len(item) >= 1:
                keywords.append(str(item[0]))
            elif isinstance(item, dict):
                kw = item.get("word", item.get("text", ""))
                if kw:
                    keywords.append(str(kw))
            elif isinstance(item, str):
                keywords.append(item)
        return keywords

    # ═══════════════════════════════════════════════════════════════
    # Step 2: 规则引擎
    # ═══════════════════════════════════════════════════════════════

    def _build_default_rules(self) -> list[RewriteRule]:
        """构建内置改写规则列表（按优先级排序）。

        Returns:
            规则列表。
        """
        rules = [
            # ── R1: 情绪型钩子 ──
            RewriteRule(
                name="emotional_hook",
                priority=100,
                condition=lambda r: (
                    isinstance(r.get("hook"), dict)
                    and r["hook"].get("type") == "情绪型"
                ),
                apply=self._apply_emotional_hook,
            ),
            # ── R2: 快语速/高密度 ──
            RewriteRule(
                name="fast_paced_speech",
                priority=90,
                condition=lambda r: (
                    isinstance(r.get("speech_rate"), dict)
                    and r["speech_rate"].get("speech_density") in ("very_high", "高", "high")
                ),
                apply=self._apply_fast_paced,
            ),
            # ── R3: excitement 情绪 ──
            RewriteRule(
                name="excitement_emotion",
                priority=80,
                condition=lambda r: (
                    isinstance(r.get("emotion"), dict)
                    and isinstance(r["emotion"].get("summary"), dict)
                    and r["emotion"]["summary"].get("dominant_emotion") == "excitement"
                ),
                apply=self._apply_excitement_mode,
            ),
            # ── R4: 数字型钩子 ──
            RewriteRule(
                name="numeric_hook",
                priority=70,
                condition=lambda r: (
                    isinstance(r.get("hook"), dict)
                    and r["hook"].get("type") == "数字型"
                ),
                apply=self._apply_numeric_hook,
            ),
            # ── R5: 反差型钩子 ──
            RewriteRule(
                name="contrast_hook",
                priority=70,
                condition=lambda r: (
                    isinstance(r.get("hook"), dict)
                    and r["hook"].get("type") == "反差型"
                ),
                apply=self._apply_contrast_hook,
            ),
            # ── R6: 快节奏剪辑 ──
            RewriteRule(
                name="fast_editing",
                priority=60,
                condition=lambda r: (
                    isinstance(r.get("editing"), dict)
                    and r["editing"].get("avg_shot_duration_sec", 99) <= 1.5
                ),
                apply=self._apply_fast_paced,
            ),
            # ── R7: 焦虑情绪（加重痛点描述）──
            RewriteRule(
                name="anxiety_emotion",
                priority=50,
                condition=lambda r: (
                    isinstance(r.get("emotion"), dict)
                    and isinstance(r["emotion"].get("summary"), dict)
                    and r["emotion"]["summary"].get("dominant_emotion") == "anxiety"
                ),
                apply=self._apply_anxiety_mode,
            ),
        ]

        rules.sort(key=lambda r: r.priority, reverse=True)
        return rules

    def _apply_rules(
        self,
        ctx: RewriteContext,
        report: dict[str, Any],
        features: dict[str, Any],
    ) -> None:
        """按优先级顺序执行所有匹配的改写规则。

        Args:
            ctx: 改写上下文（被规则原地修改）。
            report: 分析报告字典。
            features: 预提取的特征字典。
        """
        ctx.hook_type = features["hook_type"]
        ctx.speech_density = features["speech_density"]
        ctx.dominant_emotion = features["dominant_emotion"]

        applied: list[str] = []
        for rule in self._rules:
            if not rule.enabled:
                continue
            try:
                if rule.condition(report):
                    rule.apply(ctx, report)
                    applied.append(rule.name)
                    logger.debug(f"  规则触发: [{rule.name}]")
            except Exception as exc:
                logger.warning(f"规则 [{rule.name}] 执行失败: {exc}")

        logger.info(f"规则引擎: {len(applied)}/{len(self._rules)} 条触发 — {applied}")

    # ── 规则 apply 函数 ──────────────────────────────────────────

    def _apply_emotional_hook(self, ctx: RewriteContext, report: dict[str, Any]) -> None:
        """应用情绪型钩子策略。

        效果：
        - 设置 is_emotional_hook = True
        - 使用 "太好了，XX终于拍明白了" 模板族
        - 添加共鸣、真实 风格标签
        """
        ctx.is_emotional_hook = True
        ctx.style_tags.update({"共鸣", "真实", "情绪"})
        ctx.tone_modifiers.append("真的！")
        ctx.hook_template = "emotional"
        logger.debug("  → 情绪型钩子模式：共鸣+真实风格")

    def _apply_fast_paced(self, ctx: RewriteContext, report: dict[str, Any]) -> None:
        """应用快节奏策略。

        效果：
        - 设置 is_fast_paced = True
        - pace = 'fast'
        - 追加快节奏语气词
        - 缩短每段时长分配
        """
        ctx.is_fast_paced = True
        ctx.pace = "fast"
        ctx.style_tags.add("快节奏")
        # 随机选 3-5 个快节奏修饰词
        picked = self._rng.sample(
            FAST_PACED_MODIFIERS,
            min(len(FAST_PACED_MODIFIERS), 4),
        )
        ctx.tone_modifiers.extend(picked)
        logger.debug(f"  → 快节奏模式: pace=fast, modifiers={picked}")

    def _apply_excitement_mode(self, ctx: RewriteContext, report: dict[str, Any]) -> None:
        """应用 excitement 兴奋模式。

        效果：
        - 设置 is_excitement_mode = True
        - 叠加 震惊/反转/夸张/吐槽 语气词
        """
        ctx.is_excitement_mode = True
        ctx.style_tags.update({"兴奋", "夸张"})
        # 从三个词库各取一些
        picked = self._rng.sample(EXCITEMENT_MODIFIERS, min(3, len(EXCITEMENT_MODIFIERS)))
        picked += self._rng.sample(ROAST_MODIFIERS, min(2, len(ROAST_MODIFIERS)))
        ctx.tone_modifiers.extend(picked)
        logger.debug(f"  → 兴奋模式: modifiers={picked}")

    def _apply_numeric_hook(self, ctx: RewriteContext, report: dict[str, Any]) -> None:
        """应用数字型钩子策略。"""
        ctx.style_tags.add("数字冲击")
        ctx.hook_template = "numeric"

    def _apply_contrast_hook(self, ctx: RewriteContext, report: dict[str, Any]) -> None:
        """应用反差型钩子策略。"""
        ctx.style_tags.add("反差反转")
        ctx.hook_template = "contrast"

    def _apply_anxiety_mode(self, ctx: RewriteContext, report: dict[str, Any]) -> None:
        """应用焦虑情绪策略 — 加重痛点描述的语气。"""
        ctx.style_tags.add("焦虑共鸣")
        ctx.tone_modifiers.append("真的忍不了了！")

    # ═══════════════════════════════════════════════════════════════
    # Step 3: 分段生成
    # ═══════════════════════════════════════════════════════════════

    def _generate_segments(
        self,
        report: dict[str, Any],
        ctx: RewriteContext,
        features: dict[str, Any],
    ) -> list[RewriteSegment]:
        """根据 context + features 生成 5 段 RewriteSegment。

        生成顺序：hook → pain_point → solution → social_proof → cta

        Args:
            report: 分析报告字典。
            ctx: 改写上下文。
            features: 特征字典。

        Returns:
            RewriteSegment 列表（5 段）。
        """
        # 选择时长分配
        durations = (
            FAST_PACED_DURATIONS if ctx.is_fast_paced
            else DEFAULT_SEGMENT_DURATIONS
        )

        # 选择语速
        speech_rate = features["chars_per_second"]
        if ctx.is_fast_paced and speech_rate < FAST_SPEECH_RATE:
            speech_rate = FAST_SPEECH_RATE

        purposes = ["hook", "pain_point", "solution", "social_proof", "cta"]
        emotion_map = {
            "hook": ctx.dominant_emotion if ctx.dominant_emotion != "neutral" else "curiosity",
            "pain_point": "anxiety",
            "solution": "confidence",
            "social_proof": "trust",
            "cta": "enthusiasm",
        }

        # excitement 模式下覆盖情绪
        if ctx.is_excitement_mode:
            emotion_map["hook"] = "excitement"
            emotion_map["solution"] = "excitement"

        segments: list[RewriteSegment] = []
        current_time: float = 0.0

        for i, purpose in enumerate(purposes):
            dur = durations.get(purpose, 3.0)

            # 根据语速计算字数上限
            max_chars = int(dur * speech_rate)

            # 生成文案
            text = self._generate_segment_text(
                purpose=purpose,
                ctx=ctx,
                features=features,
                max_chars=max_chars,
            )

            # 快节奏/excitement 模式下插入语气修饰词
            text = self._apply_tone_modifiers(text, ctx, purpose)

            # 构造原始文案（从 report segments 匹配）
            original_text = self._find_original_text(report, purpose)

            segments.append(RewriteSegment(
                index=i,
                start=round(current_time, 1),
                end=round(current_time + dur, 1),
                original_text=original_text,
                rewritten_text=text,
                emotion=emotion_map.get(purpose, "neutral"),
                purpose=purpose,
            ))

            current_time += dur

        logger.info(f"分段生成: {len(segments)} 段, 总时长 {current_time:.0f}s")
        return segments

    def _generate_segment_text(
        self,
        purpose: str,
        ctx: RewriteContext,
        features: dict[str, Any],
        max_chars: int,
    ) -> str:
        """为单个 purpose 生成文案文本。

        策略：
        1. 从模板库中筛选匹配当前 purpose 的模板
        2. 按 ctx 中的 style_tags 加权选模板
        3. 随机选一条 texts，填充变量
        4. 截断到 max_chars

        Args:
            purpose: 结构角色。
            ctx: 改写上下文。
            features: 特征字典。
            max_chars: 本段字数上限。

        Returns:
            生成的文案字符串。
        """
        templates = self._templates.get(purpose, [])

        # Hook 段：按 hook_type 筛选
        if purpose == "hook" and ctx.hook_type:
            # 优先匹配当前 hook_type 的模板
            type_templates = HOOK_TEMPLATES.get(ctx.hook_type, [])
            if type_templates:
                templates = type_templates + templates
            # 去重
            seen_names: set[str] = set()
            unique: list[SegmentTemplate] = []
            for t in templates:
                if t.name not in seen_names:
                    seen_names.add(t.name)
                    unique.append(t)
            templates = unique

        if not templates:
            logger.warning(f"无 {purpose} 模板可用，生成占位文本")
            return f"[{purpose}内容待生成]"

        # 加权选模板：匹配 style_tags 越多的模板权重越高
        weighted = self._weight_templates(templates, ctx.style_tags)

        # 随机选（加权）
        template = self._weighted_choice(weighted)
        if template is None:
            template = self._rng.choice(templates)

        # 随机选一条文案
        if not template.texts:
            return ""

        raw_text = self._rng.choice(template.texts)

        # 填充变量
        text = self._fill_template_vars(raw_text, features, ctx)

        # 截断
        if len(text) > max_chars:
            text = text[:max_chars - 1] + "！"

        return text

    def _fill_template_vars(
        self,
        template: str,
        features: dict[str, Any],
        ctx: RewriteContext,
    ) -> str:
        """填充模板中的 {变量} 占位符。

        支持的变量:
            {topic} — 从 keywords 取第一个
            {number} — 随机数字 3/5/10/90/99
            {num} — 随机数字 1/2/3
            {unit} — 时间单位 天/月/年
            {time} — 时间段 一周/一个月/三个月
            {emotion_word} — 根据情绪选词
            {problem} — 从原文案中提取或使用通用词
            {adj_good}, {adj_bad} — 形容词对
            {tool_or_method} — 工具/方法名
            {metric} — 指标名
            {ratio}, {percent}, {amount}, {price}, {steps}
            {step1}, {step2}, {step3}
            {secret}, {core_idea}, {evidence}
            {people}, {old_problem}, {old_way}

        Args:
            template: 含占位符的模板字符串。
            features: 特征字典。
            ctx: 改写上下文。

        Returns:
            填充后的字符串。
        """
        # 从 keywords 获取 topic
        keywords = features.get("keywords", [])
        topic = keywords[0] if keywords else "这个技巧"

        # 高频随机数字
        numbers_high = ["3", "5", "10", "90", "99", "80", "7", "30"]
        numbers_low = ["1", "2", "3", "5", "7"]

        vars_map: dict[str, str] = {
            "topic": topic,
            "number": self._rng.choice(numbers_high),
            "num": self._rng.choice(numbers_low),
            "unit": self._rng.choice(["天", "个月", "年", "周"]),
            "time": self._rng.choice(["一周", "一个月", "三个月", "半年", "一年"]),
            "emotion_word": self._rng.choice(["崩溃", "头大", "无语", "焦虑", "烦躁"]),
            "problem": self._rng.choice([
                "一团糟", "毫无头绪", "效率极低", "看不到效果", "无从下手",
            ]),
            "adj_good": self._rng.choice(["好用", "厉害", "简单", "专业"]),
            "adj_bad": self._rng.choice(["难用", "坑爹", "麻烦", "低效"]),
            "tool_or_method": self._rng.choice([
                "这个AI工具", "这个小技巧", "这个框架", "这个方法论",
            ]),
            "metric": self._rng.choice(["效率", "产出", "质量", "速度", "效果"]),
            "ratio": self._rng.choice(["八成", "九成", "大部分", "几乎所有"]),
            "percent": self._rng.choice(["30", "50", "80", "200", "300"]),
            "amount": self._rng.choice(["1000块", "5000块", "一半时间", "大量精力"]),
            "price": self._rng.choice(["几十块", "几百块", "上千块", "几万块"]),
            "steps": self._rng.choice(["3步", "这几步", "这个方法"]),
            "step1": self._rng.choice(["找到核心问题", "明确目标", "选对工具"]),
            "step2": self._rng.choice(["拆解成小任务", "制定计划", "批量处理"]),
            "step3": self._rng.choice(["持续优化", "复盘总结", "自动化运行"]),
            "secret": self._rng.choice([
                "把复杂的事情拆成小步骤", "用工具代替手工",
                "先完成再完美", "找到核心杠杆点",
            ]),
            "core_idea": self._rng.choice([
                "系统化思维", "杠杆原理", "复利效应", "自动化",
            ]),
            "evidence": self._rng.choice([
                "前后对比图", "数据截图", "实际效果", "用户反馈",
            ]),
            "people": self._rng.choice(["朋友", "同事", "学员", "粉丝", "用户"]),
            "old_problem": self._rng.choice([
                "为这个话题头疼", "踩过坑", "浪费过时间",
            ]),
            "old_way": self._rng.choice([
                "手动操作", "传统方法", "老路子", "旧习惯",
            ]),
        }

        result = template
        for key, value in vars_map.items():
            placeholder = "{" + key + "}"
            if placeholder in result:
                result = result.replace(placeholder, value)

        return result

    def _apply_tone_modifiers(
        self,
        text: str,
        ctx: RewriteContext,
        purpose: str,
    ) -> str:
        """在文案中插入语气修饰词。

        策略：
        - Hook 段：前置 1 个修饰词
        - Pain Point 段：前置 1 个修饰词
        - CTA 段：追加 1 个修饰词
        - excitement 模式：每段多加

        Args:
            text: 原始文案。
            ctx: 改写上下文。
            purpose: 段落角色。

        Returns:
            修饰后的文案。
        """
        modifiers = list(ctx.tone_modifiers)
        if not modifiers:
            return text

        if purpose == "hook":
            # 前置一个修饰词
            prefix = self._rng.choice(modifiers)
            return f"{prefix}{text}"

        elif purpose == "pain_point":
            prefix = self._rng.choice(modifiers)
            return f"{prefix}{text}"

        elif purpose == "cta":
            # 后置
            suffix = self._rng.choice(modifiers)
            return f"{text}{suffix}"

        elif ctx.is_excitement_mode and purpose in ("solution", "social_proof"):
            # 兴奋模式下中间段也加
            prefix = self._rng.choice(modifiers)
            return f"{prefix}{text}"

        return text

    # ═══════════════════════════════════════════════════════════════
    # Step 4: 组装 RewriteResult
    # ═══════════════════════════════════════════════════════════════

    def _assemble_result(
        self,
        report: dict[str, Any],
        ctx: RewriteContext,
        segments: list[RewriteSegment],
        features: dict[str, Any],
    ) -> RewriteResult:
        """从 context + segments 组装最终 RewriteResult。

        Args:
            report: 分析报告字典。
            ctx: 改写上下文。
            segments: 生成的文案分段。
            features: 特征字典。

        Returns:
            RewriteResult。
        """
        # 提取标题和钩子
        title = self._generate_title(segments, features, ctx)
        hook = segments[0].rewritten_text[:MAX_HOOK_CHARS] if segments else ""

        # 生成 storyboard
        storyboard = self._generate_storyboard(segments, ctx)

        # 收集风格标签
        style_tags = sorted(ctx.style_tags)
        style_str = "、".join(style_tags) if style_tags else "口语化"

        # 元数据
        meta = report.get("meta", {})
        metadata: dict[str, Any] = {
            "source_video": str(meta.get("video_name", "")) if isinstance(meta, dict) else "",
            "rewrite_method": "rule_engine",
            "hook_type": ctx.hook_type,
            "dominant_emotion": ctx.dominant_emotion,
            "pace": ctx.pace,
            "is_fast_paced": ctx.is_fast_paced,
            "is_excitement_mode": ctx.is_excitement_mode,
            "applied_style_tags": style_tags,
            "llm_polished": False,
        }

        return RewriteResult(
            title=title,
            hook=hook,
            style=style_str,
            segments=segments,
            storyboard=storyboard,
            metadata=metadata,
        )

    def _generate_title(
        self,
        segments: list[RewriteSegment],
        features: dict[str, Any],
        ctx: RewriteContext,
    ) -> str:
        """从 hook 段提取或生成标题。

        Args:
            segments: 文案分段。
            features: 特征字典。
            ctx: 改写上下文。

        Returns:
            ≤20 字的标题。
        """
        if not segments:
            return "精彩内容"

        hook_text = segments[0].rewritten_text

        # 简单策略：去标点 + 截断
        clean = re.sub(r"[！？。，、；：！\?\!\.\,]", "", hook_text)
        clean = re.sub(r"\{[^}]*\}", "", clean)  # 去未填充占位符

        if len(clean) > MAX_TITLE_CHARS:
            clean = clean[:MAX_TITLE_CHARS - 1] + "…"

        return clean.strip() if clean.strip() else "精彩内容"

    def _generate_storyboard(
        self,
        segments: list[RewriteSegment],
        ctx: RewriteContext,
    ) -> list[StoryboardScene]:
        """从 segments 自动生成 storyboard 场景列表。

        Args:
            segments: 文案分段。
            ctx: 改写上下文。

        Returns:
            StoryboardScene 列表。
        """
        # 景别 + 运镜 自动映射
        shot_map: dict[str, tuple[str, str, str]] = {
            "hook": ("close_up", "zoom_in", "人物特写 开场 关注"),
            "pain_point": ("medium", "handheld", "中景 情绪 共鸣"),
            "solution": ("product_show", "tracking", "产品展示 方法 效果"),
            "social_proof": ("medium", "static", "中景 证明 数据"),
            "cta": ("close_up", "zoom_out", "特写 结尾 互动"),
        }

        # 快节奏：全部用 cut + 更紧凑的运镜
        fast_map: dict[str, tuple[str, str, str]] = {
            "hook": ("close_up", "zoom_in", "快切 特写 冲击"),
            "pain_point": ("medium", "handheld", "手持 抖动 情绪"),
            "solution": ("product_show", "tracking", "快切 展示 效果"),
            "social_proof": ("wide", "pan_right", "全景 摇镜 数据"),
            "cta": ("close_up", "zoom_out", "特写 结尾 关注"),
        }

        mapping = fast_map if ctx.is_fast_paced else shot_map

        scenes: list[StoryboardScene] = []
        for seg in segments:
            shot_type, cam, query = mapping.get(seg.purpose, ("medium", "static", "常规"))

            # Excitement 模式加更多动感
            if ctx.is_excitement_mode and seg.purpose in ("hook", "solution"):
                cam = "tracking"

            subtitle = seg.rewritten_text[:35] if seg.rewritten_text else ""

            scenes.append(StoryboardScene(
                scene_id=seg.index + 1,
                duration=seg.duration,
                shot_type=shot_type,
                camera_movement=cam,
                subtitle=subtitle,
                asset_query=f"{query} {seg.emotion}",
                emotion=seg.emotion,
            ))

        return scenes

    # ═══════════════════════════════════════════════════════════════
    # 辅助方法
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def _find_original_text(report: dict[str, Any], purpose: str) -> str:
        """从 report 的原始 segments 中找到对应 purpose 的文本。

        Args:
            report: 分析报告字典。
            purpose: 结构角色。

        Returns:
            匹配到的原始文本，找不到返回 ""。
        """
        script = report.get("script", {})
        if not isinstance(script, dict):
            return ""

        segments = script.get("segments", [])
        if not isinstance(segments, list):
            return ""

        for seg in segments:
            if isinstance(seg, dict) and seg.get("type") == purpose:
                return str(seg.get("text", ""))

        return ""

    @staticmethod
    def _weight_templates(
        templates: list[SegmentTemplate],
        style_tags: set[str],
    ) -> list[tuple[SegmentTemplate, int]]:
        """按 style_tags 匹配度对模板加权。

        匹配度 = 模板 tone_tags 与 style_tags 的交集大小。

        Args:
            templates: 模板列表。
            style_tags: 当前风格标签集合。

        Returns:
            [(template, weight), ...]，权重至少为 1。
        """
        result: list[tuple[SegmentTemplate, int]] = []
        for t in templates:
            overlap = len(t.tone_tags & style_tags)
            result.append((t, max(1, overlap + 1)))
        return result

    @staticmethod
    def _weighted_choice(
        weighted: list[tuple[SegmentTemplate, int]],
    ) -> Optional[SegmentTemplate]:
        """加权随机选择。

        Args:
            weighted: [(template, weight), ...]。

        Returns:
            选中的模板，列表为空返回 None。
        """
        if not weighted:
            return None

        templates, weights = zip(*weighted)
        total = sum(weights)
        r = random.random() * total
        cumulative = 0.0
        for t, w in weighted:
            cumulative += w
            if r <= cumulative:
                return t
        return weighted[-1][0]  # fallback

    def _build_polish_prompt(self, result: RewriteResult) -> str:
        """构建 LLM 润色 prompt。

        Args:
            result: 规则生成的基础结果。

        Returns:
            润色 prompt 字符串。
        """
        segments_text = "\n".join(
            f"[{seg.purpose}] {seg.rewritten_text}"
            for seg in result.segments
        )
        return (
            f"请润色以下短视频口播文案，增强口语感和节奏感，"
            f"但保持原意和结构不变：\n\n{segments_text}\n\n"
            f"直接输出润色后的文案，格式不变。"
        )

    def _apply_polished_text(
        self,
        result: RewriteResult,
        polished: str,
    ) -> None:
        """将 LLM 润色结果解析并应用到 segments。

        Args:
            result: 待更新的 RewriteResult。
            polished: LLM 润色后的文本。
        """
        # 简单策略：按行分割，尝试匹配 [purpose] 标记
        lines = polished.strip().split("\n")
        purpose_order = ["hook", "pain_point", "solution", "social_proof", "cta"]

        for line in lines:
            line = line.strip()
            for purpose in purpose_order:
                prefix = f"[{purpose}]"
                if line.startswith(prefix):
                    text = line[len(prefix):].strip()
                    if text:
                        for seg in result.segments:
                            if seg.purpose == purpose:
                                seg.rewritten_text = text
                                break
                    break


# ═══════════════════════════════════════════════════════════════════════════
# 便捷函数
# ═══════════════════════════════════════════════════════════════════════════

def rewrite_report(
    report: dict[str, Any],
    use_llm: bool = False,
) -> RewriteResult:
    """便捷函数：一键从 report 生成 RewriteResult。

    Args:
        report: 分析报告字典。
        use_llm: 是否尝试使用 LLM 润色（需要已设置 LLM 适配器）。

    Returns:
        RewriteResult。
    """
    rewriter = TextRewriter()
    if use_llm:
        return rewriter.rewrite_with_llm(report)
    return rewriter.rewrite(report)


def rewrite_report_file(
    report_path: str,
    use_llm: bool = False,
) -> RewriteResult:
    """便捷函数：从 report JSON 文件路径生成 RewriteResult。

    Args:
        report_path: report.json 路径。
        use_llm: 是否使用 LLM。

    Returns:
        RewriteResult。
    """
    import json
    from pathlib import Path

    data = json.loads(Path(report_path).read_text(encoding="utf-8"))
    return rewrite_report(data, use_llm)


# ═══════════════════════════════════════════════════════════════════════════
# 模块自检
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    """使用模拟 report 测试规则引擎。"""
    logger.info("text_rewrite.py 自检开始...")

    # ── 测试 1: 情绪型钩子 ──
    print("\n" + "=" * 60)
    print("  测试 1: 情绪型钩子")
    print("=" * 60)

    mock_emotional: dict[str, Any] = {
        "meta": {"video_name": "test_emotional.mp4", "duration_sec": 30.0},
        "hook": {"type": "情绪型", "score": 0.85, "reasons": ["情感共鸣强烈"]},
        "emotion": {
            "summary": {"dominant_emotion": "curiosity", "emotion_diversity": 3.0},
            "curve": [],
        },
        "speech_rate": {"chars_per_second": 5.0, "speech_density": "normal"},
        "editing": {"shot_count": 8, "avg_shot_duration_sec": 3.0},
        "script": {
            "full_text": "原测试文案",
            "structure": {"hook_pct": 0.2, "pain_point_pct": 0.25, "solution_pct": 0.35, "social_proof_pct": 0.1, "cta_pct": 0.1},
            "top_keywords": [["情感表达", 0.5], ["沟通", 0.3]],
        },
        "viral_factors": {"overall_score": 75},
    }

    rewriter = TextRewriter()
    result1 = rewriter.rewrite(mock_emotional)

    print(f"  title:  {result1.title}")
    print(f"  hook:   {result1.hook[:50]}...")
    print(f"  style:  {result1.style}")
    print(f"  method: {result1.metadata['rewrite_method']}")
    for seg in result1.segments:
        print(f"  [{seg.purpose}] {seg.emotion} | {seg.rewritten_text[:60]}...")

    assert result1.metadata["hook_type"] == "情绪型"
    assert len(result1.segments) == 5
    assert result1.segments[0].purpose == "hook"
    assert result1.segments[0].emotion == "curiosity"
    assert result1.metadata["rewrite_method"] == "rule_engine"
    logger.info("  测试 1 ✓")

    # ── 测试 2: 快节奏 + excitement ──
    print("\n" + "=" * 60)
    print("  测试 2: 快节奏 + excitement 组合")
    print("=" * 60)

    mock_fast: dict[str, Any] = {
        "meta": {"video_name": "test_fast.mp4", "duration_sec": 18.0},
        "hook": {"type": "数字型", "score": 0.9},
        "emotion": {
            "summary": {"dominant_emotion": "excitement", "emotion_diversity": 5.0},
            "curve": [{"sec": 0, "emotion": "excitement", "intensity": 0.9}],
        },
        "speech_rate": {"chars_per_second": 7.0, "speech_density": "very_high"},
        "editing": {"shot_count": 20, "avg_shot_duration_sec": 1.2},
        "script": {
            "full_text": "数字型原文案",
            "structure": {"hook_pct": 0.25, "pain_point_pct": 0.2, "solution_pct": 0.3, "social_proof_pct": 0.1, "cta_pct": 0.15},
            "top_keywords": [["AI工具", 0.6], ["效率", 0.4], ["办公", 0.3]],
        },
        "viral_factors": {"overall_score": 88},
    }

    result2 = rewriter.rewrite(mock_fast)

    print(f"  title:  {result2.title}")
    print(f"  hook:   {result2.hook[:50]}...")
    print(f"  style:  {result2.style}")
    print(f"  pace:   {result2.metadata['pace']}")
    print(f"  fast:   {result2.metadata['is_fast_paced']}")
    print(f"  excite: {result2.metadata['is_excitement_mode']}")
    for seg in result2.segments:
        print(f"  [{seg.purpose}] {seg.emotion} | dur={seg.duration:.0f}s | {seg.rewritten_text[:60]}...")

    assert result2.metadata["is_fast_paced"] == True
    assert result2.metadata["is_excitement_mode"] == True
    assert result2.metadata["pace"] == "fast"
    assert "快节奏" in result2.style or "兴奋" in result2.style or "夸张" in result2.style or "数字冲击" in result2.style
    # 快节奏时长应更短
    assert result2.segments[0].duration <= 2.5
    logger.info("  测试 2 ✓")

    # ── 测试 3: 反差型 ──
    print("\n" + "=" * 60)
    print("  测试 3: 反差型钩子")
    print("=" * 60)

    mock_contrast: dict[str, Any] = {
        "meta": {"video_name": "test_contrast.mp4", "duration_sec": 45.0},
        "hook": {"type": "反差型", "score": 0.78},
        "emotion": {"summary": {"dominant_emotion": "surprise", "emotion_diversity": 4.0}},
        "speech_rate": {"chars_per_second": 5.5, "speech_density": "normal"},
        "script": {
            "full_text": "你以为这很简单？其实..."
        },
    }

    result3 = rewriter.rewrite(mock_contrast)
    print(f"  title: {result3.title}")
    print(f"  hook:  {result3.hook[:50]}...")
    assert result3.metadata["hook_type"] == "反差型"
    logger.info("  测试 3 ✓")

    # ── 测试 4: 空数据降级 ──
    print("\n" + "=" * 60)
    print("  测试 4: 空 report 降级")
    print("=" * 60)
    result4 = rewriter.rewrite({})
    assert len(result4.segments) == 5
    assert result4.title != ""
    assert result4.hook != ""
    print(f"  title: {result4.title}")
    print(f"  段数: {len(result4.segments)}")
    logger.info("  测试 4 ✓")

    # ── 测试 5: 模板注册 ──
    print("\n" + "=" * 60)
    print("  测试 5: 自定义模板注册")
    print("=" * 60)
    rewriter.register_template(SegmentTemplate(
        name="自定义-测试钩子",
        purpose="hook",
        texts=["【自定义模板】这个消息太炸裂了！{topic}终于曝光！"],
        emotion="excitement",
        tone_tags={"测试", "自定义"},
    ))
    result5 = rewriter.rewrite(mock_emotional)
    print(f"  hook: {result5.hook[:50]}...")
    logger.info("  测试 5 ✓")

    # ── 测试 6: JSON 往返 ──
    print("\n" + "=" * 60)
    print("  测试 6: RewriteResult JSON 往返")
    print("=" * 60)
    d = result2.to_dict()
    restored = RewriteResult.from_dict(d)
    assert restored.title == result2.title
    assert len(restored.segments) == len(result2.segments)
    assert restored.metadata["is_fast_paced"] == result2.metadata["is_fast_paced"]
    logger.info("  测试 6 ✓")

    logger.info("\n全部自检通过 ✓")
