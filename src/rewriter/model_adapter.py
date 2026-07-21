"""
Phase 2 Adapter — V1 ↔ V2 模型转换桥接层。

职责：
    1. 在不修改 V1 模块 (structure_parser, prompt_builder, text_rewrite, storyboard)
       的前提下，将其输出转换为 V2 类型。
    2. 提供双向转换函数，保证 round-trip 数据不丢失（允许信息增益）。
    3. 提供 StoryboardRenderer 最小实现（V2 script_gen.py 需要但 V1 storyboard.py 缺失）。

转换矩阵：
    V1                         →  V2
    ─────────────────────────────────────────
    ExplosivePoint             →  ViralHighlight     (1:1 field mapping)
    RewriteSegment             →  ScriptSegment      (field rename + drop)
    StoryboardScene            →  ShotSpec           (field rename + add)
    RewriteResult              →  RewriteOutput      (structural split)
    list[ExplosivePoint]       →  ViralReport        (aggregation)

Usage:
    from .model_adapter import (
        explosive_to_viral, viral_to_explosive,
        rewrite_segment_to_script, script_to_rewrite_segment,
        storyboard_scene_to_shot, shot_to_storyboard_scene,
        rewrite_result_to_output, output_to_rewrite_result,
        StoryboardRenderer,
    )
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from loguru import logger

# V1 models (unchanged)
from .models import (
    ExplosivePoint,
    RewriteResult as V1RewriteResult,
    RewriteSegment,
    StoryboardScene,
)

# V2 models (recovered)
from .data_models import (
    RewriteOutput,
    ScriptSegment,
    ShotSpec,
    Storyboard,
    ViralHighlight,
    ViralReport,
)


# ═══════════════════════════════════════════════════════════════════════════
# 1. ExplosivePoint ↔ ViralHighlight
# ═══════════════════════════════════════════════════════════════════════════

def explosive_to_viral(ep: ExplosivePoint) -> ViralHighlight:
    """V1 ExplosivePoint → V2 ViralHighlight (1:1 direct mapping).

    Fields: type→type, score→score, evidence→evidence (all identical).

    Args:
        ep: V1 爆点对象。

    Returns:
        ViralHighlight: V2 爆款基因对象。
    """
    return ViralHighlight(
        type=ep.type,
        score=ep.score,
        evidence=ep.evidence,
    )


def viral_to_explosive(vh: ViralHighlight) -> ExplosivePoint:
    """V2 ViralHighlight → V1 ExplosivePoint (1:1 reverse mapping).

    Args:
        vh: V2 爆款基因对象。

    Returns:
        ExplosivePoint: V1 爆点对象。
    """
    return ExplosivePoint(
        type=vh.type,
        score=vh.score,
        evidence=vh.evidence,
    )


# ═══════════════════════════════════════════════════════════════════════════
# 2. RewriteSegment ↔ ScriptSegment
# ═══════════════════════════════════════════════════════════════════════════

def rewrite_segment_to_script(seg: RewriteSegment) -> ScriptSegment:
    """V1 RewriteSegment → V2 ScriptSegment。

    字段映射:
        rewritten_text → text
        duration      → duration_sec
        purpose       → segment_type
        keywords      → [] (V1 无此字段，填默认空列表)

    丢弃字段 (V2 不需要):
        index, start, end, original_text, emotion

    Args:
        seg: V1 文案分段。

    Returns:
        ScriptSegment: V2 脚本分段。
    """
    return ScriptSegment(
        text=seg.rewritten_text,
        duration_sec=seg.duration,
        segment_type=seg.purpose,
        keywords=[],  # V1 has no keywords — default empty
    )


def script_to_rewrite_segment(
    script: ScriptSegment,
    index: int = 0,
) -> RewriteSegment:
    """V2 ScriptSegment → V1 RewriteSegment。

    反向映射需要重建 V1 独有字段:
        index  → 由调用方提供 (默认 0)
        start  → 由调用方维护 (默认 0.0)
        end    → start + duration_sec
        original_text → "" (V2 不保留原文)
        emotion → "neutral" (V2 ScriptSegment 无 emotion 字段)

    字段映射:
        text         → rewritten_text
        duration_sec → duration
        segment_type → purpose

    Args:
        script: V2 脚本分段。
        index: 段序号 (V2 无此字段，由调用方指定)。

    Returns:
        RewriteSegment: V1 文案分段。
    """
    return RewriteSegment(
        index=index,
        start=0.0,  # V2 doesn't track absolute time — caller must set
        end=script.duration_sec,
        original_text="",  # V2 doesn't retain original
        rewritten_text=script.text,
        emotion="neutral",  # V2 ScriptSegment has no emotion
        purpose=script.segment_type,
    )


# ═══════════════════════════════════════════════════════════════════════════
# 3. StoryboardScene ↔ ShotSpec
# ═══════════════════════════════════════════════════════════════════════════

def storyboard_scene_to_shot(sc: StoryboardScene) -> ShotSpec:
    """V1 StoryboardScene → V2 ShotSpec。

    字段映射:
        scene_id        → shot_id
        duration        → duration_sec
        shot_type       → shot_type       (identical)
        camera_movement → camera_motion   (rename: movement→motion)
        emotion         → emotion_target  (rename)
        asset_query     → keywords_for_asset_search (str→list[str]: split by space)

    V2 新增字段 (V1 无对应，填默认值):
        asset_path, asset_fallback → ""
        scene_description → ""
        color_temp        → "neutral"
        composition       → "center"

    丢弃字段: subtitle (V2 ShotSpec 无此字段，改为在 scene_description 中保留)

    Args:
        sc: V1 分镜场景。

    Returns:
        ShotSpec: V2 镜头规格。
    """
    # asset_query is a space-separated string in V1, list in V2
    if sc.asset_query.strip():
        keywords = sc.asset_query.strip().split()
    else:
        keywords = []

    return ShotSpec(
        shot_id=sc.scene_id,
        duration_sec=sc.duration,
        shot_type=sc.shot_type,
        camera_motion=sc.camera_movement,
        emotion_target=sc.emotion,
        keywords_for_asset_search=keywords,
        scene_description=sc.subtitle,  # preserve subtitle as scene_description
        asset_path="",
        asset_fallback="",
        color_temp="neutral",
        composition="center",
    )


def shot_to_storyboard_scene(shot: ShotSpec) -> StoryboardScene:
    """V2 ShotSpec → V1 StoryboardScene。

    反向映射:
        shot_id        → scene_id
        duration_sec   → duration
        shot_type      → shot_type       (identical)
        camera_motion  → camera_movement (rename: motion→movement)
        emotion_target → emotion         (rename)
        keywords_for_asset_search → asset_query (list[str]→str: join by space)

    丢弃字段 (V1 不需要):
        asset_path, asset_fallback, scene_description,
        color_temp, composition

    Args:
        shot: V2 镜头规格。

    Returns:
        StoryboardScene: V1 分镜场景。
    """
    return StoryboardScene(
        scene_id=shot.shot_id,
        duration=shot.duration_sec,
        shot_type=shot.shot_type,
        camera_movement=shot.camera_motion,
        subtitle=shot.scene_description,  # restore from scene_description
        asset_query=" ".join(shot.keywords_for_asset_search),
        emotion=shot.emotion_target,
    )


# ═══════════════════════════════════════════════════════════════════════════
# 4. RewriteResult ↔ RewriteOutput
# ═══════════════════════════════════════════════════════════════════════════

def rewrite_result_to_output(result: V1RewriteResult) -> RewriteOutput:
    """V1 RewriteResult → V2 RewriteOutput。

    V1 RewriteResult 聚合了文案 (segments) + 分镜 (storyboard) + 元数据 (metadata)。
    V2 拆分为两个独立对象: RewriteOutput (文案) + Storyboard (分镜)。

    本函数只转换文案部分。分镜部分需单独调用 storyboard_scene_to_shot()。

    字段映射:
        result.title  → output.title
        result.hook   → output.hook
        result.segments → output.segments (逐条转换)

    V2 新增字段 (V1 无对应，填充默认/推断值):
        full_text       → 从 segments[].rewritten_text 拼接
        total_chars     → 计算
        rewrite_method  → "v1_to_v2_adapter"
        original_structure_profile → {}
        speech_rate_chars_per_sec  → 5.0 (默认)

    Args:
        result: V1 最终输出对象。

    Returns:
        RewriteOutput: V2 文案产出对象。
    """
    segments_v2 = [
        rewrite_segment_to_script(seg) for seg in result.segments
    ]
    full_text = "\n".join(seg.text for seg in segments_v2)
    total_chars = sum(len(seg.text) for seg in segments_v2)

    return RewriteOutput(
        full_text=full_text,
        title=result.title,
        hook=result.hook,
        segments=segments_v2,
        total_chars=total_chars,
        rewrite_method="v1_to_v2_adapter",
        original_structure_profile={},
        speech_rate_chars_per_sec=5.0,
    )


def output_to_rewrite_result(
    output: RewriteOutput,
    storyboard_v2: Storyboard | None = None,
) -> V1RewriteResult:
    """V2 RewriteOutput → V1 RewriteResult。

    反向映射需要同时提供 Storyboard (V2) 用于填充 V1 的 storyboard 字段。

    字段映射:
        output.title    → result.title
        output.hook     → result.hook
        output.style    → result.style (V2 RewriteOutput 无此字段，用默认 "口语化")
        output.segments → result.segments (逐条反向转换，需指定 index)
        storyboard_v2.shots → result.storyboard (逐条反向转换)

    Args:
        output: V2 文案产出。
        storyboard_v2: V2 分镜表 (可选)。若不提供，storyboard 字段为空列表。

    Returns:
        V1RewriteResult: V1 最终输出对象。
    """
    segments_v1 = [
        script_to_rewrite_segment(seg, index=i)
        for i, seg in enumerate(output.segments)
    ]

    if storyboard_v2 is not None:
        scenes_v1 = [
            shot_to_storyboard_scene(shot) for shot in storyboard_v2.shots
        ]
    else:
        scenes_v1 = []

    return V1RewriteResult(
        title=output.title,
        hook=output.hook,
        style="口语化",  # V2 RewriteOutput has no style field
        segments=segments_v1,
        storyboard=scenes_v1,
        metadata={
            "rewrite_method": output.rewrite_method,
            "total_chars": output.total_chars,
            "speech_rate_chars_per_sec": output.speech_rate_chars_per_sec,
        },
    )


# ═══════════════════════════════════════════════════════════════════════════
# 5. Batch converters (convenience)
# ═══════════════════════════════════════════════════════════════════════════

def explosive_list_to_viral_report(
    points: list[ExplosivePoint],
    overall_viral_score: float = 0.0,
) -> ViralReport:
    """V1 list[ExplosivePoint] → V2 ViralReport。

    将 V1 structure_parser.parse() 的输出包装为 V2 ViralReport。

    Args:
        points: V1 爆点列表。
        overall_viral_score: 综合爆款评分 (需从 report 提取，默认 0.0)。

    Returns:
        ViralReport: V2 爆款基因报告。
    """
    highlights = [explosive_to_viral(p) for p in points]
    return ViralReport(
        highlights=highlights,
        overall_viral_score=overall_viral_score,
    )


def rewrite_result_extract_storyboard(
    result: V1RewriteResult,
) -> Storyboard:
    """从 V1 RewriteResult 提取 V2 Storyboard。

    V1 RewriteResult.storyboard 是 list[StoryboardScene]，
    需转换为 Storyboard 对象 (含 shots 列表)。

    Args:
        result: V1 最终输出。

    Returns:
        Storyboard: V2 分镜表。
    """
    shots = [
        storyboard_scene_to_shot(sc) for sc in result.storyboard
    ]
    return Storyboard(
        title=result.title,
        shots=shots,
        global_style="v1_to_v2_adapter",
    )


# ═══════════════════════════════════════════════════════════════════════════
# 6. StoryboardRenderer — V2 兼容的最小实现
# ═══════════════════════════════════════════════════════════════════════════

class StoryboardRenderer:
    """V2 StoryboardRenderer 最小实现。

    V1 storyboard.py 无此类。V2 script_gen.py 期望:
        renderer = StoryboardRenderer(output_dir=output_dir)
        files = renderer.save_all(storyboard, output_name)
        # returns {"json": str, "html": str}

    本实现:
        - save_all() → 保存 JSON (Storyboard.to_json()) + 最小 HTML
    """

    def __init__(self, output_dir: str = "outputs/storyboards") -> None:
        """初始化渲染器。

        Args:
            output_dir: 输出目录路径。
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"StoryboardRenderer (V2 stub) 初始化: {self.output_dir}")

    def save_all(
        self,
        storyboard: Storyboard,
        output_name: str = "storyboard",
    ) -> dict[str, str]:
        """保存 JSON + HTML。

        Args:
            storyboard: V2 分镜表对象。
            output_name: 输出文件名 (不含扩展名)。

        Returns:
            {"json": str, "html": str} — 两个输出文件的绝对路径。
        """
        json_path = self._save_json(storyboard, output_name)
        html_path = self._render_html(storyboard, output_name)
        return {"json": json_path, "html": html_path}

    def _save_json(
        self,
        storyboard: Storyboard,
        output_name: str,
    ) -> str:
        """保存 JSON 文件。

        Args:
            storyboard: 分镜表。
            output_name: 文件名。

        Returns:
            JSON 文件绝对路径。
        """
        json_path = self.output_dir / f"{output_name}.json"
        json_path.write_text(
            storyboard.to_json(),
            encoding="utf-8",
        )
        logger.info(f"Storyboard JSON 已保存: {json_path}")
        return str(json_path)

    def _render_html(
        self,
        storyboard: Storyboard,
        output_name: str,
    ) -> str:
        """渲染最小 HTML 文件。

        Args:
            storyboard: 分镜表。
            output_name: 文件名。

        Returns:
            HTML 文件绝对路径。
        """
        shots_html = ""
        for shot in storyboard.shots:
            shots_html += f"""
            <div class="shot" style="border-left:3px solid #e94560;margin:8px 0;padding:8px 12px;background:#1a1a2e;border-radius:6px">
              <strong>#{shot.shot_id}</strong>
              <span style="color:#888"> {shot.shot_type} | {shot.camera_motion} | {shot.duration_sec:.1f}s</span>
              <div style="color:#4fc3f7;margin-top:4px">{shot.scene_description[:80]}</div>
              <div style="color:#ffcc80;font-size:13px">{shot.keywords_for_asset_search[:5]}</div>
            </div>"""

        html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>分镜表 — {storyboard.title}</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:'Microsoft YaHei',sans-serif;background:#0f0f23;color:#e0e0e0;padding:20px}}
.container{{max-width:800px;margin:0 auto}}
h1{{color:#e94560;margin-bottom:4px}}
.meta{{color:#888;font-size:13px;margin-bottom:20px}}
</style>
</head>
<body>
<div class="container">
<h1>{storyboard.title}</h1>
<div class="meta">
  镜头: {storyboard.shot_count} | 时长: {storyboard.duration_total_sec:.1f}s | 风格: {storyboard.global_style}
</div>
{shots_html}
</div>
</body>
</html>"""

        html_path = self.output_dir / f"{output_name}.html"
        html_path.write_text(html, encoding="utf-8")
        logger.info(f"Storyboard HTML 已保存: {html_path}")
        return str(html_path)


# ═══════════════════════════════════════════════════════════════════════════
# Module self-test: round-trip verification
# ═══════════════════════════════════════════════════════════════════════════

def _run_roundtrip_tests() -> int:
    """Run all adapter round-trip tests. Returns number of failures."""
    failures = 0

    # ── Test 1: ExplosivePoint ↔ ViralHighlight ────────────────
    ep = ExplosivePoint(type="hook", score=0.92, evidence="前3秒悬念")
    vh = explosive_to_viral(ep)
    ep2 = viral_to_explosive(vh)
    if ep != ep2:
        logger.error("Test 1 FAIL: ExplosivePoint round-trip")
        failures += 1
    else:
        logger.info("Test 1 PASS: ExplosivePoint ↔ ViralHighlight")

    # ── Test 2: RewriteSegment ↔ ScriptSegment ─────────────────
    seg = RewriteSegment(
        index=0, start=0.0, end=3.0,
        original_text="你知道吗？",
        rewritten_text="告诉你一个秘密！",
        emotion="curiosity", purpose="hook",
    )
    script = rewrite_segment_to_script(seg)
    assert script.text == seg.rewritten_text
    assert script.segment_type == seg.purpose
    assert script.duration_sec == seg.duration
    seg2 = script_to_rewrite_segment(script, index=seg.index)
    # Reverse: some fields differ (original_text, emotion)
    if seg2.rewritten_text != seg.rewritten_text:
        logger.error("Test 2 FAIL: RewriteSegment→ScriptSegment text mismatch")
        failures += 1
    elif seg2.purpose != seg.purpose:
        logger.error("Test 2 FAIL: RewriteSegment→ScriptSegment purpose mismatch")
        failures += 1
    else:
        logger.info("Test 2 PASS: RewriteSegment ↔ ScriptSegment")

    # ── Test 3: StoryboardScene ↔ ShotSpec ─────────────────────
    sc = StoryboardScene(
        scene_id=1, duration=3.0, shot_type="close_up",
        camera_movement="zoom_in", subtitle="告诉你一个秘密",
        asset_query="人物特写 推近 好奇", emotion="curiosity",
    )
    shot = storyboard_scene_to_shot(sc)
    assert shot.shot_id == sc.scene_id
    assert shot.duration_sec == sc.duration
    assert shot.shot_type == sc.shot_type
    assert shot.camera_motion == sc.camera_movement
    assert shot.emotion_target == sc.emotion
    sc2 = shot_to_storyboard_scene(shot)
    if sc2.scene_id != sc.scene_id:
        logger.error("Test 3 FAIL: ShotSpec round-trip scene_id")
        failures += 1
    elif sc2.shot_type != sc.shot_type:
        logger.error("Test 3 FAIL: ShotSpec round-trip shot_type")
        failures += 1
    else:
        logger.info("Test 3 PASS: StoryboardScene ↔ ShotSpec")

    # ── Test 4: RewriteResult ↔ RewriteOutput ──────────────────
    segs_v1 = [
        RewriteSegment(index=0, start=0.0, end=3.0,
                       original_text="a", rewritten_text="A",
                       emotion="curiosity", purpose="hook"),
        RewriteSegment(index=1, start=3.0, end=7.0,
                       original_text="b", rewritten_text="B",
                       emotion="anxiety", purpose="pain_point"),
    ]
    result_v1 = V1RewriteResult(
        title="Test Video", hook="Hook text", style="口语化",
        segments=segs_v1, storyboard=[], metadata={"k": "v"},
    )
    output_v2 = rewrite_result_to_output(result_v1)
    assert output_v2.title == result_v1.title
    assert output_v2.hook == result_v1.hook
    assert len(output_v2.segments) == len(result_v1.segments)
    assert output_v2.total_chars > 0
    # Reverse
    sb_v2 = Storyboard(title="Test", shots=[], global_style="test")
    result_v1_back = output_to_rewrite_result(output_v2, storyboard_v2=sb_v2)
    if result_v1_back.title != result_v1.title:
        logger.error("Test 4 FAIL: RewriteResult round-trip title")
        failures += 1
    elif len(result_v1_back.segments) != len(result_v1.segments):
        logger.error("Test 4 FAIL: RewriteResult round-trip segment count")
        failures += 1
    else:
        logger.info("Test 4 PASS: RewriteResult ↔ RewriteOutput")

    # ── Test 5: Batch converter ─────────────────────────────────
    points = [
        ExplosivePoint(type="hook", score=0.9, evidence="e1"),
        ExplosivePoint(type="pain_point", score=0.7, evidence="e2"),
    ]
    vr = explosive_list_to_viral_report(points, overall_viral_score=82.0)
    assert len(vr.highlights) == 2
    assert vr.overall_viral_score == 82.0
    logger.info("Test 5 PASS: explosive_list_to_viral_report")

    # ── Test 6: StoryboardRenderer ──────────────────────────────
    renderer = StoryboardRenderer(output_dir="/tmp/_test_storyboard")
    shot_v2 = storyboard_scene_to_shot(sc)
    sb = Storyboard(
        title="Test Render", shots=[shot_v2],
        shot_count=1, duration_total_sec=3.0, global_style="test",
    )
    files = renderer.save_all(sb, "test_output")
    assert "json" in files
    assert "html" in files
    assert Path(files["json"]).exists()
    assert Path(files["html"]).exists()
    Path(files["json"]).unlink()
    Path(files["html"]).unlink()
    logger.info("Test 6 PASS: StoryboardRenderer save_all")

    return failures


if __name__ == "__main__":
    logger.info("model_adapter.py round-trip self-test starting...")
    failures = _run_roundtrip_tests()
    if failures == 0:
        logger.info("ALL 6 TESTS PASSED ✓")
    else:
        logger.error(f"{failures} TEST(S) FAILED ✗")
        raise SystemExit(1)
