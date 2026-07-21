"""
Crawler Scheduler — APScheduler-based periodic crawl enqueuer.

Start:
    python -m src.crawler.scheduler --add --keyword "AI工具" --platform xiaohongshu --interval 3600
    python -m src.crawler.scheduler --daemon
    python -m src.crawler.scheduler --list
    python -m src.crawler.scheduler --remove <job_id>
"""

from __future__ import annotations

import argparse
import signal
import sys
import time
from typing import Optional

from loguru import logger

try:
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.interval import IntervalTrigger
    HAS_APSCHEDULER = True
except ImportError:
    HAS_APSCHEDULER = False
    BackgroundScheduler = None  # type: ignore
    IntervalTrigger = None  # type: ignore


class CrawlScheduler:
    """Manages scheduled crawl jobs via APScheduler."""

    def __init__(self) -> None:
        if not HAS_APSCHEDULER:
            raise ImportError("APScheduler required. Install: pip install apscheduler")
        from .task_queue import get_crawler_queue
        self._queue = get_crawler_queue()
        self._scheduler = BackgroundScheduler()
        self._scheduler.start()
        logger.info("CrawlScheduler started")

    def add_job(
        self, platform: str, keyword: str,
        interval_seconds: int = 3600, max_results: int = 50, min_likes: int = 100,
    ) -> str:
        """Add a recurring crawl job. Returns job_id."""
        import time as _time
        job_id = f"{platform}_{keyword}_{int(_time.time())}"

        def _enqueue():
            tid = self._queue.enqueue_search(
                platform=platform, keyword=keyword,
                max_results=max_results, min_likes=min_likes,
            )
            logger.info(f"Scheduled enqueue: {tid} [{platform}] '{keyword}'")

        self._scheduler.add_job(
            _enqueue, trigger=IntervalTrigger(seconds=interval_seconds),
            id=job_id, name=f"[{platform}] {keyword}", replace_existing=True,
        )
        logger.info(f"Job added: {job_id} — [{platform}] '{keyword}' every {interval_seconds}s")
        return job_id

    def list_jobs(self) -> list[dict]:
        """List all scheduled jobs."""
        return [
            {"id": j.id, "name": j.name, "next_run": str(j.next_run_time),
             "trigger": str(j.trigger)}
            for j in self._scheduler.get_jobs()
        ]

    def remove_job(self, job_id: str) -> bool:
        """Remove a scheduled job."""
        try:
            self._scheduler.remove_job(job_id)
            logger.info(f"Job removed: {job_id}")
            return True
        except Exception:
            return False

    def shutdown(self) -> None:
        self._scheduler.shutdown(wait=False)
        logger.info("CrawlScheduler stopped")


# ═══════════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logger.remove()
    logger.add(sys.stderr, level="INFO",
               format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
               colorize=True)

    if not HAS_APSCHEDULER:
        print("APScheduler required: pip install apscheduler")
        sys.exit(1)

    p = argparse.ArgumentParser(description="Crawler periodic scheduler")
    p.add_argument("--add", action="store_true", help="Add a scheduled job")
    p.add_argument("--keyword", "-k", default="", help="Search keyword")
    p.add_argument("--platform", "-p", default="xiaohongshu", choices=["xiaohongshu","douyin"])
    p.add_argument("--interval", type=int, default=3600, help="Interval in seconds (default: 3600)")
    p.add_argument("--max-results", type=int, default=50)
    p.add_argument("--min-likes", type=int, default=100)
    p.add_argument("--list", action="store_true", help="List all jobs")
    p.add_argument("--remove", default=None, help="Remove a job by ID")
    p.add_argument("--daemon", action="store_true", help="Run as background daemon")

    args = p.parse_args()
    scheduler = CrawlScheduler()

    if args.list:
        jobs = scheduler.list_jobs()
        for j in jobs:
            print(f"  {j['id']}: {j['name']} | next={j['next_run']} | {j['trigger']}")
        if not jobs: print("  No scheduled jobs")
        scheduler.shutdown()
        sys.exit(0)

    if args.remove:
        ok = scheduler.remove_job(args.remove)
        print(f"{'Removed' if ok else 'Not found'}: {args.remove}")
        scheduler.shutdown()
        sys.exit(0)

    if args.add:
        if not args.keyword:
            p.error("--keyword is required with --add")
        job_id = scheduler.add_job(
            platform=args.platform, keyword=args.keyword,
            interval_seconds=args.interval,
            max_results=args.max_results, min_likes=args.min_likes,
        )
        print(f"Job added: {job_id}")
        if args.daemon:
            print("Scheduler daemon running. Press Ctrl+C to stop.")
            try:
                while True: time.sleep(1)
            except KeyboardInterrupt:
                print("\nShutting down...")
        scheduler.shutdown()
    elif args.daemon:
        print("CrawlScheduler daemon running. Press Ctrl+C to stop.")
        try:
            while True: time.sleep(1)
        except KeyboardInterrupt:
            print("\nShutting down...")
        scheduler.shutdown()
    else:
        p.print_help()
        scheduler.shutdown()
