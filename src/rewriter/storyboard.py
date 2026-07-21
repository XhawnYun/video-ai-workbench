"""
分镜表构建器 — V2 兼容 (ScriptSegment → ShotSpec → Storyboard).

输入: list[ScriptSegment]
输出: Storyboard (含 list[ShotSpec])

核心规则:
    时长: ≤2s→close_up / 3-5s→medium / >5s→wide或product_show
    情绪: excitement→shake, curiosity→zoom_in, anxiety→handheld
    剧情: solution+excitement→push_in (高潮), hook+反转→whip_pan

Usage:
    builder = StoryboardBuilder()
    storyboard = builder.build(segments)
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, Protocol

from loguru import logger

from .data_models import ScriptSegment, ShotSpec, Storyboard


# ═══════════════════════════════════════════════════════════════════════════
# LLM Advisor Protocol (future)
# ═══════════════════════════════════════════════════════════════════════════

class LLMShotAdvisor(Protocol):
    def advise(self, text: str, emotion: str, purpose: str, duration: float) -> dict[str, str]: ...


# ═══════════════════════════════════════════════════════════════════════════
# ShotRule & ShotDirective
# ═══════════════════════════════════════════════════════════════════════════

@dataclass
class ShotRule:
    name: str
    priority: int
    category: str
    condition: Callable[[ScriptSegment], bool]
    apply: Callable[["ShotDirective", ScriptSegment], None]
    enabled: bool = True


@dataclass
class ShotDirective:
    shot_type: str = "medium"
    camera_motion: str = "static"
    reason: str = ""
    subtitle: str = ""
    asset_tags: list[str] = field(default_factory=list)


# ── Module-level emotion map ──
SEGMENT_TYPE_EMOTION_MAP: dict[str, str] = {
    "hook": "curiosity", "pain_point": "anxiety",
    "solution": "confidence", "social_proof": "trust", "cta": "enthusiasm",
}

# ── Keyword tables for asset_query ──
SHOT_TYPE_ASSET_TAGS: dict[str, str] = {
    "close_up": "人物特写", "medium": "中景", "wide": "全景",
    "product_show": "产品展示", "text_overlay": "文字背景",
}
CAMERA_ASSET_TAGS: dict[str, str] = {
    "static": "固定", "zoom_in": "推近", "zoom_out": "拉远",
    "push_in": "推进", "pan_right": "右摇", "whip_pan": "快速摇镜",
    "tracking": "跟拍", "handheld": "手持", "shake": "抖动",
}
EMOTION_ASSET_TAGS: dict[str, str] = {
    "curiosity": "好奇 悬念", "surprise": "震惊 反转", "anxiety": "焦虑 紧张",
    "excitement": "兴奋 高能", "confidence": "自信 专业",
    "trust": "信任 温暖", "enthusiasm": "热情 号召", "neutral": "中性 常规",
}
TEXT_TRIGGER_TAGS: dict[str, str] = {
    "数据": "数据图表", "%": "数据可视化", "对比": "前后对比",
    "方法": "教程步骤", "展示": "产品展示", "关注": "关注按钮",
    "点赞": "点赞动画", "收藏": "收藏图标",
}


# ═══════════════════════════════════════════════════════════════════════════
# StoryboardBuilder
# ═══════════════════════════════════════════════════════════════════════════

class StoryboardBuilder:
    """将 ScriptSegment 列表映射为 Storyboard (V2).

    Usage:
        builder = StoryboardBuilder()
        storyboard = builder.build(segments)
    """

    def __init__(
        self,
        default_shot_duration: float = 3.0,
        transition_mode: str = "inherit",
        emotion_map: dict[str, str] | None = None,
    ) -> None:
        self.default_shot_duration = default_shot_duration
        self.transition_mode = transition_mode
        self._emotion_map = emotion_map or SEGMENT_TYPE_EMOTION_MAP
        self._rules: list[ShotRule] = self._build_default_rules()
        self._llm_advisor: Optional[LLMShotAdvisor] = None
        logger.info(f"StoryboardBuilder V2: {len(self._rules)} 规则")

    # ── Main API ─────────────────────────────────────────────────

    def build(self, segments: list[ScriptSegment]) -> Storyboard:
        """主入口: ScriptSegment → Storyboard.

        Args:
            segments: ScriptSegment 列表.

        Returns:
            Storyboard 对象 (含 ShotSpec 列表).
        """
        if not segments:
            logger.warning("segments 为空，返回空分镜表")
            return Storyboard(title="未命名", shots=[], global_style="default")

        logger.info(f"开始构建分镜表: {len(segments)} 段 → 分镜")
        scenes: list[ShotSpec] = [
            self._build_scene(seg, i + 1) for i, seg in enumerate(segments)
        ]

        shot_types = Counter(s.shot_type for s in scenes)
        cam_types = Counter(s.camera_motion for s in scenes)

        # Phase 1.3: auto-assign transitions, motion, SFX
        self._assign_transitions(scenes)
        self._assign_motion(scenes)

        logger.info(f"分镜表完成: {len(scenes)} 镜 | 景别={dict(shot_types)} | 运镜={dict(cam_types)}")

        title = segments[0].text[:20] if segments else "未命名"
        total_dur = sum(s.duration_sec for s in scenes)

        return Storyboard(
            title=title,
            shot_count=len(scenes),
            duration_total_sec=total_dur,
            shots=scenes,
            global_style="v2_rule_engine",
        )

    # ── Single Shot ──────────────────────────────────────────────

    def _build_scene(self, segment: ScriptSegment, shot_id: int) -> ShotSpec:
        directive = self._default_directive(segment)
        applied: list[str] = []

        for rule in self._rules:
            if not rule.enabled:
                continue
            try:
                if rule.condition(segment):
                    rule.apply(directive, segment)
                    applied.append(rule.name)
            except Exception as exc:
                logger.warning(f"规则 [{rule.name}] 失败: {exc}")

        if applied:
            logger.debug(f"  #{shot_id}: {len(applied)} 规则 — {', '.join(applied[:4])}")

        subtitle = self._build_subtitle(segment.text)
        asset_query = self._build_asset_query(directive, segment)

        return ShotSpec(
            shot_id=shot_id,
            duration_sec=round(segment.duration_sec, 1),
            shot_type=directive.shot_type,
            camera_motion=directive.camera_motion,
            scene_description=subtitle,
            keywords_for_asset_search=asset_query.split() if asset_query else [],
            emotion_target=self._emotion_map.get(segment.segment_type, "neutral"),
            asset_path="", asset_fallback="", color_temp="neutral", composition="center",
            # Phase 2.1: content-aware commentary fields
            beat_type=getattr(segment, 'beat_type', segment.segment_type),
            narration_text=getattr(segment, 'narration_text', segment.text),
            visual_query=getattr(segment, 'visual_query', asset_query),
            required_tags=list(getattr(segment, 'required_tags', [])),
            forbidden_tags=list(getattr(segment, 'forbidden_tags', ["fitness","scenery","test","wrong_domain"])),
            allow_hard_subtitle=getattr(segment, 'allow_hard_subtitle', False),
        )

    # ── Default Directive ────────────────────────────────────────

    @staticmethod
    def _default_directive(segment: ScriptSegment) -> ShotDirective:
        defaults = {
            "hook": ("close_up", "zoom_in", "钩子开场"),
            "pain_point": ("medium", "handheld", "痛点共鸣"),
            "solution": ("product_show", "tracking", "方案展示"),
            "social_proof": ("medium", "static", "社交证明"),
            "cta": ("close_up", "zoom_out", "CTA结尾"),
        }
        st, cam, reason = defaults.get(segment.segment_type, ("medium", "static", "默认"))
        return ShotDirective(shot_type=st, camera_motion=cam, reason=reason)

    # ── Subtitle ─────────────────────────────────────────────────

    @staticmethod
    def _build_subtitle(text: str) -> str:
        if not text:
            return ""
        from src.utils.text_normalize import normalize_zh
        text = normalize_zh(text)
        cleaned = re.sub(
            r"^(注意！|记住！|关键是！|重点来了！|真的！|绝了！|天哪！|太强了！|"
            r"震惊！|反转来了！|太夸张了吧！|离谱！|不敢相信！|直接封神！|"
            r"好用到哭！|救命！|我真的无语了！|谁懂啊！|破防了！|真的忍不了了！)",
            "", text,
        ).strip()
        return cleaned[:40]

    # ── Asset Query ──────────────────────────────────────────────

    @staticmethod
    def _build_asset_query(directive: ShotDirective, segment: ScriptSegment) -> str:
        tags: list[str] = []
        tags.append(SHOT_TYPE_ASSET_TAGS.get(directive.shot_type, directive.shot_type))
        tags.append(CAMERA_ASSET_TAGS.get(directive.camera_motion, directive.camera_motion))
        tags.append(EMOTION_ASSET_TAGS.get(
            SEGMENT_TYPE_EMOTION_MAP.get(segment.segment_type, "neutral"), ""))
        for trigger, tag in TEXT_TRIGGER_TAGS.items():
            if trigger in segment.text:
                tags.append(tag)
        tags.extend(directive.asset_tags)
        seen: set[str] = set()
        return " ".join([t for t in tags if t and not (t in seen or seen.add(t))])

    # ── Rules ────────────────────────────────────────────────────

    def _build_default_rules(self) -> list[ShotRule]:
        emap = self._emotion_map
        rules = [
            # Duration rules
            ShotRule("duration_close_up", 200, "duration",
                     lambda seg: 0 < seg.duration_sec <= 2.0,
                     lambda d, s: self._set_shot(d, "close_up", "≤2s特写")),
            ShotRule("duration_medium", 190, "duration",
                     lambda seg: 3.0 <= seg.duration_sec <= 5.0,
                     lambda d, s: self._set_shot(d, "medium", "3-5s中景")),
            ShotRule("duration_wide", 180, "duration",
                     lambda seg: seg.duration_sec > 5.0,
                     lambda d, s: self._set_shot(
                         d, "wide" if s.segment_type != "solution" else "product_show", ">5s")),
            # Emotion → camera
            ShotRule("emotion_shake", 170, "emotion",
                     lambda seg: emap.get(seg.segment_type) == "excitement",
                     lambda d, s: self._set_cam(d, "shake", "excitement→抖动")),
            # Plot
            ShotRule("climax_push_in", 160, "plot",
                     lambda seg: (seg.segment_type == "solution"
                                  and emap.get(seg.segment_type) in ("excitement", "confidence")),
                     lambda d, s: self._set_cam(d, "push_in", "高潮→推进")),
            ShotRule("reversal_whip_pan", 160, "plot",
                     lambda seg: (seg.segment_type == "hook"
                                  and emap.get(seg.segment_type) in ("surprise", "excitement")
                                  and any(w in seg.text for w in (
                                      "反转","反差","没想到","竟然","原来","其实","你以为","千万别"))),
                     lambda d, s: self._set_cam(d, "whip_pan", "反转→摇镜")),
            ShotRule("reversal_pain", 155, "plot",
                     lambda seg: (seg.segment_type == "pain_point"
                                  and any(w in seg.text for w in ("反转","其实","但不是","然而","不过"))),
                     lambda d, s: self._set_cam(d, "whip_pan", "痛点反转→摇镜")),
            # Emotion single rules
            ShotRule("curiosity_zoom_in", 140, "emotion",
                     lambda seg: emap.get(seg.segment_type) == "curiosity",
                     lambda d, s: self._set_cam(d, "zoom_in", "curiosity→推近")),
            ShotRule("anxiety_handheld", 140, "emotion",
                     lambda seg: emap.get(seg.segment_type) == "anxiety",
                     lambda d, s: self._set_cam(d, "handheld", "anxiety→手持")),
            ShotRule("trust_static", 140, "emotion",
                     lambda seg: emap.get(seg.segment_type) == "trust",
                     lambda d, s: self._set_cam(d, "static", "trust→固定")),
            ShotRule("enthusiasm_zoom_out", 140, "emotion",
                     lambda seg: emap.get(seg.segment_type) == "enthusiasm",
                     lambda d, s: self._set_cam(d, "zoom_out", "enthusiasm→拉远")),
            # Purpose rules
            ShotRule("hook_closeup", 130, "purpose",
                     lambda seg: seg.segment_type == "hook",
                     lambda d, s: self._set_shot(d, "close_up", "钩子→特写")),
            ShotRule("pain_medium", 130, "purpose",
                     lambda seg: seg.segment_type == "pain_point",
                     lambda d, s: self._set_shot(d, "medium", "痛点→中景")),
            ShotRule("solution_product", 130, "purpose",
                     lambda seg: seg.segment_type == "solution",
                     lambda d, s: self._set_shot(d, "product_show", "方案→展示")),
            ShotRule("cta_closeup", 130, "purpose",
                     lambda seg: seg.segment_type == "cta",
                     lambda d, s: self._set_shot(d, "close_up", "CTA→特写")),
            # Compound
            ShotRule("long_excitement_tracking", 165, "emotion",
                     lambda seg: (seg.duration_sec > 3.0
                                  and emap.get(seg.segment_type) == "excitement"
                                  and seg.segment_type != "solution"),
                     lambda d, s: self._set_cam(d, "tracking", "长段excitement→跟拍")),
            # Text triggers
            ShotRule("text_contrast_tag", 50, "purpose",
                     lambda seg: "对比" in seg.text,
                     lambda d, s: d.asset_tags.append("前后对比")),
            ShotRule("text_data_tag", 50, "purpose",
                     lambda seg: ("数据" in seg.text or "%" in seg.text
                                  or bool(re.search(r"\d+%", seg.text))),
                     lambda d, s: d.asset_tags.append("数据可视化")),
        ]
        rules.sort(key=lambda r: r.priority, reverse=True)
        return rules

    @staticmethod
    def _set_shot(d: ShotDirective, shot_type: str, reason: str) -> None:
        d.shot_type = shot_type
        d.reason = reason

    @staticmethod
    def _set_cam(d: ShotDirective, cam: str, reason: str) -> None:
        d.camera_motion = cam
        d.reason = reason

    def set_llm_advisor(self, advisor: LLMShotAdvisor) -> None:
        self._llm_advisor = advisor

    def register_rule(self, rule: ShotRule) -> None:
        self._rules.append(rule)
        self._rules.sort(key=lambda r: r.priority, reverse=True)


# ═══════════════════════════════════════════════════════════════════════════
# StoryboardRenderer
# ═══════════════════════════════════════════════════════════════════════════

    def _assign_transitions(self, scenes):
        """Phase 1.3: auto-assign transition_out per shot."""
        import random
        pool = ["cut", "crossfade", "slide_left", "zoom_blur", "flash", "fade_out"]
        for i, s in enumerate(scenes):
            s.transition_in = "none" if i == 0 else pool[(i - 1) % len(pool)]
            if i == len(scenes) - 1:
                s.transition_out = "fade_out"
                s.transition_duration = 0.5
            elif i == 0:
                s.transition_out = "flash"
                s.transition_duration = 0.18
            else:
                s.transition_out = pool[(i + 1) % (len(pool) - 1)]
                s.transition_duration = 0.4

    def _assign_motion(self, scenes):
        """Phase 1.3: auto-assign motion_effect per shot."""
        motions = ["slow_zoom_in", "slow_zoom_out", "slight_pan_left", "slight_pan_right"]
        for i, s in enumerate(scenes):
            s.motion_effect = motions[i % len(motions)]


class StoryboardRenderer:
    """保存 Storyboard 为 JSON + HTML (V2)."""

    def __init__(self, output_dir: str = "outputs/storyboards") -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def save_all(
        self, storyboard: Storyboard, output_name: str = "storyboard"
    ) -> dict[str, str]:
        json_path = self._save_json(storyboard, output_name)
        html_path = self._render_html(storyboard, output_name)
        return {"json": json_path, "html": html_path}

    def _save_json(self, storyboard: Storyboard, name: str) -> str:
        from src.utils.text_normalize import normalize_zh
        p = self.output_dir / f"{name}.json"
        d = {
            "title": storyboard.title,
            "shot_count": storyboard.shot_count,
            "duration_total_sec": storyboard.duration_total_sec,
            "global_style": storyboard.global_style,
            "global_bgm": storyboard.global_bgm,
            "asset_domain": getattr(storyboard, "_asset_domain", ""),
            "storyboard": [
                {
                    "shot_id": s.shot_id, "duration_sec": s.duration_sec,
                    "shot_type": s.shot_type, "camera_motion": s.camera_motion,
                    "scene_description": s.scene_description,
                    "emotion_target": s.emotion_target,
                    "keywords_for_asset_search": s.keywords_for_asset_search,
                    "asset_path": s.asset_path,
                    "asset_fallback": s.asset_fallback,
                    "asset_media_type": s.asset_media_type,
                    "asset_score": s.asset_score,
                    "asset_reason": s.asset_reason,
                    "asset_category": getattr(s, "asset_category", ""),
                    "asset_start_sec": s.asset_start_sec,
                    "asset_end_sec": s.asset_end_sec,
                    "asset_muted": s.asset_muted,
                    "audio": {
                        "bgm": getattr(s, "_bgm", "") or getattr(storyboard, "global_bgm", ""),
                        "bgm_volume": 0.25,
                        "sfx": getattr(s, "_sfx", ""),
                    },
                    "transition_in": s.transition_in,
                    "transition_out": s.transition_out,
                    "transition_duration": s.transition_duration,
                    "motion_effect": s.motion_effect,
                    "subtitle_style": s.subtitle_style,
                    "subtitle_text": normalize_zh(getattr(s, "narration_text", "") or getattr(s, "scene_description", ""))[:14],
                    "display_subtitle": normalize_zh(getattr(s, "narration_text", "") or getattr(s, "scene_description", ""))[:14],
                    "text_highlights": getattr(s, "text_highlights", []),
                    "overlay_text": normalize_zh(getattr(s, "overlay_text", "")),
                    # Phase 2.1: content-aware commentary
                    "beat_type": normalize_zh(getattr(s, "beat_type", "")),
                    "narration_text": normalize_zh(getattr(s, "narration_text", "")),
                    "visual_query": getattr(s, "visual_query", ""),
                    "required_tags": getattr(s, "required_tags", []),
                    "forbidden_tags": getattr(s, "forbidden_tags", []),
                    "allow_hard_subtitle": getattr(s, "allow_hard_subtitle", False),
                    # Phase 2.2: clip-level retrieval
                    "clip_id": getattr(s, "_clip_id", ""),
                    "retrieval_backend": getattr(s, "_retrieval_backend", "CLIP_INDEX"),
                    "visual_tags": getattr(s, "_visual_tags", []),
                }
                for s in storyboard.shots
            ],
        }
        p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info(f"Storyboard JSON 已保存: {p}")
        return str(p)

    def _render_html(self, storyboard: Storyboard, name: str) -> str:
        shots_html = ""
        for s in storyboard.shots:
            shots_html += (
                f'<div class="shot" style="border-left:3px solid #e94560;margin:8px 0;'
                f'padding:8px 12px;background:#1a1a2e;border-radius:6px">'
                f'<strong>#{s.shot_id}</strong> '
                f'<span style="color:#888"> {s.shot_type} | {s.camera_motion} | {s.duration_sec:.1f}s</span>'
                f'<div style="color:#4fc3f7;margin-top:4px">{s.scene_description[:80]}</div>'
                f'</div>'
            )

        html = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>分镜表 — {storyboard.title}</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:'Microsoft YaHei',sans-serif;background:#0f0f23;color:#e0e0e0;padding:20px}}
.container{{max-width:800px;margin:0 auto}}
h1{{color:#e94560;margin-bottom:4px}}
.meta{{color:#888;font-size:13px;margin-bottom:20px}}
</style></head><body><div class="container">
<h1>{storyboard.title}</h1>
<div class="meta">镜头: {storyboard.shot_count} | 时长: {storyboard.duration_total_sec:.1f}s | 风格: {storyboard.global_style}</div>
{shots_html}
</div></body></html>"""

        p = self.output_dir / f"{name}.html"
        p.write_text(html, encoding="utf-8")
        logger.info(f"Storyboard HTML 已保存: {p}")
        return str(p)


# ═══════════════════════════════════════════════════════════════════════════
# Convenience
# ═══════════════════════════════════════════════════════════════════════════

def build_storyboard(segments: list[ScriptSegment]) -> Storyboard:
    """便捷函数: ScriptSegment → Storyboard."""
    return StoryboardBuilder().build(segments)
