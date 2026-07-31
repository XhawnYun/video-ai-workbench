"""
Phase 2.5.1: Hot Trend Intelligence Agent — CLI handlers.
"""

from __future__ import annotations

from pathlib import Path

from .collector import MockTrendCollector
from .storage import save_hot_contents, list_hot_contents, export_to_json


def cmd_trend_collect(args) -> None:
    """Collect trending content (mock) and persist."""
    collector = MockTrendCollector()

    print("Fetching trending content (mock)...")
    raw = collector.fetch()
    print(f"  Raw items collected: {len(raw)}")

    normalized = collector.normalize(raw)
    print(f"  Normalized items:    {len(normalized)}")

    count = save_hot_contents(normalized)
    print(f"  Saved to DB:         {count} rows")

    output_path = args.output or "outputs/trends/hot_contents.json"
    export_to_json(normalized, output_path)
    print(f"  JSON exported:       {output_path}")


def cmd_trend_list(args) -> None:
    """List recent trending content from the database."""
    limit = args.limit or 20
    items = list_hot_contents(limit=limit)

    if not items:
        print("(no hot content in database)")
        return

    print(f"{'#':<4} {'platform':<14} {'category':<10} {'title':<40} {'score':<8}")
    print("-" * 80)
    for i, item in enumerate(items, 1):
        metrics = item.get("metrics", {})
        score = metrics.get("trend_score", 0)
        print(f"{i:<4} {item['platform']:<14} {item.get('category',''):<10} "
              f"{item['title'][:38]:<40} {score:<8.1f}")
