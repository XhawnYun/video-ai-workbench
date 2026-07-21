"""
Crawler Task Queue — SQLite-backed crawl task management.

Usage:
    from src.crawler.task_queue import get_crawler_queue
    q = get_crawler_queue()
    tid = q.enqueue_search("xiaohongshu", "AI工具", max_results=50)
    q.update_task(tid, "running")
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Optional

from loguru import logger

DEFAULT_DB_PATH = Path(__file__).parent.parent.parent / "data" / "crawler_tasks.db"


class CrawlTaskQueue:
    """SQLite-backed crawl task queue. Thread-safe."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()
        self._init_db()
        logger.info(f"CrawlTaskQueue initialized: {self.db_path}")

    def _init_db(self) -> None:
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            conn.execute("""
                CREATE TABLE IF NOT EXISTS crawl_tasks (
                    task_id      TEXT PRIMARY KEY,
                    platform     TEXT NOT NULL,
                    keyword      TEXT NOT NULL,
                    max_results  INTEGER NOT NULL DEFAULT 50,
                    min_likes    INTEGER NOT NULL DEFAULT 100,
                    status       TEXT NOT NULL DEFAULT 'pending',
                    result       TEXT,
                    error        TEXT,
                    created_at   TEXT NOT NULL,
                    updated_at   TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_ct_status ON crawl_tasks(status)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_ct_created ON crawl_tasks(created_at DESC)")
            conn.commit()
            conn.close()

    # ── Public API ────────────────────────────────────────────────

    def enqueue_search(
        self, platform: str, keyword: str,
        max_results: int = 50, min_likes: int = 100,
        task_id: Optional[str] = None,
    ) -> str:
        """Enqueue a search crawl task. Returns task_id."""
        if task_id is None:
            task_id = uuid.uuid4().hex[:12]
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            conn.execute(
                "INSERT OR REPLACE INTO crawl_tasks "
                "(task_id, platform, keyword, max_results, min_likes, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)",
                (task_id, platform, keyword, max_results, min_likes, now, now),
            )
            conn.commit()
            conn.close()
        logger.info(f"Crawl task enqueued: {task_id} [{platform}] '{keyword}'")
        return task_id

    def get_task(self, task_id: str) -> Optional[dict[str, Any]]:
        """Get a single task by ID. Returns None if not found."""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM crawl_tasks WHERE task_id=?", (task_id,)).fetchone()
        conn.close()
        return self._row_to_dict(row) if row else None

    def update_task(
        self, task_id: str, status: str,
        result: Optional[list[dict[str, Any]]] = None,
        error: Optional[str] = None,
    ) -> None:
        """Update task status and optionally result/error."""
        now = datetime.now(timezone.utc).isoformat()
        result_json = json.dumps(result, ensure_ascii=False, default=str) if result else None

        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            if result_json:
                conn.execute(
                    "UPDATE crawl_tasks SET status=?, result=?, updated_at=? WHERE task_id=?",
                    (status, result_json, now, task_id),
                )
            elif error:
                conn.execute(
                    "UPDATE crawl_tasks SET status=?, error=?, updated_at=? WHERE task_id=?",
                    (status, error, now, task_id),
                )
            else:
                conn.execute(
                    "UPDATE crawl_tasks SET status=?, updated_at=? WHERE task_id=?",
                    (status, now, task_id),
                )
            conn.commit()
            conn.close()

    def list_tasks(
        self, status: Optional[str] = None, limit: int = 20,
    ) -> list[dict[str, Any]]:
        """List tasks, optionally filtered by status."""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        if status:
            rows = conn.execute(
                "SELECT * FROM crawl_tasks WHERE status=? ORDER BY created_at DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM crawl_tasks ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        conn.close()
        return [self._row_to_dict(r) for r in rows]

    def delete_task(self, task_id: str) -> bool:
        """Delete a task. Returns True if deleted."""
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            cur = conn.execute("DELETE FROM crawl_tasks WHERE task_id=?", (task_id,))
            deleted = cur.rowcount > 0
            conn.commit()
            conn.close()
        return deleted

    # ── Helpers ───────────────────────────────────────────────────

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        if d.get("result"):
            try: d["result"] = json.loads(d["result"])
            except json.JSONDecodeError: pass
        return d


# ── Singleton ────────────────────────────────────────────────────

_crawl_queue: Optional[CrawlTaskQueue] = None


def get_crawler_queue() -> CrawlTaskQueue:
    global _crawl_queue
    if _crawl_queue is None:
        _crawl_queue = CrawlTaskQueue()
    return _crawl_queue
