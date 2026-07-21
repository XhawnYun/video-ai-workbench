"""
文案重写引擎 — 纯规则驱动 + LLM 可选增强 (V2 兼容)。

输入: ViralReport (爆款基因报告) + original_text (原文案)
输出: RewriteOutput (含 ScriptSegment 列表)

规则引擎:
    - hook=情绪型 → "太好了，XX终于拍明白了" 模板族
    - speech_density=high → 快节奏短句
    - emotion=excitement → 震惊/反转/夸张/吐槽 语气词

Usage:
    rewriter = TextRewriter()
    output = rewriter.rewrite(viral_report, original_text="...")
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, Protocol

from loguru import logger

from .data_models import (
    RewriteOutput,
    ScriptSegment,
    ShotSpec,
    Storyboard,
    ViralHighlight,
    ViralReport,
)


# ═══════════════════════════════════════════════════════════════════════════
# Constants
# ═══════════════════════════════════════════════════════════════════════════

DEFAULT_SEGMENT_DURATIONS: dict[str, float] = {
    "hook": 3.0, "pain_point": 6.0, "solution": 12.0,
    "social_proof": 6.0, "cta": 3.0,
}
FAST_PACED_DURATIONS: dict[str, float] = {
    "hook": 2.0, "pain_point": 4.0, "solution": 7.0,
    "social_proof": 3.0, "cta": 2.0,
}
DEFAULT_SPEECH_RATE: float = 5.0
FAST_SPEECH_RATE: float = 7.0
MAX_TITLE_CHARS: int = 20
MAX_HOOK_CHARS: int = 40


# ═══════════════════════════════════════════════════════════════════════════
# LLM Adapter Protocol (future)
# ═══════════════════════════════════════════════════════════════════════════

class LLMAdapter(Protocol):
    """LLM 适配器协议 — 未来接入 Claude / OpenAI 时实现此接口."""
    def generate(self, prompt: str, system_prompt: str = "") -> str: ...


# ═══════════════════════════════════════════════════════════════════════════
# Rewrite Rules
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class RewriteRule:
    name: str
    priority: int
    condition: Callable[[dict[str, Any]], bool]
    apply: Callable[["RewriteContext", dict[str, Any]], None]
    enabled: bool = True


# ═══════════════════════════════════════════════════════════════════════════
# Segment Templates
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class SegmentTemplate:
    name: str
    purpose: str
    texts: list[str] = field(default_factory=list)
    emotion: str = "neutral"
    tone_tags: set[str] = field(default_factory=set)


# ═══════════════════════════════════════════════════════════════════════════
# RewriteContext
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class RewriteContext:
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
# Template Library
# ═══════════════════════════════════════════════════════════════════════════

SHORT_DRAMA_TEMPLATES: dict[str, list[SegmentTemplate]] = {
    "情绪型": [SegmentTemplate(name="短剧-情绪钩子", purpose="hook",
        texts=["这部短剧终于拍明白了！{topic}真的太精彩了！",
               "看完这部短剧我直接破防了！{topic}值得一看！",
               "最近这部火爆短剧你看过了吗？{topic}真的绝了！"],
        emotion="curiosity", tone_tags={"短剧", "情绪"})],
    "数字型": [SegmentTemplate(name="短剧-数字冲击", purpose="hook",
        texts=["{number}集短剧带你体验{topic}！第一集就上头！",
               "这部短剧{number}万人追更，{topic}到底有多好看？"],
        emotion="curiosity", tone_tags={"短剧", "数字"})],
    "反差型": [SegmentTemplate(name="短剧-反转", purpose="hook",
        texts=["你知道这部短剧的反转有多绝吗？{topic}直接封神！",
               "千万别错过这部短剧！{topic}的剧情让人意想不到！"],
        emotion="surprise", tone_tags={"短剧", "反转"})],
    "悬念型": [SegmentTemplate(name="短剧-悬念", purpose="hook",
        texts=["这部短剧的结局你绝对猜不到！{topic}值得细品！",
               "揭秘{topic}短剧背后的精彩剧情！"],
        emotion="curiosity", tone_tags={"短剧", "悬念"})],
}
SHORT_DRAMA_PAIN = [SegmentTemplate(name="短剧-剧情设定", purpose="pain_point",
    texts=["故事从{topic}开始，主角面临着艰难的选择。",
           "开篇{topic}的设定就让人完全沉浸其中。"],
    emotion="anxiety", tone_tags={"剧情"})]
SHORT_DRAMA_SOLUTION = [SegmentTemplate(name="短剧-爽点反转", purpose="solution",
    texts=["随着剧情推进，{topic}的反转让人直呼过瘾！",
           "终于到了高潮部分，{topic}的精彩程度超出想象！"],
    emotion="excitement", tone_tags={"爽点"})]
SHORT_DRAMA_PROOF = [SegmentTemplate(name="短剧-人物关系", purpose="social_proof",
    texts=["剧中的人物关系也处理得非常好，{topic}的演技让人印象深刻。",
           "我身边的朋友都在追这部短剧，{topic}确实制作精良。"],
    emotion="trust", tone_tags={"人物"})]
SHORT_DRAMA_CTA = [SegmentTemplate(name="短剧-推荐总结", purpose="cta",
    texts=["赶紧点赞收藏！想看更多{topic}短剧解说，关注我不迷路！",
           "评论区告诉我你最喜欢{topic}的哪个角色！关注我每天解说！"],
    emotion="enthusiasm", tone_tags={"推荐"})]

HOOK_TEMPLATES: dict[str, list[SegmentTemplate]] = {
    "情绪型": [SegmentTemplate(name="情绪型-共鸣式", purpose="hook",
        texts=["太好了，{topic}终于有人拍明白了！", "看到这条视频，我直接破防了！{topic}真的太真实了！",
               "姐妹们！{topic}这件事情我必须说清楚！"],
        emotion="curiosity", tone_tags={"共鸣", "真实"})],
    "数字型": [SegmentTemplate(name="数字型-冲击式", purpose="hook",
        texts=["{number}%的人都在用错{topic}！你中招了吗？",
               "{number}个{topic}方法，第{num}个直接封神！",
               "告诉你一个秘密：{topic}只需要{number}步！"],
        emotion="curiosity", tone_tags={"冲击", "数字"})],
    "反差型": [SegmentTemplate(name="反差型-反转式", purpose="hook",
        texts=["你以为{topic}很{adj_good}？其实{adj_bad}到离谱！",
               "千万别再{topic}了！我踩过的坑你一定要避开！"],
        emotion="surprise", tone_tags={"反转", "警示"})],
    "悬念型": [SegmentTemplate(name="悬念型-揭秘式", purpose="hook",
        texts=["你知道吗？{topic}的秘密我终于发现了！",
               "揭秘{topic}背后的真相，看完你就懂了！"],
        emotion="curiosity", tone_tags={"悬念", "揭秘"})],
    "利益型": [SegmentTemplate(name="利益型-价值式", purpose="hook",
        texts=["学会{topic}，让你的{metric}直接翻倍！",
               "这个{topic}方法，帮我省下了{amount}！"],
        emotion="excitement", tone_tags={"利益", "实用"})],
    "痛点型": [SegmentTemplate(name="痛点型-共鸣式", purpose="hook",
        texts=["你是不是也有{topic}的困扰？我真的忍很久了！",
               "每次{topic}都{problem}？你不是一个人！"],
        emotion="anxiety", tone_tags={"痛点", "共鸣"})],
}

PAIN_POINT_TEMPLATES = [SegmentTemplate(name="痛点-焦虑共鸣", purpose="pain_point",
    texts=["每次{topic}的时候，你是不是也{emotion_word}？",
           "最让人崩溃的是{topic}的时候{problem}！",
           "说实话，{topic}这个问题真的困扰我很久了。"],
    emotion="anxiety", tone_tags={"共鸣", "真实"})]

SOLUTION_TEMPLATES = [SegmentTemplate(name="方案-方法论", purpose="solution",
    texts=["其实解决{topic}的方法很简单，只需要{tool_or_method}！",
           "我用了{tool_or_method}之后，{topic}的效率直接翻倍！",
           "秘诀就是：{secret}。很多人不知道！"],
    emotion="confidence", tone_tags={"方法", "实用"})]

SOCIAL_PROOF_TEMPLATES = [SegmentTemplate(name="证明-体验背书", purpose="social_proof",
    texts=["我已经用这个方法{time}了，效果真的肉眼可见！",
           "你看，这是{evidence}，是不是和之前完全不一样了？"],
    emotion="trust", tone_tags={"背书", "可信"})]

CTA_TEMPLATES = [SegmentTemplate(name="CTA-互动引导", purpose="cta",
    texts=["赶紧点赞收藏，下次用得到！评论区告诉我你的{topic}体验！",
           "关注我，每天分享一个{topic}干货，错过就找不到了！"],
    emotion="enthusiasm", tone_tags={"互动", "转化"})]

FAST_PACED_MODIFIERS = ["注意！", "记住！", "关键是！", "重点来了！", "真的！", "绝了！"]
EXCITEMENT_MODIFIERS = ["震惊！", "反转来了！", "太夸张了吧！", "离谱！", "直接封神！"]
ROAST_MODIFIERS = ["救命！", "我真的无语了！", "谁懂啊！", "破防了！"]

# ── 情绪映射: segment_type → default emotion ──
SEGMENT_TYPE_EMOTION_MAP = {
    "hook": "curiosity", "pain_point": "anxiety",
    "solution": "confidence", "social_proof": "trust", "cta": "enthusiasm",
}


# ═══════════════════════════════════════════════════════════════════════════
# TextRewriter
# ═══════════════════════════════════════════════════════════════════════════

class TextRewriter:
    """纯规则文案重写引擎 (V2 兼容).

    Usage:
        rewriter = TextRewriter()
        output = rewriter.rewrite(viral_report, original_text="...")
    """

    def __init__(self) -> None:
        self._rules: list[RewriteRule] = self._build_default_rules()
        self._templates: dict[str, list[SegmentTemplate]] = {
            "hook": [], "pain_point": list(PAIN_POINT_TEMPLATES),
            "solution": list(SOLUTION_TEMPLATES),
            "social_proof": list(SOCIAL_PROOF_TEMPLATES),
            "cta": list(CTA_TEMPLATES),
        }
        for hook_tmpls in HOOK_TEMPLATES.values():
            self._templates["hook"].extend(hook_tmpls)
        self._llm: Optional[LLMAdapter] = None
        self._nick: str = "科技数码"
        self._rng = random.Random()
        logger.info(f"TextRewriter V2: {len(self._rules)} 规则, "
                    f"{sum(len(v) for v in self._templates.values())} 段模板")

    # ── Main API ─────────────────────────────────────────────────

    def rewrite(
        self,
        viral_report: ViralReport,
        original_text: str = "",
        llm_client: Optional[Any] = None,
    ) -> RewriteOutput:
        """从 ViralReport 生成 RewriteOutput.

        Args:
            viral_report: 爆款基因报告 (from StructureParser).
            original_text: 原视频文案 (降级方案参考).
            llm_client: LLM 客户端 (可选，规则引擎不依赖).

        Returns:
            RewriteOutput: 含 ScriptSegment 列表.
        """
        logger.info("开始规则引擎文案重写 (V2)...")

        # Step 1: 从 ViralReport.highlights 提取特征
        features = self._analyze_viral_report(viral_report, original_text)

        # Step 2: 应用规则
        ctx = RewriteContext()
        self._apply_rules(ctx, features)

        # Step 3: 生成 ScriptSegment 列表
        segments = self._generate_segments(ctx, features)

        # Step 4: 组装 RewriteOutput
        result = self._assemble_result(segments, ctx, features)

        logger.info(f"文案重写完成: title='{result.title}', "
                    f"{len(result.segments)} 段, {result.total_chars} 字, method={result.rewrite_method}")
        return result

    def rewrite_with_llm(
        self,
        viral_report: ViralReport,
        original_text: str = "",
        llm_client=None,
    ) -> RewriteOutput:
        """Phase 1.4: LLM-powered rewrite."""
        logger.info("LLM rewrite requested...")
        if llm_client is None:
            logger.warning("No LLM client, fallback to rule_engine")
            return self.rewrite(viral_report, original_text)
        try:
            from .llm_client import generate
            prompt = self._build_llm_prompt(viral_report, original_text)
            llm_output = generate(prompt, system_prompt="You are a professional short video scriptwriter. Output JSON only.")
            return self._parse_llm_output(llm_output, viral_report)
        except Exception as e:
            logger.warning(f"LLM failed, fallback to rule_engine: {e}")
            result = self.rewrite(viral_report, original_text)
            result.rewrite_method = "rule_engine (llm_fallback)"
            return result

    def rewrite_original(
        self,
        viral_report: ViralReport,
        original_text: str = "",
    ) -> RewriteOutput:
        """Phase 1.4: use original transcript text as-is, segment by timing."""
        logger.info("Original transcript mode...")
        if not original_text:
            logger.warning("No original_text, fallback to rule_engine")
            return self.rewrite(viral_report, original_text)
        # Split original text into ~5 segments evenly
        words = list(original_text)
        seg_size = max(1, len(words) // 5)
        segments = []
        for i in range(5):
            start = i * seg_size
            end = start + seg_size if i < 4 else len(words)
            chunk = "".join(words[start:end]).strip()
            if not chunk:
                chunk = original_text[start:min(start+20, len(original_text))].strip()
            dur = 3.0 if i == 0 else (6.0 if i in (1,3) else 12.0 if i == 2 else 3.0)
            ptype = ["hook","pain_point","solution","social_proof","cta"][i]
            segments.append(ScriptSegment(text=chunk[:40], duration_sec=dur, segment_type=ptype, keywords=[]))
        full = original_text
        return RewriteOutput(full_text=full, title=full[:20], hook=segments[0].text[:40] if segments else "",
                             segments=segments, total_chars=len(full), rewrite_method="original")

    def _build_llm_prompt(self, viral_report, original_text: str) -> str:
        nick = getattr(self, '_nick', '科技数码')
        highlights = [f"- {h.type}: {h.evidence}" for h in viral_report.highlights[:8]]

        # Phase 2.2: travel/scenery style prompt
        if nick == "文旅号":
            return f"""You are a travel video scriptwriter. Write an immersive travel scenery script.
Original reference: {original_text[:200]}
Viral highlights:
{chr(10).join(highlights)}

OUTPUT ONLY VALID JSON. The JSON must have exactly this structure:
{{
  "title": "max 20 Chinese chars, poetic travel title",
  "hook": "max 40 chars opening hook",
  "segments": [
    {{
      "narration": "10-18 Chinese chars. Poetic, immersive, suitable for scenery. No plot/drama.",
      "beat_type": "hook|scene|experience|emotion|cta",
      "visual_query": "visual scene description: mountain/lake/street/food/sunset etc",
      "required_tags": ["nature","city","landmark","food","broll"],
      "forbidden_tags": ["short_drama","fitness","test","hard_subtitle","wrong_domain","low_quality"],
      "duration_sec": 4.0
    }}
  ]
}}
RULES:
- 5 segments: hook(3s) -> scene(5s) -> experience(7s) -> emotion(5s) -> cta(4s), total ~24s.
- Style: immersive travel, XiaoHongShu/Douyin travel, poetic and visual.
- NO: plot, drama, female lead, twist, conflict, short drama terms. These words are FORBIDDEN.
- Narration must be peaceful, scenic, emotional, NOT dramatic.
- visual_query describes real scenery: mountain, lake, ancient town, street, food, sunset, clouds.
- required_tags from: nature,city,landmark,food,broll.
- forbidden_tags always: short_drama,fitness,test,hard_subtitle,wrong_domain,low_quality.
- title Chinese only, max 20 chars."""

        # Default: short drama / commentary style prompt
        return f"""You are a short video scriptwriter. Write a commentary script for topic "{nick}".
Original reference: {original_text[:200]}
Viral highlights:
{chr(10).join(highlights)}

OUTPUT ONLY VALID JSON. No markdown, no explanation text outside JSON. The JSON must have exactly this structure:
{{
  "title": "max 20 Chinese chars, no English",
  "hook": "max 40 chars opening hook",
  "segments": [
    {{
      "narration": "one complete narration sentence for voiceover",
      "beat_type": "hook|setup|conflict|turning_point|climax|cta",
      "visual_query": "visual description for finding matching footage",
      "required_tags": ["dialogue","conflict","reaction","stage","broll"],
      "forbidden_tags": ["fitness","scenery","test","wrong_domain"],
      "duration_sec": 3.0
    }}
  ]
}}
Rules:
- 5 segments total.
- beat_type sequence: hook -> setup -> conflict -> climax -> cta.
- duration_sec: hook=3, setup=5, conflict=8, climax=5, cta=3 (total ~24s).
- visual_query describes what should appear on screen.
- required_tags pick from: dialogue,conflict,reaction,stage,broll.
- forbidden_tags always include: fitness,scenery,test,wrong_domain.
- title must be Chinese, max 20 characters. No English ever."""

    def _parse_llm_output(self, llm_output: str, viral_report) -> RewriteOutput:
        import json, re
        data = None
        # Try direct JSON parse
        try:
            data = json.loads(llm_output)
        except json.JSONDecodeError:
            # Try to extract JSON from markdown code blocks
            m = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', llm_output, re.DOTALL)
            if not m:
                m = re.search(r'\{.*"segments".*\}', llm_output, re.DOTALL)
            if m:
                try:
                    data = json.loads(m.group(1) if m.lastindex else m.group())
                except json.JSONDecodeError:
                    pass
        # Validate parse result
        if not data or not isinstance(data, dict) or "segments" not in data:
            logger.warning("LLM output is not valid JSON with segments — falling back to rule_engine")
            result = self.rewrite(viral_report, original_text="")
            result.rewrite_method = "rule_engine (llm_parse_failed)"
            return result
        # Phase 2.1.1: normalize Chinese text
        from src.utils.text_normalize import normalize_zh
        # Reject if title contains English
        title = normalize_zh(str(data.get("title", "")))[:20]
        if any(c.isascii() and c.isalpha() for c in title):
            logger.warning(f"LLM title contains English '{title}' — falling back to rule_engine")
            result = self.rewrite(viral_report, original_text="")
            result.rewrite_method = "rule_engine (llm_english_title)"
            return result

        segs = []
        for i, s in enumerate(data.get("segments", [])[:5]):
            narration = normalize_zh(str(s.get("narration", s.get("text", ""))), max_len=80)
            beat_type = normalize_zh(str(s.get("beat_type", s.get("segment_type", "setup"))))
            visual_query = normalize_zh(str(s.get("visual_query", s.get("text", narration))), max_len=60)
            required_tags = list(s.get("required_tags", s.get("keywords", ["broll"])))
            forbidden_tags = list(s.get("forbidden_tags", ["fitness", "scenery", "test", "wrong_domain"]))
            dur = float(s.get("duration_sec", 3.0))
            segs.append(ScriptSegment(
                text=narration[:40],  # short form for display
                duration_sec=dur,
                segment_type=beat_type,
                keywords=required_tags,
                narration_text=narration,
                beat_type=beat_type,
                visual_query=visual_query,
                required_tags=required_tags,
                forbidden_tags=forbidden_tags,
                allow_hard_subtitle=False,
            ))
        full_text = "\n".join(s.text for s in segs)
        return RewriteOutput(
            full_text=full_text,
            title=str(data.get("title", ""))[:20],
            hook=str(data.get("hook", ""))[:40],
            segments=segs,
            total_chars=sum(len(s.text) for s in segs),
            rewrite_method="llm",
        )

    def set_llm_adapter(self, adapter: LLMAdapter) -> None:
        self._llm = adapter
        logger.info(f"LLM 适配器已设置: {type(adapter).__name__}")

    # ═══════════════════════════════════════════════════════════════
    # Feature Extraction from ViralReport
    # ═══════════════════════════════════════════════════════════════

    def _analyze_viral_report(
        self, viral: ViralReport, original_text: str
    ) -> dict[str, Any]:
        """从 ViralReport 提取改写特征.

        Args:
            viral: 爆款基因报告.
            original_text: 原文案.

        Returns:
            特征 dict: hook_type, dominant_emotion, speech_density, ...
        """
        features: dict[str, Any] = {
            "original_text": original_text,
            "original_char_count": len(original_text),
            "original_snippet": original_text[:100],
            "hook_type": "",
            "hook_score": 0.0,
            "dominant_emotion": "neutral",
            "speech_density": "normal",
            "chars_per_second": DEFAULT_SPEECH_RATE,
            "avg_shot_duration": 3.0,
            "shot_count": 0,
            "keywords": [],
            "duration_sec": 30.0,
            "video_name": "",
            "viral_score": viral.overall_viral_score,
        }

        # 从 highlights 提取: hook_type, emotion, keywords
        for h in viral.highlights:
            if h.type == "hook_type":
                # Parse evidence: "分类=数字型 | 评分=0.85 (强)"
                features["hook_type"] = self._extract_hook_type_from_evidence(h.evidence)
                features["hook_score"] = h.score
            elif h.type == "emotion_type":
                # Parse evidence: "主导情绪=curiosity | 平均强度=0.62"
                em = self._extract_emotion_from_evidence(h.evidence)
                if em:
                    features["dominant_emotion"] = em
            elif h.type == "speech_rate":
                # Parse: "语速=6.5字/秒 (快语速)"
                rate = self._extract_speech_rate_from_evidence(h.evidence)
                if rate > 0:
                    features["chars_per_second"] = rate
                    features["speech_density"] = "very_high" if rate >= 6.0 else "high" if rate >= 5.0 else "normal"
            elif h.type == "shot_rhythm":
                # Parse: "平均镜头时长=1.8s"
                dur = self._extract_shot_dur_from_evidence(h.evidence)
                if dur > 0:
                    features["avg_shot_duration"] = dur
            elif h.type == "keywords":
                # Parse: "高频关键词: AI工具 | 工作效率 | ..."
                kws = self._extract_keywords_from_evidence(h.evidence)
                if kws:
                    features["keywords"] = kws

        logger.debug(f"特征提取: hook='{features['hook_type']}', "
                    f"emotion='{features['dominant_emotion']}', "
                    f"keywords={features['keywords'][:3]}")

        return features

    # ── Evidence parsers (extract structured data from highlight text) ──

    @staticmethod
    def _extract_hook_type_from_evidence(ev: str) -> str:
        m = re.search(r"分类=(\S+)", ev)
        return m.group(1) if m else ""

    @staticmethod
    def _extract_emotion_from_evidence(ev: str) -> str:
        m = re.search(r"主导情绪=(\S+)", ev)
        return m.group(1) if m else ""

    @staticmethod
    def _extract_speech_rate_from_evidence(ev: str) -> float:
        m = re.search(r"语速=([\d.]+)", ev)
        return float(m.group(1)) if m else 0.0

    @staticmethod
    def _extract_shot_dur_from_evidence(ev: str) -> float:
        m = re.search(r"平均镜头时长=([\d.]+)", ev)
        return float(m.group(1)) if m else 0.0

    @staticmethod
    def _extract_keywords_from_evidence(ev: str) -> list[str]:
        m = re.search(r"高频关键词:\s*(.+)", ev)
        if m:
            return [kw.strip() for kw in m.group(1).split("|")]
        return []

    # ═══════════════════════════════════════════════════════════════
    # Rule Engine
    # ═══════════════════════════════════════════════════════════════

    def _build_default_rules(self) -> list[RewriteRule]:
        rules = [
            RewriteRule(name="emotional_hook", priority=100,
                condition=lambda f: f.get("hook_type") == "情绪型",
                apply=self._apply_emotional_hook),
            RewriteRule(name="fast_paced_speech", priority=90,
                condition=lambda f: f.get("speech_density") in ("very_high", "high", "高"),
                apply=self._apply_fast_paced),
            RewriteRule(name="excitement_emotion", priority=80,
                condition=lambda f: f.get("dominant_emotion") == "excitement",
                apply=self._apply_excitement_mode),
            RewriteRule(name="numeric_hook", priority=70,
                condition=lambda f: f.get("hook_type") == "数字型",
                apply=lambda ctx, f: setattr(ctx, "hook_template", "numeric")),
            RewriteRule(name="contrast_hook", priority=70,
                condition=lambda f: f.get("hook_type") == "反差型",
                apply=lambda ctx, f: setattr(ctx, "hook_template", "contrast")),
            RewriteRule(name="fast_editing", priority=60,
                condition=lambda f: f.get("avg_shot_duration", 99) <= 1.5,
                apply=self._apply_fast_paced),
            RewriteRule(name="anxiety_emotion", priority=50,
                condition=lambda f: f.get("dominant_emotion") == "anxiety",
                apply=lambda ctx, f: ctx.tone_modifiers.append("真的忍不了了！")),
        ]
        rules.sort(key=lambda r: r.priority, reverse=True)
        return rules

    def _apply_rules(self, ctx: RewriteContext, features: dict[str, Any]) -> None:
        ctx.hook_type = features.get("hook_type", "")
        ctx.speech_density = features.get("speech_density", "normal")
        ctx.dominant_emotion = features.get("dominant_emotion", "neutral")
        applied = []
        for rule in self._rules:
            if not rule.enabled:
                continue
            try:
                if rule.condition(features):
                    rule.apply(ctx, features)
                    applied.append(rule.name)
            except Exception as exc:
                logger.warning(f"规则 [{rule.name}] 执行失败: {exc}")
        logger.info(f"规则引擎: {len(applied)}/{len(self._rules)} 条触发 — {applied}")

    def _apply_emotional_hook(self, ctx: RewriteContext, _f: dict) -> None:
        ctx.is_emotional_hook = True
        ctx.style_tags.update({"共鸣", "真实", "情绪"})
        ctx.hook_template = "emotional"

    def _apply_fast_paced(self, ctx: RewriteContext, _f: dict) -> None:
        ctx.is_fast_paced = True
        ctx.pace = "fast"
        ctx.style_tags.add("快节奏")
        ctx.tone_modifiers.extend(
            self._rng.sample(FAST_PACED_MODIFIERS, min(len(FAST_PACED_MODIFIERS), 4)))

    def _apply_excitement_mode(self, ctx: RewriteContext, _f: dict) -> None:
        ctx.is_excitement_mode = True
        ctx.style_tags.update({"兴奋", "夸张"})
        ctx.tone_modifiers.extend(
            self._rng.sample(EXCITEMENT_MODIFIERS, min(3, len(EXCITEMENT_MODIFIERS))))
        ctx.tone_modifiers.extend(
            self._rng.sample(ROAST_MODIFIERS, min(2, len(ROAST_MODIFIERS))))

    # ═══════════════════════════════════════════════════════════════
    # Segment Generation
    # ═══════════════════════════════════════════════════════════════

    def _generate_segments(
        self, ctx: RewriteContext, features: dict[str, Any]
    ) -> list[ScriptSegment]:
        """生成 5 段 ScriptSegment (hook → pain → solution → proof → cta)."""
        durations = FAST_PACED_DURATIONS if ctx.is_fast_paced else DEFAULT_SEGMENT_DURATIONS
        speech_rate = max(features.get("chars_per_second", DEFAULT_SPEECH_RATE), DEFAULT_SPEECH_RATE)
        if ctx.is_fast_paced:
            speech_rate = max(speech_rate, FAST_SPEECH_RATE)

        purposes = ["hook", "pain_point", "solution", "social_proof", "cta"]
        if ctx.is_excitement_mode:
            emotion_map = {"hook": "excitement", "pain_point": "anxiety",
                           "solution": "excitement", "social_proof": "trust", "cta": "enthusiasm"}
        else:
            emotion_map = dict(SEGMENT_TYPE_EMOTION_MAP)

        segments: list[ScriptSegment] = []
        current_time: float = 0.0

        for i, purpose in enumerate(purposes):
            dur = durations.get(purpose, 3.0)
            max_chars = int(dur * speech_rate)
            text = self._generate_segment_text(purpose, ctx, features, max_chars)
            text = self._apply_tone_modifiers(text, ctx, purpose)

            segments.append(ScriptSegment(
                text=text,
                duration_sec=dur,
                segment_type=purpose,
                keywords=features.get("keywords", [])[:3],
            ))
            current_time += dur

        logger.info(f"分段生成: {len(segments)} 段, 总时长 {current_time:.0f}s")
        return segments

    def _fill_and_pick(self, templates, features, max_chars):
        """Pick a template, fill vars, and truncate."""
        if not templates: return ""
        t = self._rng.choice(templates)
        if not t.texts: return ""
        raw = self._rng.choice(t.texts)
        text = self._fill_template_vars(raw, features)
        if len(text) > max_chars:
            text = text[:max_chars - 1] + "！"
        return text

    def _generate_segment_text(
        self, purpose: str, ctx: RewriteContext,
        features: dict[str, Any], max_chars: int,
    ) -> str:
        # Phase 1.4: use short drama templates if nick matches
        is_short_drama = any(kw in self._nick for kw in ["短剧", "解说", "影视", "drama", "short"])
        if is_short_drama:
            if purpose == "hook" and ctx.hook_type:
                templates = SHORT_DRAMA_TEMPLATES.get(ctx.hook_type, SHORT_DRAMA_TEMPLATES.get("情绪型", []))
            elif purpose == "pain_point": templates = SHORT_DRAMA_PAIN
            elif purpose == "solution": templates = SHORT_DRAMA_SOLUTION
            elif purpose == "social_proof": templates = SHORT_DRAMA_PROOF
            elif purpose == "cta": templates = SHORT_DRAMA_CTA
            else: templates = []
            if templates: return self._fill_and_pick(templates, features, max_chars)
        templates = self._templates.get(purpose, [])
        if purpose == "hook" and ctx.hook_type:
            type_templates = HOOK_TEMPLATES.get(ctx.hook_type, [])
            templates = type_templates + [t for t in templates if t not in type_templates]

        if not templates:
            return f"[{purpose}内容待生成]"

        weighted = self._weight_templates(templates, ctx.style_tags)
        template = self._weighted_choice(weighted)
        if template is None or not template.texts:
            return ""

        raw_text = self._rng.choice(template.texts)
        text = self._fill_template_vars(raw_text, features)
        if len(text) > max_chars:
            text = text[:max_chars - 1] + "！"
        return text

    def _fill_template_vars(self, template: str, features: dict[str, Any]) -> str:
        keywords = features.get("keywords", [])
        topic = keywords[0] if keywords else "这个技巧"
        vars_map = {
            "topic": topic,
            "number": self._rng.choice(["3", "5", "10", "90", "99", "80"]),
            "num": self._rng.choice(["1", "2", "3", "5"]),
            "unit": self._rng.choice(["天", "个月", "年"]),
            "time": self._rng.choice(["一周", "一个月", "三个月"]),
            "emotion_word": self._rng.choice(["崩溃", "头大", "无语", "焦虑"]),
            "problem": self._rng.choice(["一团糟", "毫无头绪", "效率极低"]),
            "adj_good": self._rng.choice(["好用", "厉害", "简单"]),
            "adj_bad": self._rng.choice(["难用", "坑爹", "麻烦"]),
            "tool_or_method": self._rng.choice(["这个AI工具", "这个小技巧", "这个框架"]),
            "metric": self._rng.choice(["效率", "产出", "质量"]),
            "amount": self._rng.choice(["1000块", "一半时间"]),
            "secret": self._rng.choice(["把复杂的事情拆成小步骤", "用工具代替手工"]),
            "evidence": self._rng.choice(["前后对比图", "数据截图", "实际效果"]),
        }
        result = template
        for key, value in vars_map.items():
            result = result.replace("{" + key + "}", value)
        return result

    def _apply_tone_modifiers(
        self, text: str, ctx: RewriteContext, purpose: str
    ) -> str:
        modifiers = list(ctx.tone_modifiers)
        if not modifiers:
            return text
        if purpose in ("hook", "pain_point"):
            return f"{self._rng.choice(modifiers)}{text}"
        if purpose == "cta":
            return f"{text}{self._rng.choice(modifiers)}"
        if ctx.is_excitement_mode and purpose in ("solution", "social_proof"):
            return f"{self._rng.choice(modifiers)}{text}"
        return text

    # ═══════════════════════════════════════════════════════════════
    # Assembly → RewriteOutput
    # ═══════════════════════════════════════════════════════════════

    def _assemble_result(
        self, segments: list[ScriptSegment],
        ctx: RewriteContext, features: dict[str, Any],
    ) -> RewriteOutput:
        full_text = "\n".join(seg.text for seg in segments)
        title = self._generate_title(segments)
        hook = segments[0].text[:MAX_HOOK_CHARS] if segments else ""

        style_tags = sorted(ctx.style_tags)
        style_str = "、".join(style_tags) if style_tags else "口语化"

        return RewriteOutput(
            full_text=full_text,
            title=title,
            hook=hook,
            segments=segments,
            total_chars=sum(len(s.text) for s in segments),
            rewrite_method="rule_engine",
            original_structure_profile={},
            speech_rate_chars_per_sec=features.get("chars_per_second", DEFAULT_SPEECH_RATE),
        )

    def _generate_title(self, segments: list[ScriptSegment]) -> str:
        if not segments:
            return "精彩内容"
        clean = re.sub(r"[！？。，、；：!?,]", "", segments[0].text)
        clean = re.sub(r"\{[^}]*\}", "", clean)
        return clean[:MAX_TITLE_CHARS] if len(clean) > MAX_TITLE_CHARS else clean.strip() or "精彩内容"

    # ═══════════════════════════════════════════════════════════════
    # Helpers
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def _weight_templates(
        templates: list[SegmentTemplate], style_tags: set[str]
    ) -> list[tuple[SegmentTemplate, int]]:
        return [(t, max(1, len(t.tone_tags & style_tags) + 1)) for t in templates]

    @staticmethod
    def _weighted_choice(
        weighted: list[tuple[SegmentTemplate, int]]
    ) -> Optional[SegmentTemplate]:
        if not weighted:
            return None
        total = sum(w for _, w in weighted)
        r = random.random() * total
        cum = 0.0
        for t, w in weighted:
            cum += w
            if r <= cum:
                return t
        return weighted[-1][0]

    def register_rule(self, rule: RewriteRule) -> None:
        self._rules.append(rule)
        self._rules.sort(key=lambda r: r.priority, reverse=True)

    def register_template(self, template: SegmentTemplate) -> None:
        self._templates.setdefault(template.purpose, []).append(template)


# ═══════════════════════════════════════════════════════════════════════════
# Convenience
# ═══════════════════════════════════════════════════════════════════════════

def rewrite_viral_report(
    viral_report: ViralReport,
    original_text: str = "",
    llm_client: Optional[Any] = None,
) -> RewriteOutput:
    """便捷函数: ViralReport → RewriteOutput."""
    return TextRewriter().rewrite(viral_report, original_text, llm_client)
