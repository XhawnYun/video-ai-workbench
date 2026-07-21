"""
Crawler Worker — polls pending crawl tasks and executes them.

Start:
    python -m src.crawler.worker
    python -m src.crawler.worker --interval 30 --once
    python -m src.crawler.worker --no-headless  (use CDP Chrome)
"""

from __future__ import annotations

import argparse
import signal
import sys
import time

from loguru import logger

from .task_queue import get_crawler_queue


def run_worker(interval: int = 10, once: bool = False, headless: bool = True) -> None:
    """Main worker loop."""
    queue = get_crawler_queue()
    running = True

    def _shutdown(signum, frame):
        nonlocal running
        logger.info(f"Signal {signum}, shutting down...")
        running = False

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    logger.info(f"Worker started (interval={interval}s, once={once}, headless={headless})")

    try:
        while running:
            tasks = queue.list_tasks(status="pending", limit=1)
            if not tasks:
                if once:
                    logger.info("No pending tasks, exiting")
                    break
                time.sleep(interval)
                continue

            task = tasks[0]
            tid = task["task_id"]
            platform = task["platform"]
            keyword = task["keyword"]
            max_results = task.get("max_results", 50)
            min_likes = task.get("min_likes", 100)

            logger.info(f"Processing: {tid} [{platform}] '{keyword}'")
            queue.update_task(tid, "running")

            try:
                results = _execute_crawl(platform, keyword, max_results, min_likes, headless)
                queue.update_task(tid, "completed", result=results)
                logger.info(f"Task {tid} completed: {len(results)} results")
            except Exception as exc:
                logger.error(f"Task {tid} failed: {exc}")
                queue.update_task(tid, "failed", error=str(exc))

            if once:
                break

    except KeyboardInterrupt:
        logger.info("Worker stopped")
    finally:
        logger.info("Worker exited")


def _execute_crawl(
    platform: str, keyword: str, max_results: int, min_likes: int, headless: bool,
) -> list[dict]:
    """Execute a crawl for the given platform."""
    if platform == "xiaohongshu":
        from .xiaohongshu import XiaohongshuCrawler
        crawler = XiaohongshuCrawler(min_likes=min_likes, headless=headless)
        return crawler.search(keyword=keyword, max_results=max_results)
    elif platform == "douyin":
        from .douyin import DouyinCrawler
        crawler = DouyinCrawler(min_likes=min_likes, headless=headless)
        return crawler.search(keyword=keyword, max_results=max_results)
    else:
        raise ValueError(f"Unsupported platform: {platform}")


# ═══════════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    logger.remove()
    logger.add(sys.stderr, level="INFO",
               format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
               colorize=True)

    p = argparse.ArgumentParser(description="Crawler background worker")
    p.add_argument("--interval", type=int, default=10, help="Poll interval (seconds)")
    p.add_argument("--once", action="store_true", help="Process one task and exit")
    p.add_argument("--no-headless", action="store_true", help="Disable headless (use CDP Chrome)")
    args = p.parse_args()
    run_worker(interval=args.interval, once=args.once, headless=not args.no_headless)
