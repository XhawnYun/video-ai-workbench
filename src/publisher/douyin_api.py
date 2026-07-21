"""
抖音发布API — 模拟抖音开放平台视频发布接口。

功能：
- 视频上传（模拟）
- 发布帖子（模拟）
- 查询发布状态
- 获取表现数据（模拟真实数据）

配置参考：https://developer.open-douyin.com/
"""

import time
import random
import uuid
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from typing import Optional

from loguru import logger


@dataclass
class PublishResult:
    """发布结果。"""
    success: bool
    platform: str = "douyin"
    post_id: str = ""
    status: str = "pending"  # pending / processing / published / failed
    message: str = ""
    publish_time: Optional[datetime] = None


@dataclass
class PerformanceData:
    """视频表现数据。"""
    post_id: str
    play_count: int = 0
    like_count: int = 0
    comment_count: int = 0
    share_count: int = 0
    collect_count: int = 0
    completion_rate: float = 0.0
    interaction_rate: float = 0.0
    follower_gain: int = 0
    recorded_at: datetime = field(default_factory=datetime.now)


class DouyinPublisher:
    """抖音发布器（Mock实现）。

    模拟抖音开放平台 /video/upload/ 和 /video/publish/ 接口。
    当 config.yaml 中 publisher.douyin.mock=true 时使用本实现。
    """

    def __init__(self, client_key: str = "", client_secret: str = ""):
        self.client_key = client_key or f"mock_key_{uuid.uuid4().hex[:8]}"
        self.client_secret = client_secret or f"mock_secret_{uuid.uuid4().hex[:16]}"
        self._access_token: Optional[str] = None
        self._uploaded_videos: dict[str, dict] = {}
        self._published_posts: dict[str, dict] = {}
        logger.info(f"抖音发布器初始化 (Mock) — client_key={self.client_key[:12]}...")

    def authenticate(self) -> str:
        """模拟获取 access_token。"""
        self._access_token = f"mock_douyin_token_{uuid.uuid4().hex}"
        logger.debug(f"抖音认证成功 (Mock): token={self._access_token[:16]}...")
        return self._access_token

    def upload_video(
        self,
        video_path: str,
        title: str = "",
        tags: list[str] = None,
        cover_path: str = "",
        progress_callback: callable = None,
    ) -> PublishResult:
        """模拟视频上传。

        Args:
            video_path: 视频文件路径
            title: 视频标题
            tags: 话题标签列表
            cover_path: 封面图路径
            progress_callback: 上传进度回调
        Returns:
            PublishResult
        """
        logger.info(f"抖音视频上传 (Mock): {video_path}")

        # 模拟上传进度
        if progress_callback:
            for pct in [20, 50, 80, 100]:
                time.sleep(random.uniform(0.1, 0.3))
                progress_callback(pct)

        video_id = f"douyin_v_{uuid.uuid4().hex[:12]}"
        self._uploaded_videos[video_id] = {
            "path": video_path,
            "title": title,
            "tags": tags or [],
            "cover": cover_path,
            "uploaded_at": datetime.now(),
            "file_size": random.randint(5, 50) * 1024 * 1024,  # 5-50 MB
        }

        return PublishResult(
            success=True,
            post_id=video_id,
            status="uploaded",
            message=f"视频上传成功 (Mock) — video_id={video_id}",
        )

    def publish(
        self,
        video_id: str,
        title: str = "",
        tags: list[str] = None,
        visibility: str = "public",
        scheduled_at: Optional[datetime] = None,
    ) -> PublishResult:
        """模拟发布视频。

        Args:
            video_id: upload_video 返回的 video_id
            title: 发布标题
            tags: 话题标签
            visibility: 可见性 (public/private/friends)
            scheduled_at: 定时发布时间
        Returns:
            PublishResult
        """
        if visibility == "public":
            logger.info(f"抖音发布 (Mock): {title[:30]}...")

        post_id = f"douyin_post_{uuid.uuid4().hex[:10]}"
        now = datetime.now()
        pub_time = scheduled_at or now

        self._published_posts[post_id] = {
            "video_id": video_id,
            "title": title,
            "tags": tags or [],
            "visibility": visibility,
            "scheduled_at": scheduled_at,
            "published_at": pub_time,
            "url": f"https://www.douyin.com/video/{post_id}",
        }

        return PublishResult(
            success=True,
            post_id=post_id,
            status="published" if not scheduled_at else "scheduled",
            message=f"发布成功 (Mock) — post_id={post_id}",
            publish_time=pub_time if not scheduled_at else None,
        )

    def get_status(self, post_id: str) -> dict:
        """查询发布状态。"""
        if post_id in self._published_posts:
            post = self._published_posts[post_id]
            return {
                "post_id": post_id,
                "status": "published",
                "url": post["url"],
                "published_at": post["published_at"],
                "audit_status": "approved",
            }
        return {"post_id": post_id, "status": "not_found"}

    def get_performance(self, post_id: str, days_since_publish: int = 7) -> PerformanceData:
        """获取视频表现数据（模拟真实数据分布）。

        模拟抖音典型数据分布：少数爆款，多数长尾。
        """
        # 用 post_id 的 hash 决定这条视频是"爆款"还是"普通"
        seed = hash(post_id) % 100

        if seed < 5:
            # 5% 爆款
            plays = random.randint(100_000, 5_000_000)
            like_rate = random.uniform(0.03, 0.08)
            comment_rate = random.uniform(0.002, 0.008)
            share_rate = random.uniform(0.005, 0.02)
            completion = random.uniform(0.45, 0.75)
        elif seed < 25:
            # 20% 热门
            plays = random.randint(10_000, 100_000)
            like_rate = random.uniform(0.02, 0.05)
            comment_rate = random.uniform(0.001, 0.005)
            share_rate = random.uniform(0.003, 0.01)
            completion = random.uniform(0.35, 0.60)
        else:
            # 75% 普通
            plays = random.randint(100, 10_000)
            like_rate = random.uniform(0.005, 0.03)
            comment_rate = random.uniform(0.0005, 0.003)
            share_rate = random.uniform(0.001, 0.005)
            completion = random.uniform(0.20, 0.50)

        likes = int(plays * like_rate)
        comments = int(plays * comment_rate)
        shares = int(plays * share_rate)
        collects = int(plays * random.uniform(0.01, 0.04))
        followers = int(plays * random.uniform(0.001, 0.01))

        return PerformanceData(
            post_id=post_id,
            play_count=plays,
            like_count=likes,
            comment_count=comments,
            share_count=shares,
            collect_count=collects,
            completion_rate=round(completion, 3),
            interaction_rate=round((likes + comments + shares) / max(plays, 1), 4),
            follower_gain=followers,
            recorded_at=datetime.now() - timedelta(days=random.randint(0, days_since_publish)),
        )
