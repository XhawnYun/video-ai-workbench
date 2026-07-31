"""
Phase 2.5.4: Content Intelligence Agent — report writer.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from loguru import logger

from .models import ContentStrategy


def save_intelligence_report(strategy: ContentStrategy, output_dir: str | Path) -> Path:
    """Save ContentStrategy to JSON."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = output_dir / f"intelligence_report_{ts}.json"
    output_path.write_text(
        json.dumps(strategy.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info(f"Intelligence report saved: {output_path}")
    return output_path


def print_strategy(strategy: ContentStrategy) -> None:
    """Print a human-readable content strategy."""
    width = 70
    print("=" * width)
    print("  CONTENT INTELLIGENCE STRATEGY")
    print("=" * width)
    print(f"  Source: {strategy.source_summary}")
    print()

    _section("TARGET AUDIENCE", strategy.target_audience)
    _section("USER PAIN POINTS", strategy.user_pain_points)
    _section("TOPIC DIRECTION", strategy.topic_direction)
    _section("RECOMMENDED HOOKS", strategy.recommended_hooks)
    _section("RECOMMENDED STRUCTURE", strategy.recommended_structure)
    _section("RECOMMENDED TITLES", strategy.recommended_titles)
    _section("EMOTION STRATEGY", strategy.emotion_strategy)
    _section("COPY STRATEGY", strategy.copy_strategy)

    print("=" * width)


def _section(title: str, items: list[str]) -> None:
    print(f"  ▸ {title}")
    for item in items[:5]:
        print(f"    • {item}")
    print()
