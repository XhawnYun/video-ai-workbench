"""
Phase 2.6: Script Generation Agent — report writer.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from loguru import logger
from .models import ScriptSchema


def save_script(script: ScriptSchema, output_dir: str | Path) -> Path:
    """Save a ScriptSchema to JSON."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = output_dir / f"script_{ts}.json"
    output_path.write_text(
        json.dumps(script.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info(f"Script saved: {output_path}")
    return output_path


def print_script(script: ScriptSchema) -> None:
    """Print a human-readable script."""
    w = 60
    print("=" * w)
    print(f"  SCRIPT: {script.title}")
    print("=" * w)
    print(f"  Duration:   {script.duration:.1f}s")
    print(f"  Audience:   {', '.join(script.target_audience[:3])}")
    print(f"  Pain Point: {script.pain_point}")
    print(f"  Hook:       {script.hook}")
    print()
    for scene in script.scenes:
        sid = scene.get("scene_id", "?")
        dur = scene.get("duration_sec", 0)
        st = scene.get("shot_type", "")
        nar = scene.get("narration", "")
        print(f"  [{sid}] {st} {dur:.1f}s — {nar}")
    print()
    print(f"  Voiceover ({len(script.voiceover)} chars)")
    print(f"  Editing: {script.editing_instruction}")
    print(f"  Emotion: {' → '.join(script.emotion_curve)}")
    print(f"  Formula: {script.copy_formula}")
    print("=" * w)
