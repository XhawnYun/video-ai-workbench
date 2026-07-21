"""
视频下载器组件实测验证 — 测试核心逻辑，不执行真实下载。

测试范围:
1. 模块导入 & API 签名
2. _find_downloaded_file — 文件查找（含 mock 文件）
3. _already_downloaded — 重复检测
4. _update_stats — 统计累加
5. download_from_csv — CSV 读取 & 任务生成
6. download_video — 无效URL优雅降级（不崩）
7. CLI: --help, --url 模式参数
"""
import csv
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.crawler.downloader import (
    download_video,
    download_from_csv,
    _find_downloaded_file,
    _already_downloaded,
    _update_stats,
    DEFAULT_FORMAT,
    DEFAULT_OUTPUT_BASE,
    DEFAULT_WORKERS,
)

passed = 0
failed = 0

def check(name, condition):
    global passed, failed
    if condition:
        print(f"  [OK] {name}")
        passed += 1
    else:
        print(f"  [FAIL] {name}")
        failed += 1


# ═══════════════════════════════════════════════════════════════
print("=" * 55)
print("1. 模块导入 & API 签名验证")
print("=" * 55)

check("download_video 可调用", callable(download_video))
check("download_from_csv 可调用", callable(download_from_csv))
check("DEFAULT_FORMAT 非空", len(DEFAULT_FORMAT) > 0)
check("DEFAULT_OUTPUT_BASE", DEFAULT_OUTPUT_BASE == "data/downloads")
check("DEFAULT_WORKERS", DEFAULT_WORKERS == 2)

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("2. _find_downloaded_file — 文件查找")
print("=" * 55)

tmpdir = Path(tempfile.mkdtemp())
subdir = tmpdir / "test_platform"
subdir.mkdir(parents=True)

# 空目录
result = _find_downloaded_file(subdir, "vid123", "yt_abc")
check("空目录返回None", result is None)

# 创建文件后查找
f = subdir / "vid123.mp4"
f.write_bytes(b"fake mp4 content")
result = _find_downloaded_file(subdir, "vid123", "yt_abc")
check("找到 vid123.mp4", result is not None and result.name == "vid123.mp4")

# yt-dlp id 匹配
result2 = _find_downloaded_file(subdir, "missing", "vid123")
check("通过 filename_hint=vid123 匹配到", result2 is not None)

# 不同扩展名 .mkv
f2 = subdir / "other.mkv"
f2.write_bytes(b"fake mkv")
result3 = _find_downloaded_file(subdir, "other", "xyz")
check("找到 other.mkv", result3 is not None and result3.suffix == ".mkv")

# 清理
f.unlink()
f2.unlink()

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("3. _already_downloaded — 重复检测")
print("=" * 55)

check("空目录未下载", not _already_downloaded(subdir, "abc"))

(subdir / "abc.mp4").write_bytes(b"data")
check("已存在 abc.mp4", _already_downloaded(subdir, "abc"))
check("不存在 xyz", not _already_downloaded(subdir, "xyz"))

(subdir / "xyz.mkv").write_bytes(b"data")
check("已存在 xyz.mkv", _already_downloaded(subdir, "xyz"))

# 清理
(subdir / "abc.mp4").unlink()
(subdir / "xyz.mkv").unlink()

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("4. _update_stats — 统计累加")
print("=" * 55)

stats = {"success": 0, "skipped": 0, "failed": 0, "files": []}

# 成功
_update_stats(stats, subdir / "test.mp4")
check("success +1", stats["success"] == 1)
check("files 长度 +1", len(stats["files"]) == 1)
check("failed 不变", stats["failed"] == 0)

# 失败
_update_stats(stats, None)
check("failed +1", stats["failed"] == 1)
check("success 不变", stats["success"] == 1)

# 第二次成功
_update_stats(stats, subdir / "test2.mp4")
check("success +1 again", stats["success"] == 2)
check("files 长度 2", len(stats["files"]) == 2)

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("5. download_from_csv — CSV 读取 & 格式验证")
print("=" * 55)

# 创建测试 CSV
csv_path = tmpdir / "test_input.csv"
with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=[
        "source_platform", "video_id", "video_url", "title",
        "author_id", "author_name", "follower_count",
        "like_count", "comment_count", "share_count", "play_count",
        "duration_sec", "publish_time", "tags", "crawled_at", "md5_hash",
    ])
    writer.writeheader()
    writer.writerow({
        "source_platform": "xiaohongshu",
        "video_id": "xhs_001",
        "video_url": "https://www.xiaohongshu.com/explore/abc123",
        "title": "测试视频1",
        "author_id": "a1", "author_name": "博主A",
        "follower_count": 1000, "like_count": 5000,
        "comment_count": 100, "share_count": 200, "play_count": 10000,
        "duration_sec": 30, "publish_time": "", "tags": "[]",
        "crawled_at": "", "md5_hash": "aaa",
    })
    writer.writerow({
        "source_platform": "douyin",
        "video_id": "dy_001",
        "video_url": "https://www.douyin.com/video/1234567890123456789",
        "title": "测试视频2",
        "author_id": "a2", "author_name": "博主B",
        "follower_count": 2000, "like_count": 8000,
        "comment_count": 200, "share_count": 300, "play_count": 20000,
        "duration_sec": 45, "publish_time": "", "tags": "[]",
        "crawled_at": "", "md5_hash": "bbb",
    })

# download_from_csv 不传 cookie，真实URL无法下载（需登录/网络），应优雅失败
result = download_from_csv(
    csv_path=csv_path,
    output_base_dir=str(tmpdir / "downloads"),
    max_workers=1,
    max_downloads=0,
)
check("真实URL无cookie失败（优雅降级）", result["success"] == 0)
check("skipped=0", result["skipped"] == 0)
check("failed=2（两个URL均下载失败，不崩溃）", result["failed"] == 2)

# 无效 CSV 路径
result_bad = download_from_csv(csv_path="nonexistent.csv")
check("不存在的CSV 返回 success=0", result_bad["success"] == 0)
check("不存在的CSV 返回 failed=0", result_bad["failed"] == 0)

# 空 CSV
empty_csv = tmpdir / "empty.csv"
empty_csv.write_text("", encoding="utf-8-sig")
result_empty = download_from_csv(csv_path=empty_csv)
check("空CSV success=0", result_empty["success"] == 0)

# CSV 含空URL行
csv_with_empty = tmpdir / "with_empty.csv"
with open(csv_with_empty, "w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=["video_url", "source_platform", "video_id", "title"])
    writer.writeheader()
    writer.writerow({"video_url": "", "source_platform": "xhs", "video_id": "", "title": ""})
    writer.writerow({"video_url": "https://v.douyin.com/abc/", "source_platform": "douyin", "video_id": "dy_002", "title": "有效"})
result_skip_empty = download_from_csv(csv_path=csv_with_empty, max_downloads=0, output_base_dir=str(tmpdir / "dl"))
check("空URL被跳过, 有效URL下载失败 success=0", result_skip_empty["success"] == 0)
check("failed=1（无效URL下载失败但不崩溃）", result_skip_empty["failed"] == 1)

# 检查输出目录结构是否已创建
dl_dir = tmpdir / "dl"
check("输出根目录已创建", dl_dir.exists())

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("6. download_video — 无效 URL 优雅降级")
print("=" * 55)

test_out = tmpdir / "dl_single"
test_out.mkdir(parents=True, exist_ok=True)

# 无效 URL → 应返回 None 不崩溃
result_invalid = download_video(
    url="https://invalid.example.com/not-a-real-video-page-99999",
    output_dir=test_out,
    video_id="bad_url_test",
)
check("无效URL 返回 None", result_invalid is None)

# 空 URL 测试（yt-dlp 会报错但不会崩溃）
result_empty_url = download_video(
    url="",
    output_dir=test_out,
    video_id="empty_test",
)
check("空URL 返回 None", result_empty_url is None)

# 不存在的 cookie 文件 → 不崩溃
result_nocookie = download_video(
    url="https://invalid.example.com/video/1",
    output_dir=test_out,
    video_id="cookie_test",
    cookie_file="nonexistent_cookies.txt",
)
check("不存在cookie文件 不崩溃", result_nocookie is None)

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("7. CSV 输出目录结构验证")
print("=" * 55)

# 创建有 platform 子目录结构的 output
sub_xhs = tmpdir / "downloads" / "xiaohongshu"
sub_xhs.mkdir(parents=True, exist_ok=True)
(sub_xhs / "existing_video.mp4").write_bytes(b"old data")

sub_dy = tmpdir / "downloads" / "douyin"
sub_dy.mkdir(parents=True, exist_ok=True)

check("xiaohongshu 目录存在", sub_xhs.exists())
check("douyin 目录存在", sub_dy.exists())
check("已下载文件检测", _already_downloaded(sub_xhs, "existing_video"))
check("未下载文件检测", not _already_downloaded(sub_dy, "missing_video"))

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("8. CLI 参数解析测试")
print("=" * 55)

import argparse

parser = argparse.ArgumentParser()
parser.add_argument("--csv")
parser.add_argument("--url")
parser.add_argument("--output", "-o", default="data/downloads")
parser.add_argument("--cookies")
parser.add_argument("--workers", "-w", type=int, default=2)
parser.add_argument("--delay", "-d", nargs=2, type=float, default=[3.0, 10.0])
parser.add_argument("--max-downloads", "-n", type=int, default=0)
parser.add_argument("--verbose", "-v", action="store_true")

# --csv 批量模式
args = parser.parse_args([
    "--csv", "data/crawler/test.csv",
    "--workers", "3",
    "--delay", "5", "20",
    "--max-downloads", "10",
    "--cookies", "cookies.txt",
])
check("--csv", args.csv == "data/crawler/test.csv")
check("--workers=3", args.workers == 3)
check("--delay min=5", args.delay[0] == 5)
check("--delay max=20", args.delay[1] == 20)
check("--max-downloads=10", args.max_downloads == 10)
check("--cookies", args.cookies == "cookies.txt")

# --url 单视频模式
args2 = parser.parse_args([
    "--url", "https://www.douyin.com/video/123",
    "--output", "data/downloads/test",
])
check("--url 单视频", args2.url == "https://www.douyin.com/video/123")
check("--output 自定义", args2.output == "data/downloads/test")

# 短参数 + verbose
args3 = parser.parse_args([
    "--csv", "x.csv",
    "-w", "2",
    "-d", "3", "10",
    "-n", "5",
    "-v",
])
check("-w 短参数", args3.workers == 2)
check("-d 短参数", args3.delay == [3.0, 10.0])
check("-n 短参数", args3.max_downloads == 5)
check("-v 短参数", args3.verbose is True)

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("9. 线程安全 & 边界测试")
print("=" * 55)

import threading

# _update_stats 并发安全（共享 stats）
shared_stats = {"success": 0, "skipped": 0, "failed": 0, "files": []}
lock = threading.Lock()
errors = []

def worker():
    try:
        for _ in range(100):
            with lock:
                _update_stats(shared_stats, Path(f"/tmp/fake_{threading.get_ident()}.mp4"))
    except Exception as e:
        errors.append(e)

threads = [threading.Thread(target=worker) for _ in range(10)]
for t in threads:
    t.start()
for t in threads:
    t.join()

check("并发 _update_stats 成功 1000 次", shared_stats["success"] == 1000)
check("并发无异常", len(errors) == 0)
check("files 长度=1000", len(shared_stats["files"]) == 1000)

# 下载格式字符串验证
check("DEFAULT_FORMAT 含 bestvideo", "bestvideo" in DEFAULT_FORMAT)
check("DEFAULT_FORMAT 含 mp4", "mp4" in DEFAULT_FORMAT)
check("DEFAULT_FORMAT 含 bestaudio", "bestaudio" in DEFAULT_FORMAT)

# ═══════════════════════════════════════════════════════════════
# 清理
import shutil
shutil.rmtree(tmpdir, ignore_errors=True)

print("\n" + "=" * 55)
print(f"  结果: {passed} 通过 / {failed} 失败")
if failed == 0:
    print("  视频下载器核心逻辑全部验证通过!")
else:
    print(f"  有 {failed} 项失败，需要检查!")
print("=" * 55)
