"""
SQLAlchemy 2.0 ORM 模型定义 — 8张核心表。

表关系：
  discoveries (采集) ← analyses (拆解)
  analyses           ← storyboards (分镜)
  storyboards        ← videos (生成视频)
  videos             ← publish_logs (发布)
  publish_logs       ← performance (表现)
  videos             ← ad_campaigns (广告)
"""

from datetime import datetime
from pathlib import Path

from sqlalchemy import (
    Column, Integer, String, Float, Text, DateTime, ForeignKey,
    JSON, LargeBinary, create_engine,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


# ============================================================
# 1. discoveries — 爬虫采集结果
# ============================================================
class Discovery(Base):
    __tablename__ = "discoveries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source_platform = Column(String(32), nullable=False, index=True)       # xiaohongshu / douyin
    video_id = Column(String(128), nullable=False, index=True)             # 平台侧视频ID
    video_url = Column(String(512), nullable=False)
    title = Column(Text, default="")
    author_id = Column(String(128), default="")
    author_name = Column(String(128), default="")
    follower_count = Column(Integer, default=0)
    like_count = Column(Integer, default=0)
    comment_count = Column(Integer, default=0)
    share_count = Column(Integer, default=0)
    play_count = Column(Integer, default=0)
    duration_sec = Column(Float, default=0.0)
    publish_time = Column(DateTime, nullable=True)
    tags = Column(JSON, default=list)
    crawled_at = Column(DateTime, default=datetime.now)
    md5_hash = Column(String(64), unique=True, index=True)

    # 关联
    analyses = relationship("Analysis", back_populates="discovery", lazy="select")

    def __repr__(self):
        return f"<Discovery {self.source_platform}:{self.video_id}>"


# ============================================================
# 2. assets — 素材索引
# ============================================================
class Asset(Base):
    __tablename__ = "assets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    file_path = Column(String(512), nullable=False, unique=True)
    source = Column(String(32), nullable=False, default="manual")         # crawler / local / manual
    media_type = Column(String(16), nullable=False)                        # video / image / audio
    duration_sec = Column(Float, default=0.0)
    file_size_mb = Column(Float, default=0.0)
    resolution = Column(String(32), default="")
    tags = Column(JSON, default=list)
    clip_embedding = Column(LargeBinary, nullable=True)                    # numpy ndarray 序列化
    scene_category = Column(String(128), default="")
    color_palette = Column(JSON, default=list)
    created_at = Column(DateTime, default=datetime.now)

    def __repr__(self):
        return f"<Asset {self.media_type}:{Path(self.file_path).name}>"


# ============================================================
# 3. analyses — AI拆解报告
# ============================================================
class Analysis(Base):
    __tablename__ = "analyses"

    id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(Integer, ForeignKey("discoveries.id"), nullable=True, index=True)
    report_json_path = Column(String(512), default="")                     # 报告JSON文件路径
    html_path = Column(String(512), default="")                            # HTML报告路径
    overall_score = Column(Float, default=0.0)                             # 综合评分 0-100
    created_at = Column(DateTime, default=datetime.now)

    # 关联
    discovery = relationship("Discovery", back_populates="analyses")
    storyboards = relationship("Storyboard", back_populates="analysis", lazy="select")

    def __repr__(self):
        return f"<Analysis #{self.id} score={self.overall_score}>"


# ============================================================
# 4. storyboards — 分镜表
# ============================================================
class Storyboard(Base):
    __tablename__ = "storyboards"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(256), default="")
    source_analysis_id = Column(Integer, ForeignKey("analyses.id"), nullable=True)
    storyboard_json_path = Column(String(512), default="")                 # 分镜JSON文件路径
    created_at = Column(DateTime, default=datetime.now)

    # 关联
    analysis = relationship("Analysis", back_populates="storyboards")
    videos = relationship("Video", back_populates="storyboard", lazy="select")

    def __repr__(self):
        return f"<Storyboard {self.title}>"


# ============================================================
# 5. videos — 生成的视频
# ============================================================
class Video(Base):
    __tablename__ = "videos"

    id = Column(Integer, primary_key=True, autoincrement=True)
    storyboard_id = Column(Integer, ForeignKey("storyboards.id"), nullable=True)
    output_path = Column(String(512), nullable=False)
    duration_sec = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.now)

    # 关联
    storyboard = relationship("Storyboard", back_populates="videos")
    publish_logs = relationship("PublishLog", back_populates="video", lazy="select")
    ad_campaigns = relationship("AdCampaign", back_populates="video", lazy="select")

    def __repr__(self):
        return f"<Video {Path(self.output_path).name}>"


# ============================================================
# 6. publish_logs — 发布记录
# ============================================================
class PublishLog(Base):
    __tablename__ = "publish_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(Integer, ForeignKey("videos.id"), nullable=True)
    platform = Column(String(32), nullable=False)                          # xiaohongshu / douyin
    publish_time = Column(DateTime, nullable=True)
    status = Column(String(32), default="pending")                         # pending / published / failed
    post_url = Column(String(512), default="")

    # 关联
    video = relationship("Video", back_populates="publish_logs")
    performances = relationship("Performance", back_populates="publish_log", lazy="select")

    def __repr__(self):
        return f"<PublishLog {self.platform}:{self.status}>"


# ============================================================
# 7. performance — 表现数据
# ============================================================
class Performance(Base):
    __tablename__ = "performance"

    id = Column(Integer, primary_key=True, autoincrement=True)
    publish_log_id = Column(Integer, ForeignKey("publish_logs.id"), nullable=True)
    stat_date = Column(DateTime, default=datetime.now)                     # 统计日期
    play_count = Column(Integer, default=0)
    like_count = Column(Integer, default=0)
    comment_count = Column(Integer, default=0)
    share_count = Column(Integer, default=0)
    collect_count = Column(Integer, default=0)
    finish_rate = Column(Float, default=0.0)                               # 完播率
    interaction_rate = Column(Float, default=0.0)                          # 互动率

    # 关联
    publish_log = relationship("PublishLog", back_populates="performances")

    def __repr__(self):
        return f"<Performance #{self.publish_log_id} plays={self.play_count}>"


# ============================================================
# 8. ad_campaigns — 广告投放
# ============================================================
class AdCampaign(Base):
    __tablename__ = "ad_campaigns"

    id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(Integer, ForeignKey("videos.id"), nullable=True)
    platform = Column(String(32), nullable=False)
    campaign_id = Column(String(128), default="")
    budget = Column(Float, default=0.0)                                    # 总预算(元)
    spend = Column(Float, default=0.0)                                     # 已消耗(元)
    roi = Column(Float, default=0.0)
    status = Column(String(32), default="created")                         # created / active / paused / stopped

    # 关联
    video = relationship("Video", back_populates="ad_campaigns")

    def __repr__(self):
        return f"<AdCampaign {self.platform}:{self.campaign_id}>"


# ============================================================
# 工具函数
# ============================================================
def create_engine_from_config(db_path: str):
    """根据配置创建 SQLAlchemy 引擎。"""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(f"sqlite:///{db_path}", echo=False)
