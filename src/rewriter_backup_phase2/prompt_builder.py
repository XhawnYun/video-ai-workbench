"""
Prompt 构建器 — 将 report + 爆点列表 组装为 LLM 重写 prompt。

职责：
    1. 读取 report dict（原始分析报告）
    2. 读取 list[ExplosivePoint]（structure_parser 提取的爆点）
    3. 按 7 个维度聚合信息，填充结构化 prompt
    4. 输出可直接送入 LLM 的单条 prompt 字符串

Prompt 结构（固定 7 段）：
    【视频摘要】  — 基本信息 + 原文案概要
    【Hook分析】  — 钩子类型与评分
    【语速分析】  — 口播节奏
    【情绪分析】  — 情绪曲线与主导情绪
    【镜头节奏】  — 剪辑密度与镜头数据
    【平台特征】  — 目标平台偏好
    【爆点公式】  — 可复制要素

LLM 要求输出（结构化）：
    标题：
    开头3秒：
    分段脚本：
    情绪标签：
    素材建议：

特性：
    - 纯 f-string 模板，无外部模板引擎
    - 通过 PLATFORM_PROFILES 常量支持抖音/快手/小红书差异化
    - 模板通过 TemplateRegistry 注册，易于扩展
    - 数据缺失时显示 "（无数据）"，不炸 prompt

Usage:
    builder = PromptBuilder(platform="douyin")
    prompt = builder.build(report_dict, explosive_points)
    # prompt 可直接送入 llm_client.generate()
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from loguru import logger

from .models import ExplosivePoint


# ═══════════════════════════════════════════════════════════════════════════
# 平台差异化配置
# ═══════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class PlatformProfile:
    """单个平台的创作偏好参数。

    Attributes:
        key: 平台标识 ('douyin' / 'kuaishou' / 'xiaohongshu').
        label: 中文名称.
        optimal_duration: 推荐时长范围描述.
        hook_style: 钩子风格偏好.
        speech_style: 语速/口播风格.
        subtitle_style: 字幕风格.
        bgm_style: BGM 风格偏好.
        emotion_prefer: 偏好情绪.
        editing_style: 剪辑风格偏好.
        content_tone: 内容调性.
    """

    key: str
    label: str = ""
    optimal_duration: str = ""
    hook_style: str = ""
    speech_style: str = ""
    subtitle_style: str = ""
    bgm_style: str = ""
    emotion_prefer: str = ""
    editing_style: str = ""
    content_tone: str = ""


# 三平台完整配置
PLATFORM_PROFILES: dict[str, PlatformProfile] = {
    "douyin": PlatformProfile(
        key="douyin",
        label="抖音",
        optimal_duration="15-60秒，黄金前3秒定生死",
        hook_style="强冲击、数字型/反差型优先，3秒内必须有视觉+文案双重刺激",
        speech_style="快语速 (5-7字/秒)，连续输出不拖沓，停顿≤0.3秒",
        subtitle_style="大字弹幕式，关键词高亮（黄/红色），每屏≤10字",
        bgm_style="强节奏电子/嘻哈，BPM 100-150，卡点剪辑",
        emotion_prefer="好奇→兴奋→满足 三段式，情绪起伏大",
        editing_style="快切为主 (1-2秒/镜)，cut占比≥70%，少用叠化",
        content_tone="接地气、口语化、节奏感强，适合口播+演示混剪",
    ),
    "kuaishou": PlatformProfile(
        key="kuaishou",
        label="快手",
        optimal_duration="10-45秒，前5秒建立信任感",
        hook_style="真实感开头，痛点型/利益型优先，老铁人设",
        speech_style="中快语速 (4-6字/秒)，口语化带方言感，像跟朋友聊天",
        subtitle_style="中等大小，白字黑边，每屏≤15字",
        bgm_style="流行/乡土/喊麦风，BPM 90-140，人声突出",
        emotion_prefer="共鸣→信任→行动，情绪真实不夸张",
        editing_style="中快切为主 (1.5-3秒/镜)，适当手持感",
        content_tone="接地气、真实感、信任驱动，突出实用性",
    ),
    "xiaohongshu": PlatformProfile(
        key="xiaohongshu",
        label="小红书",
        optimal_duration="30-90秒，信息密度高",
        hook_style="精致封面+文字标题，利益型/教程型优先",
        speech_style="中等语速 (3-5字/秒)，清晰有条理，适合教程讲解",
        subtitle_style="精致排版，多色标记，每屏≤20字，适合截图传播",
        bgm_style="轻快流行/Lo-fi/钢琴，BPM 70-120，不抢人声",
        emotion_prefer="好奇→认可→收藏 逻辑驱动，情绪温和但有共鸣",
        editing_style="中等节奏 (2-4秒/镜)，精致转场，画面美感优先",
        content_tone="精致、专业、有审美，突出干货和生活方式",
    ),
}

# 默认（不指定平台时使用）
DEFAULT_PLATFORM_PROFILE = PlatformProfile(
    key="default",
    label="短视频通用",
    optimal_duration="15-60秒",
    hook_style="强钩子优先",
    speech_style="口语化，节奏感强",
    subtitle_style="关键词高亮",
    bgm_style="节奏感BGM",
    emotion_prefer="好奇→共鸣→行动",
    editing_style="快节奏剪辑",
    content_tone="口语化、接地气",
)


# ═══════════════════════════════════════════════════════════════════════════
# Prompt 模板 — 7 个段，全部 f-string 兼容
# ═══════════════════════════════════════════════════════════════════════════

# ── Section 1: 视频摘要 ──
SECTION_VIDEO_SUMMARY: str = """【视频摘要】
- 视频名称: {video_name}
- 视频时长: {duration_sec:.0f}秒
- 爆款综合评分: {viral_score:.0f}/100
- 原文案字数: {original_char_count}字
- 原文案前100字: {original_snippet}
- 文案结构分布: {structure_text}"""

# ── Section 2: Hook 分析 ──
SECTION_HOOK: str = """【Hook分析】
- 钩子类型: {hook_type}
- 钩子评分: {hook_score:.2f}/1.0 ({hook_level})
- 详细原因: {hook_reasons}
- 目标平台 ({platform_label}) 钩子建议: {platform_hook_style}"""

# ── Section 3: 语速分析 ──
SECTION_SPEECH: str = """【语速分析】
- 口播语速: {speech_rate:.1f}字/秒 ({speech_level})
- 停顿比: {pause_text}
- 语音密度: {speech_density}
- 目标平台 ({platform_label}) 语速建议: {platform_speech_style}"""

# ── Section 4: 情绪分析 ──
SECTION_EMOTION: str = """【情绪分析】
- 主导情绪: {dominant_emotion}
- 情绪曲线峰值: {emotion_peaks}
- 情绪多样性: {emotion_diversity}
- 目标平台 ({platform_label}) 情绪偏好: {platform_emotion_prefer}"""

# ── Section 5: 镜头节奏 ──
SECTION_RHYTHM: str = """【镜头节奏】
- 总镜头数: {shot_count}
- 平均镜头时长: {avg_shot_duration:.1f}秒/镜 ({pace_label})
- 镜头密度: {shot_density:.2f}镜/秒
- 转场类型: {transition_types}
- 目标平台 ({platform_label}) 剪辑建议: {platform_editing_style}"""

# ── Section 6: 平台特征 ──
SECTION_PLATFORM: str = """【平台特征 — 目标: {platform_label}】
- 推荐时长: {platform_duration}
- 内容调性: {platform_tone}
- BGM风格: {platform_bgm}
- 字幕风格: {platform_subtitle}
- 最佳适配平台: {best_platform_label}
- 各平台适配分: {platform_scores}"""

# ── Section 7: 爆点公式 ──
SECTION_VIRAL_FORMULA: str = """【爆点公式 — 可复制要素】
{formula_items}"""

# ── LLM 输出格式要求 ──
SECTION_OUTPUT_FORMAT: str = """【输出要求】
请基于以上分析，创作一条适合**{platform_label}**平台的{style}风格全新视频脚本。

必须按以下格式输出（用中文冒号）：

标题：（≤15字，吸引点击）
开头3秒：（≤40字，黄金钩子，与标题呼应）
分段脚本：
  段1 (hook):（口播文案）
  段2 (pain_point):（口播文案）
  段3 (solution):（口播文案）
  段4 (social_proof):（口播文案）
  段5 (cta):（口播文案）
情绪标签：（每段对应的情绪标签，逗号分隔）
素材建议：（每段需要什么类型的画面/素材，逗号分隔）

创作约束：
1. 总字数控制在{max_chars}字以内
2. 严格保留原文案的结构比例
3. 内容必须全新创作，不得照搬原文案
4. 语言口语化，像真人说话
5. 符合{platform_label}平台调性（{platform_tone}）"""


# ═══════════════════════════════════════════════════════════════════════════
# 模板注册表 — 支持运行时扩展
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class TemplateRegistry:
    """Prompt 模板注册表。

    将 7 个段 + 输出格式的模板集中管理，支持：
    - 按名称获取模板
    - 运行时注册自定义模板
    - 重置为默认模板

    Attributes:
        sections: 有序的段模板列表 [(name, template_str), ...].
    """

    sections: list[tuple[str, str]] = field(default_factory=lambda: [
        ("video_summary", SECTION_VIDEO_SUMMARY),
        ("hook", SECTION_HOOK),
        ("speech", SECTION_SPEECH),
        ("emotion", SECTION_EMOTION),
        ("rhythm", SECTION_RHYTHM),
        ("platform", SECTION_PLATFORM),
        ("viral_formula", SECTION_VIRAL_FORMULA),
    ])
    output_format: str = SECTION_OUTPUT_FORMAT

    def get_section(self, name: str) -> str | None:
        """按名称获取段模板。

        Args:
            name: 段名称，如 'hook', 'speech'.

        Returns:
            模板字符串，不存在返回 None.
        """
        for n, tpl in self.sections:
            if n == name:
                return tpl
        return None

    def register_section(
        self, name: str, template: str, after: str | None = None
    ) -> None:
        """注册或替换一个段模板。

        Args:
            name: 段名称.
            template: 新模板字符串.
            after: 插入位置（在某段之后）。为 None 则追加到末尾。
        """
        # 移除已有同名模板
        self.sections = [(n, t) for n, t in self.sections if n != name]

        if after is not None:
            for i, (n, _) in enumerate(self.sections):
                if n == after:
                    self.sections.insert(i + 1, (name, template))
                    logger.info(f"模板 [{name}] 已注册在 [{after}] 之后")
                    return

        self.sections.append((name, template))
        logger.info(f"模板 [{name}] 已追加到末尾")

    def set_output_format(self, template: str) -> None:
        """替换输出格式模板。

        Args:
            template: 新的输出格式模板字符串.
        """
        self.output_format = template
        logger.info("输出格式模板已更新")


# ═══════════════════════════════════════════════════════════════════════════
# PromptBuilder
# ═══════════════════════════════════════════════════════════════════════════

class PromptBuilder:
    """将 report + 爆点 组装为 LLM prompt。

    工作流程：
        1. 从 report 各字段提取结构化数据
        2. 从 explosive_points 按 type 聚合爆点
        3. 逐段填充模板（7 个信息段 + 1 个输出格式段）
        4. 用空行拼接为完整 prompt 字符串

    平台支持：
        通过 platform 参数指定目标平台，
        自动注入该平台的创作偏好提示。

    Usage:
        builder = PromptBuilder(platform="douyin", style="口语化")
        prompt = builder.build(report_dict, explosive_points)
        # 送入 LLM
        from src.rewriter.llm_client import generate
        result = generate(prompt)
    """

    # ── 爆点 type → 段映射 ──
    # 用于将 ExplosivePoint 按 type 分流到对应段
    POINT_TYPE_TO_SECTION: dict[str, str] = {
        "hook_type": "hook",
        "viral_score": "video_summary",
        "viral_dimension": "video_summary",
        "shot_rhythm": "rhythm",
        "speech_rate": "speech",
        "emotion_type": "emotion",
        "emotion_peak": "emotion",
        "platform_fit": "platform",
        "keywords": "video_summary",
        "plot_summary": "viral_formula",
    }

    def __init__(
        self,
        platform: str = "douyin",
        style: str = "口语化",
        registry: TemplateRegistry | None = None,
    ) -> None:
        """初始化 Prompt 构建器。

        Args:
            platform: 目标平台，'douyin' / 'kuaishou' / 'xiaohongshu'。
            style: 文案风格标签，如 '口语化' / '专业感' / '幽默'。
            registry: 自定义模板注册表，None 则用默认。
        """
        self.platform = platform if platform in PLATFORM_PROFILES else "douyin"
        self.style = style
        self.registry = registry or TemplateRegistry()

        profile = PLATFORM_PROFILES.get(self.platform, DEFAULT_PLATFORM_PROFILE)
        logger.info(
            f"PromptBuilder 初始化: platform={profile.label}, style={style}"
        )

    # ── 公共入口 ──────────────────────────────────────────────────

    def build(
        self,
        report: dict[str, Any],
        explosive_points: list[ExplosivePoint],
    ) -> str:
        """主入口：构建完整 LLM prompt。

        Args:
            report: analyzer 输出的完整 report 字典。
            explosive_points: StructureParser 提取的爆点列表。

        Returns:
            完整 prompt 字符串，可直接送入 LLM。
        """
        logger.info(f"开始构建 Prompt ({self.platform})...")

        # 按 type 分组爆点，方便各段引用
        grouped = self._group_points(explosive_points)

        # 构建上下文字典（所有模板变量在此计算）
        ctx = self._build_context(report, grouped)

        # 逐段渲染
        sections_rendered: list[str] = []
        for name, template in self.registry.sections:
            try:
                rendered = template.format(**ctx)
                sections_rendered.append(rendered)
            except KeyError as exc:
                logger.warning(f"模板 [{name}] 缺少变量: {exc}，跳过")
            except Exception as exc:
                logger.warning(f"模板 [{name}] 渲染失败: {exc}，跳过")

        # 输出格式段
        try:
            output_section = self.registry.output_format.format(**ctx)
            sections_rendered.append(output_section)
        except Exception as exc:
            logger.warning(f"输出格式模板渲染失败: {exc}")
            sections_rendered.append("【输出要求】\n请按结构化格式输出。")

        # 用空行拼接
        prompt = "\n\n".join(sections_rendered)

        logger.info(
            f"Prompt 构建完成: {len(sections_rendered)} 段, "
            f"总 {len(prompt)} 字符"
        )
        return prompt

    def build_system_user(
        self,
        report: dict[str, Any],
        explosive_points: list[ExplosivePoint],
    ) -> list[dict[str, str]]:
        """构建 system + user 双消息格式（适配 OpenAI chat API）。

        Args:
            report: 分析报告字典。
            explosive_points: 爆点列表。

        Returns:
            [{"role": "system", "content": str}, {"role": "user", "content": str}]
        """
        profile = PLATFORM_PROFILES.get(self.platform, DEFAULT_PLATFORM_PROFILE)
        system = (
            f"你是资深短视频内容策划专家，擅长{profile.label}平台的爆款内容创作。"
            f"你的任务是基于视频拆解数据，创作一条适合{profile.label}平台的全新视频脚本。"
            f"输出风格：{self.style}。必须严格遵循要求的输出格式。"
        )
        user = self.build(report, explosive_points)
        logger.info(f"构建 chat messages: system={len(system)}c, user={len(user)}c")
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

    # ── 模板注册表操作 ────────────────────────────────────────────

    def register_section(self, name: str, template: str, after: str | None = None) -> None:
        """注册自定义段模板。

        Args:
            name: 段名称。
            template: f-string 模板，可用 {ctx} 中的变量。
            after: 插入位置段名。
        """
        self.registry.register_section(name, template, after)

    def set_output_format(self, template: str) -> None:
        """自定义 LLM 输出格式模板。

        Args:
            template: f-string 模板字符串。
        """
        self.registry.set_output_format(template)

    # ═══════════════════════════════════════════════════════════════
    # 上下文构建
    # ═══════════════════════════════════════════════════════════════

    def _build_context(
        self,
        report: dict[str, Any],
        grouped: dict[str, list[ExplosivePoint]],
    ) -> dict[str, Any]:
        """构建模板渲染上下文 —— 一个包含所有变量的 dict。

        Args:
            report: 分析报告字典。
            grouped: 按 type 分组的爆点 dict。

        Returns:
            上下文字典，key 对应模板中的 {变量名}。
        """
        ctx: dict[str, Any] = {}

        # ── 基础信息 ──
        meta = report.get("meta", {}) if isinstance(report.get("meta"), dict) else {}
        script = report.get("script", {}) if isinstance(report.get("script"), dict) else {}
        editing = report.get("editing", {}) if isinstance(report.get("editing"), dict) else {}
        emotion = report.get("emotion", {}) if isinstance(report.get("emotion"), dict) else {}
        hook = report.get("hook", {}) if isinstance(report.get("hook"), dict) else {}
        platform_data = report.get("platform", {}) if isinstance(report.get("platform"), dict) else {}
        formula = report.get("viral_formula", {}) if isinstance(report.get("viral_formula"), dict) else {}
        speech = report.get("speech_rate", {}) if isinstance(report.get("speech_rate"), dict) else {}

        profile = PLATFORM_PROFILES.get(self.platform, DEFAULT_PLATFORM_PROFILE)

        # ── 视频摘要段变量 ──
        ctx["video_name"] = str(meta.get("video_name", "未知"))
        ctx["duration_sec"] = float(meta.get("duration_sec", 0))
        ctx["viral_score"] = self._get_viral_score(report, grouped)
        full_text = str(script.get("full_text", ""))
        ctx["original_char_count"] = len(full_text)
        ctx["original_snippet"] = full_text[:100].replace("\n", " ") + ("..." if len(full_text) > 100 else "")
        ctx["structure_text"] = self._format_structure(script.get("structure", {}))

        # ── Hook 段变量 ──
        ctx["hook_type"] = self._safe_str(hook.get("type"), "未知")
        ctx["hook_score"] = float(hook.get("score", 0))
        ctx["hook_level"] = self._score_label(ctx["hook_score"])
        reasons = hook.get("reasons", [])
        ctx["hook_reasons"] = "；".join(str(r) for r in reasons[:3]) if reasons else "无详细数据"
        ctx["platform_hook_style"] = profile.hook_style
        ctx["platform_label"] = profile.label

        # ── 语速段变量 ──
        ctx["speech_rate"] = self._get_speech_rate(speech, script, report.get("audio", {}))
        ctx["speech_level"] = self._speech_level_label(ctx["speech_rate"])
        pause_ratio = float(speech.get("pause_ratio", -1))
        ctx["pause_text"] = f"{pause_ratio:.2f}" if pause_ratio >= 0 else "无数据"
        ctx["speech_density"] = str(speech.get("speech_density", "无数据"))
        ctx["platform_speech_style"] = profile.speech_style

        # ── 情绪段变量 ──
        emotion_summary = emotion.get("summary", {}) if isinstance(emotion.get("summary"), dict) else {}
        ctx["dominant_emotion"] = self._safe_str(emotion_summary.get("dominant_emotion"), "无数据")
        ctx["emotion_peaks"] = self._format_emotion_peaks(emotion.get("curve", []))
        ctx["emotion_diversity"] = (
            f"{float(emotion_summary.get('emotion_diversity', 0)):.1f}/7"
            if emotion_summary.get("emotion_diversity") is not None
            else "无数据"
        )
        ctx["platform_emotion_prefer"] = profile.emotion_prefer

        # ── 镜头节奏段变量 ──
        ctx["shot_count"] = int(editing.get("shot_count", 0))
        ctx["avg_shot_duration"] = float(editing.get("avg_shot_duration_sec", 0))
        ctx["pace_label"] = self._pace_label(ctx["avg_shot_duration"])
        video_dur = float(meta.get("duration_sec", 0))
        ctx["shot_density"] = (
            ctx["shot_count"] / video_dur if video_dur > 0 and ctx["shot_count"] > 0 else 0.0
        )
        transitions = editing.get("transitions", [])
        if transitions:
            trans_names = Counter(t.get("type", "cut") for t in transitions)
            ctx["transition_types"] = ", ".join(
                f"{k}×{v}" for k, v in trans_names.most_common(5)
            )
        else:
            ctx["transition_types"] = "无数据"
        ctx["platform_editing_style"] = profile.editing_style

        # ── 平台段变量 ──
        ctx["platform_duration"] = profile.optimal_duration
        ctx["platform_tone"] = profile.content_tone
        ctx["platform_bgm"] = profile.bgm_style
        ctx["platform_subtitle"] = profile.subtitle_style
        best_platform = str(platform_data.get("best_platform", self.platform))
        best_label_map = {"douyin": "抖音", "kuaishou": "快手", "xiaohongshu": "小红书"}
        ctx["best_platform_label"] = best_label_map.get(best_platform, best_platform)
        ctx["platform_scores"] = self._format_platform_scores(platform_data, best_label_map)

        # ── 爆点公式段变量 ──
        ctx["formula_items"] = self._format_formula(formula, grouped)

        # ── 输出格式段变量 ──
        ctx["style"] = self.style
        ctx["max_chars"] = max(80, int(ctx["duration_sec"] * 5))

        return ctx

    # ═══════════════════════════════════════════════════════════════
    # 辅助：爆点分组
    # ═══════════════════════════════════════════════════════════════

    def _group_points(
        self, points: list[ExplosivePoint]
    ) -> dict[str, list[ExplosivePoint]]:
        """按 type 将爆点分桶。

        Args:
            points: 爆点列表。

        Returns:
            {type: [ExplosivePoint, ...]}。
        """
        grouped: dict[str, list[ExplosivePoint]] = {}
        for p in points:
            grouped.setdefault(p.type, []).append(p)
        return grouped

    # ═══════════════════════════════════════════════════════════════
    # 辅助：格式化方法
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def _safe_str(value: Any, default: str = "无数据") -> str:
        """安全取字符串值，None / 空串 → default。

        Args:
            value: 任意值。
            default: 默认返回值。

        Returns:
            非空字符串。
        """
        s = str(value).strip() if value is not None else ""
        return s if s else default

    @staticmethod
    def _score_label(score: float) -> str:
        """将 0-1 分数转为中文等级。

        Args:
            score: 评分值。

        Returns:
            '强' / '中' / '弱'.
        """
        if score >= 0.7:
            return "强"
        elif score >= 0.4:
            return "中"
        return "弱"

    @staticmethod
    def _speech_level_label(chars_per_sec: float) -> str:
        """语速等级标签。

        Args:
            chars_per_sec: 字/秒。

        Returns:
            '快语速' / '正常语速' / '慢语速'.
        """
        if chars_per_sec >= 6.0:
            return "快语速"
        elif chars_per_sec >= 3.5:
            return "正常语速"
        return "慢语速"

    @staticmethod
    def _pace_label(avg_shot_duration: float) -> str:
        """剪辑节奏标签。

        Args:
            avg_shot_duration: 平均镜头时长（秒）。

        Returns:
            '快节奏' / '中等节奏' / '慢节奏'.
        """
        if avg_shot_duration <= 1.5:
            return "快节奏"
        elif avg_shot_duration <= 3.0:
            return "中等节奏"
        elif avg_shot_duration > 0:
            return "慢节奏"
        return "无数据"

    @staticmethod
    def _get_viral_score(
        report: dict[str, Any],
        grouped: dict[str, list[ExplosivePoint]],
    ) -> float:
        """从多个来源获取爆款评分。

        优先级: report.viral_factors.overall_score → grouped['viral_score'] → 0

        Args:
            report: 分析报告。
            grouped: 分组爆点。

        Returns:
            爆款评分 0-100。
        """
        viral = report.get("viral_factors")
        if isinstance(viral, dict):
            score = viral.get("overall_score", 0)
            if score > 0:
                return float(score)

        # 从爆点列表取
        for p in grouped.get("viral_score", []):
            if p.score > 0:
                return p.score * 100.0

        return 0.0

    @staticmethod
    def _get_speech_rate(
        speech: dict[str, Any],
        script: dict[str, Any],
        audio: dict[str, Any],
    ) -> float:
        """三级回退获取语速。

        Args:
            speech: speech_rate 模块输出。
            script: script 模块输出。
            audio: audio 模块输出。

        Returns:
            字/秒。
        """
        rate = float(speech.get("chars_per_second", 0))
        if rate > 0:
            return rate
        rate = float(script.get("speech_rate_chars_per_sec", 0))
        if rate > 0:
            return rate
        rate = float(audio.get("speech_rate", 0)) if isinstance(audio, dict) else 0.0
        return rate

    @staticmethod
    def _format_structure(structure: dict[str, Any]) -> str:
        """格式化文案结构比例。

        Args:
            structure: {hook_pct, pain_point_pct, solution_pct, ...}.

        Returns:
            格式化字符串。
        """
        if not structure:
            return "无数据"

        labels = [
            ("hook_pct", "钩子"),
            ("pain_point_pct", "痛点"),
            ("solution_pct", "方案"),
            ("social_proof_pct", "社交证明"),
            ("cta_pct", "CTA"),
        ]
        parts = [
            f"{label}={int(float(structure.get(k, 0)) * 100)}%"
            for k, label in labels
        ]
        return " | ".join(parts)

    @staticmethod
    def _format_emotion_peaks(curve: list[dict[str, Any]]) -> str:
        """格式化情绪峰值列表。

        Args:
            curve: 情绪曲线列表。

        Returns:
            格式化文本。
        """
        if not curve:
            return "无数据"

        sorted_curve = sorted(
            curve, key=lambda p: float(p.get("intensity", 0)), reverse=True
        )
        parts: list[str] = []
        for p in sorted_curve[:3]:
            sec = float(p.get("sec", 0))
            emotion = str(p.get("emotion", "?"))
            intensity = float(p.get("intensity", 0))
            parts.append(f"{emotion}@{sec:.0f}s(i={intensity:.2f})")
        return ", ".join(parts) if parts else "无数据"

    @staticmethod
    def _format_platform_scores(
        platform_data: dict[str, Any],
        label_map: dict[str, str],
    ) -> str:
        """格式化各平台适配分。

        Args:
            platform_data: report.platform 数据。
            label_map: key → 中文名。

        Returns:
            格式化字符串。
        """
        parts: list[str] = []
        for key in ("douyin", "kuaishou", "xiaohongshu"):
            plat = platform_data.get(key)
            if isinstance(plat, dict):
                score = float(plat.get("score", 0))
                if score > 0:
                    label = label_map.get(key, key)
                    parts.append(f"{label}={score:.2f}")
        return " | ".join(parts) if parts else "无数据"

    def _format_formula(
        self,
        formula: dict[str, Any],
        grouped: dict[str, list[ExplosivePoint]],
    ) -> str:
        """格式化爆点公式 + 可复制要素。

        优先从 formula dict 取，其次从 plot_summary 爆点取。

        Args:
            formula: report.viral_formula 数据。
            grouped: 分组爆点。

        Returns:
            格式化文本。
        """
        lines: list[str] = []

        # 从 formula dict 取
        if formula:
            if formula.get("hook"):
                lines.append(f"  - Hook公式: {formula['hook']}")
            if formula.get("emotion"):
                lines.append(f"  - 情绪驱动: {formula['emotion']}")
            if formula.get("editing"):
                lines.append(f"  - 剪辑风格: {formula['editing']}")
            if formula.get("subtitle_style"):
                lines.append(f"  - 字幕风格: {formula['subtitle_style']}")
            if formula.get("bgm_type"):
                lines.append(f"  - BGM类型: {formula['bgm_type']}")
            if formula.get("viral_score"):
                lines.append(f"  - 公式评分: {formula['viral_score']}/100")

            replicable = formula.get("replicable_elements", [])
            if replicable:
                items = "；".join(str(r) for r in replicable)
                lines.append(f"  - 可复制要素: {items}")

        # 从 plot_summary 爆点补充
        if not lines:
            for p in grouped.get("plot_summary", []):
                lines.append(f"  - {p.evidence}")

        if not lines:
            lines.append("  - （无爆点公式数据，按通用短视频最佳实践创作）")

        return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════════════════
# 便捷函数
# ═══════════════════════════════════════════════════════════════════════════

def build_prompt(
    report: dict[str, Any],
    explosive_points: list[ExplosivePoint],
    platform: str = "douyin",
    style: str = "口语化",
) -> str:
    """便捷函数：一键构建 LLM prompt 字符串。

    Args:
        report: 分析报告字典。
        explosive_points: StructureParser 提取的爆点列表。
        platform: 目标平台。
        style: 文案风格。

    Returns:
        完整 prompt 字符串。
    """
    builder = PromptBuilder(platform=platform, style=style)
    return builder.build(report, explosive_points)


def build_prompt_messages(
    report: dict[str, Any],
    explosive_points: list[ExplosivePoint],
    platform: str = "douyin",
    style: str = "口语化",
) -> list[dict[str, str]]:
    """便捷函数：构建 OpenAI chat messages 格式。

    Args:
        report: 分析报告字典。
        explosive_points: 爆点列表。
        platform: 目标平台。
        style: 文案风格。

    Returns:
        [{"role": "system", ...}, {"role": "user", ...}]
    """
    builder = PromptBuilder(platform=platform, style=style)
    return builder.build_system_user(report, explosive_points)


# ═══════════════════════════════════════════════════════════════════════════
# 模块自检
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    """使用模拟数据测试 Prompt 构建。"""
    import json
    from collections import Counter

    logger.info("prompt_builder.py 自检开始...")

    # ── 构造模拟 report ──
    mock_report: dict[str, Any] = {
        "meta": {
            "video_name": "爆款测试视频.mp4",
            "duration_sec": 45.0,
        },
        "hook": {
            "type": "数字型",
            "score": 0.85,
            "reasons": ["开头数字具有冲击力", "数据引发好奇心", "与目标人群高度相关"],
        },
        "viral_factors": {
            "overall_score": 82,
            "dimensions": {
                "hook_strength": 85, "visual_quality": 72,
                "audio_appeal": 68, "pacing": 90, "information_density": 78,
            },
        },
        "script": {
            "full_text": "你知道吗？90%的人都在浪费工作时间！每次做PPT加班到凌晨，你是不是也感到崩溃？其实只需要这3个AI工具，效率直接翻倍！我已经用了一个月，真的回不去了。赶紧点赞收藏，评论区告诉你最想要哪个！",
            "structure": {
                "hook_pct": 0.20, "pain_point_pct": 0.25,
                "solution_pct": 0.35, "social_proof_pct": 0.10, "cta_pct": 0.10,
            },
        },
        "speech_rate": {
            "chars_per_second": 6.5,
            "pause_ratio": 0.22,
            "speech_density": "高",
        },
        "editing": {
            "shot_count": 15,
            "avg_shot_duration_sec": 1.8,
            "transitions": [
                {"type": "cut", "count": 12},
                {"type": "dissolve", "count": 3},
            ],
        },
        "emotion": {
            "summary": {
                "dominant_emotion": "curiosity",
                "emotion_diversity": 4.5,
            },
            "curve": [
                {"sec": 0, "emotion": "curiosity", "intensity": 0.7},
                {"sec": 5, "emotion": "anxiety", "intensity": 0.55},
                {"sec": 15, "emotion": "excitement", "intensity": 0.9},
                {"sec": 25, "emotion": "excitement", "intensity": 0.75},
                {"sec": 35, "emotion": "neutral", "intensity": 0.3},
            ],
        },
        "platform": {
            "best_platform": "douyin",
            "douyin": {"score": 0.82},
            "kuaishou": {"score": 0.58},
            "xiaohongshu": {"score": 0.65},
        },
        "viral_formula": {
            "hook": "数字冲击+悬念反转",
            "emotion": "好奇心驱动→焦虑→兴奋 三段式",
            "editing": "快切+卡点转场",
            "subtitle_style": "大字弹幕式",
            "bgm_type": "电子乐+鼓点 BPM 120",
            "viral_score": 78,
            "replicable_elements": [
                "开头数字型钩子",
                "痛点共鸣话术（加班/浪费时间）",
                "3点式方案框架",
                "个人使用体验背书",
                "结尾互动CTA",
            ],
        },
    }

    # ── 构造模拟爆点列表 ──
    from .models import ExplosivePoint

    mock_points: list[ExplosivePoint] = [
        ExplosivePoint(type="hook_type", score=0.85,
                       evidence="分类=数字型 | 评分=0.85 (强) | 原因: 开头数字具有冲击力"),
        ExplosivePoint(type="hook_type", score=0.45,
                       evidence="次高钩子类型=悬念型 | 评分=0.45 | 主类型=数字型"),
        ExplosivePoint(type="viral_score", score=0.82,
                       evidence="综合爆款评分=82/100 (优质级)"),
        ExplosivePoint(type="viral_dimension", score=0.90,
                       evidence="节奏感=90/100 (强)"),
        ExplosivePoint(type="viral_dimension", score=0.85,
                       evidence="钩子力度=85/100 (强)"),
        ExplosivePoint(type="shot_rhythm", score=0.70,
                       evidence="平均镜头时长=1.8s (中等节奏) | 总镜头数=15 (镜头适中)"),
        ExplosivePoint(type="shot_rhythm", score=0.33,
                       evidence="镜头密度=0.33镜/秒 (中密度) | 时长=45s"),
        ExplosivePoint(type="speech_rate", score=0.85,
                       evidence="语速=6.5字/秒 (快语速) | 来源=speech_rate模块 | 密度=高 | 停顿比=0.22"),
        ExplosivePoint(type="emotion_type", score=0.62,
                       evidence="主导情绪=curiosity | 平均强度=0.62 (中等强度)"),
        ExplosivePoint(type="emotion_type", score=0.64,
                       evidence="情绪多样性=4.5/7 (情绪适中)"),
        ExplosivePoint(type="emotion_peak", score=0.90,
                       evidence="情绪峰值=excitement @15s | 平均强度=0.62"),
        ExplosivePoint(type="platform_fit", score=0.82,
                       evidence="最佳分发平台=抖音 | 适配分=0.82 (高度适配)"),
        ExplosivePoint(type="keywords", score=0.42,
                       evidence="高频关键词: AI工具 | 工作效率 | PPT | 加班 | 自动化 | 方法 | 办公 | 时间管理"),
        ExplosivePoint(type="plot_summary", score=0.78,
                       evidence="Hook公式=数字冲击+悬念反转 | 情绪驱动=好奇心驱动→焦虑→兴奋 | 公式评分=78/100"),
        ExplosivePoint(type="plot_summary", score=0.70,
                       evidence="文案结构: 钩子=20% | 痛点=25% | 方案=35% | 社交证明=10% | 行动号召=10% | 主导段=方案"),
        ExplosivePoint(type="plot_summary", score=0.65,
                       evidence="可复制要素: 开头数字型钩子；痛点共鸣话术；3点式方案框架；个人使用体验背书；结尾互动CTA"),
    ]

    # ── 测试三种平台 ──
    for plat in ("douyin", "kuaishou", "xiaohongshu"):
        print(f"\n{'='*70}")
        print(f"  平台: {plat}")
        print(f"{'='*70}")

        builder = PromptBuilder(platform=plat, style="口语化")
        prompt = builder.build(mock_report, mock_points)

        print(f"  Prompt 长度: {len(prompt)} 字符")
        print(f"  包含段: ", end="")
        for name, _ in builder.registry.sections:
            print(f"[{name}]", end=" ")
        print()

        # 断言
        assert len(prompt) > 200, f"Prompt 太短 ({len(prompt)} 字符)"
        assert "视频摘要" in prompt
        assert "Hook分析" in prompt
        assert "语速分析" in prompt
        assert "情绪分析" in prompt
        assert "镜头节奏" in prompt
        assert "平台特征" in prompt
        assert "爆点公式" in prompt
        assert "输出要求" in prompt
        assert "标题：" in prompt
        assert "开头3秒：" in prompt
        assert "分段脚本：" in prompt
        assert "情绪标签：" in prompt
        assert "素材建议：" in prompt

        logger.info(f"  {plat} ✓ — 7 段 + 输出格式 全部包含")

    # ── 测试自定义模板 ──
    print(f"\n{'='*70}")
    print("  自定义模板测试")
    print(f"{'='*70}")
    builder2 = PromptBuilder(platform="douyin")
    builder2.register_section(
        "custom_extra",
        "【额外要求】\n请额外生成3个备选标题。",
        after="viral_formula",
    )
    prompt2 = builder2.build(mock_report, mock_points)
    assert "【额外要求】" in prompt2
    assert "备选标题" in prompt2
    logger.info("  自定义模板注册 ✓")

    # ── 测试空数据 ──
    empty_prompt = PromptBuilder().build({}, [])
    assert len(empty_prompt) > 50
    assert "无数据" in empty_prompt or "未知" in empty_prompt
    logger.info(f"  空数据降级 ✓ ({len(empty_prompt)} 字符)")

    # ── 测试 system_user 格式 ──
    msgs = PromptBuilder().build_system_user(mock_report, mock_points)
    assert len(msgs) == 2
    assert msgs[0]["role"] == "system"
    assert msgs[1]["role"] == "user"
    logger.info("  system_user 格式 ✓")

    logger.info("\n全部自检通过 ✓")
