"""
Phase 2.7: Video Understanding Agent — report writer.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from loguru import logger
from .models import VideoBlueprint


def save_video_analysis(bp: VideoBlueprint, output_dir: str | Path | None = None) -> Path:
    if output_dir is None:
        from src.db_path import resolve_output_root
        output_dir = resolve_output_root() / "video_analysis"
    else:
        output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = Path(bp.source_path).stem if bp.source_path else "unknown"
    output_path = output_dir / f"video_analysis_{name}_{ts}.json"
    output_path.write_text(json.dumps(bp.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info(f"Video analysis saved: {output_path}")
    return output_path


def print_analysis(bp: VideoBlueprint) -> None:
    w = 60
    print("=" * w)
    print(f"  VIDEO ANALYSIS: {Path(bp.source_path).name}")
    print("=" * w)
    print(f"  Duration:   {bp.duration_sec:.1f}s  FPS: {bp.fps:.0f}  Resolution: {bp.resolution}")
    print(f"  Hook:       {bp.hook_pattern}")
    print(f"  Shots:      {len(bp.shot_structure)} ({bp.visual_pattern.get('avg_shot_duration','?')}s avg)")
    print(f"  Editing:    tempo={bp.editing_pattern.get('tempo','?')} cut_rate={bp.editing_pattern.get('avg_cut_rate','?')}/s")
    bpm = bp.audio_pattern.get('estimated_bpm')
    bpm_str = f"{bpm}" if bpm is not None else "N/A"
    print(f"  Audio:      has_audio={bp.audio_pattern.get('has_audio')} bpm={bpm_str} confidence={bp.audio_pattern.get('bpm_confidence','?')}")
    print(f"  Subtitle:   {bp.subtitle_style}")
    print()
    if bp.shot_structure:
        print(f"  {'#':<4} {'start':<8} {'end':<8} {'dur':<6} {'type':<10}")
        print(f"  {'-'*36}")
        for s in bp.shot_structure[:10]:
            print(f"  {s['segment']:<4} {s['start_sec']:<8} {s['end_sec']:<8} {s['duration_sec']:<6} {s['shot_type']:<10}")
    print("=" * w)
