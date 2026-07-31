"""
Phase 2.5.5: Content Memory Agent — retriever.

Keyword-based search over the content_memories table.
"""

from __future__ import annotations

from .database import search_by_keyword


def search_memories(keyword: str, limit: int = 20) -> dict:
    """Search content memories and return formatted results."""
    results = search_by_keyword(keyword, limit=limit)
    return {
        "keyword": keyword,
        "total_hits": len(results),
        "results": results,
    }
