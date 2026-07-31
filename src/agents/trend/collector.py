"""
Phase 2.5.1: Hot Trend Intelligence Agent — collectors.

BaseCollector: abstract interface for trend data collection.
MockTrendCollector: generates 10 sample hot content items for testing.
"""

from __future__ import annotations

import random
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from typing import Any


class BaseCollector(ABC):
    """Abstract collector interface. Subclasses implement fetch() and normalize()."""

    @abstractmethod
    def fetch(self) -> list[dict[str, Any]]:
        """Retrieve raw trending content from a data source."""

    @abstractmethod
    def normalize(self, raw_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Normalize raw items into the standard HotContent dict format."""


class MockTrendCollector(BaseCollector):
    """Generates 10 mock trending content items for testing and development.

    Not connected to any real platform API. No scraping.
    """

    MOCK_CATEGORIES = ["科技", "旅行", "美食", "健身", "数码", "文旅"]
    MOCK_PLATFORMS = ["douyin", "xiaohongshu", "kuaishou"]
    MOCK_AUTHORS = ["科技小明", "旅行达人Lily", "美食探店王", "健身教练Leo",
                    "数码评测室", "文旅种草机", "旅行日记", "摄影老张",
                    "户外探险家", "快讯先锋"]

    def fetch(self) -> list[dict[str, Any]]:
        """Generate 10 mock trending items."""
        now = datetime.now()
        items = []
        for i in range(10):
            platform = random.choice(self.MOCK_PLATFORMS)
            category = random.choice(self.MOCK_CATEGORIES)
            author = random.choice(self.MOCK_AUTHORS)
            rank = i + 1

            items.append({
                "rank": rank,
                "platform": platform,
                "title": f"[Mock] #{rank} {category}热门内容 — {author}",
                "url": f"https://{platform}.com/trending/item_{rank}",
                "author": author,
                "category": category,
                "raw_metrics": {
                    "views": random.randint(5000, 500000),
                    "likes": random.randint(100, 50000),
                    "comments": random.randint(10, 5000),
                    "shares": random.randint(5, 2000),
                    "trend_score": round(random.uniform(0.5, 9.9), 1),
                },
                "published_at": (now - timedelta(hours=random.randint(1, 48))).isoformat(),
                "collected_at": now.isoformat(),
                "source": "mock_collector_v1",
            })
        return items

    def normalize(self, raw_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Normalize raw mock data into standard HotContent dicts."""
        normalized = []
        for raw in raw_items:
            normalized.append({
                "platform": raw.get("platform", ""),
                "title": raw.get("title", ""),
                "url": raw.get("url", ""),
                "author": raw.get("author", ""),
                "category": raw.get("category", ""),
                "metrics": {
                    "views": raw.get("raw_metrics", {}).get("views", 0),
                    "likes": raw.get("raw_metrics", {}).get("likes", 0),
                    "comments": raw.get("raw_metrics", {}).get("comments", 0),
                    "shares": raw.get("raw_metrics", {}).get("shares", 0),
                    "trend_score": raw.get("raw_metrics", {}).get("trend_score", 0),
                },
                "published_at": raw.get("published_at"),
                "collected_at": raw.get("collected_at"),
                "raw_data": raw,
            })
        return normalized
