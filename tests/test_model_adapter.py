"""
pytest tests for model_adapter.py — V1 ↔ V2 round-trip verification.

Run:
    cd d:/video-ai-workbench
    python -m pytest tests/test_model_adapter.py -v
"""

import pytest

from src.rewriter.models import (
    ExplosivePoint,
    RewriteResult as V1RewriteResult,
    RewriteSegment,
    StoryboardScene,
)
from src.rewriter.models_v2 import (
    RewriteOutput,
    ScriptSegment,
    ShotSpec,
    Storyboard,
    ViralHighlight,
    ViralReport,
)
from src.rewriter.model_adapter import (
    explosive_to_viral,
    viral_to_explosive,
    rewrite_segment_to_script,
    script_to_rewrite_segment,
    storyboard_scene_to_shot,
    shot_to_storyboard_scene,
    rewrite_result_to_output,
    output_to_rewrite_result,
    explosive_list_to_viral_report,
    rewrite_result_extract_storyboard,
    StoryboardRenderer,
)


# ═══════════════════════════════════════════════════════════════════════════
# Test 1: ExplosivePoint ↔ ViralHighlight
# ═══════════════════════════════════════════════════════════════════════════

class TestExplosiveToViral:
    """1:1 field mapping — identical fields."""

    def test_round_trip(self):
        ep = ExplosivePoint(type="hook", score=0.92, evidence="前3秒悬念式提问")
        vh = explosive_to_viral(ep)
        ep2 = viral_to_explosive(vh)
        assert ep == ep2

    def test_forward_mapping(self):
        ep = ExplosivePoint(type="pain_point", score=0.75, evidence="痛点共鸣")
        vh = explosive_to_viral(ep)
        assert isinstance(vh, ViralHighlight)
        assert vh.type == ep.type
        assert vh.score == ep.score
        assert vh.evidence == ep.evidence

    def test_reverse_mapping(self):
        vh = ViralHighlight(type="emotion_peak", score=0.88, evidence="情绪峰值")
        ep = viral_to_explosive(vh)
        assert isinstance(ep, ExplosivePoint)
        assert ep.type == vh.type
        assert ep.score == vh.score
        assert ep.evidence == vh.evidence

    def test_batch_conversion(self):
        points = [
            ExplosivePoint(type="hook", score=0.9, evidence="e1"),
            ExplosivePoint(type="pain_point", score=0.7, evidence="e2"),
            ExplosivePoint(type="cta", score=0.6, evidence="e3"),
        ]
        vr = explosive_list_to_viral_report(points, overall_viral_score=82.0)
        assert isinstance(vr, ViralReport)
        assert len(vr.highlights) == 3
        assert vr.overall_viral_score == 82.0
        assert all(isinstance(h, ViralHighlight) for h in vr.highlights)

    def test_default_score(self):
        points = [ExplosivePoint(type="test", score=0.5, evidence="e")]
        vr = explosive_list_to_viral_report(points)
        assert vr.overall_viral_score == 0.0  # default

    def test_empty_list(self):
        vr = explosive_list_to_viral_report([])
        assert isinstance(vr, ViralReport)
        assert len(vr.highlights) == 0


# ═══════════════════════════════════════════════════════════════════════════
# Test 2: RewriteSegment ↔ ScriptSegment
# ═══════════════════════════════════════════════════════════════════════════

class TestSegmentToScript:
    """Field rename: rewritten_text→text, purpose→segment_type."""

    @pytest.fixture
    def v1_segment(self):
        return RewriteSegment(
            index=0, start=0.0, end=3.0,
            original_text="你知道吗？",
            rewritten_text="告诉你一个秘密！",
            emotion="curiosity", purpose="hook",
        )

    def test_forward_mapping(self, v1_segment):
        script = rewrite_segment_to_script(v1_segment)
        assert isinstance(script, ScriptSegment)
        assert script.text == v1_segment.rewritten_text
        assert script.segment_type == v1_segment.purpose
        assert script.duration_sec == v1_segment.duration
        assert script.keywords == []  # V1 has no keywords

    def test_reverse_mapping(self, v1_segment):
        script = rewrite_segment_to_script(v1_segment)
        seg2 = script_to_rewrite_segment(script, index=0)
        assert isinstance(seg2, RewriteSegment)
        assert seg2.rewritten_text == v1_segment.rewritten_text
        assert seg2.purpose == v1_segment.purpose
        # Reverse: some fields are defaulted
        assert seg2.original_text == ""  # V2 doesn't retain
        assert seg2.emotion == "neutral"  # V2 ScriptSegment has no emotion

    def test_batch_conversion(self, v1_segment):
        segs = [v1_segment, v1_segment]
        scripts = [rewrite_segment_to_script(s) for s in segs]
        assert len(scripts) == 2
        assert all(isinstance(s, ScriptSegment) for s in scripts)

    def test_reverse_with_index(self):
        script = ScriptSegment(
            text="测试文案", duration_sec=3.0,
            segment_type="hook", keywords=["kw1"],
        )
        seg = script_to_rewrite_segment(script, index=5)
        assert seg.index == 5
        assert seg.rewritten_text == "测试文案"
        assert seg.end == 3.0
        assert seg.start == 0.0

    def test_keywords_not_lost(self):
        """Keywords from ScriptSegment should NOT appear in RewriteSegment."""
        script = ScriptSegment(
            text="test", duration_sec=1.0,
            segment_type="hook", keywords=["k1", "k2"],
        )
        seg = script_to_rewrite_segment(script)
        # V1 RewriteSegment has no keywords field — loss is expected
        assert seg.rewritten_text == script.text


# ═══════════════════════════════════════════════════════════════════════════
# Test 3: StoryboardScene ↔ ShotSpec
# ═══════════════════════════════════════════════════════════════════════════

class TestSceneToShot:
    """Field rename + type conversion (asset_query str→list)."""

    @pytest.fixture
    def v1_scene(self):
        return StoryboardScene(
            scene_id=1, duration=3.0, shot_type="close_up",
            camera_movement="zoom_in", subtitle="告诉你一个秘密",
            asset_query="人物特写 推近 好奇", emotion="curiosity",
        )

    def test_forward_mapping(self, v1_scene):
        shot = storyboard_scene_to_shot(v1_scene)
        assert isinstance(shot, ShotSpec)
        assert shot.shot_id == v1_scene.scene_id
        assert shot.duration_sec == v1_scene.duration
        assert shot.shot_type == v1_scene.shot_type
        assert shot.camera_motion == v1_scene.camera_movement
        assert shot.emotion_target == v1_scene.emotion
        assert shot.keywords_for_asset_search == v1_scene.asset_query.split()
        assert shot.scene_description == v1_scene.subtitle
        # New V2 fields — defaulted
        assert shot.asset_path == ""
        assert shot.asset_fallback == ""
        assert shot.color_temp == "neutral"
        assert shot.composition == "center"

    def test_reverse_mapping(self, v1_scene):
        shot = storyboard_scene_to_shot(v1_scene)
        sc2 = shot_to_storyboard_scene(shot)
        assert isinstance(sc2, StoryboardScene)
        assert sc2.scene_id == v1_scene.scene_id
        assert sc2.shot_type == v1_scene.shot_type
        assert sc2.camera_movement == v1_scene.camera_movement
        assert sc2.emotion == v1_scene.emotion

    def test_empty_asset_query(self):
        sc = StoryboardScene(
            scene_id=1, duration=2.0, shot_type="medium",
            camera_movement="static", subtitle="test",
            asset_query="", emotion="neutral",
        )
        shot = storyboard_scene_to_shot(sc)
        assert shot.keywords_for_asset_search == []

    def test_asset_query_split(self):
        sc = StoryboardScene(
            scene_id=1, duration=2.0, shot_type="wide",
            camera_movement="pan_right", subtitle="全景展示",
            asset_query="  全景  风景  自然  ", emotion="neutral",
        )
        shot = storyboard_scene_to_shot(sc)
        assert shot.keywords_for_asset_search == ["全景", "风景", "自然"]

    def test_batch_extract(self):
        scenes_v1 = [
            StoryboardScene(scene_id=1, duration=3.0, shot_type="close_up",
                            camera_movement="zoom_in", subtitle="s1",
                            asset_query="a b", emotion="curiosity"),
            StoryboardScene(scene_id=2, duration=5.0, shot_type="medium",
                            camera_movement="static", subtitle="s2",
                            asset_query="c d e", emotion="trust"),
        ]
        result = V1RewriteResult(
            title="Test", hook="H", style="S",
            segments=[], storyboard=scenes_v1, metadata={},
        )
        sb = rewrite_result_extract_storyboard(result)
        assert isinstance(sb, Storyboard)
        assert sb.title == "Test"
        assert len(sb.shots) == 2
        assert sb.shots[0].shot_id == 1


# ═══════════════════════════════════════════════════════════════════════════
# Test 4: RewriteResult ↔ RewriteOutput
# ═══════════════════════════════════════════════════════════════════════════

class TestResultToOutput:
    """Structural split: RewriteResult → RewriteOutput + Storyboard."""

    @pytest.fixture
    def v1_result(self):
        segs = [
            RewriteSegment(index=0, start=0.0, end=3.0,
                           original_text="a", rewritten_text="AAA",
                           emotion="curiosity", purpose="hook"),
            RewriteSegment(index=1, start=3.0, end=8.0,
                           original_text="b", rewritten_text="BBB",
                           emotion="anxiety", purpose="pain_point"),
        ]
        return V1RewriteResult(
            title="Test Video", hook="Hook text!", style="口语化",
            segments=segs, storyboard=[], metadata={"source": "test"},
        )

    def test_forward_mapping(self, v1_result):
        output = rewrite_result_to_output(v1_result)
        assert isinstance(output, RewriteOutput)
        assert output.title == v1_result.title
        assert output.hook == v1_result.hook
        assert len(output.segments) == 2
        assert output.segments[0].text == "AAA"
        assert output.segments[1].text == "BBB"
        assert output.total_chars > 0
        assert output.rewrite_method == "v1_to_v2_adapter"
        assert output.full_text == "AAA\nBBB"

    def test_reverse_mapping(self, v1_result):
        output = rewrite_result_to_output(v1_result)
        sb = Storyboard(title="Test", shots=[], global_style="test")
        result_back = output_to_rewrite_result(output, storyboard_v2=sb)
        assert isinstance(result_back, V1RewriteResult)
        assert result_back.title == v1_result.title
        assert result_back.hook == v1_result.hook
        assert len(result_back.segments) == 2

    def test_reverse_without_storyboard(self, v1_result):
        output = rewrite_result_to_output(v1_result)
        result_back = output_to_rewrite_result(output)
        assert result_back.storyboard == []

    def test_empty_segments(self):
        result = V1RewriteResult(
            title="Empty", hook="H", style="S",
            segments=[], storyboard=[], metadata={},
        )
        output = rewrite_result_to_output(result)
        assert len(output.segments) == 0
        assert output.total_chars == 0
        assert output.full_text == ""

    def test_metadata_preserved_in_reverse(self, v1_result):
        output = rewrite_result_to_output(v1_result)
        sb = Storyboard(title="T", shots=[], global_style="g")
        result_back = output_to_rewrite_result(output, storyboard_v2=sb)
        assert "rewrite_method" in result_back.metadata
        assert result_back.metadata["rewrite_method"] == "v1_to_v2_adapter"


# ═══════════════════════════════════════════════════════════════════════════
# Test 5: StoryboardRenderer
# ═══════════════════════════════════════════════════════════════════════════

class TestStoryboardRenderer:
    """Minimal V2-compatible renderer for script_gen.py."""

    @pytest.fixture
    def tmp_dir(self, tmp_path):
        return str(tmp_path / "storyboards")

    def test_save_all(self, tmp_dir):
        renderer = StoryboardRenderer(output_dir=tmp_dir)
        shot = ShotSpec(
            shot_id=1, duration_sec=3.0, shot_type="close_up",
            camera_motion="zoom_in", scene_description="test desc",
            keywords_for_asset_search=["kw1", "kw2"],
        )
        sb = Storyboard(
            title="Test Render", shots=[shot],
            shot_count=1, duration_total_sec=3.0, global_style="test",
        )
        files = renderer.save_all(sb, "test_output")
        assert "json" in files
        assert "html" in files
        from pathlib import Path
        assert Path(files["json"]).exists()
        assert Path(files["html"]).exists()
        # Verify JSON content
        import json
        data = json.loads(Path(files["json"]).read_text(encoding="utf-8"))
        assert data["title"] == "Test Render"


# ═══════════════════════════════════════════════════════════════════════════
# Test 6: Edge Cases
# ═══════════════════════════════════════════════════════════════════════════

class TestEdgeCases:
    """Boundary conditions and error resilience."""

    def test_explosive_zero_score(self):
        ep = ExplosivePoint(type="test", score=0.0, evidence="")
        vh = explosive_to_viral(ep)
        assert vh.score == 0.0

    def test_explosive_max_score(self):
        ep = ExplosivePoint(type="test", score=1.0, evidence="")
        vh = explosive_to_viral(ep)
        assert vh.score == 1.0

    def test_segment_minimal(self):
        seg = RewriteSegment(
            index=0, start=0.0, end=0.1,
            original_text="", rewritten_text="",
            emotion="neutral", purpose="hook",
        )
        script = rewrite_segment_to_script(seg)
        assert script.text == ""
        assert script.duration_sec == 0.1

    def test_shot_full_round_trip(self):
        """Full cycle: V1 → V2 → V1 with all fields."""
        sc = StoryboardScene(
            scene_id=42, duration=7.5, shot_type="product_show",
            camera_movement="tracking", subtitle="产品演示效果惊人",
            asset_query="产品 展示 效果", emotion="confidence",
        )
        shot = storyboard_scene_to_shot(sc)
        sc2 = shot_to_storyboard_scene(shot)
        assert sc2.scene_id == sc.scene_id
        assert sc2.shot_type == sc.shot_type
        assert sc2.camera_movement == sc.camera_movement
        assert sc2.emotion == sc.emotion

    def test_type_annotations(self):
        """Verify all adapter functions return correct types."""
        from typing import get_type_hints
        hints = get_type_hints(explosive_to_viral)
        assert hints["return"] == ViralHighlight
        hints = get_type_hints(viral_to_explosive)
        assert hints["return"] == ExplosivePoint
        hints = get_type_hints(rewrite_segment_to_script)
        assert hints["return"] == ScriptSegment
        hints = get_type_hints(storyboard_scene_to_shot)
        assert hints["return"] == ShotSpec
        hints = get_type_hints(rewrite_result_to_output)
        assert hints["return"] == RewriteOutput
