"""
Phase 2.5.1: Hot Trend Intelligence Agent — storage layer.

Persists hot content to SQLite and exports to JSON.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from loguru import logger
from src.db import get_session, create_tables
from .models import HotContent


def ensure_table() -> None:
    """Ensure hot_contents table exists in the database (idempotent)."""
    create_tables()


def save_hot_contents(items: list[dict[str, Any]]) -> int:
    """Persist a list of normalized HotContent dicts to the database.

    Returns the number of rows inserted.
    """
    ensure_table()
    session = get_session()
    count = 0
    try:
        for item in items:
            hc = HotContent.from_dict(item)
            session.add(hc)
            count += 1
        session.commit()
        logger.info(f"Saved {count} hot content items to database")
    except Exception:
        session.rollback()
        logger.exception("Failed to save hot contents")
        raise
    finally:
        session.close()
    return count


def list_hot_contents(limit: int = 50) -> list[dict[str, Any]]:
    """Retrieve recent hot contents from the database."""
    session = get_session()
    try:
        rows = (session.query(HotContent)
                .order_by(HotContent.collected_at.desc())
                .limit(limit)
                .all())
        return [r.to_dict() for r in rows]
    finally:
        session.close()


def export_to_json(items: list[dict[str, Any]], output_path: str | Path) -> Path:
    """Export hot content items to a JSON file."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "exported_at": datetime.now().isoformat(),
        "count": len(items),
        "items": items,
    }
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info(f"Exported {len(items)} items to {output_path}")
    return output_path
