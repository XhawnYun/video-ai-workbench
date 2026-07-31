"""
Phase 2.5.5: Content Memory Agent — database layer.
"""

from __future__ import annotations

from typing import Any

from loguru import logger
from src.db import get_session, create_tables
from .models import ContentMemory


def ensure_table() -> None:
    create_tables()


def insert_memory(item: dict[str, Any]) -> int | None:
    """Insert a single ContentMemory row. Returns id or None."""
    session = get_session()
    try:
        cm = ContentMemory(
            source_type=item.get("source_type", "deconstruction"),
            source_file=item.get("source_file", ""),
            platform=item.get("platform", ""),
            title=item.get("title", ""),
            category=item.get("category", ""),
            viral_score=float(item.get("viral_score", 0)),
            hook_pattern=item.get("hook_pattern", ""),
            content_structure=item.get("content_structure", []),
            emotion_pattern=item.get("emotion_pattern", []),
            pain_point=item.get("pain_point", ""),
            copy_formula=item.get("copy_formula", ""),
            recommendation=item.get("recommendation", ""),
            keywords=item.get("keywords", []),
        )
        session.add(cm)
        session.commit()
        return cm.id
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def count_memories() -> int:
    session = get_session()
    try:
        return session.query(ContentMemory).count()
    finally:
        session.close()


def search_by_keyword(keyword: str, limit: int = 20) -> list[dict[str, Any]]:
    """Search memories by keyword in title, category, pain_point, or keywords JSON."""
    session = get_session()
    try:
        pattern = f"%{keyword}%"
        rows = (
            session.query(ContentMemory)
            .filter(
                (ContentMemory.title.ilike(pattern))
                | (ContentMemory.category.ilike(pattern))
                | (ContentMemory.pain_point.ilike(pattern))
                | (ContentMemory.hook_pattern.ilike(pattern))
            )
            .order_by(ContentMemory.viral_score.desc())
            .limit(limit)
            .all()
        )
        return [r.to_dict() for r in rows]
    finally:
        session.close()


def list_all(limit: int = 50) -> list[dict[str, Any]]:
    session = get_session()
    try:
        rows = (
            session.query(ContentMemory)
            .order_by(ContentMemory.imported_at.desc())
            .limit(limit)
            .all()
        )
        return [r.to_dict() for r in rows]
    finally:
        session.close()
