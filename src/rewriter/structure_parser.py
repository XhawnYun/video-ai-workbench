"""
爆点提取器 — 从 analyzer 报告 JSON 中提取可复用的"爆款基因"。

读取 analyzer 输出的 report.json，自动提取 8 类爆点：
    1. Hook 类型       — 钩子策略分类与评分
    2. 爆款评分        — 综合病毒传播潜力
    3. 平均镜头时长    — 剪辑节奏特征
    4. 语速            — 口播节奏特征
    5. 情绪类型        — 主导情绪和情绪峰值
    6. 平台适配        — 最佳分发平台
    7. 高频关键词      — 内容语义核心
    8. 核心剧情摘要    — 文案结构概览

输入：analyzer report dict（或 JSON 文件路径）
输出：list[ExplosivePoint]

设计原则：
    - 纯规则驱动，不依赖 LLM
    - 所有阈值提取为模块级常量
    - 字段不存在时安全降级，不抛异常
    - 全部使用 loguru 记录日志

Usage:
    parser = StructureParser()
    points = parser.parse(report_dict)
    # 或从文件加载
    points = parser.parse_file("outputs/reports/vid001_report.json")
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from loguru import logger

from .models import ExplosivePoint
from .model_adapter import explosive_list_to_viral_report
from .data_models import ViralReport


# ═══════════════════════════════════════════════════════════════════════════
# 阈值常量 — 所有可调参数集中在此
# ═══════════════════════════════════════════════════════════════════════════

# ── 爆款评分阈值 ──
VIRAL_SCORE_VERY_HIGH: float = 85.0
"""爆款评分 ≥ 此值 → 标记为 '爆款级'"""

VIRAL_SCORE_HIGH: float = 70.0
"""爆款评分 ≥ 此值 → 标记为 '优质级'"""

VIRAL_SCORE_MODERATE: float = 50.0
"""爆款评分 ≥ 此值 → 标记为 '及格级'，低于此值 → '普通级'"""

# ── 镜头时长阈值（秒）──
SHOT_DURATION_FAST: float = 1.5
"""平均镜头时长 ≤ 此值 → 快节奏"""

SHOT_DURATION_MODERATE: float = 3.0
"""平均镜头时长 ≤ 此值 → 中等节奏，高于此值 → 慢节奏"""

SHOT_COUNT_LOW: int = 5
"""镜头数 ≤ 此值 → 镜头偏少"""

SHOT_COUNT_HIGH: int = 20
"""镜头数 ≥ 此值 → 镜头丰富"""

# ── 语速阈值（字/秒）──
SPEECH_RATE_FAST: float = 6.0
"""语速 ≥ 此值 → 快语速"""

SPEECH_RATE_SLOW: float = 3.5
"""语速 ≤ 此值 → 慢语速，介于两者之间 → 正常语速"""

# ── 情绪相关阈值 ──
EMOTION_INTENSITY_HIGH: float = 0.7
"""情绪强度 ≥ 此值 → 高强度"""

EMOTION_INTENSITY_MODERATE: float = 0.4
"""情绪强度 ≥ 此值 → 中等强度"""

EMOTION_PEAK_COUNT_TOP: int = 3
"""取前 N 个情绪峰值"""

EMOTION_DIVERSITY_LOW: float = 2.0
"""情绪多样性 ≤ 此值 → 单一情绪"""

EMOTION_DIVERSITY_HIGH: float = 5.0
"""情绪多样性 ≥ 此值 → 情绪丰富"""

# ── Hook 评分阈值 ──
HOOK_SCORE_STRONG: float = 0.7
"""Hook 评分 ≥ 此值 → 强钩子"""

HOOK_SCORE_MODERATE: float = 0.4
"""Hook 评分 ≥ 此值 → 中等钩子"""

# ── 平台评分阈值 ──
PLATFORM_SCORE_HIGH: float = 0.7
"""平台适配分 ≥ 此值 → 高度适配"""

# ── 关键词数量 ──
TOP_KEYWORDS_COUNT: int = 8
"""提取的高频关键词数量上限"""

# ── 文本截断长度 ──
SUMMARY_MAX_CHARS: int = 120
"""核心剧情摘要最大字符数"""

HOOK_EVIDENCE_MAX_CHARS: int = 80
"""Hook 证据文本最大字符数"""

KEYWORD_EVIDENCE_MIN_SCORE: float = 0.01
"""关键词 evidence 中的最低 TF-IDF 分数"""


# ═══════════════════════════════════════════════════════════════════════════
# StructureParser
# ═══════════════════════════════════════════════════════════════════════════

class StructureParser:
    """从 analyzer 报告提取爆款基因的主类。

    对 report dict 的每个维度执行规则化提取，产出一个 ExplosivePoint 列表。
    每条 ExplosivePoint 包含：类型标签、可信度评分、人类可读的证据文本。

    所有提取方法均为纯规则，不调用外部 API 或 LLM。
    字段缺失时安全降级，不会因报告格式差异而崩溃。

    Usage:
        parser = StructureParser()
        points = parser.parse(report_dict)
        for p in points:
            print(f"[{p.type}] {p.score:.2f} — {p.evidence}")
    """

    def __init__(self) -> None:
        """初始化解析器（无状态，可直接复用）."""
        logger.info("StructureParser 初始化完成 (8 个提取维度)")

    # ── 公共入口 ──────────────────────────────────────────────────

    def parse(self, report: dict[str, Any]) -> ViralReport:
        """从 report dict 提取全部 8 类爆点。

        对每个维度独立提取，单维度异常不影响其他维度。

        Args:
            report: analyzer 输出的完整 report 字典。

        Returns:
            ExplosivePoint 列表，按类型分组（hook → viral_score → ...）。
        """
        logger.info("开始提取爆款基因 (8 个维度)...")

        extractors = [
            ("1/8 Hook类型", self._extract_hook_type),
            ("2/8 爆款评分", self._extract_viral_score),
            ("3/8 平均镜头时长", self._extract_shot_duration),
            ("4/8 语速", self._extract_speech_rate),
            ("5/8 情绪类型", self._extract_emotion_type),
            ("6/8 平台适配", self._extract_platform_fit),
            ("7/8 高频关键词", self._extract_keywords),
            ("8/8 核心剧情摘要", self._extract_plot_summary),
        ]

        all_points: list[ExplosivePoint] = []

        for label, extractor in extractors:
            try:
                points = extractor(report)
                all_points.extend(points)
                logger.debug(f"  [{label}] → {len(points)} 条")
            except Exception as exc:
                logger.warning(f"  [{label}] 提取失败（跳过）: {exc}")

        # 按 score 降序排列
        all_points.sort(key=lambda p: p.score, reverse=True)

        logger.info(
            f"爆点提取完成: 共 {len(all_points)} 条, "
            f"top-3 = {[p.type for p in all_points[:3]]}"
        )
        
        viral_report = explosive_list_to_viral_report(
            all_points
        )
        return viral_report


    def parse_file(self, report_path: str | Path) -> list[ExplosivePoint]:
        """从 report JSON 文件加载并提取爆点。

        Args:
            report_path: analyzer 输出的 *_report.json 文件路径。

        Returns:
            ExplosivePoint 列表。

        Raises:
            FileNotFoundError: 文件不存在时。
            json.JSONDecodeError: JSON 格式错误时。
        """
        report_path = Path(report_path)
        if not report_path.exists():
            raise FileNotFoundError(f"报告文件不存在: {report_path}")

        logger.info(f"加载分析报告: {report_path.name}")
        with open(report_path, encoding="utf-8") as f:
            report = json.load(f)

        return self.parse(report)

    # ═══════════════════════════════════════════════════════════════
    # 1. Hook 类型提取
    # ═══════════════════════════════════════════════════════════════

    def _extract_hook_type(self, report: dict[str, Any]) -> list[ExplosivePoint]:
        """提取 Hook（前3秒钩子）类型与评分。

        数据来源:
            report["hook"] — hook.py 的输出
            {
                "type": "数字型" | "反差型" | "痛点型" | ...,
                "score": 0.0-1.0,
                "reasons": ["原因1", "原因2", ...],
                "all_scores": {"数字型": 0.8, "反差型": 0.3, ...}
            }

        降级策略:
            hook 字段不存在时，尝试从 script.segments 第一个 segment 推断。

        Args:
            report: 分析报告字典。

        Returns:
            ExplosivePoint 列表（通常 1 条，含主类型 + 次类型）。
        """
        points: list[ExplosivePoint] = []
        hook = report.get("hook")

        if isinstance(hook, dict) and hook:
            hook_type = str(hook.get("type", "")).strip()
            hook_score = float(hook.get("score", 0))
            reasons = hook.get("reasons", [])
            all_scores = hook.get("all_scores", {})

            if hook_type:
                # 主 Hook 类型
                level = self._score_level(hook_score, HOOK_SCORE_STRONG, HOOK_SCORE_MODERATE)
                evidence_parts = [f"分类={hook_type}", f"评分={hook_score:.2f} ({level})"]
                if reasons:
                    evidence_parts.append("原因: " + "; ".join(str(r) for r in reasons[:3]))

                points.append(ExplosivePoint(
                    type="hook_type",
                    score=round(hook_score, 3),
                    evidence=" | ".join(evidence_parts)[:HOOK_EVIDENCE_MAX_CHARS],
                ))

                # 次高 Hook 类型（如有显著差异）
                if all_scores:
                    sorted_types = sorted(all_scores.items(), key=lambda x: x[1], reverse=True)
                    if len(sorted_types) >= 2:
                        second_type, second_score = sorted_types[1]
                        if second_score >= HOOK_SCORE_MODERATE:
                            points.append(ExplosivePoint(
                                type="hook_type",
                                score=round(float(second_score), 3),
                                evidence=(
                                    f"次高钩子类型={second_type} | "
                                    f"评分={float(second_score):.2f} | "
                                    f"主类型={hook_type}"
                                )[:HOOK_EVIDENCE_MAX_CHARS],
                            ))
            else:
                logger.debug("hook.type 为空，跳过 Hook 类型提取")
        else:
            logger.debug("report.hook 不存在或为空，跳过 Hook 类型提取")

        # 降级：从 script 推断
        if not points:
            points.extend(self._fallback_hook_from_script(report))

        return points

    def _fallback_hook_from_script(self, report: dict[str, Any]) -> list[ExplosivePoint]:
        """当 report.hook 缺失时，从 script 的前几句推断 Hook。

        简单启发式：
        - 数字开头 → 数字型
        - 问句开头 → 悬念型
        - 否定词开头 → 反差型
        - "你知道吗"开头 → 悬念型

        Args:
            report: 分析报告字典。

        Returns:
            ExplosivePoint 列表（最多 1 条）。
        """
        script = report.get("script")
        if not isinstance(script, dict):
            return []

        full_text = str(script.get("full_text", ""))
        if not full_text:
            # 尝试从 segments 获取
            segments = script.get("segments")
            if isinstance(segments, list) and segments:
                full_text = str(segments[0].get("text", ""))

        if not full_text.strip():
            return []

        first_sentence = full_text.strip()[:60]
        hook_type = "悬念型"  # 默认
        score = 0.4

        if re.search(r"^\d+", first_sentence):
            hook_type = "数字型"
            score = 0.5
        elif "?" in first_sentence or "？" in first_sentence:
            hook_type = "悬念型"
            score = 0.55
        elif any(w in first_sentence for w in ["但是", "却", "竟然", "原来"]):
            hook_type = "反差型"
            score = 0.5
        elif any(w in first_sentence for w in ["你知道吗", "告诉你", "秘密"]):
            hook_type = "悬念型"
            score = 0.6

        logger.debug(f"从 script 推断 Hook: type={hook_type}, score={score:.2f}")

        return [ExplosivePoint(
            type="hook_type",
            score=round(score, 3),
            evidence=f"从口播文案推断 | 分类={hook_type} | 开头: {first_sentence[:40]}",
        )]

    # ═══════════════════════════════════════════════════════════════
    # 2. 爆款评分提取
    # ═══════════════════════════════════════════════════════════════

    def _extract_viral_score(self, report: dict[str, Any]) -> list[ExplosivePoint]:
        """提取综合爆款评分及各维度得分。

        数据来源:
            report["viral_factors"] — radar.py + viral_scorer 的输出
            {
                "overall_score": 0-100,
                "dimensions": {
                    "hook_strength": 0-100,
                    "visual_quality": 0-100,
                    "audio_appeal": 0-100,
                    "pacing": 0-100,
                    "information_density": 0-100,
                }
            }

        Args:
            report: 分析报告字典。

        Returns:
            ExplosivePoint 列表（1 条 overall + N 条维度细分）。
        """
        points: list[ExplosivePoint] = []
        viral = report.get("viral_factors")

        if not isinstance(viral, dict):
            logger.debug("report.viral_factors 不存在，跳过爆款评分提取")
            return points

        overall = float(viral.get("overall_score", 0))
        dims = viral.get("dimensions", {})

        # 综合评分
        level = (
            "爆款级" if overall >= VIRAL_SCORE_VERY_HIGH else
            "优质级" if overall >= VIRAL_SCORE_HIGH else
            "及格级" if overall >= VIRAL_SCORE_MODERATE else
            "普通级"
        )
        points.append(ExplosivePoint(
            type="viral_score",
            score=round(overall / 100.0, 3),
            evidence=f"综合爆款评分={overall:.0f}/100 ({level})",
        ))

        # 各维度得分
        dim_labels: dict[str, str] = {
            "hook_strength": "钩子力度",
            "visual_quality": "视觉质量",
            "audio_appeal": "音频吸引力",
            "pacing": "节奏感",
            "information_density": "信息密度",
        }
        for key, label in dim_labels.items():
            val = dims.get(key, 0)
            if val > 0:
                d_level = self._score_level(
                    val / 100.0,
                    VIRAL_SCORE_VERY_HIGH / 100.0,
                    VIRAL_SCORE_HIGH / 100.0,
                )
                points.append(ExplosivePoint(
                    type="viral_dimension",
                    score=round(val / 100.0, 3),
                    evidence=f"{label}={val}/100 ({d_level})",
                ))

        return points

    # ═══════════════════════════════════════════════════════════════
    # 3. 平均镜头时长提取
    # ═══════════════════════════════════════════════════════════════

    def _extract_shot_duration(self, report: dict[str, Any]) -> list[ExplosivePoint]:
        """提取剪辑节奏特征（平均镜头时长、镜头数、镜头密度）。

        数据来源:
            report["editing"] — editing.py 的输出
            {
                "shot_count": int,
                "avg_shot_duration_sec": float,
                "tempo_variance": float,
                "transitions": [{"type": str, "count": int}, ...],
            }

        Args:
            report: 分析报告字典。

        Returns:
            ExplosivePoint 列表（1-2 条）。
        """
        points: list[ExplosivePoint] = []
        editing = report.get("editing")

        if not isinstance(editing, dict):
            logger.debug("report.editing 不存在，跳过镜头时长提取")
            return points

        avg_dur = float(editing.get("avg_shot_duration_sec", 0))
        shot_count = int(editing.get("shot_count", 0))

        if avg_dur <= 0:
            # 尝试从 scenes 计算
            scenes = report.get("scenes")
            if isinstance(scenes, list) and scenes:
                durations = [
                    float(s.get("duration_sec", s.get("end_sec", 0) - s.get("start_sec", 0)))
                    for s in scenes
                ]
                durations = [d for d in durations if d > 0]
                if durations:
                    avg_dur = sum(durations) / len(durations)
                    shot_count = len(durations)
                    logger.debug(f"从 scenes 计算 avg_shot_duration: {avg_dur:.2f}s ({shot_count} 镜)")

        if avg_dur <= 0:
            return points

        # 节奏判断
        if avg_dur <= SHOT_DURATION_FAST:
            pace_label = "快节奏"
            score = 0.9
        elif avg_dur <= SHOT_DURATION_MODERATE:
            pace_label = "中等节奏"
            score = 0.7
        else:
            pace_label = "慢节奏"
            score = 0.4

        # 镜头数量维度
        count_label = (
            "镜头丰富" if shot_count >= SHOT_COUNT_HIGH else
            "镜头偏少" if shot_count <= SHOT_COUNT_LOW else
            "镜头适中"
        )

        points.append(ExplosivePoint(
            type="shot_rhythm",
            score=round(score, 3),
            evidence=(
                f"平均镜头时长={avg_dur:.1f}s ({pace_label}) | "
                f"总镜头数={shot_count} ({count_label})"
            ),
        ))

        # 镜头密度（镜/秒）
        video_dur = self._get_video_duration(report)
        if video_dur > 0 and shot_count > 0:
            density = shot_count / video_dur
            density_label = (
                "高密度剪辑" if density >= 0.5 else
                "中密度" if density >= 0.25 else
                "低密度"
            )
            points.append(ExplosivePoint(
                type="shot_rhythm",
                score=round(min(density, 1.0), 3),
                evidence=f"镜头密度={density:.2f}镜/秒 ({density_label}) | 时长={video_dur:.0f}s",
            ))

        return points

    # ═══════════════════════════════════════════════════════════════
    # 4. 语速提取
    # ═══════════════════════════════════════════════════════════════

    def _extract_speech_rate(self, report: dict[str, Any]) -> list[ExplosivePoint]:
        """提取口播语速特征。

        数据来源（优先级）:
            1. report["speech_rate"] — speech_rate.py 的输出
               {"chars_per_second": float, "words_per_second": float,
                "pause_ratio": float, "speech_density": str, ...}
            2. report["script"]["speech_rate_chars_per_sec"] — script.py 的输出
            3. report["audio"] — 含 speech_rate 字段

        Args:
            report: 分析报告字典。

        Returns:
            ExplosivePoint 列表（1-2 条）。
        """
        points: list[ExplosivePoint] = []

        speech = report.get("speech_rate")
        script = report.get("script", {})
        audio = report.get("audio", {})

        chars_per_sec: float = 0.0
        pause_ratio: float | None = None
        speech_density: str = ""
        source: str = ""

        # 优先级 1: speech_rate 模块
        if isinstance(speech, dict):
            chars_per_sec = float(speech.get("chars_per_second", 0))
            pause_ratio = float(speech.get("pause_ratio", -1))
            speech_density = str(speech.get("speech_density", ""))
            source = "speech_rate模块"

        # 优先级 2: script 模块
        if chars_per_sec <= 0:
            chars_per_sec = float(script.get("speech_rate_chars_per_sec", 0))
            source = "script模块" if chars_per_sec > 0 else ""

        # 优先级 3: audio 模块
        if chars_per_sec <= 0:
            chars_per_sec = float(audio.get("speech_rate", 0))
            source = "audio模块" if chars_per_sec > 0 else ""

        if chars_per_sec <= 0:
            logger.debug("无法获取语速数据，跳过语速提取")
            return points

        # 语速等级
        if chars_per_sec >= SPEECH_RATE_FAST:
            rate_label = "快语速"
            score = 0.85
        elif chars_per_sec <= SPEECH_RATE_SLOW:
            rate_label = "慢语速"
            score = 0.4
        else:
            rate_label = "正常语速"
            score = 0.65

        evidence = f"语速={chars_per_sec:.1f}字/秒 ({rate_label}) | 来源={source}"
        if speech_density:
            evidence += f" | 密度={speech_density}"
        if pause_ratio is not None and pause_ratio >= 0:
            evidence += f" | 停顿比={pause_ratio:.2f}"

        points.append(ExplosivePoint(
            type="speech_rate",
            score=round(score, 3),
            evidence=evidence,
        ))

        # 停顿比作为补充爆点
        if pause_ratio is not None and pause_ratio >= 0:
            if pause_ratio > 0.4:
                points.append(ExplosivePoint(
                    type="speech_rate",
                    score=0.5,
                    evidence=f"高停顿比={pause_ratio:.2f} — 节奏感强，适合字幕卡点",
                ))
            elif pause_ratio < 0.15:
                points.append(ExplosivePoint(
                    type="speech_rate",
                    score=0.6,
                    evidence=f"低停顿比={pause_ratio:.2f} — 信息密集，适合干货型内容",
                ))

        return points

    # ═══════════════════════════════════════════════════════════════
    # 5. 情绪类型提取
    # ═══════════════════════════════════════════════════════════════

    def _extract_emotion_type(self, report: dict[str, Any]) -> list[ExplosivePoint]:
        """提取情绪特征：主导情绪、情绪峰值、多样性。

        数据来源:
            report["emotion"] — emotion.py 的输出
            {
                "summary": {
                    "dominant_emotion": str,
                    "avg_intensity": float,
                    "peak_emotion": str,
                    "peak_sec": float,
                    "emotion_diversity": float,
                },
                "curve": [{"sec": float, "emotion": str, "intensity": float}, ...],
            }

        Args:
            report: 分析报告字典。

        Returns:
            ExplosivePoint 列表（1-4 条）。
        """
        points: list[ExplosivePoint] = []
        emotion = report.get("emotion")

        if not isinstance(emotion, dict):
            logger.debug("report.emotion 不存在，跳过情绪类型提取")
            return points

        summary = emotion.get("summary", {})
        curve = emotion.get("curve", [])

        if not isinstance(summary, dict) or not summary:
            logger.debug("emotion.summary 为空，跳过情绪类型提取")
            return points

        # 主导情绪
        dominant = str(summary.get("dominant_emotion", ""))
        avg_intensity = float(summary.get("avg_intensity", 0))
        diversity = float(summary.get("emotion_diversity", 0))
        peak_emotion = str(summary.get("peak_emotion", ""))
        peak_sec = float(summary.get("peak_sec", 0))

        if dominant:
            intensity_label = (
                "高强度" if avg_intensity >= EMOTION_INTENSITY_HIGH else
                "中等强度" if avg_intensity >= EMOTION_INTENSITY_MODERATE else
                "低强度"
            )
            points.append(ExplosivePoint(
                type="emotion_type",
                score=round(min(avg_intensity, 1.0), 3),
                evidence=(
                    f"主导情绪={dominant} | "
                    f"平均强度={avg_intensity:.2f} ({intensity_label})"
                ),
            ))

        # 情绪多样性
        if diversity > 0:
            div_label = (
                "情绪丰富" if diversity >= EMOTION_DIVERSITY_HIGH else
                "情绪单一" if diversity <= EMOTION_DIVERSITY_LOW else
                "情绪适中"
            )
            points.append(ExplosivePoint(
                type="emotion_type",
                score=round(min(diversity / 7.0, 1.0), 3),
                evidence=f"情绪多样性={diversity:.1f}/7 ({div_label})",
            ))

        # 情绪峰值
        if peak_emotion and avg_intensity >= EMOTION_INTENSITY_MODERATE:
            points.append(ExplosivePoint(
                type="emotion_peak",
                score=round(min(avg_intensity + 0.1, 1.0), 3),
                evidence=(
                    f"情绪峰值={peak_emotion} @{peak_sec:.0f}s | "
                    f"平均强度={avg_intensity:.2f}"
                ),
            ))

        # 从 curve 提取次高峰
        if isinstance(curve, list) and len(curve) > 1:
            sorted_curve = sorted(curve, key=lambda p: float(p.get("intensity", 0)), reverse=True)
            top_peaks = sorted_curve[:EMOTION_PEAK_COUNT_TOP]
            if len(top_peaks) >= 2:
                second = top_peaks[1]
                sec_emotion = str(second.get("emotion", "?"))
                sec_intensity = float(second.get("intensity", 0))
                sec_time = float(second.get("sec", 0))
                if sec_intensity >= EMOTION_INTENSITY_MODERATE:
                    points.append(ExplosivePoint(
                        type="emotion_peak",
                        score=round(sec_intensity, 3),
                        evidence=f"次高情绪峰值={sec_emotion} @{sec_time:.0f}s (强度={sec_intensity:.2f})",
                    ))

        return points

    # ═══════════════════════════════════════════════════════════════
    # 6. 平台适配提取
    # ═══════════════════════════════════════════════════════════════

    def _extract_platform_fit(self, report: dict[str, Any]) -> list[ExplosivePoint]:
        """提取平台适配分析：最佳平台 + 各平台适配度。

        数据来源:
            report["platform"] — platform.py 的输出
            {
                "best_platform": "douyin" | "xiaohongshu" | "kuaishou",
                "douyin": {"score": 0.0-1.0, "dimensions": {...}},
                "xiaohongshu": {...},
                "kuaishou": {...},
            }

        Args:
            report: 分析报告字典。

        Returns:
            ExplosivePoint 列表（1-4 条）。
        """
        points: list[ExplosivePoint] = []
        platform = report.get("platform")

        if not isinstance(platform, dict):
            logger.debug("report.platform 不存在，跳过平台适配提取")
            return points

        best = str(platform.get("best_platform", ""))
        platform_labels: dict[str, str] = {
            "douyin": "抖音",
            "xiaohongshu": "小红书",
            "kuaishou": "快手",
        }

        # 最佳平台
        if best:
            best_label = platform_labels.get(best, best)
            # 取最佳平台的综合分
            best_data = platform.get(best, {})
            best_score = float(best_data.get("score", 0)) if isinstance(best_data, dict) else 0.0

            fit_level = (
                "高度适配" if best_score >= PLATFORM_SCORE_HIGH else
                "适度适配"
            )
            points.append(ExplosivePoint(
                type="platform_fit",
                score=round(best_score, 3),
                evidence=f"最佳分发平台={best_label} | 适配分={best_score:.2f} ({fit_level})",
            ))

        # 各平台适配详情
        for key, label in platform_labels.items():
            plat_data = platform.get(key)
            if not isinstance(plat_data, dict):
                continue
            plat_score = float(plat_data.get("score", 0))
            if plat_score > 0:
                points.append(ExplosivePoint(
                    type="platform_fit",
                    score=round(plat_score, 3),
                    evidence=f"{label}适配分={plat_score:.2f}",
                ))

        return points

    # ═══════════════════════════════════════════════════════════════
    # 7. 高频关键词提取
    # ═══════════════════════════════════════════════════════════════

    def _extract_keywords(self, report: dict[str, Any]) -> list[ExplosivePoint]:
        """提取高频关键词（TF-IDF 得分）。

        数据来源:
            report["script"]["top_keywords"] — script.py 输出的
            [[word, score], [word, score], ...]

        降级策略:
            top_keywords 不存在时，从 full_text 中做基础词频统计。

        Args:
            report: 分析报告字典。

        Returns:
            ExplosivePoint 列表（1 条，包含 top-N 关键词）。
        """
        script = report.get("script")
        if not isinstance(script, dict):
            logger.debug("report.script 不存在，跳过关键词提取")
            return []

        top_kw = script.get("top_keywords")
        keywords: list[tuple[str, float]] = []

        if isinstance(top_kw, list) and top_kw:
            for item in top_kw[:TOP_KEYWORDS_COUNT]:
                if isinstance(item, (list, tuple)) and len(item) >= 2:
                    word = str(item[0]).strip()
                    score = float(item[1])
                elif isinstance(item, dict):
                    word = str(item.get("word", item.get("text", ""))).strip()
                    score = float(item.get("score", item.get("weight", 0.01)))
                elif isinstance(item, str):
                    word = item.strip()
                    score = 0.01  # 最小分数
                else:
                    continue

                if word and len(word) >= 2:
                    keywords.append((word, score))

        # 降级：从 full_text 做词频统计
        if not keywords:
            logger.debug("top_keywords 为空，从 full_text 做降级词频统计")
            full_text = str(script.get("full_text", ""))
            if full_text:
                keywords = self._fallback_keyword_extraction(full_text)

        if not keywords:
            return []

        # 格式化证据文本
        kw_lines = [
            f"{i}. {word} ({score:.3f})"
            for i, (word, score) in enumerate(keywords[:TOP_KEYWORDS_COUNT], 1)
        ]
        avg_score = sum(s for _, s in keywords) / max(len(keywords), 1)

        return [ExplosivePoint(
            type="keywords",
            score=round(min(avg_score * 5, 1.0), 3),  # TF-IDF 分数通常很小，放大
            evidence="高频关键词: " + " | ".join(
                f"{w}" for w, _ in keywords[:TOP_KEYWORDS_COUNT]
            ),
        )]

    def _fallback_keyword_extraction(
        self, text: str
    ) -> list[tuple[str, float]]:
        """从纯文本中提取高频词（简易 TF 统计）。

        分词策略: 2-4 字滑动窗口 + 停用词过滤。

        Args:
            text: 原始口播文案。

        Returns:
            [(word, normalized_score), ...] 按频率降序排列。
        """
        if not text.strip():
            return []

        stopwords: set[str] = {
            "就是", "一个", "这个", "那个", "可以", "我们", "他们",
            "不是", "还是", "因为", "所以", "如果", "虽然", "但是",
            "而且", "然后", "之后", "之前", "已经", "还是", "没有",
            "知道", "觉得", "应该", "可能", "一定", "什么", "怎么",
            "怎么样", "为什么", "真的", "特别", "非常", "比较",
            "一下", "一点", "一些", "一种", "一阵", "一会",
            "这是", "那是", "你是", "我是", "他在", "我在",
        }

        # 清理文本
        cleaned = re.sub(r"[^一-鿿]", "", text)

        # 2-3 字 n-gram 提取
        counter: Counter[str] = Counter()
        for n in [2, 3]:
            for i in range(len(cleaned) - n + 1):
                ngram = cleaned[i:i + n]
                if ngram not in stopwords:
                    counter[ngram] += 1

        total = sum(counter.values()) or 1
        top_items = counter.most_common(TOP_KEYWORDS_COUNT)

        return [(word, count / total) for word, count in top_items]

    # ═══════════════════════════════════════════════════════════════
    # 8. 核心剧情摘要提取
    # ═══════════════════════════════════════════════════════════════

    def _extract_plot_summary(self, report: dict[str, Any]) -> list[ExplosivePoint]:
        """提取核心剧情摘要：文案结构 + 爆款公式 + 可复制元素。

        数据来源:
            - report["script"]["structure"] — 五段式结构占比
            - report["viral_formula"] — 爆款公式 + 可复制元素
            - report["meta"] — 视频元信息

        Args:
            report: 分析报告字典。

        Returns:
            ExplosivePoint 列表（1-3 条：结构摘要 + 公式 + 可复制元素）。
        """
        points: list[ExplosivePoint] = []

        # ── 8a. 文案结构摘要 ─────────────────────────────────
        script = report.get("script", {})
        structure = script.get("structure", {}) if isinstance(script, dict) else {}

        if isinstance(structure, dict) and structure:
            label_map: dict[str, str] = {
                "hook_pct": "钩子",
                "pain_point_pct": "痛点",
                "solution_pct": "方案",
                "social_proof_pct": "社交证明",
                "cta_pct": "行动号召",
            }
            struct_parts: list[str] = []
            dominant_seg = ("", 0.0)

            for key, label in label_map.items():
                pct = float(structure.get(key, 0))
                struct_parts.append(f"{label}={int(pct * 100)}%")
                if pct > dominant_seg[1]:
                    dominant_seg = (label, pct)

            evidence = "文案结构: " + " | ".join(struct_parts)
            if dominant_seg[0]:
                evidence += f" | 主导段={dominant_seg[0]}"

            points.append(ExplosivePoint(
                type="plot_summary",
                score=0.7,
                evidence=evidence,
            ))

        # ── 8b. 爆款公式 ─────────────────────────────────────
        formula = report.get("viral_formula")
        if isinstance(formula, dict):
            f_hook = str(formula.get("hook", ""))
            f_emotion = str(formula.get("emotion", ""))
            f_score = float(formula.get("viral_score", 0))
            replicable = formula.get("replicable_elements", [])

            if f_hook or f_emotion:
                parts = []
                if f_hook:
                    parts.append(f"Hook公式={f_hook[:60]}")
                if f_emotion:
                    parts.append(f"情绪驱动={f_emotion[:40]}")
                parts.append(f"公式评分={f_score:.0f}/100")

                points.append(ExplosivePoint(
                    type="plot_summary",
                    score=round(f_score / 100.0, 3),
                    evidence=" | ".join(parts)[:SUMMARY_MAX_CHARS],
                ))

            # ── 8c. 可复制元素 ─────────────────────────────
            if isinstance(replicable, list) and replicable:
                items = [str(r) for r in replicable[:5]]
                points.append(ExplosivePoint(
                    type="plot_summary",
                    score=0.65,
                    evidence="可复制要素: " + "；".join(items)[:SUMMARY_MAX_CHARS],
                ))

        # ── 8d. 视频元信息兜底 ──────────────────────────────
        if not points:
            meta = report.get("meta", {})
            video_name = str(meta.get("video_name", "未知"))
            duration = float(meta.get("duration_sec", 0))
            points.append(ExplosivePoint(
                type="plot_summary",
                score=0.3,
                evidence=f"视频={video_name} | 时长={duration:.0f}s",
            ))

        return points

    # ═══════════════════════════════════════════════════════════════
    # 辅助方法
    # ═══════════════════════════════════════════════════════════════

    @staticmethod
    def _score_level(score: float, high: float, moderate: float) -> str:
        """将数值评分映射为人类可读的等级标签。

        Args:
            score: 评分值。
            high: 高阈值。
            moderate: 中阈值。

        Returns:
            等级标签字符串。
        """
        if score >= high:
            return "强"
        elif score >= moderate:
            return "中"
        else:
            return "弱"

    @staticmethod
    def _get_video_duration(report: dict[str, Any]) -> float:
        """从 report 多个可能位置获取视频时长。

        查找顺序: meta.duration_sec → scenes 求和。

        Args:
            report: 分析报告字典。

        Returns:
            视频时长（秒），获取不到返回 0.0。
        """
        meta = report.get("meta", {})
        dur = float(meta.get("duration_sec", 0)) if isinstance(meta, dict) else 0.0
        if dur > 0:
            return dur

        # 从 scenes 计算
        scenes = report.get("scenes")
        if isinstance(scenes, list):
            total = 0.0
            for s in scenes:
                if isinstance(s, dict):
                    total += float(s.get("duration_sec", s.get("end_sec", 0) - s.get("start_sec", 0)))
            return total

        return 0.0


# ═══════════════════════════════════════════════════════════════════════════
# 便捷函数
# ═══════════════════════════════════════════════════════════════════════════

def extract_explosive_points(
    report: dict[str, Any] | str | Path,
) -> list[ExplosivePoint]:
    """便捷函数：从 report 字典或文件路径提取爆点列表。

    Args:
        report: 分析报告 dict，或 report JSON 文件路径。

    Returns:
        ExplosivePoint 列表。

    Raises:
        FileNotFoundError: 文件路径不存在时。
        json.JSONDecodeError: JSON 解析失败时。
    """
    parser = StructureParser()

    if isinstance(report, (str, Path)):
        return parser.parse_file(Path(report))
    else:
        return parser.parse(report)


# ═══════════════════════════════════════════════════════════════════════════
# 模块自检
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    """使用模拟 report 数据运行自检，验证 8 个维度的提取逻辑。"""
    logger.info("structure_parser.py 自检开始...")

    # 构造覆盖所有字段的模拟 report
    mock_report: dict[str, Any] = {
        "meta": {
            "video_name": "测试爆款视频.mp4",
            "duration_sec": 45.0,
        },
        "hook": {
            "type": "数字型",
            "score": 0.85,
            "reasons": ["开头使用了具体数字吸引注意", "数据具有冲击力"],
            "all_scores": {"数字型": 0.85, "悬念型": 0.45, "反差型": 0.30},
        },
        "viral_factors": {
            "overall_score": 82,
            "dimensions": {
                "hook_strength": 85, "visual_quality": 72,
                "audio_appeal": 68, "pacing": 90,
                "information_density": 78,
            },
        },
        "editing": {
            "shot_count": 15,
            "avg_shot_duration_sec": 1.8,
            "tempo_variance": 0.35,
            "transitions": [{"type": "cut", "count": 12}, {"type": "dissolve", "count": 3}],
        },
        "speech_rate": {
            "chars_per_second": 6.5,
            "words_per_second": 3.2,
            "pause_ratio": 0.22,
            "speech_density": "高",
            "avg_segment_duration": 3.5,
            "total_speech_duration": 38.0,
        },
        "script": {
            "full_text": "你知道吗？90%的人都在浪费工作时间！每次做PPT加班到凌晨，你是否也感到崩溃？其实只需要这3个AI工具...",
            "structure": {
                "hook_pct": 0.20, "pain_point_pct": 0.25,
                "solution_pct": 0.35, "social_proof_pct": 0.10,
                "cta_pct": 0.10,
            },
            "top_keywords": [
                ["AI工具", 0.15], ["工作效率", 0.12], ["PPT", 0.10],
                ["加班", 0.08], ["自动化", 0.07], ["方法", 0.06],
                ["办公", 0.05], ["时间管理", 0.04],
            ],
        },
        "emotion": {
            "summary": {
                "dominant_emotion": "curiosity",
                "avg_intensity": 0.62,
                "peak_emotion": "excitement",
                "peak_sec": 15.0,
                "emotion_diversity": 4.5,
            },
            "curve": [
                {"sec": 0.0, "emotion": "curiosity", "intensity": 0.7},
                {"sec": 5.0, "emotion": "anxiety", "intensity": 0.55},
                {"sec": 10.0, "emotion": "excitement", "intensity": 0.9},
                {"sec": 20.0, "emotion": "excitement", "intensity": 0.75},
                {"sec": 30.0, "emotion": "neutral", "intensity": 0.3},
            ],
        },
        "platform": {
            "best_platform": "douyin",
            "douyin": {"score": 0.82, "dimensions": {}},
            "xiaohongshu": {"score": 0.65, "dimensions": {}},
            "kuaishou": {"score": 0.58, "dimensions": {}},
        },
        "viral_formula": {
            "hook": "数字冲击+悬念反转",
            "emotion": "好奇心驱动→焦虑→兴奋",
            "editing": "快节奏+卡点转场",
            "subtitle_style": "大字弹幕式",
            "bgm_type": "电子乐+鼓点",
            "viral_score": 78,
            "replicable_elements": [
                "开头数字型钩子", "痛点共鸣话术",
                "3点式方案框架", "结尾点赞收藏CTA",
            ],
        },
    }

    parser = StructureParser()
    points = parser.parse(mock_report)

    # 按类型分组展示
    type_groups: dict[str, list[ExplosivePoint]] = {}
    for p in points:
        type_groups.setdefault(p.type, []).append(p)

    print(f"\n{'='*60}")
    print(f"提取结果: {len(points)} 条 ExplosivePoint")
    print(f"{'='*60}")

    for etype, eps in sorted(type_groups.items()):
        print(f"\n── {etype} ({len(eps)} 条) ──")
        for ep in eps:
            print(f"  [{ep.score:.3f}] {ep.evidence[:100]}")

    # 断言检查
    assert len(points) >= 8, f"预期至少 8 条，实际 {len(points)}"
    assert all(isinstance(p, ExplosivePoint) for p in points)
    assert all(0.0 <= p.score <= 1.0 for p in points)
    assert all(p.type for p in points)
    assert all(p.evidence for p in points)

    # JSON 往返检查
    for p in points:
        restored = ExplosivePoint.from_dict(p.to_dict())
        assert restored == p, f"JSON 往返失败: {p.type}"

    logger.info(f"自检通过 ✓ — {len(points)} 条爆点全部合法\n")

    # 测试空 report
    empty_points = parser.parse({})
    assert isinstance(empty_points, list)
    logger.info(f"空 report 测试: {len(empty_points)} 条 (预期 0) ✓")
