"""
Analysis engine entry point — orchestrates all analysis modules.

Pipeline (12 steps):
  1. Scene detection    2. Visual analysis     3. Audio analysis
  4. Script analysis    5. Speech rate         6. Editing analysis
  7. Hook analysis      8. Emotion curve       9. Multimodal fusion
 10. Viral formula     11. Platform scoring   12. Report generation

Supports both synchronous and async (task-based) execution via TaskManager.

CLI:
    # Sync mode (original)
    python -m src.analyzer.run --input video.mp4

    # Async mode — create task, return task_id immediately
    python -m src.analyzer.run --input video.mp4 --task-id

    # Query task status
    python -m src.analyzer.run --status <task_id>

    # Create task and wait for completion
    python -m src.analyzer.run --input video.mp4 --task-id --wait
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Optional

from loguru import logger

from src.config import get_config
from src.rewriter.data_models import AnalysisReport

from .task_manager import TaskManager, get_task_manager


# ═══════════════════════════════════════════════════════════════════════════
# Step 1: Scene Detection
# ═══════════════════════════════════════════════════════════════════════════

def step_scene_detection(
    video_path: str | Path,
    threshold: float = 30.0,
    min_duration: float = 0.5,
) -> list[dict[str, Any]]:
    """Detect scene boundaries in video.

    Args:
        video_path: Path to video file.
        threshold: PySceneDetect threshold.
        min_duration: Minimum scene duration in seconds.

    Returns:
        List of scene dicts with scene_id, start_sec, end_sec, duration_sec.
    """
    logger.info("[1/12] Scene detection...")
    from .scene import SceneDetector
    detector = SceneDetector(threshold=threshold, min_scene_duration=min_duration)
    scenes = detector.detect(str(video_path))
    logger.info(f"  -> {len(scenes)} shots detected")
    return scenes


# ═══════════════════════════════════════════════════════════════════════════
# Step 2: Visual Analysis
# ═══════════════════════════════════════════════════════════════════════════

def step_visual_analysis(
    video_path: str | Path,
    scenes: list[dict[str, Any]],
    sample_interval: float = 0.5,
) -> list[dict[str, Any]]:
    """Analyze visual features for each scene.

    Args:
        video_path: Path to video file.
        scenes: Scene list from step 1.
        sample_interval: Frame sampling interval in seconds.

    Returns:
        List of visual analysis dicts per scene.
    """
    logger.info("[2/12] Visual analysis...")
    from .visual import analyze_scenes
    results = analyze_scenes(str(video_path), scenes, sample_interval=sample_interval)
    logger.info(f"  -> {len(results)} scenes analyzed")
    return results


# ═══════════════════════════════════════════════════════════════════════════
# Step 3: Audio Analysis
# ═══════════════════════════════════════════════════════════════════════════

def step_audio_analysis(
    video_path: str | Path,
    skip_demucs: bool = False,
) -> dict[str, Any]:
    """Extract audio features: BGM detection, voice gender, SFX events.

    Args:
        video_path: Path to video file.
        skip_demucs: Use HPSS fallback instead of demucs.

    Returns:
        Audio analysis dict (has_bgm, bgm_genre, voice_gender, sfx_events, vocals_path).
    """
    logger.info("[3/12] Audio analysis...")
    cfg = get_config()
    from .audio import AudioAnalyzer
    analyzer = AudioAnalyzer(
        demucs_model=cfg.analyzer.demucs_model,
        device=cfg.analyzer.whisper_device,
    )
    if skip_demucs:
        analyzer._demucs_separate = analyzer._hpss_separate
    result = analyzer.analyze(str(video_path))
    logger.info(f"  -> BGM: {'yes' if result.get('has_bgm') else 'no'}, "
                f"voice: {result.get('voice_gender', 'none')}")
    return result


# ═══════════════════════════════════════════════════════════════════════════
# Step 4: Script Analysis (Whisper transcription)
# ═══════════════════════════════════════════════════════════════════════════

def step_script_analysis(
    audio_path: str | Path,
    whisper_model: str = "medium",
    device: str = "cpu",
    compute_type: str = "int8",
    skip_whisper: bool = False,
) -> dict[str, Any]:
    """Transcribe speech to text with word-level timestamps.

    Args:
        audio_path: Path to audio file (or video with audio track).
        whisper_model: faster-whisper model size.
        device: cpu / cuda.
        compute_type: float32 / float16 / int8.
        skip_whisper: Return empty dict without transcribing.

    Returns:
        Script dict (full_text, segments, structure, language, top_keywords).
    """
    default = {"full_text": "", "segments": [], "structure": {},
               "language": "zh", "speech_rate_chars_per_sec": 0.0, "top_keywords": []}

    if skip_whisper:
        logger.info("[4/12] Script analysis — skipped")
        return default

    logger.info("[4/12] Script analysis...")
    try:
        from .script import ScriptAnalyzer
        analyzer = ScriptAnalyzer(
            whisper_model=whisper_model, device=device, compute_type=compute_type,
        )
        result = analyzer.full_analysis(str(audio_path))
        logger.info(f"  -> {len(result.get('full_text', ''))} chars, "
                    f"{len(result.get('segments', []))} segments")
        return result
    except Exception as e:
        logger.warning(f"Script analysis failed (skipping): {e}")
        return default


# ═══════════════════════════════════════════════════════════════════════════
# Step 5: Speech Rate Analysis
# ═══════════════════════════════════════════════════════════════════════════

def step_speech_rate_analysis(
    script_result: dict[str, Any],
) -> Any:  # SpeechRateResult
    """Analyze speech rate, density, and pause patterns.

    Args:
        script_result: Script analysis output from step 4.

    Returns:
        SpeechRateResult object (chars_per_second, speech_density, pause_ratio).
    """
    logger.info("[5/12] Speech rate analysis...")
    from .speech_rate import SpeechRateAnalyzer
    analyzer = SpeechRateAnalyzer()
    result = analyzer.analyze(script_result)
    logger.info(f"  -> {result.chars_per_second} chars/s, density={result.speech_density}")
    return result


# ═══════════════════════════════════════════════════════════════════════════
# Step 6: Editing Rhythm Analysis
# ═══════════════════════════════════════════════════════════════════════════

def step_editing_analysis(
    video_path: str | Path,
    scenes: list[dict[str, Any]],
) -> dict[str, Any]:
    """Analyze editing rhythm: shot count, avg duration, transitions.

    Args:
        video_path: Path to video file.
        scenes: Scene list from step 1.

    Returns:
        Editing dict (shot_count, avg_shot_duration_sec, transitions, tempo_variance).
    """
    logger.info("[6/12] Editing rhythm analysis...")
    from .editing import EditingAnalyzer
    analyzer = EditingAnalyzer()
    result = analyzer.analyze(str(video_path), scenes)
    logger.info(f"  -> avg {result.get('avg_shot_duration_sec', 0)}s/shot, "
                f"{result.get('shot_count', 0)} shots")
    return result


# ═══════════════════════════════════════════════════════════════════════════
# Step 7: Hook Pattern Classification
# ═══════════════════════════════════════════════════════════════════════════

def step_hook_analysis(
    script_result: dict[str, Any],
    scenes: list[dict[str, Any]],
) -> dict[str, Any]:
    """Classify the opening hook pattern.

    Args:
        script_result: Script analysis from step 4.
        scenes: Scene list from step 1.

    Returns:
        Hook dict (type, score, reasons, all_scores).
    """
    logger.info("[7/12] Hook pattern classification...")
    from .hook import HookAnalyzer
    analyzer = HookAnalyzer()
    result = analyzer.analyze(script_result, scenes)
    logger.info(f"  -> {result['type']} (confidence: {result['score']:.2f})")
    return result


# ═══════════════════════════════════════════════════════════════════════════
# Step 8: Emotion Curve Analysis
# ═══════════════════════════════════════════════════════════════════════════

def step_emotion_analysis(
    script_result: dict[str, Any],
    editing_result: dict[str, Any],
    scenes: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Generate emotion curve and summary.

    Args:
        script_result: Script analysis from step 4.
        editing_result: Editing analysis from step 6.
        scenes: Scene list from step 1.

    Returns:
        (emotion_curve, emotion_summary) tuple.
    """
    logger.info("[8/12] Emotion curve analysis...")
    from .emotion import EmotionAnalyzer
    duration_sec = sum(s.get("duration_sec", 0) for s in scenes)
    analyzer = EmotionAnalyzer()
    curve = analyzer.analyze(
        script_result=script_result, editing_result=editing_result, duration_sec=duration_sec,
    )
    summary = analyzer.summarize(curve)
    logger.info(f"  -> dominant: {summary['dominant_emotion']}, intensity: {summary['avg_intensity']:.2f}")
    return curve, summary


# ═══════════════════════════════════════════════════════════════════════════
# Step 9: Multimodal Fusion
# ═══════════════════════════════════════════════════════════════════════════

def step_multimodal_fusion(
    script_result: dict[str, Any],
    audio_result: dict[str, Any],
    visual_results: list[dict[str, Any]],
    editing_result: dict[str, Any],
    emotion_summary: dict[str, Any],
) -> dict[str, Any]:
    """Fuse all modalities into a unified analysis.

    Args:
        script_result, audio_result, visual_results, editing_result, emotion_summary:
            Outputs from prior steps.

    Returns:
        Multimodal fusion dict (fusion_score, recommendations).
    """
    logger.info("[9/12] Multimodal fusion...")
    from .multimodal import MultimodalFusionEngine
    engine = MultimodalFusionEngine()
    result = engine.fuse(
        script_result=script_result, audio_result=audio_result,
        visual_result=visual_results, editing_result=editing_result,
        emotion_result=emotion_summary,
    )
    logger.info(f"  -> fusion score: {result['fusion_score']:.2f}")
    return result


# ═══════════════════════════════════════════════════════════════════════════
# Step 10: Viral Formula Synthesis
# ═══════════════════════════════════════════════════════════════════════════

def step_viral_formula(
    script_result: dict[str, Any],
    audio_result: dict[str, Any],
    editing_result: dict[str, Any],
    visual_results: list[dict[str, Any]],
    emotion_summary: dict[str, Any],
    hook_result: dict[str, Any],
) -> dict[str, Any]:
    """Synthesize viral formula from all dimensions.

    Args:
        Outputs from prior steps.

    Returns:
        Viral formula dict (viral_score, hook, emotion, editing, replicable_elements).
    """
    logger.info("[10/12] Viral formula synthesis...")
    from .viral_formula import ViralFormulaEngine
    engine = ViralFormulaEngine()
    result = engine.synthesize(
        script_result=script_result, audio_result=audio_result,
        editing_result=editing_result, visual_result=visual_results,
        emotion_result=emotion_summary, hook_result=hook_result,
    )
    logger.info(f"  -> formula score: {result['viral_score']:.1f}")
    return result


# ═══════════════════════════════════════════════════════════════════════════
# Step 11: Platform Scoring
# ═══════════════════════════════════════════════════════════════════════════

def step_platform_scoring(
    duration_sec: float,
    script_result: dict[str, Any],
    editing_result: dict[str, Any],
    audio_result: dict[str, Any],
    emotion_summary: dict[str, Any],
) -> dict[str, Any]:
    """Score video suitability for Douyin, XHS, Kuaishou.

    Args:
        duration_sec: Total video duration.
        Others: Outputs from prior steps.

    Returns:
        Platform dict (best_platform, best_score, douyin, xiaohongshu, kuaishou scores).
    """
    logger.info("[11/12] Platform suitability scoring...")
    from .platform import PlatformAnalyzer
    analyzer = PlatformAnalyzer()
    result = analyzer.analyze(
        duration_sec=duration_sec, script_result=script_result,
        editing_result=editing_result, audio_result=audio_result,
        emotion_result=emotion_summary,
    )
    logger.info(f"  -> best platform: {result['best_platform']}")
    return result


# ═══════════════════════════════════════════════════════════════════════════
# Step 12: Report Generation
# ═══════════════════════════════════════════════════════════════════════════

def step_report_generation(
    video_path: str | Path,
    scenes: list[dict[str, Any]],
    visual_results: list[dict[str, Any]],
    audio_result: dict[str, Any],
    script_result: dict[str, Any],
    editing_result: dict[str, Any],
    emotion_curve: list[dict[str, Any]],
    emotion_summary: dict[str, Any],
    hook_result: dict[str, Any],
    multimodal_result: dict[str, Any],
    viral_formula: dict[str, Any],
    platform_result: dict[str, Any],
    speech_result: Any,
    output_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Generate full analysis report (JSON + HTML + radar).

    Args:
        All prior step outputs.

    Returns:
        Full report dict with meta, scenes, scores, report_files paths.
    """
    logger.info("[12/12] Generating report files...")
    from .report import generate_report

    full_report = generate_report(
        video_path=str(video_path),
        scenes=scenes,
        visual_results=visual_results,
        audio_result=audio_result,
        script_result=script_result,
        editing_result=editing_result,
        emotion_curve=emotion_curve,
        emotion_summary=emotion_summary,
        hook_result=hook_result,
        multimodal_result=multimodal_result,
        viral_formula=viral_formula,
        platform_result=platform_result,
        speech_result=speech_result.to_dict() if hasattr(speech_result, "to_dict") else speech_result,
        output_dir=str(output_dir) if output_dir else None,
    )
    overall = full_report.get("viral_factors", {}).get("overall_score", 0)
    logger.info(f"  -> Overall score: {overall}/100")
    return full_report


# ═══════════════════════════════════════════════════════════════════════════
# Orchestrator: analyze_video (supports sync + async via task_id)
# ═══════════════════════════════════════════════════════════════════════════

def analyze_video(
    video_path: str | Path,
    output_dir: Optional[str] = None,
    skip_whisper: bool = False,
    skip_demucs: bool = False,
    sample_interval: float = 0.5,
    scene_threshold: float = 30.0,
    min_scene_duration: float = 0.5,
    task_id: Optional[str] = None,
) -> AnalysisReport | str:
    """Run complete AI video breakdown analysis.

    When task_id is provided:
        - Updates task progress via TaskManager after each step.
        - On completion, stores result in task DB.
        - Returns the task_id string.
        - On failure, stores error and re-raises.

    When task_id is None:
        - Synchronous execution (original behavior).
        - Returns AnalysisReport dataclass.

    Args:
        video_path: Path to the video file.
        output_dir: Report output directory.
        skip_whisper: Skip speech recognition.
        skip_demucs: Use HPSS fallback.
        sample_interval: Visual frame sampling interval.
        scene_threshold: Scene detection threshold.
        min_scene_duration: Minimum scene duration.
        task_id: Optional task ID for async execution.

    Returns:
        AnalysisReport (sync) or task_id string (async).
    """
    cfg = get_config()
    video_path = Path(video_path)
    is_async = task_id is not None
    mgr: Optional[TaskManager] = None

    if not video_path.exists():
        raise FileNotFoundError(f"Video file not found: {video_path}")

    if output_dir is None:
        output_dir = str(Path(cfg.paths.outputs_dir) / "reports")

    if is_async:
        mgr = TaskManager()
        # Always create (or re-create) task with the exact requested ID.
        # INSERT OR REPLACE ensures idempotency — safe to call multiple times.
        mgr.create_task(video_path, task_id=task_id)
        mgr.update_progress(task_id, 0)
        logger.info(f"[Task {task_id}] Async analysis started")

    def _progress(pct: int) -> None:
        if is_async and mgr and task_id:
            mgr.update_progress(task_id, pct)

    logger.info("=" * 55)
    logger.info(f"Video AI Breakdown: {video_path.name}" + (f" [Task {task_id}]" if is_async else ""))
    logger.info("=" * 55)

    try:
        _progress(5)
        scenes = step_scene_detection(video_path, scene_threshold, min_scene_duration)

        _progress(10)
        visual_results = step_visual_analysis(video_path, scenes, sample_interval)

        _progress(20)
        audio_result = step_audio_analysis(video_path, skip_demucs)

        _progress(30)
        vocab_path = audio_result.get("vocals_path", "")
        audio_for_transcribe = vocab_path or str(video_path)
        script_result = step_script_analysis(
            audio_for_transcribe,
            whisper_model=cfg.analyzer.whisper_model,
            device=cfg.analyzer.whisper_device,
            compute_type=cfg.analyzer.whisper_compute_type,
            skip_whisper=skip_whisper,
        )

        _progress(40)
        speech_result = step_speech_rate_analysis(script_result)

        _progress(50)
        editing_result = step_editing_analysis(video_path, scenes)

        _progress(55)
        hook_result = step_hook_analysis(script_result, scenes)

        _progress(60)
        emotion_curve, emotion_summary = step_emotion_analysis(
            script_result, editing_result, scenes,
        )

        _progress(70)
        multimodal_result = step_multimodal_fusion(
            script_result, audio_result, visual_results, editing_result, emotion_summary,
        )

        _progress(80)
        viral_formula = step_viral_formula(
            script_result, audio_result, editing_result, visual_results,
            emotion_summary, hook_result,
        )

        duration_sec = sum(s.get("duration_sec", 0) for s in scenes)
        _progress(85)
        platform_result = step_platform_scoring(
            duration_sec, script_result, editing_result, audio_result, emotion_summary,
        )

        _progress(90)
        full_report = step_report_generation(
            video_path, scenes, visual_results, audio_result, script_result,
            editing_result, emotion_curve, emotion_summary, hook_result,
            multimodal_result, viral_formula, platform_result, speech_result, output_dir,
        )

        _progress(95)
        report = AnalysisReport(
            meta=full_report.get("meta", {}),
            scenes=full_report.get("scenes", []),
            visual=visual_results,
            audio=audio_result,
            editing=editing_result,
            script=script_result,
            hook=hook_result,
            emotion_curve=emotion_curve,
            viral_formula=viral_formula,
            platform=platform_result,
            speech_rate=speech_result.to_dict() if hasattr(speech_result, "to_dict") else speech_result,
            scores=full_report.get("viral_factors", {}),
        )

        _progress(100)

        overall = full_report.get("viral_factors", {}).get("overall_score", 0)
        report_files = full_report.get("report_files", {})

        logger.info("=" * 55)
        logger.info(f"Analysis complete! Overall score: {overall}/100")
        for key, path in report_files.items():
            if path:
                logger.info(f"  {key}: {path}")
        logger.info("=" * 55)

        if is_async and mgr and task_id:
            mgr.update_result(task_id, report.to_dict())
            logger.info(f"[Task {task_id}] Completed and stored")
            return task_id  # type: ignore[return-value]

        return report

    except Exception as exc:
        logger.exception(f"Analysis failed: {exc}")
        if is_async and mgr and task_id:
            mgr.update_error(task_id, str(exc))
            return task_id  # type: ignore[return-value]
        raise


# ═══════════════════════════════════════════════════════════════════════════
# CLI Entry Point
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logger.remove()
    logger.add(
        sys.stderr, level="INFO",
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
        colorize=True,
    )

    parser = argparse.ArgumentParser(
        description="AI Video Breakdown — complete analysis pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python -m src.analyzer.run --input video.mp4
  python -m src.analyzer.run --input video.mp4 --task-id
  python -m src.analyzer.run --input video.mp4 --task-id --wait
  python -m src.analyzer.run --status abc123def456
  python -m src.analyzer.run --input video.mp4 --skip-whisper --json-only
        """,
    )
    parser.add_argument("--input", "-i", default=None,
                        help="Input video path (not required for --status)")
    parser.add_argument("--output-dir", "-o", default=None,
                        help="Report output directory")
    parser.add_argument("--skip-whisper", action="store_true",
                        help="Skip Whisper speech recognition (fast mode)")
    parser.add_argument("--skip-demucs", action="store_true",
                        help="Skip demucs source separation")
    parser.add_argument("--sample-interval", type=float, default=0.5,
                        help="Frame sampling interval (default: 0.5s)")
    parser.add_argument("--scene-threshold", "-t", type=float, default=30.0,
                        help="Scene detection threshold (default: 30.0)")
    parser.add_argument("--min-scene-duration", "-m", type=float, default=0.5,
                        help="Minimum scene duration (default: 0.5s)")
    parser.add_argument("--json-only", action="store_true",
                        help="Output JSON only (sync mode)")

    # ── Async / Task Management ──────────────────────────────────
    parser.add_argument("--task-id", type=str, default=None, metavar="TASK_ID",
                        help="Create/use task with this ID (async mode)")
    parser.add_argument("--status", type=str, default=None, metavar="TASK_ID",
                        help="Query status of an existing task")
    parser.add_argument("--wait", action="store_true",
                        help="Wait for task completion (use with --task-id)")

    args = parser.parse_args()

    # ── Mode: Query task status ──────────────────────────────────
    if args.status:
        mgr = TaskManager()
        task = mgr.get_task(args.status)
        if task is None:
            print(f"Task not found: {args.status}")
            sys.exit(1)

        bar_len = 30
        pct = task.get("progress", 0)
        filled = int(pct / 100 * bar_len)
        bar = "█" * filled + "░" * (bar_len - filled)

        print(f"Task:     {task['task_id']}")
        print(f"Status:   {task['status']}")
        print(f"Progress: [{bar}] {pct}%")
        print(f"Video:    {task['video_path']}")
        print(f"Created:  {task['created_at'][:19]}")
        if task.get("error"):
            print(f"Error:    {task['error'][:200]}")
        if task.get("report_paths"):
            print(f"Reports:  {task['report_paths']}")
        if isinstance(task.get("result"), dict):
            scores = task["result"].get("scores", {})
            if scores:
                print(f"Score:    {scores.get('overall_score', 'N/A')}/100")
        sys.exit(0)

    # ── Mode: Create/run task ────────────────────────────────────
    if not args.input:
        parser.error("--input is required (unless using --status)")

    if args.task_id:
        # Async mode — use the provided task ID
        mgr = TaskManager()
        task_id = mgr.create_task(args.input, task_id=args.task_id)

        if args.wait:
            # Block until complete
            print(f"Task created: {task_id} — waiting for completion...")
            try:
                analyze_video(
                    video_path=args.input, output_dir=args.output_dir,
                    skip_whisper=args.skip_whisper, skip_demucs=args.skip_demucs,
                    sample_interval=args.sample_interval,
                    scene_threshold=args.scene_threshold,
                    min_scene_duration=args.min_scene_duration,
                    task_id=task_id,
                )
                task = mgr.get_task(task_id)
                scores = {}
                if task and isinstance(task.get("result"), dict):
                    scores = task["result"].get("scores", {})
                print(f"\nTask {task_id} completed. Score: {scores.get('overall_score', 'N/A')}/100")
            except Exception as e:
                print(f"Task {task_id} failed: {e}")
                sys.exit(1)
        else:
            # Fire-and-forget: print task_id, let worker pick it up
            print(json.dumps({"task_id": task_id, "status": "pending"}))
            print(f"\nRun worker to process: python -m src.analyzer.worker")
            print(f"Check status: python -m src.analyzer.run --status {task_id}")
    else:
        # ── Mode: Synchronous (original behavior) ────────────────
        if args.json_only:
            logger.remove()

        try:
            report = analyze_video(
                video_path=args.input, output_dir=args.output_dir,
                skip_whisper=args.skip_whisper, skip_demucs=args.skip_demucs,
                sample_interval=args.sample_interval,
                scene_threshold=args.scene_threshold,
                min_scene_duration=args.min_scene_duration,
            )

            if args.json_only:
                json_str = json.dumps(report.to_dict(), ensure_ascii=False, indent=2, default=str)
                sys.stdout.reconfigure(encoding="utf-8") if hasattr(sys.stdout, "reconfigure") else None
                sys.stdout.write(json_str + "\n")

        except FileNotFoundError as e:
            logger.error(str(e))
            sys.exit(1)
        except KeyboardInterrupt:
            logger.warning("Analysis interrupted by user")
            sys.exit(130)
        except Exception as e:
            logger.exception(f"Analysis failed: {e}")
            sys.exit(1)
