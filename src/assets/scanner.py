"""
本地素材扫描器 — 扫描指定目录中的媒体文件并入库。

支持：
- 递归扫描指定目录
- 自动识别视频/图片/音频格式
- 提取元数据（时长、分辨率、文件大小）
- 从文件名提取关键词作为基础标签
- 增量扫描（跳过已入库文件）
"""

import os
import re
from pathlib import Path
from typing import Optional
from datetime import datetime

from loguru import logger

from src.config import get_config
from src.db import get_session
from src.models import Asset


def scan_directory(
    directories: Optional[list[str]] = None,
    source: str = "local",
) -> dict:
    """扫描指定目录中的所有媒体文件，增量入库。

    Args:
        directories: 要扫描的目录列表，默认从config中读取
        source: 来源标签 (local / manual)
    Returns:
        {"new": int, "skipped": int}
    """
    cfg = get_config()

    if directories is None:
        directories = list(cfg.assets.get("local_dirs", []))
        if not directories:
            # 回退：合并各个单独目录，确保使用 D 盘绝对路径
            for key in ("local_dir", "clips_dir"):
                d = cfg.assets.get(key, "")
                if d:
                    directories.append(d)
            if not directories:
                directories = [
                    "D:/video-ai-workbench/assets/local",
                    "D:/video-ai-workbench/assets/clips",
                ]

    video_exts = set(cfg.assets.get("video_extensions", [".mp4", ".mov", ".avi", ".m4v"]))
    image_exts = set(cfg.assets.get("image_extensions", [".jpg", ".png", ".webp"]))
    audio_exts = set(cfg.assets.get("audio_extensions", [".mp3", ".wav", ".aac", ".m4a"]))
    all_exts = video_exts | image_exts | audio_exts

    # 获取已入库文件路径集合（用于增量扫描跳过）
    session = get_session()
    existing_paths: set[str] = set()
    try:
        for row in session.query(Asset.file_path).all():
            existing_paths.add(str(Path(row[0]).resolve()))
    finally:
        session.close()

    # Phase 1.1: 加载排除规则
    exclude_dirs = [str(Path(d).resolve()) for d in cfg.assets.get("exclude_dirs", [])]
    exclude_patterns = cfg.assets.get("exclude_patterns", [])
    from fnmatch import fnmatch as glob_match

    stats = {"new": 0, "skipped": 0, "excluded": 0}
    to_insert: list[dict] = []

    for directory in directories:
        dir_path = Path(directory)
        if not dir_path.exists():
            logger.warning(f"素材目录不存在: {directory}")
            continue

        # 跳过排除目录
        dir_str = str(dir_path.resolve())
        if any(dir_str.startswith(ex) for ex in exclude_dirs):
            logger.info(f"跳过排除目录: {directory}")
            continue

        logger.info(f"扫描目录: {directory}")

        for file_path in dir_path.rglob("*"):
            if not file_path.is_file():
                continue

            # Phase 1.1: 排除模式匹配
            if exclude_patterns:
                excluded_by_pattern = False
                for pat in exclude_patterns:
                    if glob_match(file_path.name, pat):
                        excluded_by_pattern = True
                        break
                if excluded_by_pattern:
                    stats["excluded"] += 1
                    continue

            ext = file_path.suffix.lower()
            if ext not in all_exts:
                continue

            abs_path = str(file_path.resolve())
            # Phase 1.1: 也检查路径是否在排除目录下
            if any(abs_path.startswith(ex) for ex in exclude_dirs):
                stats["excluded"] += 1
                continue

            if abs_path in existing_paths:
                stats["skipped"] += 1
                continue

            media_type = (
                "video" if ext in video_exts else
                "image" if ext in image_exts else
                "audio"
            )

            metadata = _extract_metadata(file_path, media_type)
            tags = _extract_tags(file_path.stem)
            lib_type = _detect_library_type(file_path)
            if lib_type:
                tags.append(f"lib:{lib_type}")

            # Phase 1.6: auto-detect scene_category from path
            scene_cat = _detect_category(file_path)
            asset_data = {
                "file_path": abs_path,
                "source": source,
                "media_type": media_type,
                "duration_sec": metadata.get("duration", 0.0),
                "file_size_mb": file_path.stat().st_size / (1024 * 1024),
                "resolution": metadata.get("resolution", ""),
                "tags": tags,
                "scene_category": scene_cat,
                "color_palette": [],
                "created_at": datetime.now(),
            }
            to_insert.append(asset_data)
            stats["new"] += 1

    # 批量入库
    if to_insert:
        session = get_session()
        try:
            for d in to_insert:
                session.add(Asset(**d))
            session.commit()
            logger.info(f"素材入库: {len(to_insert)} 条")
        except Exception as e:
            session.rollback()
            logger.error(f"素材入库异常: {e}")
            stats["new"] = 0
            raise
        finally:
            session.close()

    # Phase 1.1+: check for stale assets in DB
    stale_count = 0
    try:
        session2 = get_session()
        # Asset already imported at module level — do NOT import again
        all_db = session2.query(Asset).all()
        for a in all_db:
            if not Path(a.file_path).exists():
                stale_count += 1
        session2.close()
    except Exception:
        stale_count = -1

    logger.info(f"扫描完成: 新增 {stats['new']}, 跳过(已存在) {stats['skipped']}, 排除 {stats.get('excluded', 0)}")
    if stale_count > 0:
        logger.warning(f"发现 {stale_count} 条数据库中已不存在的素材记录，建议运行: python run.py assets prune")
    elif stale_count == -1:
        logger.debug("stale check skipped")
    return stats


def _detect_library_type(file_path) -> str:
    """Phase 1.7: detect library_type from path."""
    p = str(Path(file_path).parent).replace("\\", "/")
    if "/production/" in p: return "production"
    if "/reference/" in p: return "reference"
    if "/rejected/" in p: return "rejected"
    if "/bgm/" in p or "/sfx/" in p: return "audio"
    # legacy fallback
    if "/local/" in p or "/clips/" in p: return "production"
    return "unknown"

def _detect_category(file_path) -> str:
    """Phase 1.6: detect asset category from directory path."""
    from pathlib import Path
    p = str(Path(file_path).parent).replace("\\", "/")
    cats = {
        "/short_drama/dialogue": "short_drama_dialogue",
        "/short_drama/reaction": "short_drama_reaction",
        "/short_drama/conflict": "short_drama_conflict",
        "/short_drama/stage": "short_drama_stage",
        "/short_drama": "short_drama",
        "/fitness": "fitness",
        "/scenery": "scenery",
        "/bgm": "bgm",
        "/sfx": "sfx",
        "/test_photos": "test",
        "/test": "test",
    }
    # Check file name keywords
    name_lower = Path(file_path).stem.lower()
    if any(kw in name_lower for kw in ["fitness", "gym", "train", "workout", "dscf", "example"]):
        for kw in ["fitness", "gym", "train", "workout"]:
            if kw in name_lower: return "fitness"
        for kw in ["dscf", "example"]:
            if kw in name_lower: return "test"
    for path_key, cat in sorted(cats.items(), key=lambda x: -len(x[0])):
        if path_key in p:
            return cat
    return ""


def _extract_metadata(file_path: Path, media_type: str) -> dict:
    """提取媒体文件元数据。

    视频：OpenCV 读取帧数/FPS → 时长，宽高 → 分辨率
    图片：Pillow 读取宽高 → 分辨率
    音频：librosa 读取采样数/采样率 → 时长
    """
    meta = {"duration": 0.0, "resolution": ""}

    try:
        if media_type == "video":
            import cv2
            cap = cv2.VideoCapture(str(file_path))
            if cap.isOpened():
                fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
                frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
                meta["duration"] = frame_count / max(fps, 1)
                w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                meta["resolution"] = f"{w}x{h}"
                cap.release()

        elif media_type == "image":
            from PIL import Image
            with Image.open(file_path) as img:
                meta["resolution"] = f"{img.width}x{img.height}"

        elif media_type == "audio":
            try:
                import librosa
                y, sr = librosa.load(str(file_path), sr=None)
                meta["duration"] = len(y) / sr
            except Exception:
                pass

    except Exception as e:
        logger.debug(f"元数据提取失败 [{file_path.name}]: {e}")

    return meta


def _extract_tags(filename: str) -> list[str]:
    """从文件名中提取基础标签。

    用常见分隔符拆词，过滤掉纯数字、单字、过短/过长的片段。
    例: "夕阳风景-航拍4K视频" → ["夕阳", "风景", "航拍", "4K", "视频"]
    """
    # 按分隔符拆词
    parts = re.split(r"[-_\s,，、。\.\+]+", filename)
    tags = []
    for p in parts:
        p = p.strip()
        # 过滤：空、纯空白、长度<2（但保留纯英文+数字如4K）、长度>20
        if not p:
            continue
        if len(p) < 2 and not re.match(r"^[A-Za-z0-9]+$", p):
            continue
        if re.match(r"^\d+$", p):
            continue
        if len(p) > 20:
            continue
        tags.append(p)
    return tags


# ═══════════════════════════════════════════════════════════════
# 命令行测试入口
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import sys
    import argparse

    logger.remove()
    logger.add(sys.stderr, level="INFO",
               format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
               colorize=True)

    parser = argparse.ArgumentParser(description="本地素材扫描器")
    parser.add_argument("--dir", "-d", nargs="*", default=None,
                        help="要扫描的目录（默认使用config中的local_dirs）")
    parser.add_argument("--source", default="local",
                        help="来源标签 (默认: local)")
    args = parser.parse_args()

    result = scan_directory(directories=args.dir, source=args.source)
    print(f"结果: {result}")
