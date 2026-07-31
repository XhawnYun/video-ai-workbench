"""
Phase 2.5.5: Content Memory Agent — models.

ContentMemory stores deconstructed viral content patterns for retrieval.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Column, Integer, String, Float, Text, DateTime, JSON
from src.models import Base


class ContentMemory(Base):
    __tablename__ = "content_memories"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source_type = Column(String(32), default="deconstruction", index=True)
    source_file = Column(String(256), default="")

    platform = Column(String(32), index=True)
    title = Column(Text, default="")
    category = Column(String(64), index=True)
    viral_score = Column(Float, default=0.0)

    hook_pattern = Column(String(64), default="")
    content_structure = Column(JSON, default=list)
    emotion_pattern = Column(JSON, default=list)
    pain_point = Column(Text, default="")
    copy_formula = Column(String(128), default="")
    recommendation = Column(Text, default="")

    keywords = Column(JSON, default=list)
    imported_at = Column(DateTime, default=datetime.now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "source_type": self.source_type,
            "platform": self.platform,
            "title": self.title,
            "category": self.category,
            "viral_score": self.viral_score,
            "hook_pattern": self.hook_pattern,
            "content_structure": self.content_structure or [],
            "emotion_pattern": self.emotion_pattern or [],
            "pain_point": self.pain_point,
            "copy_formula": self.copy_formula,
            "recommendation": self.recommendation,
            "keywords": self.keywords or [],
            "imported_at": self.imported_at.isoformat() if self.imported_at else None,
        }
