"""
Rewrite Engine 核心数据模型 — 全部使用 Python dataclass 定义。

数据流：
    analyzer report.json
           │
           ▼
    ExplosivePoint  ←  爆点提取 (structure_parser)
           │
           ▼
    RewriteSegment  ←  脚本重写 (text_rewrite)
           │
           ▼
    StoryboardScene ←  自动分镜 (storyboard)
           │
           ▼
    RewriteResult   ←  最终输出 → storyboard.json

所有模型：
  - 纯 dataclass，无外部依赖
  - to_dict() / from_dict() 支持 JSON 往返
  - 完整类型注解 (PEP 526)
  - 完整 Google 风格 docstring
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, ClassVar, Optional

from loguru import logger


# ═══════════════════════════════════════════════════════════════════════════
# 1. ExplosivePoint — 爆点
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class ExplosivePoint:
    """分析报告中提取的单条"爆款基因"。

    每个 ExplosivePoint 对应原视频中一个可复用、可借鉴的爆款特征点，
    由 structure_parser 从 analyzer 的各个子模块输出中提取。

    Attributes:
        type: 爆点类型标签。
              常见值: 'hook'（钩子）、'pain_point'（痛点）、
              'emotion_peak'（情绪峰值）、'rhythm'（节奏）、
              'visual_style'（视觉风格）、'cta'（行动号召）。
        score: 爆点强度评分，范围 0.0-1.0。
               越高表示该特征在原视频的爆款贡献中越关键。
        evidence: 支撑证据文本。
                  可以是原文案片段、时间戳区间、或数据描述，
                  用于向 LLM 解释"为什么这是一个爆点"。

    JSON 序列化示例:
        >>> ep = ExplosivePoint(type="hook", score=0.92, evidence="前3秒悬念式提问")
        >>> ep.to_dict()
        {'type': 'hook', 'score': 0.92, 'evidence': '前3秒悬念式提问'}
        >>> ExplosivePoint.from_dict(ep.to_dict()) == ep
        True
    """

    type: str
    """爆点类型标签，如 'hook' / 'pain_point' / 'emotion_peak'."""

    score: float
    """爆点强度评分，0.0-1.0，越高越关键."""

    evidence: str
    """支撑证据文本，原文片段或数据描述."""

    # ── JSON 序列化 ──────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为可 JSON 编码的字典。

        Returns:
            {'type': str, 'score': float, 'evidence': str}
        """
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ExplosivePoint":
        """从字典反序列化。

        容错设计：缺失字段使用默认值，确保旧版本 JSON 可向前兼容。

        Args:
            d: 字典。至少应包含 'type' 字段，其余字段可选。

        Returns:
            ExplosivePoint 实例。
        """
        return cls(
            type=d.get("type", ""),
            score=float(d.get("score", 0.0)),
            evidence=d.get("evidence", ""),
        )

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串（便捷方法）。

        Args:
            indent: 缩进空格数，0 表示紧凑输出。

        Returns:
            JSON 字符串。
        """
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "ExplosivePoint":
        """从 JSON 字符串反序列化。

        Args:
            s: JSON 字符串。

        Returns:
            ExplosivePoint 实例。

        Raises:
            json.JSONDecodeError: JSON 格式错误时。
        """
        return cls.from_dict(json.loads(s))


# ═══════════════════════════════════════════════════════════════════════════
# 2. RewriteSegment — 改写后的文案段
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class RewriteSegment:
    """改写后的一段口播文案，带时间轴与情绪标注。

    每段对应分镜表中的一个镜头。RewriteResult.segments
    是 RewriteSegment 的有序列表，按 index 排列。

    Attributes:
        index: 段序号，从 0 开始递增。
        start: 段落起始时间（秒），在视频时间轴上的绝对位置。
        end: 段落结束时间（秒）。end - start 即为本段时长。
        original_text: 原视频对应段落的文案文本。
                        可能为空（全新创作时）。
        rewritten_text: 改写/创作后的新文案文本。
                         由 LLM 或模板引擎生成。
        emotion: 目标情绪标签。
                 常见值: 'curiosity'（好奇）、'frustration'（焦虑）、
                 'confidence'（自信）、'trust'（信任）、
                 'enthusiasm'（热情）、'neutral'（中性）。
        purpose: 本段在视频中的结构角色/目的。
                 常见值: 'hook'（钩子/抓注意力）、'pain_point'（痛点共鸣）、
                 'solution'（解决方案）、'social_proof'（社交证明）、
                 'cta'（行动号召）。

    JSON 序列化示例:
        >>> seg = RewriteSegment(
        ...     index=0, start=0.0, end=3.0,
        ...     original_text="你知道吗？",
        ...     rewritten_text="告诉你一个秘密！",
        ...     emotion="curiosity",
        ...     purpose="hook",
        ... )
        >>> seg.to_dict()  # doctest: +ELLIPSIS
        {'index': 0, 'start': 0.0, ...}
    """

    index: int
    """段序号，从 0 开始."""

    start: float
    """起始时间（秒）."""

    end: float
    """结束时间（秒）."""

    original_text: str
    """原文案文本."""

    rewritten_text: str
    """改写后文案文本."""

    emotion: str
    """目标情绪标签."""

    purpose: str
    """结构角色 / 目的，如 'hook' / 'pain_point' / 'solution' / 'social_proof' / 'cta'."""

    # ── 派生属性 ────────────────────────────────────────────────

    @property
    def duration(self) -> float:
        """本段时长（秒），由 end - start 计算。

        Returns:
            float: 时长，保证 >= 0。
        """
        return max(0.0, self.end - self.start)

    @property
    def char_count(self) -> int:
        """改写后文案的字数。

        Returns:
            int: 字符数。
        """
        return len(self.rewritten_text)

    # ── JSON 序列化 ──────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为可 JSON 编码的字典。

        Returns:
            dict: 包含所有 7 个字段。
        """
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RewriteSegment":
        """从字典反序列化。

        Args:
            d: 字典，缺失字段使用默认值。

        Returns:
            RewriteSegment 实例。
        """
        return cls(
            index=int(d.get("index", 0)),
            start=float(d.get("start", 0.0)),
            end=float(d.get("end", 0.0)),
            original_text=str(d.get("original_text", "")),
            rewritten_text=str(d.get("rewritten_text", "")),
            emotion=str(d.get("emotion", "neutral")),
            purpose=str(d.get("purpose", "")),
        )

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串。

        Args:
            indent: 缩进空格数。

        Returns:
            JSON 字符串。
        """
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "RewriteSegment":
        """从 JSON 字符串反序列化。

        Args:
            s: JSON 字符串。

        Returns:
            RewriteSegment 实例。
        """
        return cls.from_dict(json.loads(s))


# ═══════════════════════════════════════════════════════════════════════════
# 3. StoryboardScene — 分镜场景
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class StoryboardScene:
    """分镜表中的单个镜头/场景规格。

    每个 StoryboardScene 对应 RewriteSegment 中的一个段落，
    由 storyboard 模块根据文案、情绪、爆点自动生成。

    Attributes:
        scene_id: 镜头序号，从 1 开始（符合行业惯例）。
        duration: 镜头持续时长（秒）。
        shot_type: 景别类型。
                   常见值: 'close_up'（特写）、'medium'（中景）、
                   'wide'（全景）、'product_show'（产品展示）、
                   'text_overlay'（文字覆盖）。
        camera_movement: 运镜方式。
                          常见值: 'static'（固定）、'zoom_in'（推近）、
                          'zoom_out'（拉远）、'pan_right'（右摇）、
                          'tracking'（跟拍）、'handheld'（手持）。
        subtitle: 字幕文本。由 rewritten_text 精简而来，通常 ≤ 40 字。
        asset_query: 素材搜索关键词。
                      用于在素材库中检索匹配的视频/图片片段，
                      多个关键词以空格分隔。
        emotion: 目标情绪标签，与 RewriteSegment.emotion 对齐。

    JSON 序列化示例:
        >>> sc = StoryboardScene(
        ...     scene_id=1, duration=3.0, shot_type="close_up",
        ...     camera_movement="zoom_in", subtitle="告诉你一个秘密！",
        ...     asset_query="人物特写 推近 好奇", emotion="curiosity",
        ... )
        >>> sc.to_dict()  # doctest: +ELLIPSIS
        {'scene_id': 1, 'duration': 3.0, ...}
    """

    scene_id: int
    """镜头序号，从 1 开始."""

    duration: float
    """镜头时长（秒）."""

    shot_type: str
    """景别类型，如 'close_up' / 'medium' / 'wide' / 'product_show' / 'text_overlay'."""

    camera_movement: str
    """运镜方式，如 'static' / 'zoom_in' / 'zoom_out' / 'pan_right' / 'tracking'."""

    subtitle: str
    """字幕文本（精简版口播文案）."""

    asset_query: str
    """素材搜索关键词，空格分隔."""

    emotion: str
    """目标情绪标签."""

    # ── 类型常量（枚举候选值）──────────────────────────────────

    SHOT_TYPES: ClassVar[tuple[str, ...]] = (
        "close_up", "medium", "wide", "product_show", "text_overlay",
    )
    """所有合法景别值."""

    CAMERA_MOVEMENTS: ClassVar[tuple[str, ...]] = (
        "static", "zoom_in", "zoom_out", "pan_right", "pan_left",
        "tracking", "handheld", "aerial",
    )
    """所有合法运镜值."""

    # ── JSON 序列化 ──────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为可 JSON 编码的字典。

        Returns:
            dict: 包含所有 7 个字段。
        """
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "StoryboardScene":
        """从字典反序列化。

        Args:
            d: 字典，缺失字段使用默认值。

        Returns:
            StoryboardScene 实例。
        """
        return cls(
            scene_id=int(d.get("scene_id", 0)),
            duration=float(d.get("duration", 2.0)),
            shot_type=str(d.get("shot_type", "medium")),
            camera_movement=str(d.get("camera_movement", "static")),
            subtitle=str(d.get("subtitle", "")),
            asset_query=str(d.get("asset_query", "")),
            emotion=str(d.get("emotion", "neutral")),
        )

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串。

        Args:
            indent: 缩进空格数。

        Returns:
            JSON 字符串。
        """
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "StoryboardScene":
        """从 JSON 字符串反序列化。

        Args:
            s: JSON 字符串。

        Returns:
            StoryboardScene 实例。
        """
        return cls.from_dict(json.loads(s))


# ═══════════════════════════════════════════════════════════════════════════
# 4. RewriteResult — 最终输出
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class RewriteResult:
    """重写引擎的最终输出 — 可直接保存为 storyboard.json。

    聚合了整个流水线的所有产物：
      - 标题和钩子（来自 text_rewrite）
      - 文案分段（RewriteSegment 列表）
      - 分镜表（StoryboardScene 列表）
      - 扩展元数据

    这是对外暴露的唯一输出模型。所有下游模块（editor、publisher）
    都以此作为输入。

    Attributes:
        title: 视频标题，≤ 20 字。
        hook: 开头钩子文案，≤ 30 字。
              用于在前 3 秒抓住观众注意力。
        style: 文案风格标签。
               常见值: '口语化'、'专业感'、'幽默'、'治愈'、'悬疑'。
        segments: 改写后的文案分段列表，按 index 排序。
                  每段对应一个口播单元。
        storyboard: 分镜场景列表，按 scene_id 排序。
                    每个场景对应 segments 中的一个段落。
        metadata: 扩展元数据字典。
                  可包含: 来源报告路径、改写方法、LLM 模型、
                  耗时统计、版本号等自由字段。

    JSON 序列化示例:
        >>> result = RewriteResult(
        ...     title="高效工作法揭秘",
        ...     hook="你知道吗？90%的人都在浪费时间！",
        ...     style="口语化",
        ...     segments=[
        ...         RewriteSegment(
        ...             index=0, start=0.0, end=3.0,
        ...             original_text="你知道吗",
        ...             rewritten_text="告诉你一个秘密",
        ...             emotion="curiosity", purpose="hook",
        ...         ),
        ...     ],
        ...     storyboard=[
        ...         StoryboardScene(
        ...             scene_id=1, duration=3.0, shot_type="close_up",
        ...             camera_movement="zoom_in", subtitle="告诉你一个秘密",
        ...             asset_query="人物特写 推近 好奇", emotion="curiosity",
        ...         ),
        ...     ],
        ...     metadata={"source": "vid001_report.json", "method": "llm"},
        ... )
        >>> d = result.to_dict()
        >>> d['title']
        '高效工作法揭秘'
        >>> restored = RewriteResult.from_dict(d)
        >>> restored.title == result.title
        True
        >>> len(restored.segments) == len(result.segments)
        True
        >>> json_str = result.to_json()
        >>> RewriteResult.from_json(json_str).title
        '高效工作法揭秘'
    """

    title: str
    """视频标题，≤ 20 字."""

    hook: str
    """开头钩子文案，≤ 30 字."""

    style: str
    """文案风格标签."""

    segments: list[RewriteSegment]
    """改写后的文案分段列表."""

    storyboard: list[StoryboardScene]
    """分镜场景列表."""

    metadata: dict[str, Any]
    """扩展元数据字典."""

    # ── 工厂方法 ────────────────────────────────────────────────

    @classmethod
    def empty(cls) -> "RewriteResult":
        """创建空的 RewriteResult（所有列表初始化为空）。

        用于流水线初始化时占位，各阶段逐步填充。

        Returns:
            空的 RewriteResult 实例。
        """
        return cls(
            title="",
            hook="",
            style="口语化",
            segments=[],
            storyboard=[],
            metadata={},
        )

    # ── 派生属性 ────────────────────────────────────────────────

    @property
    def total_duration(self) -> float:
        """视频总时长（秒），等于所有分镜 duration 之和。

        Returns:
            float: 总时长。
        """
        if self.storyboard:
            return sum(sc.duration for sc in self.storyboard)
        if self.segments:
            return sum(seg.duration for seg in self.segments)
        return 0.0

    @property
    def scene_count(self) -> int:
        """分镜总数。

        Returns:
            int: 场景数量。
        """
        return len(self.storyboard)

    @property
    def segment_count(self) -> int:
        """文案分段数。

        Returns:
            int: 段落数量。
        """
        return len(self.segments)

    @property
    def total_chars(self) -> int:
        """改写文案总字数。

        Returns:
            int: 所有 segment 的 rewritten_text 字数之和。
        """
        return sum(seg.char_count for seg in self.segments)

    @property
    def emotion_map(self) -> dict[int, str]:
        """scene_id → emotion 的映射表（便于查询）。

        Returns:
            dict: {scene_id: emotion_label}
        """
        return {sc.scene_id: sc.emotion for sc in self.storyboard}

    @property
    def asset_queries(self) -> list[str]:
        """所有分镜的素材搜索关键词列表。

        Returns:
            list[str]: 素材查询字符串列表，去重。
        """
        seen: set[str] = set()
        result: list[str] = []
        for sc in self.storyboard:
            q = sc.asset_query.strip()
            if q and q not in seen:
                seen.add(q)
                result.append(q)
        return result

    # ── JSON 序列化 ──────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为可 JSON 编码的字典。

        segments 和 storyboard 中的子对象会递归调用各自的 to_dict()。

        Returns:
            dict: 包含所有 6 个顶层字段，内嵌展开的子对象。
        """
        return {
            "title": self.title,
            "hook": self.hook,
            "style": self.style,
            "segments": [seg.to_dict() for seg in self.segments],
            "storyboard": [sc.to_dict() for sc in self.storyboard],
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RewriteResult":
        """从字典反序列化。

        容错设计：
          - 顶层字段缺失时使用默认值
          - segments 中非法条目被丢弃（记录 warning）
          - storyboard 中非法条目被丢弃（记录 warning）

        Args:
            d: 字典，格式应匹配 to_dict() 的输出。

        Returns:
            RewriteResult 实例。
        """
        # 解析 segments
        segments: list[RewriteSegment] = []
        for raw in d.get("segments", []):
            try:
                segments.append(RewriteSegment.from_dict(raw))
            except Exception as exc:
                logger.warning(f"跳过非法 RewriteSegment: {exc} — {raw}")

        # 解析 storyboard
        storyboard: list[StoryboardScene] = []
        for raw in d.get("storyboard", []):
            try:
                storyboard.append(StoryboardScene.from_dict(raw))
            except Exception as exc:
                logger.warning(f"跳过非法 StoryboardScene: {exc} — {raw}")

        return cls(
            title=str(d.get("title", "")),
            hook=str(d.get("hook", "")),
            style=str(d.get("style", "口语化")),
            segments=segments,
            storyboard=storyboard,
            metadata=dict(d.get("metadata", {})),
        )

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串。

        Args:
            indent: 缩进空格数。0 表示紧凑输出，适合网络传输；
                    2（默认）适合人类阅读。

        Returns:
            JSON 字符串，ensure_ascii=False。
        """
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "RewriteResult":
        """从 JSON 字符串反序列化。

        Args:
            s: JSON 字符串。

        Returns:
            RewriteResult 实例。

        Raises:
            json.JSONDecodeError: 输入不是合法 JSON 时。
        """
        return cls.from_dict(json.loads(s))

    # ── 文件 I/O ────────────────────────────────────────────────

    def save(self, file_path: str | Path) -> Path:
        """保存为 JSON 文件（storyboard.json 格式）。

        自动创建父目录（如不存在）。

        Args:
            file_path: 目标文件路径，建议扩展名 .json。

        Returns:
            Path: 实际写入的绝对路径。

        Raises:
            OSError: 目录创建或写入失败时。
        """
        file_path = Path(file_path).resolve()
        file_path.parent.mkdir(parents=True, exist_ok=True)
        json_str = self.to_json()
        file_path.write_text(json_str, encoding="utf-8")
        logger.info(
            f"RewriteResult 已保存: {file_path} "
            f"({self.scene_count} 镜, {self.total_chars} 字)"
        )
        return file_path

    @classmethod
    def load(cls, file_path: str | Path) -> "RewriteResult":
        """从 JSON 文件加载。

        Args:
            file_path: JSON 文件路径。

        Returns:
            RewriteResult 实例。

        Raises:
            FileNotFoundError: 文件不存在时。
            json.JSONDecodeError: JSON 格式错误时。
        """
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")
        data = json.loads(file_path.read_text(encoding="utf-8"))
        result = cls.from_dict(data)
        logger.info(
            f"RewriteResult 已加载: {file_path.name} "
            f"({result.scene_count} 镜, {result.total_chars} 字)"
        )
        return result

    # ── 校验 ────────────────────────────────────────────────────

    def validate(self) -> list[str]:
        """校验数据完整性，返回问题列表。

        检查项：
          - title 非空
          - hook 非空
          - segments 与 storyboard 数量一致性
          - scene_id 是否从 1 开始且连续

        Returns:
            list[str]: 问题描述列表。空列表表示校验通过。
        """
        issues: list[str] = []

        if not self.title.strip():
            issues.append("title 为空")
        if not self.hook.strip():
            issues.append("hook 为空")
        if len(self.segments) != len(self.storyboard):
            issues.append(
                f"segments ({len(self.segments)}) 与 "
                f"storyboard ({len(self.storyboard)}) 数量不一致"
            )

        # 检查 scene_id 连续
        ids = sorted(sc.scene_id for sc in self.storyboard)
        if ids and ids != list(range(1, len(ids) + 1)):
            issues.append(
                f"scene_id 不连续: 期望 1..{len(ids)}，实际 {ids[:5]}..."
            )

        return issues

    def is_valid(self) -> bool:
        """快速校验：是否通过全部检查。

        Returns:
            bool: True 表示无问题。
        """
        return len(self.validate()) == 0


# ═══════════════════════════════════════════════════════════════════════════
# 模块自检
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    """运行自检：验证全部模型的 JSON 往返一致性。"""
    logger.info("models.py 自检开始...")

    # 1. ExplosivePoint
    ep = ExplosivePoint(type="hook", score=0.92, evidence="前3秒悬念式提问")
    assert ExplosivePoint.from_dict(ep.to_dict()) == ep
    assert ExplosivePoint.from_json(ep.to_json()) == ep
    logger.info("  ExplosivePoint ✓")

    # 2. RewriteSegment
    seg = RewriteSegment(
        index=0, start=0.0, end=3.0,
        original_text="你知道吗？",
        rewritten_text="告诉你一个秘密！",
        emotion="curiosity", purpose="hook",
    )
    assert RewriteSegment.from_dict(seg.to_dict()) == seg
    assert RewriteSegment.from_json(seg.to_json()) == seg
    assert seg.duration == 3.0
    assert seg.char_count == len("告诉你一个秘密！")
    logger.info("  RewriteSegment ✓")

    # 3. StoryboardScene
    sc = StoryboardScene(
        scene_id=1, duration=3.0, shot_type="close_up",
        camera_movement="zoom_in", subtitle="告诉你一个秘密",
        asset_query="人物特写 推近 好奇", emotion="curiosity",
    )
    assert StoryboardScene.from_dict(sc.to_dict()) == sc
    assert StoryboardScene.from_json(sc.to_json()) == sc
    logger.info("  StoryboardScene ✓")

    # 4. RewriteResult
    result = RewriteResult(
        title="高效工作法",
        hook="90%的人都在浪费时间！",
        style="口语化",
        segments=[seg],
        storyboard=[sc],
        metadata={"source": "self_test"},
    )
    restored = RewriteResult.from_dict(result.to_dict())
    assert restored.title == result.title
    assert restored.hook == result.hook
    assert restored.style == result.style
    assert len(restored.segments) == 1
    assert len(restored.storyboard) == 1
    assert restored.total_duration == 3.0
    assert restored.scene_count == 1
    json_str = result.to_json()
    assert RewriteResult.from_json(json_str).title == result.title
    assert result.is_valid()

    # 测试 save/load
    tmp_path = Path("/tmp/_rewrite_result_test.json")
    result.save(tmp_path)
    loaded = RewriteResult.load(tmp_path)
    assert loaded.title == result.title
    tmp_path.unlink()
    logger.info("  RewriteResult ✓ (含 save/load)")

    logger.info("全部模型自检通过 ✓")
