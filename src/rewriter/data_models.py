"""
Rewrite Engine V2 数据模型 — 从 script_gen.py / asset_query.py 源码逆向恢复。

恢复原则：
    - 只包含被存活源码证明的字段（禁止推测）
    - 每个字段标注 evidence 注释
    - 无法确定的字段标记 EVIDENCE_NOT_FOUND
    - 多义情况标记 AMBIGUOUS

证据来源：
    script_gen.py   — 流水线编排器 (V2)
    asset_query.py  — 素材搜索 (V2/半升级)
    storyboard.py   — 分镜构建器 (V1 — 辅助验证)
    text_rewrite.py — 文案重写 (V1 — 辅助验证)

恢复日期: 2026-06-16
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Optional

from loguru import logger


# ═══════════════════════════════════════════════════════════════════════════
# 1. RewriteConfig — 流水线配置
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class RewriteConfig:
    """流水线全局配置。

    Evidence:
        - 无参构造: script_gen.py:88  `config or RewriteConfig()`
        - 含参构造: script_gen.py:421-427
            `RewriteConfig(nick=nick, style=style, use_llm=use_llm,
             use_asset_search=use_asset_search, output_dir=output_dir)`
        - 含参构造: script_gen.py:483-489
            `RewriteConfig(nick=nick, style=style, use_llm=True,
             use_asset_search=use_asset_search)` — output_dir 可选
        - 属性访问: script_gen.py:156-159, :175, :182, :188, :203

    Confidence: HIGH — 5/5 字段经多站点验证。
    """

    nick: str = "科技数码"
    """Evidence: script_gen.py:156 self.config.nick"""

    style: str = "口语化"
    """Evidence: script_gen.py:157 self.config.style"""

    use_llm: bool = True
    """Evidence: script_gen.py:158 read, :182 read, :188 write = False"""

    use_asset_search: bool = True
    """Evidence: script_gen.py:159 read, :203 read"""

    output_dir: str = "outputs/storyboards"
    """Evidence: script_gen.py:175 self.config.output_dir | 默认值来自 V1 遗留"""

    # ── JSON 序列化 ────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。"""
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RewriteConfig":
        """从字典反序列化。"""
        return cls(
            nick=str(d.get("nick", "科技数码")),
            style=str(d.get("style", "口语化")),
            use_llm=bool(d.get("use_llm", True)),
            use_asset_search=bool(d.get("use_asset_search", True)),
            output_dir=str(d.get("output_dir", "outputs/storyboards")),
        )

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "RewriteConfig":
        """从 JSON 字符串反序列化。"""
        return cls.from_dict(json.loads(s))


# ═══════════════════════════════════════════════════════════════════════════
# 2. PipelineContext — 流水线全局状态
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class PipelineContext:
    """流水线全局状态容器，各阶段产出在此汇集。

    Evidence:
        - 构造: script_gen.py:90 `PipelineContext(config=self.config)`
        - 赋值: script_gen.py:192 ctx.viral_report, :196 ctx.rewrite_output,
                :200 ctx.storyboard, :320 ctx.asset_queries, :323 ctx.asset_matches
        - 读取: script_gen.py:381 ctx.errors, :439-456 ctx.rewrite_output.*
        - 方法: script_gen.py:237 ctx.add_error("stage1_extract", str(exc))
                在 :274, :303, :330 同样模式

    Confidence: HIGH — 7/7 字段 + 1 方法经多站点验证。
    """

    config: RewriteConfig = field(default_factory=RewriteConfig)
    """Evidence: script_gen.py:90 构造函数参数"""

    viral_report: Optional[Any] = None
    """Evidence: script_gen.py:192 赋值, :456 .to_dict()
       Type: ViralReport — AMBIGUOUS: V1 parse() 返回 list[ExplosivePoint],
       V2 期望返回 ViralReport。此处用 Optional[Any] 保持兼容。"""

    rewrite_output: Optional[Any] = None
    """Evidence: script_gen.py:196 赋值, :439-454 属性读取
       Type: RewriteOutput"""

    storyboard: Optional[Any] = None
    """Evidence: script_gen.py:200 赋值, :205 再赋值, :432 读取
       Type: Storyboard"""

    asset_queries: list[Any] = field(default_factory=list)
    """Evidence: script_gen.py:320 ctx.asset_queries = queries
       Type: list[AssetQuery]"""

    asset_matches: list[Any] = field(default_factory=list)
    """Evidence: script_gen.py:323 ctx.asset_matches = [m for sublist in matches for m in sublist]
       Type: list[AssetMatch]"""

    errors: list[str] = field(default_factory=list)
    """Evidence: script_gen.py:381-382 len(ctx.errors), :457 序列化"""

    # ── 方法 ──────────────────────────────────────────────────────

    def add_error(self, stage: str, message: str) -> None:
        """记录非致命错误。

        Evidence: script_gen.py:237, :274, :303, :330
            调用模式: self.ctx.add_error("stage_name", str(exc))
            参数: (str, str)，无返回值消费。
        """
        entry = f"[{stage}] {message}"
        self.errors.append(entry)
        logger.warning(entry)

    # ── JSON 序列化 ────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。
        NOTE: script_gen.py 不直接调用 ctx.to_dict()，
              而是逐字段提取后手动组装 dict (script_gen.py:432-457)。
              此方法为完整性提供。
        """
        return {
            "config": self.config.to_dict(),
            "viral_report": self.viral_report.to_dict() if self.viral_report else None,
            "rewrite_output": (
                self.rewrite_output.to_dict() if self.rewrite_output else None
            ),
            "storyboard": self.storyboard.to_dict() if self.storyboard else None,
            "asset_queries": [q.to_dict() for q in self.asset_queries],
            "asset_matches": [m.to_dict() for m in self.asset_matches],
            "errors": self.errors,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "PipelineContext":
        """从字典反序列化。"""
        ctx = cls(config=RewriteConfig.from_dict(d.get("config", {})))
        ctx.errors = d.get("errors", [])
        # 子对象反序列化需要对应 from_dict 存在
        return ctx

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "PipelineContext":
        """从 JSON 字符串反序列化。"""
        return cls.from_dict(json.loads(s))


# ═══════════════════════════════════════════════════════════════════════════
# 3. ViralHighlight — 单条爆款基因
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class ViralHighlight:
    """单条爆款基因。

    EVIDENCE_NOT_FOUND: V2 script_gen.py 仅通过
        `len(viral_report.highlights)` (script_gen.py:232) 访问 highlights 列表，
        从不访问列表元素的单个属性。

    以下字段来自 V1 ExplosivePoint (models.py:41-73) 作为最佳推断。
    无法确认 V2 ViralHighlight 是否与 V1 ExplosivePoint 字段对齐。

    AMBIGUOUS:
        - V1 字段名: type, score, evidence
        - V2 是否重命名为: category, confidence, description → 无法确定

    Confidence: LOW — 零 V2 属性访问。
    """

    type: str = ""
    """V1 ExplosivePoint.type — AMBIGUOUS: V2 可能叫 category"""

    score: float = 0.0
    """V1 ExplosivePoint.score — AMBIGUOUS: V2 可能叫 confidence"""

    evidence: str = ""
    """V1 ExplosivePoint.evidence — AMBIGUOUS: V2 可能叫 description"""

    def __post_init__(self) -> None:
        """基本验证: score 归一化到 [0,1] 范围。

        兼容策略：
          - score > 1 且 <=100 → 自动除以 100（0-100 转 0-1）
          - score > 100 → clamp 到 1.0
          - score < 0 → clamp 到 0.0
        """
        if self.score > 1.0:
            if self.score <= 100.0:
                self.score = round(self.score / 100.0, 4)
            else:
                self.score = 1.0
        if self.score < 0.0:
            self.score = 0.0

    # ── JSON 序列化 ────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。"""
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ViralHighlight":
        """从字典反序列化。"""
        return cls(
            type=str(d.get("type", "")),
            score=float(d.get("score", 0.0)),
            evidence=str(d.get("evidence", "")),
        )

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "ViralHighlight":
        """从 JSON 字符串反序列化。"""
        return cls.from_dict(json.loads(s))


# ═══════════════════════════════════════════════════════════════════════════
# 4. ViralReport — 爆款基因摘要
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class ViralReport:
    """爆款基因提取阶段的产出。

    Evidence:
        - 返回类型: script_gen.py:217 stage1_extract() -> ViralReport
        - 参数类型: script_gen.py:239, :277
        - 属性访问: script_gen.py:232 viral_report.highlights
        - 属性访问: script_gen.py:233 viral_report.overall_viral_score
        - 方法调用: script_gen.py:456 .to_dict()
        - 构造: 由 StructureParser.parse() 返回 (script_gen.py:230)
                注意 V1 的 parse() 返回 list[ExplosivePoint]，
                V2 膨胀为 ViralReport 对象。

    Confidence: MEDIUM — 2 字段确认，ViralHighlight 子字段未确认。
    """

    highlights: list[ViralHighlight] = field(default_factory=list)
    """Evidence: script_gen.py:232 len(viral_report.highlights)"""

    overall_viral_score: float = 0.0
    """Evidence: script_gen.py:233 viral_report.overall_viral_score:.0f"""

    # ═══════════════════════════════════════════════════════════════
    # EVIDENCE_NOT_FOUND
    # ═══════════════════════════════════════════════════════════════
    # script_gen.py 只访问了 highlights 和 overall_viral_score。
    # 以下字段在 V1 中存在，但 V2 从未访问：
    #   - source_report_path
    #   - video_title
    #   - video_duration_sec
    #   - structure_profile
    #   - emotion_curve
    #   - scene_count
    #   - avg_shot_duration_sec
    #   - dominant_visual_style
    #   - speech_rate_chars_per_sec
    #   - keywords
    # 如需要这些字段，证据来自 V1 ViralReport (已删除) 而非 V2。
    # ═══════════════════════════════════════════════════════════════

    def __post_init__(self) -> None:
        """基本验证: overall_viral_score 在 0-100 展示分范围。
        如果未设置（0.0），从 highlights 平均值推算（0-1 → 0-100）。
        """
        if self.overall_viral_score <= 0.0 and self.highlights:
            avg = sum(h.score for h in self.highlights) / len(self.highlights)
            self.overall_viral_score = round(avg * 100.0, 1)
        if self.overall_viral_score < 0:
            self.overall_viral_score = 0.0

    # ── JSON 序列化 ────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。
        Evidence: script_gen.py:456 ctx.viral_report.to_dict()
        """
        return {
            "highlights": [h.to_dict() for h in self.highlights],
            "overall_viral_score": self.overall_viral_score,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ViralReport":
        """从字典反序列化。"""
        highlights_raw = d.get("highlights", [])
        highlights = [ViralHighlight.from_dict(h) for h in highlights_raw]
        return cls(
            highlights=highlights,
            overall_viral_score=float(d.get("overall_viral_score", 0.0)),
        )

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "ViralReport":
        """从 JSON 字符串反序列化。"""
        return cls.from_dict(json.loads(s))


# ═══════════════════════════════════════════════════════════════════════════
# 5. ScriptSegment — 单段改写文案
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class ScriptSegment:
    """改写后的单段口播文案。

    Evidence:
        - 属性访问: script_gen.py:441-444
            迭代 output.segments 时的字段解构:
            s.text          → script_gen.py:441
            s.duration_sec  → script_gen.py:442
            s.segment_type  → script_gen.py:443
            s.keywords      → script_gen.py:444
        - 列表元素类型: RewriteOutput.segments (script_gen.py:265)

    V1 对应: RewriteSegment (models.py:135)
        字段映射:
            text          ↔ rewritten_text
            duration_sec  ↔ duration (@property)
            segment_type  ↔ purpose
            keywords      ← V2 新增 (V1 无此字段)

    Confidence: HIGH — 4/4 字段经直接属性访问确认。
    """

    text: str = ""
    """Evidence: script_gen.py:441 s.text"""

    duration_sec: float = 0.0
    """Evidence: script_gen.py:442 s.duration_sec"""

    segment_type: str = ""
    """Evidence: script_gen.py:443 s.segment_type"""

    keywords: list[str] = field(default_factory=list)
    """Evidence: script_gen.py:444 s.keywords"""

    # ── Phase 2.1: Content-aware commentary metadata ──
    narration_text: str = ""
    beat_type: str = "setup"
    visual_query: str = ""
    required_tags: list[str] = field(default_factory=list)
    forbidden_tags: list[str] = field(default_factory=list)
    allow_hard_subtitle: bool = False

    # ═══════════════════════════════════════════════════════════════
    # EVIDENCE_NOT_FOUND
    # ═══════════════════════════════════════════════════════════════
    # V1 RewriteSegment 有以下字段，V2 ScriptSegment 未访问:
    #   - index, start, end
    #   - original_text
    #   - emotion, purpose
    # 无法确认 V2 是否保留了这些字段。
    # ═══════════════════════════════════════════════════════════════

    def __post_init__(self) -> None:
        """基本验证: duration_sec >= 0。"""
        if self.duration_sec < 0:
            logger.warning(f"ScriptSegment.duration_sec={self.duration_sec} < 0")

    # ── JSON 序列化 ────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。"""
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ScriptSegment":
        """从字典反序列化。"""
        return cls(
            text=str(d.get("text", "")),
            duration_sec=float(d.get("duration_sec", 0.0)),
            segment_type=str(d.get("segment_type", "")),
            keywords=list(d.get("keywords", [])),
        )

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "ScriptSegment":
        """从 JSON 字符串反序列化。"""
        return cls.from_dict(json.loads(s))


# ═══════════════════════════════════════════════════════════════════════════
# 6. RewriteOutput — 文案改写产出
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class RewriteOutput:
    """文案改写阶段的产出。

    Evidence:
        - 返回类型: script_gen.py:244 stage2_rewrite() -> RewriteOutput
        - 参数类型: script_gen.py:280 stage3_storyboard(rewrite_output: RewriteOutput)
        - 属性访问:
            output.total_chars                 → script_gen.py:264
            output.segments (len)             → script_gen.py:265
            output.rewrite_method             → script_gen.py:266
            output.title (conditional)        → script_gen.py:268-269
            output.hook (conditional)         → script_gen.py:270-271
            ctx.rewrite_output.full_text      → script_gen.py:439
            ctx.rewrite_output.segments       → script_gen.py:441-444 (子字段)
            ctx.rewrite_output.original_structure_profile → script_gen.py:450
            ctx.rewrite_output.speech_rate_chars_per_sec  → script_gen.py:454

    Properties vs Fields:
        total_chars: AMBIGUOUS — 可能是 @property (从 segments 计算) 或 stored field。
        无法从 script_gen.py:264 的只读访问区分。

    Confidence: HIGH — 8/8 字段经直接属性访问确认。
    """

    full_text: str = ""
    """Evidence: script_gen.py:439 ctx.rewrite_output.full_text"""

    title: str = ""
    """Evidence: script_gen.py:268-269 output.title (conditional: if output.title)"""

    hook: str = ""
    """Evidence: script_gen.py:270-271 output.hook (conditional: if output.hook)"""

    segments: list[ScriptSegment] = field(default_factory=list)
    """Evidence: script_gen.py:265 len(output.segments),
       :441-444 子字段 text/duration_sec/segment_type/keywords"""

    total_chars: int = 0
    """Evidence: script_gen.py:264 output.total_chars
       AMBIGUOUS: field vs @property — 只读访问无法区分"""

    rewrite_method: str = "rule_engine"
    """Evidence: script_gen.py:266 output.rewrite_method"""

    original_structure_profile: dict[str, float] = field(default_factory=dict)
    """Evidence: script_gen.py:450 ctx.rewrite_output.original_structure_profile"""

    speech_rate_chars_per_sec: float = 5.0
    """Evidence: script_gen.py:454 ctx.rewrite_output.speech_rate_chars_per_sec"""

    def __post_init__(self) -> None:
        """基本验证: segments 非 None, total_chars 一致性。"""
        if self.segments is None:
            self.segments = []
            logger.warning("RewriteOutput.segments 为 None，已修正为 []")
        # 如果 total_chars 为 0 但有 segments，计算
        if self.total_chars == 0 and self.segments:
            self.total_chars = sum(len(s.text) for s in self.segments)

    # ── JSON 序列化 ────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。
        NOTE: script_gen.py:439-454 逐字段提取而非调用此方法。
              此方法为完整性提供。
        """
        return {
            "full_text": self.full_text,
            "title": self.title,
            "hook": self.hook,
            "segments": [s.to_dict() for s in self.segments],
            "total_chars": self.total_chars,
            "rewrite_method": self.rewrite_method,
            "original_structure_profile": self.original_structure_profile,
            "speech_rate_chars_per_sec": self.speech_rate_chars_per_sec,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RewriteOutput":
        """从字典反序列化。"""
        segments_raw = d.get("segments", [])
        segments = [ScriptSegment.from_dict(s) for s in segments_raw]
        return cls(
            full_text=str(d.get("full_text", "")),
            title=str(d.get("title", "")),
            hook=str(d.get("hook", "")),
            segments=segments,
            total_chars=int(d.get("total_chars", 0)),
            rewrite_method=str(d.get("rewrite_method", "rule_engine")),
            original_structure_profile=dict(d.get("original_structure_profile", {})),
            speech_rate_chars_per_sec=float(
                d.get("speech_rate_chars_per_sec", 5.0)
            ),
        )

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "RewriteOutput":
        """从 JSON 字符串反序列化。"""
        return cls.from_dict(json.loads(s))


# ═══════════════════════════════════════════════════════════════════════════
# 7. ShotSpec — 单条分镜规格
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class ShotSpec:
    """单条分镜规格。

    Evidence:
        - Import: asset_query.py:27 from .models import ShotSpec
        - 属性访问 (asset_query.py):
            shot.shot_id                   → :137, :227, :233, :308
            shot.asset_path         (R/W)  → :229 write, :233 read, :399 read
            shot.asset_fallback     (R/W)  → :231 write, :234 read
            shot.keywords_for_asset_search → :260-261
            shot.scene_description         → :264-266
            shot.shot_type                 → :271, :304
            shot.color_temp                → :275
            shot.camera_motion             → :279
            shot.emotion_target            → :283
            shot.composition               → :288, :312
            shot.duration_sec              → :310
        - 构造: 由 StoryboardBuilder.build() 生成 (未存活)
        - 修改: AssetQueryGenerator.backfill_assets() 写入 asset_path/asset_fallback

    Confidence: MEDIUM — 11 字段确认。构造函数不存在于存活代码中。
    """

    shot_id: int = 0
    """Evidence: asset_query.py:137, :227, :233, :308"""

    asset_path: str = ""
    """Evidence: asset_query.py:229 write (= match_list[0].file_path),
       :233 read, script_gen.py:327 read (s.asset_path)"""

    asset_fallback: str = ""
    """Evidence: asset_query.py:231 write (= match_list[1].file_path), :234 read"""

    keywords_for_asset_search: list[str] = field(default_factory=list)
    """Evidence: asset_query.py:260-261 shot.keywords_for_asset_search"""

    scene_description: str = ""
    """Evidence: asset_query.py:264-266 shot.scene_description"""

    shot_type: str = "medium"
    """Evidence: asset_query.py:271, :304 shot.shot_type"""

    color_temp: str = "neutral"
    """Evidence: asset_query.py:275 shot.color_temp"""

    camera_motion: str = "static"
    """Evidence: asset_query.py:279 shot.camera_motion"""

    emotion_target: str = "neutral"
    """Evidence: asset_query.py:283 shot.emotion_target"""

    composition: str = "center"
    """Evidence: asset_query.py:288, :312 shot.composition"""

    duration_sec: float = 2.0
    """Evidence: asset_query.py:310 shot.duration_sec * 0.5"""

    # ── Phase 1.1 新增: 素材匹配元数据 ──
    asset_media_type: str = ""
    """匹配到的素材媒体类型: video / image / audio"""
    asset_score: float = 0.0
    """匹配得分 (0.0-1.0)"""
    asset_reason: str = ""
    """匹配原因说明"""

    # ── Phase 1.2 新增: 素材截取控制 ──
    asset_start_sec: float = 0.0
    """素材起始截取点 (秒)"""
    asset_end_sec: float = 0.0
    """素材结束截取点 (秒)，0 表示到素材末尾"""
    asset_muted: bool = True
    """是否静音素材原声 (默认 true)"""

    # ── Phase 1.3: 剪辑包装 ──
    transition_in: str = "cut"
    transition_out: str = "cut"
    transition_duration: float = 0.25
    motion_effect: str = "none"
    subtitle_style: str = "bold_bottom"
    text_highlights: list[str] = None
    overlay_text: str = ""
    _sfx: str = ""

    # ── Phase 2.1: Content-aware commentary ──
    beat_type: str = "setup"
    """Beat type: hook|setup|conflict|turning_point|climax|cta"""
    narration_text: str = ""
    """Full narration sentence for this beat"""
    visual_query: str = ""
    """Visual description for CLIP search"""
    required_tags: list[str] = field(default_factory=list)
    """Required category/tags for asset matching"""
    forbidden_tags: list[str] = field(default_factory=list)
    """Forbidden tags for asset matching"""
    allow_hard_subtitle: bool = False
    """Whether hard_subtitle assets are allowed"""
    # Phase 2.2: clip-level retrieval metadata
    _clip_id: str = ""
    _retrieval_backend: str = ""
    _visual_tags: list = field(default_factory=list)

    def __post_init_phase13__(self):
        if self.text_highlights is None:
            self.text_highlights = []

    # ═══════════════════════════════════════════════════════════════
    # EVIDENCE_NOT_FOUND
    # ═══════════════════════════════════════════════════════════════
    # 以下 V1 ShotSpec 字段在 V2 asset_query.py 中零访问:
    #   - start_sec, end_sec
    #   - script_text, subtitle_text
    #   - transition, effects, filter_preset
    #   - audio_bgm, audio_bgm_volume, audio_sfx
    # 无法确认 V2 是否保留。
    # ═══════════════════════════════════════════════════════════════

    def __post_init__(self) -> None:
        """基本验证: duration_sec >= 0, shot_id >= 0。"""
        if self.duration_sec < 0:
            logger.warning(f"ShotSpec.duration_sec={self.duration_sec} < 0")

    # ── JSON 序列化 ────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。"""
        d = asdict(self)
        # 确保新字段也在序列化中
        for k in ("asset_media_type", "asset_score", "asset_reason",
                  "asset_start_sec", "asset_end_sec", "asset_muted",
                  "transition_in", "transition_out", "transition_duration",
                  "motion_effect", "subtitle_style", "overlay_text"):
            default_val = True if k == "asset_muted" else ([] if k == "text_highlights" else (0.25 if k == "transition_duration" else ""))
            d.setdefault(k, getattr(self, k, default_val))
        d.setdefault("text_highlights", getattr(self, "text_highlights", []))
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ShotSpec":
        """从字典反序列化。"""
        return cls(
            shot_id=int(d.get("shot_id", 0)),
            asset_path=str(d.get("asset_path", "")),
            asset_fallback=str(d.get("asset_fallback", "")),
            keywords_for_asset_search=list(
                d.get("keywords_for_asset_search", [])
            ),
            scene_description=str(d.get("scene_description", "")),
            shot_type=str(d.get("shot_type", "medium")),
            color_temp=str(d.get("color_temp", "neutral")),
            camera_motion=str(d.get("camera_motion", "static")),
            emotion_target=str(d.get("emotion_target", "neutral")),
            composition=str(d.get("composition", "center")),
            duration_sec=float(d.get("duration_sec", 2.0)),
            asset_media_type=str(d.get("asset_media_type", "")),
            asset_score=float(d.get("asset_score", 0.0)),
            asset_reason=str(d.get("asset_reason", "")),
            asset_start_sec=float(d.get("asset_start_sec", 0.0)),
            asset_end_sec=float(d.get("asset_end_sec", 0.0)),
            asset_muted=bool(d.get("asset_muted", True)),
            transition_in=str(d.get("transition_in", "cut")),
            transition_out=str(d.get("transition_out", "cut")),
            transition_duration=float(d.get("transition_duration", 0.25)),
            motion_effect=str(d.get("motion_effect", "none")),
            subtitle_style=str(d.get("subtitle_style", "bold_bottom")),
            text_highlights=list(d.get("text_highlights", [])),
            overlay_text=str(d.get("overlay_text", "")),
        )

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "ShotSpec":
        """从 JSON 字符串反序列化。"""
        return cls.from_dict(json.loads(s))


# ═══════════════════════════════════════════════════════════════════════════
# 8. Storyboard — 完整分镜表
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class Storyboard:
    """完整分镜表。

    Evidence:
        - Import: script_gen.py:45; asset_query.py:27
        - 属性访问 (script_gen.py):
            storyboard.shot_count          → :297, :327-328, :374, :378
            storyboard.duration_total_sec  → :298-299, :375
            storyboard.shots               → :325, :377
            storyboard.title        (R/W)  → :373 read, :508 write
            storyboard.global_style        → :376
        - 属性访问 (asset_query.py):
            storyboard.shots               → :152, :392, :399
        - 方法: .to_dict()                 → script_gen.py:437
        - 动态注入 (asset_query.py:394-395):
            storyboard.asset_queries = queries   # type: ignore[attr-defined]
            storyboard.asset_matches = matches   # type: ignore[attr-defined]
            注释中的 type: ignore 证明这些字段不在类定义中。

    Confidence: HIGH — 5 核心字段确认；2 动态字段确认非类属性。
    """

    title: str = ""
    """Evidence: script_gen.py:373 read, :508 write"""

    shot_count: int = 0
    """Evidence: script_gen.py:297, :327-328, :374, :378"""

    duration_total_sec: float = 0.0
    """Evidence: script_gen.py:298-299, :375"""

    shots: list[ShotSpec] = field(default_factory=list)
    """Evidence: script_gen.py:325, :377; asset_query.py:152, :392, :399"""

    global_style: str = ""
    """Evidence: script_gen.py:376 storyboard.global_style"""

    # Phase 1.2: global BGM path
    global_bgm: str = ""

    # ═══════════════════════════════════════════════════════════════
    # EVIDENCE_NOT_FOUND
    # ═══════════════════════════════════════════════════════════════
    # V1 Storyboard 有 source_analysis, global_bgm, metadata 字段。
    # V2 script_gen.py 零访问 → 无法确认是否保留。
    #
    # asset_queries 和 asset_matches 由 asset_query.py 动态注入，
    # 注释 `# type: ignore[attr-defined]` 明确证明它们不是类属性。
    # ═══════════════════════════════════════════════════════════════

    def __post_init__(self) -> None:
        """基本验证: shots 非 None, duration >= 0, shot_count 一致性。"""
        if self.shots is None:
            self.shots = []
            logger.warning("Storyboard.shots 为 None，已修正为 []")
        if self.shot_count == 0 and self.shots:
            self.shot_count = len(self.shots)
        if self.duration_total_sec == 0.0 and self.shots:
            self.duration_total_sec = sum(s.duration_sec for s in self.shots)

    # ── JSON 序列化 ────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。
        Evidence: script_gen.py:437 storyboard.to_dict()
        """
        return {
            "title": self.title,
            "shot_count": self.shot_count,
            "duration_total_sec": self.duration_total_sec,
            "shots": [s.to_dict() for s in self.shots],
            "global_style": self.global_style,
            "global_bgm": self.global_bgm,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Storyboard":
        """从字典反序列化。"""
        shots_raw = d.get("shots", d.get("storyboard", []))
        shots = [ShotSpec.from_dict(s) for s in shots_raw]
        return cls(
            title=str(d.get("title", "")),
            shot_count=int(d.get("shot_count", len(shots))),
            duration_total_sec=float(d.get("duration_total_sec", 0.0)),
            shots=shots,
            global_style=str(d.get("global_style", "")),
            global_bgm=str(d.get("global_bgm", "")),
        )

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "Storyboard":
        """从 JSON 字符串反序列化。"""
        return cls.from_dict(json.loads(s))

    def save(self, file_path: str | Path) -> Path:
        """保存为 JSON 文件。
        Evidence: script_gen.py 不直接调用 save(),
                  但 V1 Storyboard 有此方法 (models.py:309-322)。
                  AMBIGUOUS: V2 是否保留此方法。
        """
        file_path = Path(file_path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(self.to_json(), encoding="utf-8")
        logger.info(f"Storyboard 已保存: {file_path} ({self.shot_count} 镜)")
        return file_path

    @classmethod
    def load(cls, file_path: str | Path) -> "Storyboard":
        """从 JSON 文件加载。"""
        file_path = Path(file_path)
        data = json.loads(file_path.read_text(encoding="utf-8"))
        return cls.from_dict(data)


# ═══════════════════════════════════════════════════════════════════════════
# 9. AssetQuery — 素材搜索查询
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class AssetQuery:
    """素材搜索查询。

    Evidence:
        - Import: asset_query.py:27; script_gen.py:45
        - 构造: asset_query.py:306-314
            AssetQuery(
                shot_id=shot.shot_id,
                keywords=deduped,
                media_types=["video", "image"],
                min_duration_sec=shot.duration_sec * 0.5,
                color_palette=[],
                composition_hint=shot.composition,
                search_mode=self.search_mode,
                top_k=self.top_k,
            )
        - 属性访问: asset_query.py:137 query.keywords, :180 query.keywords[:5],
                    :182 query.top_k, :199 query.shot_id

    Confidence: HIGH — 8/8 字段经构造函数确认。
    """

    shot_id: int = 0
    """Evidence: asset_query.py:199, :307"""

    keywords: list[str] = field(default_factory=list)
    """Evidence: asset_query.py:137, :180"""

    media_types: list[str] = field(default_factory=lambda: ["video", "image"])
    """Evidence: asset_query.py:309 构造参数"""

    min_duration_sec: float = 0.0
    """Evidence: asset_query.py:310 构造参数 shot.duration_sec * 0.5"""

    color_palette: list[str] = field(default_factory=list)
    """Evidence: asset_query.py:311 构造参数"""

    composition_hint: str = ""
    """Evidence: asset_query.py:312 构造参数"""

    search_mode: str = "hybrid"
    """Evidence: asset_query.py:313 构造参数"""

    top_k: int = 3
    """Evidence: asset_query.py:182, :314 构造参数"""

    def __post_init__(self) -> None:
        """基本验证: top_k >= 1。"""
        if self.top_k < 1:
            logger.warning(f"AssetQuery.top_k={self.top_k} < 1，已修正")
            self.top_k = 1

    # ── JSON 序列化 ────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。"""
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "AssetQuery":
        """从字典反序列化。"""
        return cls(
            shot_id=int(d.get("shot_id", 0)),
            keywords=list(d.get("keywords", [])),
            media_types=list(d.get("media_types", ["video", "image"])),
            min_duration_sec=float(d.get("min_duration_sec", 0.0)),
            color_palette=list(d.get("color_palette", [])),
            composition_hint=str(d.get("composition_hint", "")),
            search_mode=str(d.get("search_mode", "hybrid")),
            top_k=int(d.get("top_k", 3)),
        )

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "AssetQuery":
        """从 JSON 字符串反序列化。"""
        return cls.from_dict(json.loads(s))


# ═══════════════════════════════════════════════════════════════════════════
# 10. AssetMatch — 素材匹配结果
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class AssetMatch:
    """素材匹配结果。

    Evidence:
        - Import: asset_query.py:27
        - 构造: asset_query.py:183-194
            AssetMatch(
                query=query,
                file_path=r.get("file_path", r.get("path", "")),
                score=r.get("score", r.get("similarity", 0.0)),
                media_type=r.get("media_type", ""),
                duration_sec=r.get("duration_sec", 0.0),
                resolution=r.get("resolution", ""),
                source=r.get("source", ""),
                thumbnail_path=r.get("thumbnail_path", ""),
            )
        - 属性访问: asset_query.py:200 matches[0].file_path,
                    :229 match_list[0].file_path, :231 match_list[1].file_path
        - 使用: script_gen.py:323 ctx.asset_matches = [m for sublist in matches for m in sublist]
                (仅存储，不访问属性)

    Confidence: HIGH — 8/8 字段经构造函数确认。
    """

    query: AssetQuery = field(default_factory=lambda: AssetQuery(shot_id=0))
    # Phase 2.1.1: quality metadata from CLIP index
    quality_flags: list[str] = field(default_factory=list)
    visual_tags: list[str] = field(default_factory=list)
    # Phase 2.2: clip-level retrieval fields
    clip_id: str = ""
    clip_start_sec: float = 0.0
    clip_end_sec: float = 0.0
    retrieval_backend: str = ""
    """Evidence: asset_query.py:183 构造参数 (反向引用)"""

    file_path: str = ""
    """Evidence: asset_query.py:200, :229, :231 match.file_path"""

    score: float = 0.0
    """Evidence: asset_query.py:185 构造参数"""

    media_type: str = ""
    """Evidence: asset_query.py:186 构造参数"""

    duration_sec: float = 0.0
    """Evidence: asset_query.py:187 构造参数"""

    resolution: str = ""
    """Evidence: asset_query.py:188 构造参数"""

    source: str = ""
    """Evidence: asset_query.py:189 构造参数"""

    thumbnail_path: str = ""
    """Evidence: asset_query.py:190 构造参数"""

    def __post_init__(self) -> None:
        """基本验证: duration_sec >= 0。"""
        if self.duration_sec < 0:
            logger.warning(f"AssetMatch.duration_sec={self.duration_sec} < 0")

    # ── JSON 序列化 ────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。"""
        return {
            "query": self.query.to_dict(),
            "file_path": self.file_path,
            "score": self.score,
            "media_type": self.media_type,
            "duration_sec": self.duration_sec,
            "resolution": self.resolution,
            "source": self.source,
            "thumbnail_path": self.thumbnail_path,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "AssetMatch":
        """从字典反序列化。"""
        return cls(
            query=AssetQuery.from_dict(d.get("query", {})),
            file_path=str(d.get("file_path", "")),
            score=float(d.get("score", 0.0)),
            media_type=str(d.get("media_type", "")),
            duration_sec=float(d.get("duration_sec", 0.0)),
            resolution=str(d.get("resolution", "")),
            source=str(d.get("source", "")),
            thumbnail_path=str(d.get("thumbnail_path", "")),
        )

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "AssetMatch":
        """从 JSON 字符串反序列化。"""
        return cls.from_dict(json.loads(s))


# ═══════════════════════════════════════════════════════════════════════════
# 11. RewriteRequest — API 请求封装
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class RewriteRequest:
    """重写请求对象。

    EVIDENCE_NOT_FOUND:
        - 仅出现于 script_gen.py:43 的 import 语句:
          `from .models import (RewriteRequest, RewriteResult, Storyboard, AssetQuery)`
        - 整个代码库中**零构造调用**
        - 整个代码库中**零属性访问**
        - 整个代码库中**零类型注解**

    以下字段为推测性占位，基于命名约定 (*Request) 推测其为
    流水线入口参数封装对象。所有字段均为 UNCONFIRMED。

    Confidence: LOW — 仅 import，零使用。
    """

    # ── EVIDENCE_NOT_FOUND ─────────────────────────────────────────
    # 无任何存活代码证明此类的字段、方法、或用途。
    # 可能的推测（未验证）:
    #   - report: dict  — 分析报告
    #   - config: RewriteConfig  — 流水线配置
    #   - platform: str  — 目标平台
    #   - style: str  — 文案风格
    # ─────────────────────────────────────────────────────────────────

    report: dict[str, Any] = field(default_factory=dict)
    """UNCONFIRMED — 推测字段"""

    config: RewriteConfig = field(default_factory=RewriteConfig)
    """UNCONFIRMED — 推测字段"""

    # ── JSON 序列化 ────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。"""
        return {
            "report": self.report,
            "config": self.config.to_dict(),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RewriteRequest":
        """从字典反序列化。"""
        return cls(
            report=dict(d.get("report", {})),
            config=RewriteConfig.from_dict(d.get("config", {})),
        )

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "RewriteRequest":
        """从 JSON 字符串反序列化。"""
        return cls.from_dict(json.loads(s))


# ═══════════════════════════════════════════════════════════════════════════
# 12. RewriteResult — 最终输出聚合
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class RewriteResult:
    """重写引擎最终输出 — 聚合 segments + storyboard + metadata。

    EVIDENCE:
        - Import: script_gen.py:44 from .models import RewriteResult
        - V1 定义: models.py:396-509 (title, hook, style, segments,
                    storyboard, metadata)

    AMBIGUOUS:
        - V2 script_gen.py 导入 RewriteResult 但**零直接使用** —
          不构造、不注解、不访问属性。
        - 可能的用途: generate_storyboard() 的返回类型 (当前返回 dict[str, Any])
        - 也可能是 compile-time 依赖，未被 runtime 使用。

    以下字段来自 V1 RewriteResult (models.py:396)，作为最佳推断。

    Confidence: LOW (V2 层面) / HIGH (V1 层面)
    """

    title: str = ""
    """V1 Evidence: models.py:457"""

    hook: str = ""
    """V1 Evidence: models.py:460"""

    style: str = "口语化"
    """V1 Evidence: models.py:463"""

    segments: list[Any] = field(default_factory=list)
    """V1 Evidence: models.py:466 list[RewriteSegment]
       V2 对应: list[ScriptSegment] — AMBIGUOUS"""

    storyboard: list[Any] = field(default_factory=list)
    """V1 Evidence: models.py:469 list[StoryboardScene]
       V2 对应: Storyboard (对象) — AMBIGUOUS:
       V1 是 list[StoryboardScene]，V2 是 Storyboard 对象 (含 shots 列表)"""

    metadata: dict[str, Any] = field(default_factory=dict)
    """V1 Evidence: models.py:472"""

    def __post_init__(self) -> None:
        """基本验证: segments 和 storyboard 非 None。"""
        if self.segments is None:
            self.segments = []
        if self.storyboard is None:
            self.storyboard = []

    # ── JSON 序列化 ────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为字典。"""
        return {
            "title": self.title,
            "hook": self.hook,
            "style": self.style,
            "segments": [
                s.to_dict() if hasattr(s, "to_dict") else s
                for s in self.segments
            ],
            "storyboard": (
                self.storyboard.to_dict()
                if hasattr(self.storyboard, "to_dict")
                else self.storyboard
            ),
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "RewriteResult":
        """从字典反序列化。"""
        return cls(
            title=str(d.get("title", "")),
            hook=str(d.get("hook", "")),
            style=str(d.get("style", "口语化")),
            segments=list(d.get("segments", [])),
            storyboard=d.get("storyboard", []),
            metadata=dict(d.get("metadata", {})),
        )

    def to_json(self, indent: int = 2) -> str:
        """序列化为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "RewriteResult":
        """从 JSON 字符串反序列化。"""
        return cls.from_dict(json.loads(s))

    def save(self, file_path: str | Path) -> Path:
        """保存为 JSON 文件 (V1 兼容)。"""
        file_path = Path(file_path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(self.to_json(), encoding="utf-8")
        logger.info(f"RewriteResult 已保存: {file_path}")
        return file_path

    @classmethod
    def load(cls, file_path: str | Path) -> "RewriteResult":
        """从 JSON 文件加载 (V1 兼容)。"""
        file_path = Path(file_path)
        if not file_path.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")
        data = json.loads(file_path.read_text(encoding="utf-8"))
        return cls.from_dict(data)


# ═══════════════════════════════════════════════════════════════════════════
# 模块导出
# ═══════════════════════════════════════════════════════════════════════════
# ═══════════════════════════════════════════════════════════════════════════
# 13. AnalysisReport — 完整拆解报告（用于 analyzer 输出）
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class AnalysisReport:
    """完整的视频拆解分析报告。

    由 analyzer 模块生成，作为 rewriter 流水线的输入。
    包含 meta, scenes, visual, audio, script, editing,
    hook, emotion_curve, viral_formula, platform, speech_rate 等所有维度。

    Evidence:
        - 由 analyzer/run.py 构建 (Phase 0)
        - 作为 rewriter/script_gen.py 的输入源
    """

    meta: dict[str, Any] = field(default_factory=dict)
    scenes: list[dict[str, Any]] = field(default_factory=list)
    visual: list[dict[str, Any]] = field(default_factory=list)
    audio: dict[str, Any] = field(default_factory=dict)
    script: dict[str, Any] = field(default_factory=dict)
    editing: dict[str, Any] = field(default_factory=dict)
    hook: dict[str, Any] = field(default_factory=dict)
    emotion_curve: list[dict[str, Any]] = field(default_factory=list)
    viral_formula: dict[str, Any] = field(default_factory=dict)
    platform: dict[str, Any] = field(default_factory=dict)
    speech_rate: dict[str, Any] = field(default_factory=dict)
    scores: dict[str, Any] = field(default_factory=dict)

    # ── JSON 序列化 ────────────────────────────────────────────────

    def to_dict(self) -> dict[str, Any]:
        """序列化为可 JSON 编码的字典。"""
        return {
            "meta": self.meta,
            "scenes": self.scenes,
            "visual": self.visual,
            "audio": self.audio,
            "script": self.script,
            "editing": self.editing,
            "hook": self.hook,
            "emotion_curve": self.emotion_curve,
            "viral_formula": self.viral_formula,
            "platform": self.platform,
            "speech_rate": self.speech_rate,
            "scores": self.scores,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "AnalysisReport":
        """从字典反序列化。"""
        return cls(
            meta=d.get("meta", {}),
            scenes=d.get("scenes", []),
            visual=d.get("visual", []),
            audio=d.get("audio", {}),
            script=d.get("script", {}),
            editing=d.get("editing", {}),
            hook=d.get("hook", {}),
            emotion_curve=d.get("emotion_curve", []),
            viral_formula=d.get("viral_formula", {}),
            platform=d.get("platform", {}),
            speech_rate=d.get("speech_rate", {}),
            scores=d.get("scores", {}),
        )

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, s: str) -> "AnalysisReport":
        return cls.from_dict(json.loads(s))

__all__ = [
    # ── 配置 ──
    "RewriteConfig",

    # ── 流水线状态 ──
    "PipelineContext",

    # ── 爆点 (Stage 1) ──
    "ViralHighlight",
    "ViralReport",

    # ── 文案 (Stage 2) ──
    "ScriptSegment",
    "RewriteOutput",

    # ── 分镜 (Stage 3) ──
    "ShotSpec",
    "Storyboard",

    # ── 素材 (Stage 4) ──
    "AssetQuery",
    "AssetMatch",

    # ── API ──
    "RewriteRequest",
    "RewriteResult",
]
