"""
Phase 2.5.5: Content Memory Agent — report writer.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from loguru import logger
from .database import list_all


def export_memories(output_path: str | Path) -> Path:
    """Export all memories to JSON."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    items = list_all(limit=1000)
    payload = {
        "exported_at": datetime.now().isoformat(),
        "total": len(items),
        "items": items,
    }
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info(f"Exported {len(items)} memories to {output_path}")
    return output_path


def print_search_results(results: dict) -> None:
    """Print search results in tabular format."""
    kw = results["keyword"]
    hits = results["total_hits"]
    print(f"Search: '{kw}' → {hits} hit(s)")
    if hits == 0:
        return
    print()
    print(f"{'#':<4} {'score':<8} {'platform':<14} {'category':<10} {'hook':<12} {'title':<36}")
    print("-" * 88)
    for i, item in enumerate(results["results"], 1):
        print(f"{i:<4} {item.get('viral_score',0):<8.1f} {item.get('platform',''):<14} "
              f"{item.get('category',''):<10} {item.get('hook_pattern',''):<12} "
              f"{item.get('title','')[:34]:<36}")


def print_memory_stats() -> None:
    from .database import count_memories
    total = count_memories()
    print(f"Content Memories: {total} entries")
