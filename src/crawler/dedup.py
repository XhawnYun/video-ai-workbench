"""
去重与增量更新 — 基于MD5哈希的去重入库。

支持：
- 基于URL MD5去重
- 增量更新：新记录追加，已有记录更新互动数据
- 批量入库
"""

from typing import Optional
from datetime import datetime

from loguru import logger
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_upsert

from src.db import get_session
from src.models import Discovery


def save_discoveries(
    discoveries: list[dict],
    update_existing: bool = True,
) -> dict:
    """将发现记录批量写入数据库，自动去重。

    Args:
        discoveries: discovery dict 列表
        update_existing: 是否更新已有记录的互动数据
    Returns:
        {"new": int, "updated": int, "skipped": int}
    """
    if not discoveries:
        return {"new": 0, "updated": 0, "skipped": 0}

    session = get_session()
    stats = {"new": 0, "updated": 0, "skipped": 0}

    try:
        for d in discoveries:
            existing = (
                session.query(Discovery)
                .filter(Discovery.md5_hash == d["md5_hash"])
                .first()
            )

            if existing is None:
                # 新记录
                record = Discovery(**d)
                session.add(record)
                stats["new"] += 1
            elif update_existing:
                # 更新互动数据（数据可能随时间增长）
                for field in (
                    "like_count", "comment_count", "share_count",
                    "play_count", "follower_count",
                ):
                    new_val = d.get(field, 0)
                    old_val = getattr(existing, field, 0)
                    if new_val > old_val:
                        setattr(existing, field, new_val)
                existing.crawled_at = datetime.now()
                stats["updated"] += 1
            else:
                stats["skipped"] += 1

        session.commit()
        logger.info(
            f"入库完成: 新增 {stats['new']}, "
            f"更新 {stats['updated']}, "
            f"跳过 {stats['skipped']}"
        )
    except Exception as e:
        session.rollback()
        logger.error(f"入库异常: {e}")
        raise
    finally:
        session.close()

    return stats


def get_existing_hashes() -> set[str]:
    """获取数据库中已有的所有MD5哈希。"""
    session = get_session()
    try:
        result = session.query(Discovery.md5_hash).all()
        return {r[0] for r in result}
    finally:
        session.close()


def filter_new(discoveries: list[dict]) -> list[dict]:
    """过滤掉数据库中已存在的记录。"""
    existing = get_existing_hashes()
    return [d for d in discoveries if d["md5_hash"] not in existing]


def import_from_csv(csv_path: str, platform: str = "xiaohongshu") -> dict:
    """从CSV文件导入公开采集的数据（爬虫降级方案）。

    CSV 必需列: video_url
    可选列: title, author_name, like_count, comment_count, ...

    Args:
        csv_path: CSV 文件路径
        platform: 平台标识
    Returns:
        {"new": int, "updated": int, "skipped": int}
    """
    import csv
    from .base import BaseCrawler

    discoveries = []

    with open(csv_path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            video_url = row.get("video_url") or row.get("url") or row.get("链接")
            if not video_url:
                continue

            video_id = row.get("video_id") or row.get("id") or BaseCrawler.url_hash(video_url)[:16]

            discovery = BaseCrawler.make_discovery_dict(
                platform=platform,
                video_id=str(video_id),
                video_url=video_url,
                title=row.get("title") or row.get("标题") or "",
                author_name=row.get("author_name") or row.get("作者") or "",
                like_count=int(row.get("like_count") or row.get("点赞数") or 0),
                comment_count=int(row.get("comment_count") or row.get("评论数") or 0),
                share_count=int(row.get("share_count") or row.get("收藏数") or 0),
                play_count=int(row.get("play_count") or row.get("播放量") or 0),
            )
            discoveries.append(discovery)

    logger.info(f"从CSV读取 {len(discoveries)} 条记录")
    return save_discoveries(discoveries)
