"""
分镜表构建器 — 将 RewriteSegment 列表映射为 StoryboardScene 列表。

职责：
    1. 接收 list[RewriteSegment]（text_rewrite 输出）
    2. 根据时长 / 情绪 / 目的 / 文案内容 自动决定 shot_type 和 camera_movement
    3. 生成字幕文本（精简版）和素材搜索关键词
    4. 输出 list[StoryboardScene]

核心规则（按优先级）：
    时长驱动:
        - duration ≤ 2s    → close_up
        - duration 3-5s    → medium
        - duration > 5s    → wide / product_show (按 purpose)
    情绪驱动:
        - emotion=excitement → camera_movement=shake
    剧情驱动:
        - 高潮段 (solution+excitement) → camera_movement=push_in
        - 反转段 (hook+反差/surprise)  → camera_movement=whip_pan
    Purpose 驱动:
        - hook          → close_up + zoom_in
        - pain_point    → medium + handheld
        - solution      → product_show + tracking
        - social_proof  → medium + static
        - cta           → close_up + zoom_out

扩展点:
    - register_rule()   — 注册自定义分镜规则
    - LLMShotAdvisor    — 未来接入 LLM 优化分镜

输入：list[RewriteSegment]
输出：list[StoryboardScene]

Usage:
    builder = StoryboardBuilder()
    scenes = builder.build(segments)
    for sc in scenes:
        print(f"#{sc.scene_id} {sc.shot_type} {sc.camera_movement}")
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Protocol

from loguru import logger

from .models import RewriteSegment, StoryboardScene


# ═══════════════════════════════════════════════════════════════════════════
# LLM 适配器协议（未来扩展点）
# ═══════════════════════════════════════════════════════════════════════════

class LLMShotAdvisor(Protocol):
    """LLM 分镜顾问协议 — 未来接入 Claude/OpenAI 时实现。

    定义了 StoryboardBuilder 与外部 LLM 的契约：
    - advise(segment_text, emotion, purpose, duration) → dict
    """

    def advise(
        self,
        segment_text: str,
        emotion: str,
        purpose: str,
        duration: float,
    ) -> dict[str, str]:
        """调用 LLM 为单个镜头推荐 shot_type 和 camera_movement。

        Args:
            segment_text: 口播文案。
            emotion: 情绪标签。
            purpose: 结构角色。
            duration: 时长（秒）。

        Returns:
            {"shot_type": str, "camera_movement": str, "reason": str}
        """
        ...


# ═══════════════════════════════════════════════════════════════════════════
# 分镜规则
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class ShotRule:
    """单条分镜映射规则。

    每条规则检查一个条件，命中后修改 ShotDirective（指令），
    后续规则可覆盖前序规则的决策（后发覆盖）。

    Attributes:
        name: 规则名称（日志用）。
        priority: 优先级，数字越大越先执行。
        category: 规则分类 — 'duration' / 'emotion' / 'plot' / 'purpose'.
        condition: 条件函数，签名 (seg: RewriteSegment) -> bool。
        apply: 应用函数，签名 (dir: ShotDirective, seg: RewriteSegment) -> None。
        enabled: 是否启用。
    """

    name: str
    priority: int
    category: str
    condition: Callable[[RewriteSegment], bool]
    apply: Callable[["ShotDirective", RewriteSegment], None]
    enabled: bool = True


# ═══════════════════════════════════════════════════════════════════════════
# ShotDirective — 单镜指令（规则填充，最终构建 ShotSpec）
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class ShotDirective:
    """单镜拍摄指令 — 规则引擎的输出。

    Attributes:
        shot_type: 景别。
        camera_movement: 运镜。
        reason: 决策原因（调试用）。
        subtitle: 字幕文本。
        asset_tags: 素材搜索标签列表。
    """

    shot_type: str = "medium"
    camera_movement: str = "static"
    reason: str = ""
    subtitle: str = ""
    asset_tags: list[str] = field(default_factory=list)


# ═══════════════════════════════════════════════════════════════════════════
# 关键词库 — asset_query 生成
# ═══════════════════════════════════════════════════════════════════════════

# 景别 → 中文搜索标签
SHOT_TYPE_ASSET_TAGS: dict[str, str] = {
    "close_up": "人物特写",
    "medium": "中景",
    "wide": "全景",
    "product_show": "产品展示",
    "text_overlay": "文字背景",
}

# 运镜 → 中文搜索标签
CAMERA_ASSET_TAGS: dict[str, str] = {
    "static": "固定",
    "zoom_in": "推近",
    "zoom_out": "拉远",
    "push_in": "推进",
    "pan_right": "右摇",
    "pan_left": "左摇",
    "whip_pan": "快速摇镜",
    "tracking": "跟拍",
    "handheld": "手持",
    "shake": "抖动",
    "aerial": "航拍",
}

# 情绪 → 搜索标签
EMOTION_ASSET_TAGS: dict[str, str] = {
    "curiosity": "好奇 悬念",
    "surprise": "震惊 反转",
    "anxiety": "焦虑 紧张",
    "excitement": "兴奋 高能",
    "confidence": "自信 专业",
    "trust": "信任 温暖",
    "enthusiasm": "热情 号召",
    "neutral": "中性 常规",
    "sadness": "悲伤 抒情",
    "anger": "愤怒 对抗",
}

# 文案关键词触发 → asset_query 追加标签
TEXT_TRIGGER_TAGS: dict[str, str] = {
    "数据": "数据图表",
    "%": "数据可视化",
    "对比": "前后对比",
    "方法": "教程步骤",
    "步骤": "分步演示",
    "案例": "案例展示",
    "展示": "产品展示",
    "效果": "效果演示",
    "关注": "关注按钮",
    "点赞": "点赞动画",
    "收藏": "收藏图标",
    "评论": "评论区",
    "转发": "分享动效",
}


# ═══════════════════════════════════════════════════════════════════════════
# StoryboardBuilder
# ═══════════════════════════════════════════════════════════════════════════

class StoryboardBuilder:
    """将 RewriteSegment 列表映射为 StoryboardScene 列表。

    工作流程：
        1. _apply_rules() — 逐段执行规则链，生成 ShotDirective
        2. _build_subtitle() — 从 rewritten_text 精简字幕
        3. _build_asset_query() — 聚合素材搜索关键词
        4. _assemble_scene() — 组装 StoryboardScene

    扩展方式：
        - register_rule()         — 注册自定义规则
        - set_llm_advisor()       — 接入 LLM 优化
        - build_with_llm()        — LLM 增强模式

    Usage:
        builder = StoryboardBuilder()
        scenes = builder.build(segments)
    """

    def __init__(self) -> None:
        """初始化构建器，加载内置规则."""
        self._rules: list[ShotRule] = self._build_default_rules()
        self._llm_advisor: Optional[LLMShotAdvisor] = None

        logger.info(f"StoryboardBuilder 初始化: {len(self._rules)} 条规则")

    # ── 公共入口 ──────────────────────────────────────────────────

    def build(self, segments: list[RewriteSegment]) -> list[StoryboardScene]:
        """主入口：将 RewriteSegment 列表转为 StoryboardScene 列表。

        Args:
            segments: text_rewrite 输出的文案分段列表。

        Returns:
            StoryboardScene 列表，scene_id 从 1 开始。
        """
        if not segments:
            logger.warning("segments 为空，返回空分镜列表")
            return []

        logger.info(f"开始构建分镜表: {len(segments)} 段 → 分镜")

        scenes: list[StoryboardScene] = []
        for i, seg in enumerate(segments):
            scene = self._build_scene(seg, scene_id=i + 1)
            scenes.append(scene)

        # 统计
        shot_types = Counter(sc.shot_type for sc in scenes)
        cam_types = Counter(sc.camera_movement for sc in scenes)

        logger.info(
            f"分镜表完成: {len(scenes)} 镜 | "
            f"景别={dict(shot_types)} | "
            f"运镜={dict(cam_types)}"
        )
        return scenes

    def build_from_rewrite_result(self, result: Any) -> list[StoryboardScene]:
        """从 RewriteResult 对象构建分镜。

        Args:
            result: RewriteResult 实例（含 segments）。

        Returns:
            StoryboardScene 列表。
        """
        segments = getattr(result, "segments", [])
        if not segments:
            logger.warning("RewriteResult.segments 为空")
            return []
        return self.build(segments)

    # ── LLM 扩展 ──────────────────────────────────────────────────

    def set_llm_advisor(self, advisor: LLMShotAdvisor) -> None:
        """设置 LLM 分镜顾问。

        Args:
            advisor: 实现 LLMShotAdvisor 协议的对象。
        """
        self._llm_advisor = advisor
        logger.info(f"LLM 分镜顾问已设置: {type(advisor).__name__}")

    def build_with_llm(
        self,
        segments: list[RewriteSegment],
        advisor: Optional[LLMShotAdvisor] = None,
    ) -> list[StoryboardScene]:
        """LLM 增强模式：先规则生成基础分镜，再用 LLM 逐镜优化。

        Args:
            segments: 文案分段列表。
            advisor: LLM 顾问（默认用已设置的）。

        Returns:
            StoryboardScene 列表。
        """
        llm = advisor or self._llm_advisor
        if llm is None:
            logger.warning("未设置 LLM 顾问，回退纯规则模式")
            return self.build(segments)

        scenes = self.build(segments)

        for scene in scenes:
            # 找到对应的 segment
            seg = segments[scene.scene_id - 1] if scene.scene_id <= len(segments) else None
            if seg is None:
                continue

            try:
                advice = llm.advise(
                    segment_text=seg.rewritten_text,
                    emotion=seg.emotion,
                    purpose=seg.purpose,
                    duration=seg.duration,
                )
                if advice.get("shot_type"):
                    old_type = scene.shot_type
                    scene.shot_type = advice["shot_type"]
                    logger.debug(
                        f"  LLM 优化 #{scene.scene_id}: "
                        f"{old_type} → {scene.shot_type}"
                    )
                if advice.get("camera_movement"):
                    old_cam = scene.camera_movement
                    scene.camera_movement = advice["camera_movement"]
                    logger.debug(
                        f"  LLM 优化 #{scene.scene_id} cam: "
                        f"{old_cam} → {scene.camera_movement}"
                    )
            except Exception as exc:
                logger.warning(f"LLM 优化 #{scene.scene_id} 失败: {exc}")

        logger.info(f"LLM 增强分镜完成: {len(scenes)} 镜")
        return scenes

    # ── 规则注册 ──────────────────────────────────────────────────

    def register_rule(self, rule: ShotRule) -> None:
        """注册自定义分镜规则。

        Args:
            rule: ShotRule 实例。
        """
        self._rules.append(rule)
        self._rules.sort(key=lambda r: r.priority, reverse=True)
        logger.info(f"已注册分镜规则: [{rule.name}] priority={rule.priority}")

    # ═══════════════════════════════════════════════════════════════
    # 单镜构建
    # ═══════════════════════════════════════════════════════════════

    def _build_scene(
        self,
        segment: RewriteSegment,
        scene_id: int,
    ) -> StoryboardScene:
        """为单个 RewriteSegment 构建 StoryboardScene。

        流程：
        1. 创建初始 ShotDirective（按 purpose 默认值）
        2. 执行规则链（按优先级）
        3. 生成字幕和素材关键词
        4. 组装 StoryboardScene

        Args:
            segment: 文案分段。
            scene_id: 镜头序号。

        Returns:
            StoryboardScene。
        """
        # Step 1: 初始指令（purpose 默认映射）
        directive = self._default_directive(segment)

        # Step 2: 规则链
        applied: list[str] = []
        for rule in self._rules:
            if not rule.enabled:
                continue
            try:
                if rule.condition(segment):
                    rule.apply(directive, segment)
                    applied.append(rule.name)
            except Exception as exc:
                logger.warning(f"规则 [{rule.name}] 执行失败: {exc}")

        if applied:
            logger.debug(
                f"  #{scene_id}: {len(applied)} 规则 — {', '.join(applied[:4])}"
            )

        # Step 3: 生成字幕和素材关键词
        subtitle = self._build_subtitle(segment.rewritten_text)
        asset_query = self._build_asset_query(directive, segment)

        return StoryboardScene(
            scene_id=scene_id,
            duration=round(segment.duration, 1),
            shot_type=directive.shot_type,
            camera_movement=directive.camera_movement,
            subtitle=subtitle,
            asset_query=asset_query,
            emotion=segment.emotion,
        )

    @staticmethod
    def _default_directive(segment: RewriteSegment) -> ShotDirective:
        """根据 purpose 生成默认 ShotDirective。

        Args:
            segment: 文案分段。

        Returns:
            初始 ShotDirective。
        """
        purpose_defaults: dict[str, tuple[str, str, str]] = {
            "hook": ("close_up", "zoom_in", "钩子开场，特写+推近吸引注意"),
            "pain_point": ("medium", "handheld", "痛点共鸣，手持增加真实感"),
            "solution": ("product_show", "tracking", "方案展示，产品环绕运镜"),
            "social_proof": ("medium", "static", "社交证明，中景固定呈现数据"),
            "cta": ("close_up", "zoom_out", "CTA结尾，特写拉远收束"),
        }

        shot_type, cam, reason = purpose_defaults.get(
            segment.purpose, ("medium", "static", "默认中景")
        )
        return ShotDirective(shot_type=shot_type, camera_movement=cam, reason=reason)

    # ═══════════════════════════════════════════════════════════════
    # 字幕生成
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def _build_subtitle(text: str) -> str:
        """从口播文案生成精简字幕（≤ 40 字）。

        策略：
        1. 去掉语气词和标点
        2. 取前 40 字
        3. 保持完整句子边界

        Args:
            text: 口播文案。

        Returns:
            字幕文本。
        """
        if not text:
            return ""

        # 去修饰前缀（语气词如 "注意！" "震惊！" "真的！"）
        cleaned = re.sub(
            r"^(注意！|记住！|关键是！|重点来了！|听好！|千万别眨眼！|"
            r"真的！|绝了！|天哪！|太强了！|震惊！|反转来了！|太夸张了吧！|"
            r"我真的会谢！|离谱！|不敢相信！|直接封神！|好用到哭！|"
            r"这也太绝了！|服了！|必须冲！|赶紧码住！|救命！|"
            r"我真的无语了！|求求了！|真不是我说！|太真实了！|"
            r"谁懂啊！|蚌埠住了！|破防了！|真的忍不了了！)",
            "",
            text,
        ).strip()

        # 截断到 40 字，尽量保持句尾完整
        if len(cleaned) <= 40:
            return cleaned

        truncated = cleaned[:40]
        # 回退到最后一个句号/问号/感叹号
        last_punct = max(
            truncated.rfind("。"),
            truncated.rfind("？"),
            truncated.rfind("！"),
            truncated.rfind("，"),
        )
        if last_punct > 20:  # 至少保留一半
            return truncated[:last_punct + 1]

        return truncated

    # ═══════════════════════════════════════════════════════════════
    # 素材搜索关键词生成
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def _build_asset_query(
        directive: ShotDirective,
        segment: RewriteSegment,
    ) -> str:
        """聚合素材搜索关键词。

        组合优先级:
        1. 景别中文标签
        2. 运镜中文标签
        3. 情绪搜索标签
        4. 文案触发标签（基于 rewritten_text 关键词匹配）

        Args:
            directive: 拍摄指令。
            segment: 文案分段。

        Returns:
            空格分隔的关键词字符串。
        """
        tags: list[str] = []

        # 景别标签
        shot_tag = SHOT_TYPE_ASSET_TAGS.get(directive.shot_type, directive.shot_type)
        if shot_tag:
            tags.append(shot_tag)

        # 运镜标签
        cam_tag = CAMERA_ASSET_TAGS.get(directive.camera_movement, directive.camera_movement)
        if cam_tag:
            tags.append(cam_tag)

        # 情绪标签
        emotion_tag = EMOTION_ASSET_TAGS.get(segment.emotion, "")
        if emotion_tag:
            tags.append(emotion_tag)

        # 文案关键词触发标签
        text = segment.rewritten_text
        for trigger, tag in TEXT_TRIGGER_TAGS.items():
            if trigger in text:
                tags.append(tag)

        # 合并 asset_tags（来自规则）
        tags.extend(directive.asset_tags)

        # 去重保序
        seen: set[str] = set()
        unique: list[str] = []
        for t in tags:
            if t and t not in seen:
                seen.add(t)
                unique.append(t)

        return " ".join(unique)

    # ═══════════════════════════════════════════════════════════════
    # 内置规则
    # ═══════════════════════════════════════════════════════════════

    def _build_default_rules(self) -> list[ShotRule]:
        """构建内置分镜规则（按优先级排序）。

        Returns:
            ShotRule 列表。
        """
        rules: list[ShotRule] = [

            # ── 时长规则 ──────────────────────────────────────
            ShotRule(
                name="duration_close_up",
                priority=200,
                category="duration",
                condition=lambda seg: 0 < seg.duration <= 2.0,
                apply=lambda d, seg: self._set_shot(
                    d, "close_up", "时长≤2s，特写"
                ),
            ),
            ShotRule(
                name="duration_medium",
                priority=190,
                category="duration",
                condition=lambda seg: 3.0 <= seg.duration <= 5.0,
                apply=lambda d, seg: self._set_shot(
                    d, "medium", "时长3-5s，中景"
                ),
            ),
            ShotRule(
                name="duration_wide",
                priority=180,
                category="duration",
                condition=lambda seg: seg.duration > 5.0,
                apply=lambda d, seg: self._set_shot(
                    d, "wide" if seg.purpose != "solution" else "product_show",
                    "时长>5s，全景/产品展示"
                ),
            ),

            # ── 情绪规则 — excitement → shake ─────────────────
            ShotRule(
                name="emotion_shake",
                priority=170,
                category="emotion",
                condition=lambda seg: seg.emotion == "excitement",
                apply=lambda d, seg: self._set_cam(
                    d, "shake", "excitement→镜头抖动"
                ),
            ),

            # ── 剧情规则 — 高潮 → push_in ─────────────────────
            ShotRule(
                name="climax_push_in",
                priority=160,
                category="plot",
                condition=lambda seg: (
                    seg.purpose == "solution"
                    and seg.emotion in ("excitement", "confidence")
                ),
                apply=lambda d, seg: self._set_cam(
                    d, "push_in", "solution+excitement→高潮推进"
                ),
            ),

            # ── 剧情规则 — 反转 → whip_pan ────────────────────
            ShotRule(
                name="reversal_whip_pan",
                priority=160,
                category="plot",
                condition=lambda seg: (
                    seg.purpose == "hook"
                    and seg.emotion in ("surprise", "excitement")
                    and any(
                        w in seg.rewritten_text
                        for w in ("反转", "反差", "没想到", "竟然",
                                   "原来", "其实", "你以为", "千万别")
                    )
                ),
                apply=lambda d, seg: self._set_cam(
                    d, "whip_pan", "反转剧情→快速摇镜"
                ),
            ),

            # ── 反转检测：pain_point 中也有反转 ────────────────
            ShotRule(
                name="reversal_pain_whip_pan",
                priority=155,
                category="plot",
                condition=lambda seg: (
                    seg.purpose == "pain_point"
                    and any(
                        w in seg.rewritten_text
                        for w in ("反转", "其实", "但不是", "然而", "不过")
                    )
                ),
                apply=lambda d, seg: self._set_cam(
                    d, "whip_pan", "痛点反转→快速摇镜"
                ),
            ),

            # ── 情绪规则 — curiosity → zoom_in ─────────────────
            ShotRule(
                name="curiosity_zoom_in",
                priority=140,
                category="emotion",
                condition=lambda seg: seg.emotion == "curiosity",
                apply=lambda d, seg: self._set_cam(
                    d, "zoom_in", "curiosity→推近制造悬念"
                ),
            ),

            # ── 情绪规则 — anxiety → handheld ──────────────────
            ShotRule(
                name="anxiety_handheld",
                priority=140,
                category="emotion",
                condition=lambda seg: seg.emotion == "anxiety",
                apply=lambda d, seg: self._set_cam(
                    d, "handheld", "anxiety→手持增加紧张感"
                ),
            ),

            # ── 情绪规则 — trust → static ──────────────────────
            ShotRule(
                name="trust_static",
                priority=140,
                category="emotion",
                condition=lambda seg: seg.emotion == "trust",
                apply=lambda d, seg: self._set_cam(
                    d, "static", "trust→固定建立信任"
                ),
            ),

            # ── 情绪规则 — enthusiasm → zoom_out ───────────────
            ShotRule(
                name="enthusiasm_zoom_out",
                priority=140,
                category="emotion",
                condition=lambda seg: seg.emotion == "enthusiasm",
                apply=lambda d, seg: self._set_cam(
                    d, "zoom_out", "enthusiasm→拉远收束"
                ),
            ),

            # ── purpose 规则 — hook → close_up ────────────────
            ShotRule(
                name="purpose_hook_closeup",
                priority=130,
                category="purpose",
                condition=lambda seg: seg.purpose == "hook",
                apply=lambda d, seg: self._set_shot(
                    d, "close_up", "钩子→特写吸引注意"
                ),
            ),

            # ── purpose 规则 — pain_point → medium ────────────
            ShotRule(
                name="purpose_pain_medium",
                priority=130,
                category="purpose",
                condition=lambda seg: seg.purpose == "pain_point",
                apply=lambda d, seg: self._set_shot(
                    d, "medium", "痛点→中景共鸣"
                ),
            ),

            # ── purpose 规则 — solution → product_show ────────
            ShotRule(
                name="purpose_solution_product",
                priority=130,
                category="purpose",
                condition=lambda seg: seg.purpose == "solution",
                apply=lambda d, seg: self._set_shot(
                    d, "product_show", "方案→产品展示"
                ),
            ),

            # ── purpose 规则 — cta → close_up ─────────────────
            ShotRule(
                name="purpose_cta_closeup",
                priority=130,
                category="purpose",
                condition=lambda seg: seg.purpose == "cta",
                apply=lambda d, seg: self._set_shot(
                    d, "close_up", "CTA→特写号召"
                ),
            ),

            # ── 时长-情绪复合规则 — 长段 excitement → tracking ──
            # 优先级设在 climax_push_in(160) 和 emotion_shake(170) 之间，
            # 这样 climax_push_in 会在之后运行并正确覆盖为 push_in
            ShotRule(
                name="long_excitement_tracking",
                priority=165,
                category="emotion",
                condition=lambda seg: (
                    seg.duration > 3.0
                    and seg.emotion == "excitement"
                    and seg.purpose != "solution"  # 不覆盖高潮段
                ),
                apply=lambda d, seg: self._set_cam(
                    d, "tracking", "长段excitement→跟拍保持动感"
                ),
            ),

            # ── 文案触发 — 含"对比" → 附加 asset tag ─────────
            ShotRule(
                name="text_contrast_tag",
                priority=50,
                category="purpose",
                condition=lambda seg: "对比" in seg.rewritten_text,
                apply=lambda d, seg: self._add_asset_tag(d, "前后对比"),
            ),

            # ── 文案触发 — 含"数据" → 附加 asset tag ──────────
            ShotRule(
                name="text_data_tag",
                priority=50,
                category="purpose",
                condition=lambda seg: (
                    "数据" in seg.rewritten_text
                    or "%" in seg.rewritten_text
                    or bool(re.search(r"\d+%", seg.rewritten_text))
                ),
                apply=lambda d, seg: self._add_asset_tag(d, "数据可视化"),
            ),
        ]

        rules.sort(key=lambda r: r.priority, reverse=True)
        return rules

    # ── 规则 apply 辅助方法 ──────────────────────────────────────

    @staticmethod
    def _set_shot(d: ShotDirective, shot_type: str, reason: str) -> None:
        """设置景别。

        Args:
            d: 指令。
            shot_type: 新景别。
            reason: 原因。
        """
        d.shot_type = shot_type
        d.reason = reason

    @staticmethod
    def _set_cam(d: ShotDirective, camera_movement: str, reason: str) -> None:
        """设置运镜。

        Args:
            d: 指令。
            camera_movement: 新运镜。
            reason: 原因。
        """
        d.camera_movement = camera_movement
        d.reason = reason

    @staticmethod
    def _add_asset_tag(d: ShotDirective, tag: str) -> None:
        """追加素材搜索标签。

        Args:
            d: 指令。
            tag: 标签。
        """
        if tag not in d.asset_tags:
            d.asset_tags.append(tag)


# ═══════════════════════════════════════════════════════════════════════════
# 便捷函数
# ═══════════════════════════════════════════════════════════════════════════

def build_storyboard_scenes(
    segments: list[RewriteSegment],
) -> list[StoryboardScene]:
    """便捷函数：一键将 segments 转为 storyboard scenes。

    Args:
        segments: RewriteSegment 列表。

    Returns:
        StoryboardScene 列表。
    """
    builder = StoryboardBuilder()
    return builder.build(segments)


# ═══════════════════════════════════════════════════════════════════════════
# 模块自检
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    """使用模拟 segments 测试全部规则。"""
    from collections import Counter

    logger.info("storyboard.py 自检开始...")

    # ── 构造测试 segments（覆盖各种场景）──
    test_segments: list[RewriteSegment] = [
        # 钩子 — 反转型 (surprise) → 预期 whip_pan
        RewriteSegment(
            index=0, start=0.0, end=2.0,
            original_text="",
            rewritten_text="震惊！你以为这很简单？其实90%的人都做错了！",
            emotion="surprise", purpose="hook",
        ),
        # 痛点 — anxiety → 预期 handheld
        RewriteSegment(
            index=1, start=2.0, end=6.0,
            original_text="",
            rewritten_text="每次加班到凌晨做PPT，你是不是也崩溃？",
            emotion="anxiety", purpose="pain_point",
        ),
        # 方案 — excitement (高潮) → 预期 push_in
        RewriteSegment(
            index=2, start=6.0, end=13.0,
            original_text="",
            rewritten_text="其实只需这个AI工具，效率直接翻3倍！数据证明80%的人都在用！",
            emotion="excitement", purpose="solution",
        ),
        # 社交证明 — trust → 预期 static
        RewriteSegment(
            index=3, start=13.0, end=17.0,
            original_text="",
            rewritten_text="我已经用了一个月，你看这是前后对比，效果真的肉眼可见！",
            emotion="trust", purpose="social_proof",
        ),
        # CTA — enthusiasm → 预期 zoom_out
        RewriteSegment(
            index=4, start=17.0, end=20.0,
            original_text="",
            rewritten_text="赶紧点赞收藏！评论区告诉我你最想要哪个工具！",
            emotion="enthusiasm", purpose="cta",
        ),
        # 额外：短 duration hook → 预期 close_up
        RewriteSegment(
            index=5, start=20.0, end=21.5,
            original_text="",
            rewritten_text="注意！重点来了！",
            emotion="curiosity", purpose="hook",
        ),
    ]

    builder = StoryboardBuilder()
    scenes = builder.build(test_segments)

    print(f"\n{'='*65}")
    print(f"  Storyboard ({len(scenes)} scenes)")
    print(f"{'='*65}")
    print(f"  {'#':<4} {'dur':<6} {'shot_type':<14} {'camera':<14} {'emotion':<14} {'subtitle'}")
    print(f"  {'-'*63}")

    for sc in scenes:
        sub = sc.subtitle[:28] + "…" if len(sc.subtitle) > 30 else sc.subtitle
        print(
            f"  {sc.scene_id:<4} "
            f"{sc.duration:<6.1f} "
            f"{sc.shot_type:<14} "
            f"{sc.camera_movement:<14} "
            f"{sc.emotion:<14} "
            f"{sub}"
        )

    print(f"\n  asset_queries:")
    for sc in scenes:
        print(f"    #{sc.scene_id}: {sc.asset_query}")

    # ── 断言 ──
    assert len(scenes) == 6

    # #1: surprise hook, 2.0s → close_up (duration≤2), whip_pan (反转)
    assert scenes[0].shot_type == "close_up"
    assert scenes[0].camera_movement == "whip_pan"

    # #2: anxiety pain_point, 4.0s → medium, handheld
    assert scenes[1].shot_type == "medium"
    assert scenes[1].camera_movement == "handheld"

    # #3: excitement solution, 7.0s → product_show (duration>5 + solution), push_in
    assert scenes[2].shot_type == "product_show"
    assert scenes[2].camera_movement == "push_in"

    # #4: trust social_proof, 4.0s → medium, static
    assert scenes[3].camera_movement == "static"

    # #5: enthusiasm cta, 3.0s → close_up (purpose_cta), zoom_out
    assert scenes[4].shot_type == "close_up"
    assert scenes[4].camera_movement == "zoom_out"

    # #6: short hook, 1.5s → close_up (duration rule)
    assert scenes[5].shot_type == "close_up"
    assert scenes[5].duration == 1.5

    # 验证 subtitle 长度
    for sc in scenes:
        assert len(sc.subtitle) <= 40, f"#{sc.scene_id} subtitle 超长: {len(sc.subtitle)}"

    # 验证 asset_query 非空
    for sc in scenes:
        assert sc.asset_query, f"#{sc.scene_id} asset_query 为空"

    logger.info("  基础断言全部通过 ✓")

    # ── 测试空输入 ──
    empty_scenes = builder.build([])
    assert empty_scenes == []
    logger.info("  空输入测试 ✓")

    # ── 测试规则注册 ──
    def _custom_apply(d: ShotDirective, seg: RewriteSegment) -> None:
        d.shot_type = "text_overlay"
        d.reason = "custom test"

    builder.register_rule(ShotRule(
        name="test_custom_rule",
        priority=1,  # 最低优先级 = 最后执行 = 覆盖所有规则
        category="purpose",
        condition=lambda seg: True,
        apply=_custom_apply,
    ))
    custom_scenes = builder.build([test_segments[0]])
    assert custom_scenes[0].shot_type == "text_overlay"
    logger.info("  自定义规则测试 ✓")

    # ── 测试 JSON 往返 ──
    d = scenes[0].to_dict()
    restored = StoryboardScene.from_dict(d)
    assert restored.scene_id == scenes[0].scene_id
    assert restored.shot_type == scenes[0].shot_type
    assert restored.camera_movement == scenes[0].camera_movement
    logger.info("  JSON 往返测试 ✓")

    logger.info("\n全部自检通过 ✓")
