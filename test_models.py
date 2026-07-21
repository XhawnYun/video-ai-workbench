"""
数据库模型实测验证 — 建表 + CRUD + relationship 查询 + 删除重建。

验证 8 张表: discoveries / assets / analyses / storyboards /
           videos / publish_logs / performance / ad_campaigns
"""
import sys
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.db import create_tables, get_session, close_db
from src.models import (
    Discovery, Asset, Analysis, Storyboard,
    Video, PublishLog, Performance, AdCampaign,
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

# ---- 准备工作：使用独立测试库 ----
old_db = Path("data/test_models.db")
old_db.unlink(missing_ok=True)
print("使用独立测试库: data/test_models.db")

# 临时覆盖配置中的数据库路径
from src.config import get_config
cfg = get_config()
original_db_path = cfg.paths.db_path
cfg.paths.db_path = str(old_db.resolve())

create_tables()
print("create_tables() 执行完成\n")

# ================================================================
print("=" * 55)
print("1. 表存在性验证")
print("=" * 55)
from sqlalchemy import inspect
session = get_session()
insp = inspect(session.get_bind())
table_names = insp.get_table_names()
expected = ["discoveries", "assets", "analyses", "storyboards",
            "videos", "publish_logs", "performance", "ad_campaigns"]
for t in expected:
    check(f"表 [{t}] 存在", t in table_names)
print(f"  实际表数: {len(table_names)}, 预期: {len(expected)}")

# ================================================================
print("\n" + "=" * 55)
print("2. Discovery (采集结果) — CRUD")
print("=" * 55)

# CREATE
d = Discovery(
    source_platform="xiaohongshu",
    video_id="xhs_abc123",
    video_url="https://www.xiaohongshu.com/explore/abc123",
    title="测试爆款视频",
    author_id="author_001",
    author_name="科技小明",
    follower_count=15000,
    like_count=3200,
    comment_count=456,
    share_count=1200,
    play_count=85000,
    duration_sec=45.5,
    publish_time=datetime(2026, 5, 15, 18, 30),
    tags=["科技", "AI", "测评"],
    md5_hash="d41d8cd98f00b204e9800998ecf8427e",
)
session.add(d)
session.commit()
check("INSERT discovery", d.id is not None and d.id > 0)

# READ
d2 = session.query(Discovery).filter(Discovery.video_id == "xhs_abc123").first()
check("SELECT discovery", d2 is not None and d2.title == "测试爆款视频")

# UPDATE
d2.like_count = 5000
session.commit()
d3 = session.query(Discovery).filter(Discovery.video_id == "xhs_abc123").first()
check("UPDATE discovery (likes 3200→5000)", d3.like_count == 5000)

# JSON 字段
check("JSON tags 正常", "AI" in d3.tags)

# ================================================================
print("\n" + "=" * 55)
print("3. Asset (素材索引) — CRUD")
print("=" * 55)

a = Asset(
    file_path="D:/video-ai-workbench/assets/local/bg_01.mp4",
    source="local",
    media_type="video",
    duration_sec=12.0,
    file_size_mb=8.5,
    resolution="1920x1080",
    tags=["空镜", "城市", "夜景"],
    scene_category="city_night",
    color_palette=["#1a1a2e", "#16213e", "#0f3460"],
)
session.add(a)
session.commit()
check("INSERT asset", a.id is not None)

a2 = session.query(Asset).filter(Asset.source == "local").first()
check("SELECT asset by source", a2 is not None)
check("color_palette JSON", len(a2.color_palette) == 3)

# ================================================================
print("\n" + "=" * 55)
print("4. Analysis (拆解报告) — FK 关联 Discovery")
print("=" * 55)

ana = Analysis(
    video_id=d.id,
    report_json_path="outputs/reports/xhs_abc123_analysis.json",
    html_path="outputs/reports/xhs_abc123_analysis.html",
    overall_score=78.5,
)
session.add(ana)
session.commit()
check("INSERT analysis (FK→discovery)", ana.id is not None)

ana2 = session.query(Analysis).filter(Analysis.video_id == d.id).first()
check("SELECT analysis by video_id", ana2 is not None)

# relationship 反向查询
check("Discovery → analyses (反向)", len(d.analyses) == 1)
check("Analysis → discovery (正向)", ana2.discovery is not None)
check("Analysis.discovery.title", ana2.discovery.title == "测试爆款视频")

# ================================================================
print("\n" + "=" * 55)
print("5. Storyboard (分镜表) — FK 关联 Analysis")
print("=" * 55)

sb = Storyboard(
    title="AI工具测评 — 重构版",
    source_analysis_id=ana.id,
    storyboard_json_path="outputs/storyboards/storyboard_001.json",
)
session.add(sb)
session.commit()
check("INSERT storyboard (FK→analysis)", sb.id is not None)

# relationship
check("Analysis → storyboards (反向)", len(ana.storyboards) == 1)
check("Storyboard → analysis (正向)", sb.analysis is not None)

# ================================================================
print("\n" + "=" * 55)
print("6. Video (生成视频) — FK 关联 Storyboard")
print("=" * 55)

v = Video(
    storyboard_id=sb.id,
    output_path="outputs/videos/AI工具测评_final.mp4",
    duration_sec=52.0,
)
session.add(v)
session.commit()
check("INSERT video (FK→storyboard)", v.id is not None)

# relationship
check("Storyboard → videos (反向)", len(sb.videos) == 1)
check("Video → storyboard (正向)", v.storyboard is not None)

# ================================================================
print("\n" + "=" * 55)
print("7. PublishLog (发布记录) — FK 关联 Video")
print("=" * 55)

pl = PublishLog(
    video_id=v.id,
    platform="xiaohongshu",
    publish_time=datetime(2026, 5, 20, 10, 0),
    status="published",
    post_url="https://www.xiaohongshu.com/explore/xhs_note_xyz",
)
session.add(pl)
session.commit()
check("INSERT publish_log (FK→video)", pl.id is not None)

check("Video → publish_logs (反向)", len(v.publish_logs) == 1)
check("PublishLog → video (正向)", pl.video is not None)

# ================================================================
print("\n" + "=" * 55)
print("8. Performance (表现数据) — FK 关联 PublishLog")
print("=" * 55)

# 插入多条表现数据（模拟多日统计）
for days_ago in [2, 1, 0]:
    perf = Performance(
        publish_log_id=pl.id,
        stat_date=datetime(2026, 5, 22 - days_ago),
        play_count=8500 + days_ago * 1200,
        like_count=320 + days_ago * 45,
        comment_count=45 + days_ago * 8,
        share_count=120 + days_ago * 15,
        collect_count=210 + days_ago * 30,
        finish_rate=0.42 + days_ago * 0.03,
        interaction_rate=0.051 - days_ago * 0.002,
    )
    session.add(perf)
session.commit()
check("INSERT performance x3 (FK→publish_log)", True)

perfs = session.query(Performance).filter(Performance.publish_log_id == pl.id).all()
check("SELECT performance (3条)", len(perfs) == 3)
check("finish_rate 范围", all(0 < p.finish_rate < 1 for p in perfs))

# relationship
check("PublishLog → performances (反向)", len(pl.performances) == 3)

# ================================================================
print("\n" + "=" * 55)
print("9. AdCampaign (广告投放) — FK 关联 Video")
print("=" * 55)

ad = AdCampaign(
    video_id=v.id,
    platform="xiaohongshu",
    campaign_id="xhs_ad_camp_001",
    budget=500.0,
    spend=235.5,
    roi=2.1,
    status="active",
)
session.add(ad)
session.commit()
check("INSERT ad_campaign (FK→video)", ad.id is not None)

check("Video → ad_campaigns (反向)", len(v.ad_campaigns) == 1)
check("AdCampaign → video (正向)", ad.video is not None)

# ================================================================
print("\n" + "=" * 55)
print("10. 级联删除测试")
print("=" * 55)

# 删掉一个 performance 记录
perf0 = perfs[0]
pid = perf0.id
session.delete(perf0)
session.commit()
remaining = session.query(Performance).filter(Performance.publish_log_id == pl.id).count()
check("DELETE performance (3→2)", remaining == 2)

# ================================================================
print("\n" + "=" * 55)
print("11. 重建测试（幂等）")
print("=" * 55)

session.close()
create_tables()  # 第二次调用，不应报错
check("create_tables() 幂等调用", True)

session = get_session()
counts = {}
for model in [Discovery, Asset, Analysis, Storyboard, Video,
              PublishLog, Performance, AdCampaign]:
    counts[model.__tablename__] = session.query(model).count()
check("旧数据保留 (discoveries)", counts["discoveries"] == 1)
check("旧数据保留 (assets)", counts["assets"] == 1)
check("旧数据保留 (analyses)", counts["analyses"] == 1)
check("旧数据保留 (storyboards)", counts["storyboards"] == 1)
check("旧数据保留 (videos)", counts["videos"] == 1)
check("旧数据保留 (publish_logs)", counts["publish_logs"] == 1)
check("旧数据保留 (performance)", counts["performance"] == 2)
check("旧数据保留 (ad_campaigns)", counts["ad_campaigns"] == 1)

session.close()
close_db()

# ================================================================
print("\n" + "=" * 55)
print(f"  结果: {passed} 通过 / {failed} 失败")
if failed == 0:
    print("  数据库模型定义全部验证通过!")
else:
    print(f"  有 {failed} 项失败，需要检查!")
print("=" * 55)

# 清理测试库并恢复原路径
cfg.paths.db_path = original_db_path
# 注意: Windows 下 SQLite 可能有文件锁残留，忽略清理错误
try:
    old_db.unlink(missing_ok=True)
except Exception:
    pass
