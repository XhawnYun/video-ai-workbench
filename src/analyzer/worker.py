"""
Background analysis worker — polls for pending tasks and executes them.

Start:
    python -m src.analyzer.worker
    python -m src.analyzer.worker --interval 10 --once

The worker polls the analysis_tasks DB for 'pending' tasks,
executes analyze_video(task_id=...) for each, and loops.
"""

from __future__ import annotations

import argparse
import signal
import sys
import time
from pathlib import Path
from typing import Optional

from loguru import logger


def run_worker(
    interval: int = 5,
    once: bool = False,
    db_path: str | Path | None = None,
) -> None:
    """Main worker loop.

    Args:
        interval: Polling interval in seconds.
        once: Run one task and exit.
        db_path: Override DB path.
    """
    # Late imports to avoid slow startup
    from .task_manager import TaskManager

    mgr = TaskManager(db_path)
    running = True

    def _shutdown(signum, frame):
        nonlocal running
        logger.info(f"Received signal {signum}, shutting down...")
        running = False

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    logger.info(f"Worker started (interval={interval}s, once={once})")

    try:
        while running:
            task = mgr.get_next_pending()
            if task is None:
                if once:
                    logger.info("No pending tasks, exiting (--once)")
                    break
                time.sleep(interval)
                continue

            task_id = task["task_id"]
            video_path = task["video_path"]

            logger.info(f"Picked up task {task_id}: {video_path}")
            mgr.update_progress(task_id, 0)

            try:
                from .run import analyze_video

                analyze_video(
                    video_path=video_path,
                    task_id=task_id,
                )
                logger.info(f"Task {task_id} completed successfully")
            except Exception as exc:
                logger.error(f"Task {task_id} failed: {exc}")
                mgr.update_error(task_id, str(exc))

            if once:
                break

    except KeyboardInterrupt:
        logger.info("Worker stopped by user")
    finally:
        logger.info("Worker exited")


# ═══════════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logger.remove()
    logger.add(
        sys.stderr, level="INFO",
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
        colorize=True,
    )

    parser = argparse.ArgumentParser(
        description="Background analysis worker — polls for pending tasks",
    )
    parser.add_argument(
        "--interval", type=int, default=5,
        help="Polling interval in seconds (default: 5)",
    )
    parser.add_argument(
        "--once", action="store_true",
        help="Process one task and exit",
    )
    parser.add_argument(
        "--db", default=None,
        help="Override task DB path",
    )

    args = parser.parse_args()
    run_worker(interval=args.interval, once=args.once, db_path=args.db)
