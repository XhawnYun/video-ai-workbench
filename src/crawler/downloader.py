"""
视频下载器 — 基于 yt-dlp 批量下载视频。

───────────────────────────────────────────────────────────────
功能：
  - 单视频下载：download_video(url, output_dir, cookie_file=None)
  - 批量下载：download_from_csv(csv_path, output_base_dir)
  - 并发控制 + 随机间隔，降低被封风险
  - Cookie 文件支持（Netscape 格式，从浏览器导出）
  - 下载失败自动跳过，记录日志

命令行测试：
  python -m src.crawler.downloader --csv data/crawler/xhs_results.csv
  python -m src.crawler.downloader --csv data/crawler/dy.csv -w 3 --delay 5 15
  python -m src.crawler.downloader --csv data/crawler/xxx.csv --cookies cookies.txt

使用前准备（Cookie 导出）：
  - 安装 Chrome 扩展 "Get cookies.txt LOCALLY"
  - 访问目标平台并登录
  - 点击扩展图标 → Export → 保存为 cookies.txt
───────────────────────────────────────────────────────────────
"""

import argparse
import csv
import os
import random
import sys
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Optional

from loguru import logger

# ── 依赖检查 ──────────────────────────────────────────────────
try:
    import yt_dlp
except ImportError:
    sys.exit("请安装 yt-dlp:\n  pip install yt-dlp")


# ═══════════════════════════════════════════════════════════════
# 默认配置
# ═══════════════════════════════════════════════════════════════

from src.config import get_config

DEFAULT_FORMAT = (
    "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
    "best[ext=mp4]/"
    "bestvideo+bestaudio/best"
)


def _get_default_output_dir() -> str:
    """从配置读取下载目录，保证使用 D 盘绝对路径。"""
    try:
        cfg = get_config()
        return cfg.downloads.get("output_dir", "D:/video-ai-workbench/data/downloads")
    except Exception:
        return "D:/video-ai-workbench/data/downloads"


def _get_ytdl_cache_dir() -> str:
    """从配置读取 yt-dlp 缓存目录，保证使用 D 盘绝对路径。"""
    try:
        cfg = get_config()
        return cfg.downloads.get("ytdl_cache_dir", "D:/video-ai-workbench/data/ytdl_cache")
    except Exception:
        return "D:/video-ai-workbench/data/ytdl_cache"


DEFAULT_WORKERS = 2
DEFAULT_DELAY_MIN, DEFAULT_DELAY_MAX = 3.0, 10.0


# ═══════════════════════════════════════════════════════════════
# 公开 API
# ═══════════════════════════════════════════════════════════════

def download_video(
    url: str,
    output_dir: str | Path,
    video_id: str = "",
    cookie_file: Optional[str] = None,
    timeout: int = 300,
) -> Optional[Path]:
    """下载单个视频。

    Args:
        url: 视频页面 URL
        output_dir: 输出目录
        video_id: 视频标识（用于文件名，不传则从 URL 推断）
        cookie_file: Netscape 格式 cookie 文件路径
        timeout: 下载超时（秒）

    Returns:
        下载成功的文件路径，失败返回 None
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # 输出模板：{video_id}.%(ext)s，合并后统一为 .mp4
    filename = video_id if video_id else "%(id)s"
    outtmpl = str(output_dir / f"{filename}.%(ext)s")

    ydl_opts = {
        "format": DEFAULT_FORMAT,
        "outtmpl": outtmpl,
        "merge_output_format": "mp4",
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": timeout,
        "retries": 3,
        "fragment_retries": 3,
        "extractor_retries": 3,
        "noplaylist": True,
        # yt-dlp 缓存目录 → D 盘，避免 C 盘写入
        "cachedir": _get_ytdl_cache_dir(),
        # 限速避免触发风控
        "throttledratelimit": 5 * 1024 * 1024,  # 5 MB/s
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) "
                "Version/17.0 Mobile/15E148 Safari/604.1"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    }

    if cookie_file and Path(cookie_file).exists():
        ydl_opts["cookiefile"] = cookie_file

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            video_yt_id = info.get("id", filename)

            # 查找实际落盘文件（扩展名可能不同）
            actual = _find_downloaded_file(output_dir, filename, video_yt_id)
            if actual:
                size_mb = actual.stat().st_size / (1024 * 1024)
                logger.info(f"  下载成功: {actual.name} ({size_mb:.1f} MB)")
                return actual

            logger.warning(f"  下载完成但找不到输出文件: {output_dir}")
            return None

    except yt_dlp.utils.DownloadError as e:
        msg = str(e)[:200]
        logger.warning(f"  下载失败: {msg}")
        return None
    except Exception as e:
        logger.warning(f"  下载异常: {type(e).__name__}: {e}")
        return None


def download_from_csv(
    csv_path: str | Path,
    output_base_dir: str | Path | None = None,
    cookie_file: Optional[str] = None,
    max_workers: int = DEFAULT_WORKERS,
    delay_range: tuple[float, float] = (DEFAULT_DELAY_MIN, DEFAULT_DELAY_MAX),
    max_downloads: int = 0,
) -> dict:
    """从 CSV 文件批量下载视频。

    读取 CSV 的 video_url、source_platform、video_id 列，
    输出到 {output_base_dir}/{platform}/{video_id}.mp4。

    Args:
        csv_path: 包含 video_url 列的 CSV 文件路径
        output_base_dir: 下载根目录
        cookie_file: Netscape 格式 cookie 文件
        max_workers: 最大并发下载数
        delay_range: 两次下载之间的随机延迟范围（秒）
        max_downloads: 最大下载数（0 = 全部）

    Returns:
        {"success": N, "skipped": N, "failed": N, "files": [Path, ...]}
    """
    csv_path = Path(csv_path)
    if not csv_path.exists():
        logger.error(f"CSV 文件不存在: {csv_path}")
        return {"success": 0, "skipped": 0, "failed": 0, "files": []}

    if output_base_dir is None:
        output_base_dir = _get_default_output_dir()

    output_base = Path(output_base_dir)
    output_base.mkdir(parents=True, exist_ok=True)

    # ── 读取 CSV → 任务列表 ──
    tasks: list[dict] = []
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            url = (row.get("video_url") or "").strip()
            if not url:
                continue
            platform = (row.get("source_platform") or "unknown").strip()
            vid = (row.get("video_id") or "").strip()
            title = (row.get("title") or "")[:60]
            tasks.append({
                "url": url,
                "platform": platform,
                "video_id": vid,
                "title": title,
            })

    if max_downloads > 0:
        tasks = tasks[:max_downloads]
    total = len(tasks)

    logger.info("=" * 55)
    logger.info("批量下载启动")
    logger.info(f"  CSV: {csv_path} ({total} 条记录)")
    logger.info(f"  并发数: {max_workers}")
    logger.info(f"  延迟: {delay_range[0]}~{delay_range[1]}s")
    logger.info(f"  输出: {output_base.resolve()}")
    if cookie_file:
        logger.info(f"  Cookie: {cookie_file}")
    logger.info("=" * 55)

    # ── 跳过已存在文件 ──
    pending: list[dict] = []
    skipped = 0
    for t in tasks:
        output_dir = output_base / t["platform"]
        if t["video_id"] and _already_downloaded(output_dir, t["video_id"]):
            skipped += 1
            continue
        pending.append(t)

    if skipped:
        logger.info(f"跳过 {skipped} 个已存在的文件")
    logger.info(f"需下载: {len(pending)} 个视频")

    # ── 执行下载 ──
    stats = {"success": 0, "skipped": skipped, "failed": 0, "files": []}
    lock = threading.Lock()

    def _one(task: dict, index: int, total_count: int) -> Optional[Path]:
        """单个任务：随机错开启动 + 信号量限流 + 下载。"""
        if index > 0:
            stagger = random.uniform(*delay_range)
            time.sleep(stagger)
        with semaphore:
            label = task["title"] or task["video_id"] or task["url"][:50]
            logger.info(f"[{index + 1}/{total_count}] {label}")
            output_dir = output_base / task["platform"]
            return download_video(
                url=task["url"],
                output_dir=output_dir,
                video_id=task["video_id"],
                cookie_file=cookie_file,
            )

    semaphore = threading.Semaphore(max_workers)

    if max_workers <= 1:
        for i, t in enumerate(pending):
            result = _one(t, i, len(pending))
            with lock:
                _update_stats(stats, result)
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(_one, t, i, len(pending)): i
                for i, t in enumerate(pending)
            }
            for future in as_completed(futures):
                try:
                    result = future.result()
                except Exception as e:
                    result = None
                    logger.error(f"  线程异常: {e}")
                with lock:
                    _update_stats(stats, result)

    # ── 汇总 ──
    logger.info("=" * 55)
    logger.info(
        f"下载完成: 成功 {stats['success']} / "
        f"跳过 {stats['skipped']} / 失败 {stats['failed']}"
    )
    if stats["files"]:
        logger.info(f"文件位置: {output_base.resolve()}")
    logger.info("=" * 55)
    return stats


# ═══════════════════════════════════════════════════════════════
# 内部工具
# ═══════════════════════════════════════════════════════════════

def _find_downloaded_file(
    directory: Path, filename_hint: str, video_yt_id: str,
) -> Optional[Path]:
    """在目录中查找已下载的文件（处理扩展名不确定的情况）。"""
    # 优先精确匹配自定义文件名
    for ext in (".mp4", ".mkv", ".webm", ".mov", ".flv"):
        candidate = directory / f"{filename_hint}{ext}"
        if candidate.exists():
            return candidate
    # 回退：用 yt-dlp 返回的 id 匹配
    for ext in (".mp4", ".mkv", ".webm", ".mov", ".flv"):
        candidate = directory / f"{video_yt_id}{ext}"
        if candidate.exists():
            return candidate
    # 最后：按修改时间取最新的匹配文件
    for pattern in (f"{filename_hint}.*", f"{video_yt_id}.*"):
        files = sorted(
            directory.glob(pattern),
            key=lambda f: f.stat().st_mtime, reverse=True,
        )
        if files:
            return files[0]
    return None


def _already_downloaded(directory: Path, video_id: str) -> bool:
    """检查视频是否已下载（按 video_id 匹配常见扩展名）。"""
    for ext in (".mp4", ".mkv", ".webm", ".mov"):
        if (directory / f"{video_id}{ext}").exists():
            return True
    return False


def _update_stats(stats: dict, result: Optional[Path]):
    """更新统计信息。"""
    if result is not None:
        stats["success"] += 1
        stats["files"].append(result)
    else:
        stats["failed"] += 1


# ═══════════════════════════════════════════════════════════════
# 命令行入口
# ═══════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="视频批量下载器 — 基于 yt-dlp",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  # 从CSV批量下载
  python -m src.crawler.downloader --csv data/crawler/xhs_results.csv

  # 限并发 + 自定义延迟
  python -m src.crawler.downloader --csv data/crawler/douyin_results.csv -w 3 --delay 5 20

  # 使用 Cookie（需登录的平台）
  python -m src.crawler.downloader --csv data/crawler/xxx.csv --cookies cookies.txt

  # 测试单个 URL
  python -m src.crawler.downloader --url "https://www.douyin.com/video/123" -o data/downloads/test
        """,
    )
    parser.add_argument(
        "--csv",
        help="CSV 文件路径（含 video_url 列）",
    )
    parser.add_argument(
        "--url",
        help="单个视频 URL（测试用）",
    )
    parser.add_argument(
        "--output", "-o",
        default=None,
        help=f"下载根目录 (默认: 从config读取 downloads.output_dir)",
    )
    parser.add_argument(
        "--cookies",
        default=None,
        help="Netscape 格式 Cookie 文件路径",
    )
    parser.add_argument(
        "--workers", "-w",
        type=int, default=DEFAULT_WORKERS,
        help=f"最大并发下载数 (默认: {DEFAULT_WORKERS})",
    )
    parser.add_argument(
        "--delay", "-d",
        nargs=2, type=float,
        default=[DEFAULT_DELAY_MIN, DEFAULT_DELAY_MAX],
        metavar=("MIN", "MAX"),
        help=f"下载间隔范围（秒）(默认: {DEFAULT_DELAY_MIN} {DEFAULT_DELAY_MAX})",
    )
    parser.add_argument(
        "--max-downloads", "-n",
        type=int, default=0,
        help="最多下载数量，0=全部 (默认: 0)",
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="详细日志输出",
    )
    args = parser.parse_args()

    # 日志配置
    logger.remove()
    level = "DEBUG" if args.verbose else "INFO"
    logger.add(
        sys.stderr, level=level,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
        colorize=True,
    )

    # 输出目录：CLI 未指定时从配置读取
    output_dir = args.output or _get_default_output_dir()

    if args.url:
        # 单视频模式
        logger.info(f"单视频下载: {args.url}")
        result = download_video(
            url=args.url,
            output_dir=output_dir,
            cookie_file=args.cookies,
        )
        if result:
            logger.info(f"下载成功: {result}")
        else:
            logger.error("下载失败")
            return 1

    elif args.csv:
        # 批量模式
        stats = download_from_csv(
            csv_path=args.csv,
            output_base_dir=output_dir,
            cookie_file=args.cookies,
            max_workers=args.workers,
            delay_range=tuple(args.delay),
            max_downloads=args.max_downloads,
        )
        if stats["files"]:
            logger.info(f"\n下载文件 ({len(stats['files'])} 个):")
            for f in stats["files"][:10]:
                logger.info(f"  - {f}")
            if len(stats["files"]) > 10:
                logger.info(f"  ... 还有 {len(stats['files']) - 10} 个")
        return 0 if stats["failed"] == 0 else 1

    else:
        parser.print_help()
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
