"""
Phase 2.5.4: Content Intelligence Agent — insight extraction.

Reads viral reports and deconstruction reports from disk,
extracts aggregate patterns across all analyzed content.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from loguru import logger


def _resolve_default_dir(subdir: str) -> Path:
    """Resolve a default report directory under the unified output root."""
    from src.db_path import resolve_output_root
    return resolve_output_root() / subdir


def _find_latest_json(directory: Path) -> dict[str, Any] | None:
    """Find the most recent JSON report in a directory."""
    if not directory.exists():
        return None
    files = sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for fp in files:
        try:
            return json.loads(fp.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
        except (json.JSONDecodeError, OSError):
            continue
    return None


def load_viral_data(viral_dir: Path | None = None) -> dict[str, Any]:
    """Load the latest viral analysis report."""
    d = _find_latest_json(viral_dir or _resolve_default_dir("viral_reports"))
    return d or {"analyses": [], "total_analyzed": 0}


def load_deconstruction_data(decon_dir: Path | None = None) -> dict[str, Any]:
    """Load the latest deconstruction report."""
    d = _find_latest_json(decon_dir or _resolve_default_dir("deconstruction_reports"))
    return d or {"blueprints": [], "total_deconstructed": 0}


def extract_insights(
    viral_data: dict[str, Any],
    decon_data: dict[str, Any],
) -> dict[str, Any]:
    """Extract aggregate insights from viral + deconstruction data.

    Returns a dict with counts, top patterns, and recommendations.
    """
    analyses = viral_data.get("analyses", [])
    blueprints = decon_data.get("blueprints", [])

    if not analyses and not blueprints:
        return {
            "source_count": 0,
            "top_categories": [],
            "top_platforms": [],
            "top_hooks": [],
            "avg_viral_score": 0,
            "top_pain_points": [],
            "top_emotions": [],
            "top_structures": [],
            "top_copy_formulas": [],
        }

    # Category and platform distribution
    categories = Counter(a.get("category", "") for a in analyses if a.get("category"))
    platforms = Counter(a.get("platform", "") for a in analyses if a.get("platform"))
    avg_viral = viral_data.get("avg_viral_score", 0)

    # Deconstruction patterns
    hooks = Counter(bp.get("hook_pattern", "") for bp in blueprints if bp.get("hook_pattern"))
    pain_points = Counter(bp.get("pain_point", "") for bp in blueprints if bp.get("pain_point"))
    structures = Counter(
        "→".join(bp.get("content_structure", [])) for bp in blueprints if bp.get("content_structure"))
    copy_formulas = Counter(bp.get("copy_formula", "") for bp in blueprints if bp.get("copy_formula"))

    # Emotions (flattened)
    all_emotions: list[str] = []
    for bp in blueprints:
        all_emotions.extend(bp.get("emotion_pattern", []))
    emotions = Counter(all_emotions)

    return {
        "source_count": len(analyses),
        "top_categories": categories.most_common(3),
        "top_platforms": platforms.most_common(3),
        "top_hooks": hooks.most_common(3),
        "avg_viral_score": avg_viral,
        "top_pain_points": pain_points.most_common(3),
        "top_emotions": emotions.most_common(5),
        "top_structures": structures.most_common(3),
        "top_copy_formulas": copy_formulas.most_common(3),
    }
