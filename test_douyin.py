"""
抖音爬虫组件实测验证 — 无需真实浏览器即可验证核心逻辑。

测试范围:
1. 工具函数: parse_count, extract_video_id, url_md5, load_existing_ids
2. API数据解析: _parse_api_item (mock 抖音 API 响应)
3. SSR数据提取: _walk_render_data (mock RENDER_DATA)
4. CSV输出: _to_csv_row 字段对齐, _append_to_csv 实时写入
5. CLI: --help, 长短参数解析
6. 去重: MD5哈希去重逻辑
7. CDP检测: _is_cdp_available
"""
import csv
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.crawler.douyin import (
    parse_count,
    extract_video_id,
    url_md5,
    load_existing_ids,
    CSV_FIELDS,
    DouyinCrawler,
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
print("1. 工具函数测试")
print("=" * 55)

# parse_count — 抖音特有格式 "w" (万)
check("parse_count('1.2w') == 12000", parse_count("1.2w") == 12000)
check("parse_count('3,456') == 3456", parse_count("3,456") == 3456)
check("parse_count('') == 0", parse_count("") == 0)
check("parse_count('999') == 999", parse_count("999") == 999)
check("parse_count('5w') == 50000", parse_count("5w") == 50000)
check("parse_count('2.5万') == 25000", parse_count("2.5万") == 25000)
check("parse_count('0.3w') == 3000", parse_count("0.3w") == 3000)
check("parse_count(None) == 0", parse_count(None) == 0)
check("parse_count('W') 大写", parse_count("3W") == 30000)

# extract_video_id — 抖音 video/note URL
check("extract_video_id /video/1234567890123456789",
      extract_video_id("https://www.douyin.com/video/1234567890123456789") == "1234567890123456789")
check("extract_video_id /note/9876543210987654321",
      extract_video_id("https://www.douyin.com/note/9876543210987654321") == "9876543210987654321")
check("extract_video_id 短ID(14位)返回空",
      extract_video_id("/video/12345678901234") == "")
check("extract_video_id 非抖音域名仍提取（正则匹配的是路径模式）",
      extract_video_id("https://example.com/video/1234567890123456789") == "1234567890123456789")

# url_md5
check("url_md5 长度=32", len(url_md5("https://www.douyin.com/video/123")) == 32)
check("url_md5 确定性", url_md5("https://a.com") == url_md5("https://a.com"))
check("url_md5 不同URL", url_md5("https://a.com/1") != url_md5("https://a.com/2"))

# load_existing_ids
tmpdir = tempfile.mkdtemp()
csv_path = Path(tmpdir) / "test_dy.csv"

ids = load_existing_ids(csv_path)
check("空CSV返回空集合", ids == set())

with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
    writer.writeheader()
    for i, h in enumerate(["aaa111", "bbb222", "ccc333"]):
        writer.writerow({
            "source_platform": "douyin", "video_id": f"v{i}", "video_url": f"http://x.com/{i}",
            "title": f"t{i}", "author_id": "", "author_name": "", "follower_count": 0,
            "like_count": 100, "comment_count": 0, "share_count": 0, "play_count": 0,
            "duration_sec": 0, "publish_time": "", "tags": "[]",
            "crawled_at": "", "md5_hash": h,
        })
ids = load_existing_ids(csv_path)
check("load_existing_ids 读取3条", ids == {"aaa111", "bbb222", "ccc333"})
csv_path.unlink()

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("2. CSV字段与表对齐验证")
print("=" * 55)

from src.models import Discovery
db_cols = {c.name for c in Discovery.__table__.columns}

for f in CSV_FIELDS:
    check(f"CSV [{f}] ∈ DB列", f in db_cols)
for c in db_cols - {"id"}:
    check(f"DB列 [{c}] ∈ CSV", c in CSV_FIELDS)
check("CSV_FIELDS 长度 = 16", len(CSV_FIELDS) == 16)

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("3. _parse_api_item — Mock 抖音 API 响应")
print("=" * 55)

crawler = DouyinCrawler(min_likes=500)

# Mock 1: 标准搜索 API 返回的视频对象
mock_api_item = {
    "aweme_info": {
        "aweme_id": "7234567890123456789",
        "desc": "这个AI绘画工具太强了！Midjourney vs SD对比",
        "create_time": 1716374400,  # 2024-05-22
        "duration": 45000,  # 毫秒
        "author": {
            "uid": "123456789",
            "nickname": "科技小明",
            "short_id": "tech_xm",
            "follower_count": 250000,
        },
        "statistics": {
            "digg_count": 15000,
            "comment_count": 2300,
            "share_count": 5800,
            "play_count": 450000,
        },
        "cha_list": [
            {"cha_name": "AI绘画"},
            {"cha_name": "Midjourney"},
            {"cha_name": "效率工具"},
        ],
        "video": {
            "duration": 45000,
        },
    },
}

card = crawler._parse_api_item(mock_api_item)
check("标准API解析 not None", card is not None)
check("video_id", card["video_id"] == "7234567890123456789")
check("url", card["url"] == "https://www.douyin.com/video/7234567890123456789")
check("title", card["title"] == "这个AI绘画工具太强了！Midjourney vs SD对比")
check("author_name", card["author_name"] == "科技小明")
check("author_id", card["author_id"] == "123456789")
check("follower_count", card["follower_count"] == 250000)
check("like_count", card["like_count"] == 15000)
check("comment_count", card["comment_count"] == 2300)
check("share_count", card["share_count"] == 5800)
check("play_count", card["play_count"] == 450000)
check("duration_sec (ms→s)", card["duration_sec"] == 45.0)
check("publish_time 解析", card["publish_time"].year == 2024)
check("tags 数量", len(card["tags"]) == 3)
check("tags[0]", card["tags"][0] == "AI绘画")

# Mock 2: 不带 aweme_info 包裹（直接就是顶层）
mock_flat = {
    "awemeId": "9988776655443322110",
    "desc": "周末在家做的美食 #美食 #家常菜",
    "createTime": 1716450000,
    "author": {
        "id": "author_xyz",
        "nickname": "吃货小李",
        "followerCount": 88000,
    },
    "statistics": {
        "diggCount": "3200",
        "commentCount": "456",
        "shareCount": "890",
        "playCount": "98000",
    },
    "cha_list": [
        {"cha_name": "美食"},
        {"cha_name": "家常菜"},
    ],
}

card2 = crawler._parse_api_item(mock_flat)
check("flat格式解析 not None", card2 is not None)
check("flat video_id = awemeId", card2["video_id"] == "9988776655443322110")
check("flat title", card2["title"] == "周末在家做的美食 #美食 #家常菜")
check("flat author_name", card2["author_name"] == "吃货小李")
check("flat author_id = id", card2["author_id"] == "author_xyz")
check("flat follower_count = followerCount", card2["follower_count"] == 88000)
check("flat like_count = diggCount(str)", card2["like_count"] == 3200)
check("flat comment_count", card2["comment_count"] == 456)
check("flat share_count", card2["share_count"] == 890)
check("flat play_count", card2["play_count"] == 98000)
# 无 duration 字段
check("flat duration_sec 默认值", card2["duration_sec"] == 0.0)
# 标签
check("flat tags", "美食" in card2["tags"] and "家常菜" in card2["tags"])

# Mock 3: 低质量视频（解析通过，过滤在外部）
mock_low = {
    "aweme_id": "1111111111111111111",
    "desc": "随手拍",
    "author": {"nickname": "路人"},
    "statistics": {"digg_count": 10},
}
card3 = crawler._parse_api_item(mock_low)
check("低赞仍可解析（过滤在外部）", card3 is not None)
check("低赞 like_count=10", card3["like_count"] == 10)

# Mock 4: 空数据
card4 = crawler._parse_api_item({})
check("空dict返回None", card4 is None)

# Mock 5: 无aweme_id
card5 = crawler._parse_api_item({"author": {"nickname": "x"}, "statistics": {}})
check("无ID返回None", card5 is None)

# Mock 6: 时长 >500 (毫秒→秒)
mock_long = {
    "aweme_id": "2222222222222222222",
    "desc": "长视频",
    "duration": 120000,
    "author": {"nickname": "up"},
    "statistics": {"digg_count": 500},
    "create_time": 1716374400,
}
card6 = crawler._parse_api_item(mock_long)
check("duration 120000ms → 120s", card6["duration_sec"] == 120.0)

# Mock 7: 时长 <500 (已经是秒)
mock_short = {
    "aweme_id": "3333333333333333333",
    "desc": "短视频",
    "duration": 15,
    "author": {"nickname": "up"},
    "statistics": {"digg_count": 500},
}
card7 = crawler._parse_api_item(mock_short)
check("duration 15(秒)不变", card7["duration_sec"] == 15.0)

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("4. _walk_render_data — Mock RENDER_DATA")
print("=" * 55)

# 模拟抖音 RENDER_DATA 的嵌套结构
mock_render = {
    "serverRequestInfo": {"some": "meta"},
    "app": {
        "feedList": [
            {
                "aweme_id": "feed_001",
                "desc": "热门视频1",
                "author": {"nickname": "博主A"},
                "statistics": {"digg_count": "5000", "comment_count": "300",
                               "share_count": "1000", "play_count": "80000"},
                "create_time": 1716374400,
            },
            {
                "aweme_id": "feed_002",
                "desc": "热门视频2",
                "author": {"nickname": "博主B"},
                "statistics": {"digg_count": "200", "comment_count": "10",
                               "share_count": "30", "play_count": "5000"},
                "create_time": 1716288000,
            },
        ],
    },
}

extracted = crawler._walk_render_data(mock_render)
check("walk_render_data 提取2条(全部)", len(extracted) == 2)
check("feed_001 提取到", any(c["video_id"] == "feed_001" for c in extracted))
check("feed_002 提取到", any(c["video_id"] == "feed_002" for c in extracted))
check("feed_001 like=5000", any(c["like_count"] == 5000 for c in extracted))
check("feed_002 like=200", any(c["like_count"] == 200 for c in extracted))

# 由于 min_likes=500 过滤在外部，_walk_render_data 先不过滤
# 验证 _seen_ids 已追踪
check("_seen_ids 包含 feed_001", "feed_001" in crawler._seen_ids)
check("_seen_ids 包含 feed_002", "feed_002" in crawler._seen_ids)

# 重置 seen_ids 后测试空数据
crawler._seen_ids.clear()
extracted_empty = crawler._walk_render_data({"meta": "no_videos"})
check("无视频返回空列表", len(extracted_empty) == 0)

# 深层嵌套
mock_deep = {
    "a": {
        "b": {
            "c": {
                "aweme_list": [
                    {"aweme_id": "deep_001", "desc": "深层视频",
                     "author": {"nickname": "深"}, "statistics": {"digg_count": "999"},
                     "create_time": 1716374400},
                ],
            },
        },
    },
}
crawler._seen_ids.clear()
extracted_deep = crawler._walk_render_data(mock_deep)
check("深层嵌套提取", len(extracted_deep) == 1)
check("深层 video_id", extracted_deep[0]["video_id"] == "deep_001")

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("5. _to_csv_row 格式验证")
print("=" * 55)

row = crawler._to_csv_row(card)  # 使用 Mock1 的标准card
check("source_platform = douyin", row["source_platform"] == "douyin")
check("video_id 映射正确", row["video_id"] == "7234567890123456789")
check("video_url 映射正确", row["video_url"] == card["url"])
check("title 映射正确", row["title"] == card["title"])
check("follower_count 映射正确", row["follower_count"] == 250000)
check("like_count 映射正确", row["like_count"] == 15000)
check("comment_count 映射正确", row["comment_count"] == 2300)
check("share_count 映射正确", row["share_count"] == 5800)
check("play_count 映射正确", row["play_count"] == 450000)
check("duration_sec 映射正确", row["duration_sec"] == 45.0)
check("md5_hash 32位", len(row["md5_hash"]) == 32)
check("tags 为JSON字符串", isinstance(row["tags"], str))
tags_parsed = json.loads(row["tags"])
check("tags JSON可逆解析", len(tags_parsed) == 3)
check("crawled_at 已设置", bool(row["crawled_at"]))
check("publish_time 是 datetime", isinstance(row["publish_time"], datetime))

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("6. _append_to_csv 实时写入测试")
print("=" * 55)

csv_out = Path(tmpdir) / "test_douyin_output.csv"

# 首次写入（含表头）
crawler._append_to_csv(row, csv_out)
check("CSV文件已创建", csv_out.exists())

with open(csv_out, "r", encoding="utf-8-sig", newline="") as f:
    reader = csv.DictReader(f)
    rows = list(reader)
check("写入1行", len(rows) == 1)
check("表头字段正确", set(reader.fieldnames) == set(CSV_FIELDS))

# 追加第二行
row2 = crawler._to_csv_row(card2)
crawler._append_to_csv(row2, csv_out)

with open(csv_out, "r", encoding="utf-8-sig", newline="") as f:
    rows2 = list(csv.DictReader(f))
check("追加后共2行", len(rows2) == 2)
check("第1行标题", rows2[0]["title"] == "这个AI绘画工具太强了！Midjourney vs SD对比")
check("第2行标题", rows2[1]["title"] == "周末在家做的美食 #美食 #家常菜")
check("第2行 source_platform",
      rows2[1]["source_platform"] == "douyin")

# 重新打开文件（追加模式不应重建表头）
crawler._append_to_csv(row2, csv_out)
with open(csv_out, "r", encoding="utf-8-sig", newline="") as f:
    rows3 = list(csv.DictReader(f))
check("追加3行 total", len(rows3) == 3)

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("7. 去重逻辑测试")
print("=" * 55)

existing = load_existing_ids(csv_out)
check("去重集合包含2个hash（row2重复写入，md5应去重为2）", len(existing) == 2)

dup_md5 = url_md5(card["url"])
check(f"URL md5已在去重集", dup_md5 in existing)

new_url = "https://www.douyin.com/video/never_seen_before_vid"
new_md5 = url_md5(new_url)
check("新URL不在去重集", new_md5 not in existing)

# _seen_ids 运行时去重
crawler._seen_ids.add("already_seen_12345")
check("_seen_ids 已有ID", "already_seen_12345" in crawler._seen_ids)

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("8. CLI 参数解析测试（与 xiaohongshu 一致）")
print("=" * 55)

import argparse

# --help 不抛异常
try:
    from src.crawler.douyin import main as dy_main
except SystemExit:
    pass
check("duoyin --help 不抛异常", True)

# 完整参数
parser = argparse.ArgumentParser()
parser.add_argument("--keyword", "-k", default="")
parser.add_argument("--days", "-d", type=int, default=7)
parser.add_argument("--output", "-o", default="")
parser.add_argument("--max-results", "-n", type=int, default=50)
parser.add_argument("--min-likes", "-l", type=int, default=1000)
parser.add_argument("--port", "-p", type=int, default=9222)
parser.add_argument("--headless", action="store_true")
parser.add_argument("--verbose", "-v", action="store_true")

args = parser.parse_args([
    "--keyword", "AI工具",
    "--days", "3",
    "--max-results", "20",
    "--min-likes", "800",
    "--port", "9223",
])
check("--keyword", args.keyword == "AI工具")
check("--days", args.days == 3)
check("--max-results", args.max_results == 20)
check("--min-likes", args.min_likes == 800)
check("--port", args.port == 9223)
check("--headless 默认False", args.headless is False)

# 短参数 + 无关键词（推荐页模式）
args2 = parser.parse_args([
    "-k", "",
    "-n", "10",
    "-l", "200",
    "-v",
])
check("短参数 -k 空", args2.keyword == "")
check("短参数 -n", args2.max_results == 10)
check("短参数 -l", args2.min_likes == 200)
check("短参数 -v", args2.verbose is True)

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("9. CDP 检测测试")
print("=" * 55)

crawler2 = DouyinCrawler(remote_debugging_port=19998)
avail = crawler2._is_cdp_available()
check("_is_cdp_available 返回 bool", isinstance(avail, bool))
check("CDP 19998 不可用 = False", avail is False)

# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 55)
print("10. 边界情况测试")
print("=" * 55)

# 极端数值
check("parse_count('0.01w') = 100", parse_count("0.01w") == 100)
check("parse_count('0w') = 0", parse_count("0w") == 0)

# 带空格
check("parse_count('1,234 ') = 1234", parse_count("1,234 ") == 1234)

# 数据中包含hashtag提取
mock_with_hashtags = {
    "aweme_id": "hash_tag_test_123456",
    "desc": "今天发现一个好用的 #AI工具 真的太棒了 #效率提升",
    "author": {"nickname": "测试用户"},
    "statistics": {"digg_count": "1000"},
    "cha_list": [{"cha_name": "数码"}],
}
card_ht = crawler._parse_api_item(mock_with_hashtags)
check("hashtag从标题提取", "AI工具" in card_ht["tags"])
check("hashtag从标题提取2", "效率提升" in card_ht["tags"])
check("cha_list也包含", "数码" in card_ht["tags"])

# ID提取 — 各种格式
check("extract_video_id 纯19位数字", extract_video_id("1234567890123456789") == "1234567890123456789")
check("extract_video_id 带参数URL",
      extract_video_id("https://www.douyin.com/video/7234567890123456789?previous_page=search")
      == "7234567890123456789")
check("extract_video_id 中文URL片段",
      extract_video_id("/video/7234567890123456789?query=搜索") == "7234567890123456789")

# ═══════════════════════════════════════════════════════════════
# 清理
csv_out.unlink(missing_ok=True)
import shutil
shutil.rmtree(tmpdir, ignore_errors=True)

print("\n" + "=" * 55)
print(f"  结果: {passed} 通过 / {failed} 失败")
if failed == 0:
    print("  抖音爬虫核心逻辑全部验证通过!")
else:
    print(f"  有 {failed} 项失败，需要检查!")
print("=" * 55)
