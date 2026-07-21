"""
发布与投流监控模块 — 多平台视频发布、数据监测、广告投放。

当前阶段：全部采用 Mock 实现，模拟真实 API 响应。
后续可替换为抖音开放平台 / 小红书开放平台真实 API。
"""

from .douyin_api import DouyinPublisher
from .xhs_api import XHSPublisher
from .monitor import PerformanceMonitor
from .analytics import AdAnalytics
from .ad_api import AdManager

__all__ = [
    "DouyinPublisher",
    "XHSPublisher",
    "PerformanceMonitor",
    "AdAnalytics",
    "AdManager",
]
