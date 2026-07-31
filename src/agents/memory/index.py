"""
Phase 2.5.5: Content Memory Agent — index builder.

Reads deconstruction reports from disk and imports them into content_memories.
"""

from __future__ import annotations

import json
from pathlib import Path

from loguru import logger
from .database import ensure_table, insert_memory, count_memories


def _resolve_default_dir(subdir: str) -> Path:
    """Resolve a default report directory under the unified output root."""
    from src.db_path import resolve_output_root
    return resolve_output_root() / subdir


def _extract_keywords(item: dict) -> list[str]:
    """Derive keywords from an item's fields."""
    kw = set()
    for field in ("platform", "category", "hook_pattern", "pain_point"):
        val = str(item.get(field, "")).strip()
        if val and len(val) < 50:
            kw.add(val)
    structures = item.get("content_structure", [])
    for s in structures:
        for token in str(s).replace("→", " ").replace("(", " ").replace(")", " ").split():
            if len(token) >= 2 and not token.isdigit():
                kw.add(token)
    for emo in item.get("emotion_pattern", []):
        kw.add(str(emo)[:40])
    return sorted(kw)[:20]


def build_index(force: bool = False, decon_dir: Path | None = None, intel_dir: Path | None = None) -> int:
    """Import all deconstruction blueprints into content_memories.

    force=False:  idempotent — returns existing count if any rows exist.
    force=True:   atomic rebuild — DELETE + INSERT in a single transaction.
                  On any failure the original data is preserved via rollback.
                  Final count matches the input, never doubles.

    Returns number of items in the index after the operation.
    """
    ensure_table()

    existing = count_memories()
    if existing > 0 and not force:
        logger.info(f"Index already has {existing} entries. Use --force to rebuild.")
        return existing

    decon_dir = decon_dir or _resolve_default_dir("deconstruction_reports")

    # ── Phase 1: read all reports into memory (no DB writes) ──
    prepared: list[dict] = []
    if decon_dir.exists():
        for fp in sorted(decon_dir.glob("*.json"), key=lambda p: p.stat().st_mtime):
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            for bp in data.get("blueprints", []):
                bp["source_type"] = "deconstruction"
                bp["source_file"] = str(fp)
                bp["keywords"] = _extract_keywords(bp)
                prepared.append(bp)

    # ── Guard: force=True with no valid input must not touch existing data ──
    if not prepared:
        if force:
            raise RuntimeError(
                "No valid deconstruction reports available for rebuild"
            )
        logger.info("No deconstruction reports found; index unchanged.")
        return existing

    # ── Phase 2: single-transaction DELETE + INSERT ──
    from .models import ContentMemory
    from src.db import get_session as _get_session
    import os as _os
    session = _get_session()
    try:
        if force:
            deleted = session.query(ContentMemory).delete(synchronize_session=False)
            logger.info(f"Rebuild: deleted {deleted} existing memories (was {existing})")
            existing = 0  # table is now empty

        imported = 0
        for bp in prepared:
            try:
                cm = ContentMemory(
                    source_type=bp.get("source_type", "deconstruction"),
                    source_file=bp.get("source_file", ""),
                    platform=bp.get("platform", ""),
                    title=bp.get("title", ""),
                    category=bp.get("category", ""),
                    viral_score=float(bp.get("viral_score", 0)),
                    hook_pattern=bp.get("hook_pattern", ""),
                    content_structure=bp.get("content_structure", []),
                    emotion_pattern=bp.get("emotion_pattern", []),
                    pain_point=bp.get("pain_point", ""),
                    copy_formula=bp.get("copy_formula", ""),
                    recommendation=bp.get("recommendation", ""),
                    keywords=bp.get("keywords", []),
                )
                session.add(cm)
                imported += 1
            except Exception as exc:
                logger.exception(
                    f"Memory construction failed: {bp.get('title', '?')[:60]}"
                )
                raise RuntimeError(
                    f"Memory construction failed: {bp.get('title', '?')[:60]}"
                ) from exc

        # ── Test-only failure injection (env var) ──
        if _os.environ.get("VIDEO_AI_FAIL_MEMORY_BUILD_FOR_TEST") == "true":
            raise RuntimeError(
                "FAILURE_INJECTED: VIDEO_AI_FAIL_MEMORY_BUILD_FOR_TEST=true"
            )

        session.commit()
        logger.info(f"Index built: {imported} items imported (total: {existing + imported})")
        return existing + imported
    except Exception:
        session.rollback()
        logger.warning("build_index transaction rolled back; original data preserved")
        raise
    finally:
        session.close()
