"""
小红书发布API — 模拟小红书开放平台笔记发布接口。

功能：
- 笔记发布（模拟，支持图文/视频）
- 查询发布状态
- 获取表现数据（模拟小红书真实数据特征）

配置参考：https://open.xiaohongshu.com/
"""

import time
import random
import uuid
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from typing import Optional

from loguru import logger


@dataclass
class XHSPublishResult:
    """小红书发布结果。"""
    success: bool
    platform: str = "xiaohongshu"
    note_id: str = ""
    status: str = "pending"  # pending / reviewing / published / failed
    message: str = ""
    publish_time: Optional[datetime] = None
    note_url: str = ""


@dataclass
class XHSPerformanceData:
    """小红书笔记表现数据。

    小红书特有的指标：曝光量、点击率、互动量（赞藏评）。
    与抖音不同，小红书的"分享"行为相对较少。
    """
    note_id: str
    exposure_count: int = 0      # 曝光量
    click_count: int = 0         # 点击量
    like_count: int = 0
    collect_count: int = 0       # 收藏（小红书核心指标）
    comment_count: int = 0
    share_count: int = 0
    follower_gain: int = 0
    ctr: float = 0.0            # 点击率 = click/exposure
    engagement_rate: float = 0.0  # 互动率 = (like+collect+comment)/click
    recorded_at: datetime = field(default_factory=datetime.now)


class XHSPublisher:
    """小红书发布器（Mock实现）。

    模拟小红书开放平台 /api/notes/create 接口。
    当 config.yaml 中 publisher.xiaohongshu.mock=true 时使用本实现。
    """

    def __init__(self, app_id: str = "", app_secret: str = ""):
        self.app_id = app_id or f"mock_xhs_app_{uuid.uuid4().hex[:8]}"
        self.app_secret = app_secret or f"mock_xhs_secret_{uuid.uuid4().hex[:16]}"
        self._access_token: Optional[str] = None
        self._published_notes: dict[str, dict] = {}
        logger.info(f"小红书发布器初始化 (Mock) — app_id={self.app_id[:12]}...")

    def authenticate(self) -> str:
        """模拟获取 access_token。"""
        self._access_token = f"mock_xhs_token_{uuid.uuid4().hex}"
        logger.debug(f"小红书认证成功 (Mock)")
        return self._access_token

    def publish_note(
        self,
        title: str = "",
        content: str = "",
        images: list[str] = None,
        video_path: str = "",
        tags: list[str] = None,
        topics: list[str] = None,
        location: str = "",
        is_video: bool = False,
    ) -> XHSPublishResult:
        """发布小红书笔记（模拟）。

        Args:
            title: 笔记标题（最多20字）
            content: 笔记正文
            images: 图片路径列表
            video_path: 视频文件路径
            tags: 话题标签
            topics: 参与的话题
            location: 位置信息
            is_video: 是否为视频笔记
        Returns:
            XHSPublishResult
        """
        logger.info(f"小红书笔记发布 (Mock): {title[:20]}...")

        # 模拟审核延迟
        time.sleep(random.uniform(0.05, 0.2))

        note_id = f"xhs_note_{uuid.uuid4().hex[:12]}"
        note_type = "video" if is_video or video_path else "image_text"

        now = datetime.now()
        self._published_notes[note_id] = {
            "title": title,
            "content": content,
            "note_type": note_type,
            "tags": tags or [],
            "topics": topics or [],
            "location": location,
            "published_at": now,
            "url": f"https://www.xiaohongshu.com/explore/{note_id}",
            "status": "published",
        }

        return XHSPublishResult(
            success=True,
            note_id=note_id,
            status="published",
            message=f"笔记发布成功 (Mock) — note_id={note_id}",
            publish_time=now,
            note_url=f"https://www.xiaohongshu.com/explore/{note_id}",
        )

    def get_status(self, note_id: str) -> dict:
        """查询笔记状态。"""
        if note_id in self._published_notes:
            note = self._published_notes[note_id]
            return {
                "note_id": note_id,
                "status": note["status"],
                "url": note["url"],
                "published_at": note["published_at"],
                "audit_status": "approved",
            }
        return {"note_id": note_id, "status": "not_found"}

    def get_performance(self, note_id: str, days_since_publish: int = 7) -> XHSPerformanceData:
        """获取小红书笔记表现数据（模拟真实数据分布）。

        小红书流量特征：
        - 长尾效应明显（发布后数周仍有流量）
        - 收藏率高于抖音（核心互动指标）
        - 分享率低于抖音
        - 曝光-点击转化较抖音低
        """
        seed = hash(note_id) % 100

        if seed < 8:
            # 8% 爆款笔记
            exposure = random.randint(50_000, 2_000_000)
            ctr = random.uniform(0.03, 0.12)
            like_rate = random.uniform(0.04, 0.10)
            collect_rate = random.uniform(0.03, 0.08)
        elif seed < 30:
            # 22% 热门
            exposure = random.randint(5_000, 50_000)
            ctr = random.uniform(0.02, 0.08)
            like_rate = random.uniform(0.02, 0.06)
            collect_rate = random.uniform(0.02, 0.05)
        else:
            # 70% 普通
            exposure = random.randint(200, 5_000)
            ctr = random.uniform(0.01, 0.05)
            like_rate = random.uniform(0.01, 0.04)
            collect_rate = random.uniform(0.01, 0.03)

        clicks = int(exposure * ctr)
        likes = int(clicks * like_rate)
        collects = int(clicks * collect_rate)
        comments = int(clicks * random.uniform(0.005, 0.03))
        shares = int(clicks * random.uniform(0.002, 0.01))
        followers = int(exposure * random.uniform(0.0005, 0.005))

        engagement = (likes + collects + comments) / max(clicks, 1)

        return XHSPerformanceData(
            note_id=note_id,
            exposure_count=exposure,
            click_count=clicks,
            like_count=likes,
            collect_count=collects,
            comment_count=comments,
            share_count=shares,
            follower_gain=followers,
            ctr=round(ctr, 4),
            engagement_rate=round(engagement, 4),
            recorded_at=datetime.now() - timedelta(days=random.randint(0, days_since_publish)),
        )
