"""
Phase 2.5.1: Hot Trend Intelligence Agent — data models.

HotContent represents a trending piece of content collected from a platform.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Column, Integer, String, Float, Text, DateTime, JSON
from src.models import Base


class HotContent(Base):
    __tablename__ = "hot_contents"

    id = Column(Integer, primary_key=True, autoincrement=True)
    platform = Column(String(32), nullable=False, index=True)
    title = Column(Text, nullable=False, default="")
    url = Column(String(512), nullable=False, default="")
    author = Column(String(128), default="")
    category = Column(String(64), default="", index=True)
    metrics = Column(JSON, default=dict)
    published_at = Column(DateTime, nullable=True)
    collected_at = Column(DateTime, default=datetime.now)
    raw_data = Column(JSON, default=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "platform": self.platform,
            "title": self.title,
            "url": self.url,
            "author": self.author,
            "category": self.category,
            "metrics": self.metrics or {},
            "published_at": self.published_at.isoformat() if self.published_at else None,
            "collected_at": self.collected_at.isoformat() if self.collected_at else None,
            "raw_data": self.raw_data or {},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HotContent:
        return cls(
            platform=data.get("platform", ""),
            title=data.get("title", ""),
            url=data.get("url", ""),
            author=data.get("author", ""),
            category=data.get("category", ""),
            metrics=data.get("metrics", {}),
            published_at=cls._parse_dt(data.get("published_at")),
            collected_at=cls._parse_dt(data.get("collected_at")) or datetime.now(),
            raw_data=data.get("raw_data", {}),
        )

    @staticmethod
    def _parse_dt(val: Any) -> datetime | None:
        if val is None:
            return None
        if isinstance(val, datetime):
            return val
        try:
            return datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        except (ValueError, TypeError):
            return None

    def __repr__(self) -> str:
        return f"<HotContent id={self.id} platform={self.platform} title={self.title[:30]}>"
