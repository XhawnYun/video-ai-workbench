"""
Analysis Task Manager — SQLite-backed async task state management.

Stores task lifecycle: pending → running → completed/failed.
Each task tracks progress (0-100) and can store result/error data.

Usage:
    mgr = TaskManager()
    # Auto-generate ID:
    task_id = mgr.create_task("video.mp4")
    # Use specific ID:
    task_id = mgr.create_task("video.mp4", task_id="my-custom-id")
    assert task_id == "my-custom-id"

    mgr.update_progress(task_id, 50)
    mgr.update_result(task_id, analysis_dict)
    mgr.delete_task(task_id)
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

# Default DB path relative to project root
DEFAULT_DB_PATH = Path(__file__).parent.parent.parent / "data" / "analysis_tasks.db"


class TaskManager:
    """SQLite-backed analysis task manager. Thread-safe."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()
        self._init_db()
        logger.info(f"TaskManager initialized: {self.db_path}")

    # ── Database init ─────────────────────────────────────────────

    def _init_db(self) -> None:
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            conn.execute("""
                CREATE TABLE IF NOT EXISTS analysis_tasks (
                    task_id      TEXT PRIMARY KEY,
                    video_path   TEXT NOT NULL,
                    status       TEXT NOT NULL DEFAULT 'pending',
                    progress     INTEGER NOT NULL DEFAULT 0,
                    result       TEXT,
                    error        TEXT,
                    created_at   TEXT NOT NULL,
                    updated_at   TEXT NOT NULL
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_status ON analysis_tasks(status)")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_created ON analysis_tasks(created_at DESC)")
            conn.commit()
            conn.close()

    # ── Public API ────────────────────────────────────────────────

    def create_task(
        self, video_path: str | Path, task_id: Optional[str] = None
    ) -> str:
        """Create a new pending task.

        Args:
            video_path: Path to the video file.
            task_id: Optional custom task ID. If None, auto-generates a 12-char hex ID.

        Returns:
            The task_id used (same as input if provided, else generated).
        """
        if task_id is None:
            task_id = uuid.uuid4().hex[:12]
        now = datetime.now(timezone.utc).isoformat()
        video_path = str(video_path)

        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            conn.execute(
                "INSERT OR REPLACE INTO analysis_tasks "
                "(task_id, video_path, status, progress, created_at, updated_at) "
                "VALUES (?, ?, 'pending', 0, ?, ?)",
                (task_id, video_path, now, now),
            )
            conn.commit()
            conn.close()

        logger.info(f"Task created: {task_id} ({video_path})")
        return task_id

    def update_progress(self, task_id: str, progress: int) -> None:
        """Update task progress (0-100).  Auto-transitions pending → running."""
        progress = max(0, min(100, int(progress)))
        now = datetime.now(timezone.utc).isoformat()

        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            conn.execute(
                "UPDATE analysis_tasks SET progress=?, "
                "status=CASE WHEN status='pending' THEN 'running' ELSE status END, "
                "updated_at=? WHERE task_id=?",
                (progress, now, task_id),
            )
            conn.commit()
            conn.close()

    def update_result(self, task_id: str, result: dict[str, Any]) -> None:
        """Store the completed result (as JSON).  Marks task as completed."""
        now = datetime.now(timezone.utc).isoformat()
        result_json = json.dumps(result, ensure_ascii=False, default=str)

        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            conn.execute(
                "UPDATE analysis_tasks SET status='completed', progress=100, "
                "result=?, updated_at=? WHERE task_id=?",
                (result_json, now, task_id),
            )
            conn.commit()
            conn.close()

        logger.info(f"Task completed: {task_id}")

    def update_error(self, task_id: str, error: str) -> None:
        """Store error and mark task as failed."""
        now = datetime.now(timezone.utc).isoformat()

        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            conn.execute(
                "UPDATE analysis_tasks SET status='failed', error=?, "
                "updated_at=? WHERE task_id=?",
                (error, now, task_id),
            )
            conn.commit()
            conn.close()

        logger.error(f"Task failed: {task_id} — {error[:100]}")

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        """Get a single task by ID.  Returns None if not found.

        The returned dict includes parsed 'result' JSON and all report paths
        embedded in the result (report_files.json, report_files.html).
        """
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM analysis_tasks WHERE task_id=?", (task_id,)
        ).fetchone()
        conn.close()

        if row is None:
            return None
        return self._row_to_dict(row)

    def list_tasks(self, limit: int = 20) -> list[dict[str, Any]]:
        """List recent tasks, newest first."""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM analysis_tasks ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        conn.close()
        return [self._row_to_dict(r) for r in rows]

    def get_next_pending(self) -> dict[str, Any] | None:
        """Get the oldest pending task (for worker consumption)."""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM analysis_tasks "
            "WHERE status='pending' ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
        conn.close()
        return self._row_to_dict(row) if row else None

    def delete_task(self, task_id: str) -> bool:
        """Delete a task by ID.  Returns True if deleted, False if not found."""
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.execute(
                "DELETE FROM analysis_tasks WHERE task_id=?", (task_id,)
            )
            deleted = cursor.rowcount > 0
            conn.commit()
            conn.close()

        if deleted:
            logger.info(f"Task deleted: {task_id}")
        else:
            logger.warning(f"Task not found for deletion: {task_id}")
        return deleted

    def cleanup_completed(self, older_than_days: int = 7) -> int:
        """Delete completed/failed tasks older than N days. Returns count."""
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.execute(
                "DELETE FROM analysis_tasks "
                "WHERE status IN ('completed','failed') "
                "AND updated_at < datetime('now', ? || ' days')",
                (f'-{older_than_days}',),
            )
            count = cursor.rowcount
            conn.commit()
            conn.close()
        logger.info(f"Cleaned up {count} old tasks (> {older_than_days} days)")
        return count

    # ── Helpers ───────────────────────────────────────────────────

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        # Parse JSON fields
        for field in ("result",):
            if d.get(field):
                try:
                    d[field] = json.loads(d[field])
                except json.JSONDecodeError:
                    pass
        # Extract report paths from result if present
        if isinstance(d.get("result"), dict):
            report_files = d["result"].get("report_files", {})
            if report_files:
                d.setdefault("report_paths", report_files)
        return d


# ── Module-level singleton ──────────────────────────────────────

_task_manager: Optional[TaskManager] = None


def get_task_manager(db_path: str | Path | None = None) -> TaskManager:
    global _task_manager
    if _task_manager is None:
        _task_manager = TaskManager(db_path)
    return _task_manager
