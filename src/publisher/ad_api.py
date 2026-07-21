"""
广告投放API — 模拟 DOU+ / 薯条 投放接口。

功能：
- 创建广告计划（模拟）
- 启动/暂停/停止投放
- 获取投放数据
- 智能出价建议

支持平台：抖音DOU+ / 小红书薯条
"""

import uuid
import random
from datetime import datetime, timedelta
from typing import Optional

from loguru import logger

from src.db import get_session
from src.models import AdCampaign, PublishLog


class AdManager:
    """广告投放管理器（Mock实现）。

    模拟 DOU+ (抖音) 和 薯条 (小红书) 的投放接口。

    用法:
        manager = AdManager()
        campaign = manager.create_campaign(
            post_id="xhs_note_xxx",
            platform="xiaohongshu",
            budget_daily=100.0,
        )
        manager.start_campaign(campaign_id)
        stats = manager.get_campaign_stats(campaign_id)
    """

    def __init__(self):
        self._session = get_session()

    def create_campaign(
        self,
        post_id: str,
        platform: str = "xiaohongshu",
        budget_daily: float = 100.0,
        bid_amount: float = 0.5,
        target: str = "engagement",  # engagement / exposure / follower
        duration_days: int = 7,
    ) -> dict:
        """创建广告投放计划。

        Args:
            post_id: 平台帖子ID
            platform: 平台 (xiaohongshu/douyin)
            budget_daily: 日预算（元）
            bid_amount: 出价（元）
            target: 优化目标 (engagement=互动, exposure=曝光, follower=涨粉)
            duration_days: 投放天数
        Returns:
            广告计划信息
        """
        logger.info(
            f"创建广告计划 (Mock): platform={platform}, "
            f"budget={budget_daily}元/天, target={target}, duration={duration_days}天"
        )

        campaign_id = f"{platform}_ad_{uuid.uuid4().hex[:10]}"

        # 查找对应的 publish_log
        publish_log = self._session.query(PublishLog).filter(
            PublishLog.platform_post_id == post_id
        ).first()

        campaign = AdCampaign(
            publish_log_id=publish_log.id if publish_log else None,
            platform=platform,
            campaign_id=campaign_id,
            budget_daily=budget_daily,
            bid_amount=bid_amount,
            spend=0.0,
            impressions=0,
            clicks=0,
            roi=0.0,
            status="created",
        )

        self._session.add(campaign)
        self._session.commit()

        result = {
            "campaign_id": campaign_id,
            "platform": platform,
            "budget_daily": budget_daily,
            "bid_amount": bid_amount,
            "target": target,
            "duration_days": duration_days,
            "status": "created",
            "created_at": datetime.now().isoformat(),
        }

        logger.info(f"广告计划已创建: {campaign_id}")
        return result

    def start_campaign(self, campaign_id: str) -> dict:
        """启动广告投放。"""
        campaign = self._session.query(AdCampaign).filter(
            AdCampaign.campaign_id == campaign_id
        ).first()

        if not campaign:
            return {"error": f"广告计划不存在: {campaign_id}"}

        campaign.status = "active"
        self._session.commit()

        logger.info(f"广告计划已启动: {campaign_id}")
        return {"campaign_id": campaign_id, "status": "active", "message": "投放已启动 (Mock)"}

    def stop_campaign(self, campaign_id: str) -> dict:
        """停止广告投放。"""
        campaign = self._session.query(AdCampaign).filter(
            AdCampaign.campaign_id == campaign_id
        ).first()

        if not campaign:
            return {"error": f"广告计划不存在: {campaign_id}"}

        campaign.status = "stopped"
        self._session.commit()

        logger.info(f"广告计划已停止: {campaign_id}")
        return {"campaign_id": campaign_id, "status": "stopped", "message": "投放已停止 (Mock)"}

    def pause_campaign(self, campaign_id: str) -> dict:
        """暂停广告投放。"""
        campaign = self._session.query(AdCampaign).filter(
            AdCampaign.campaign_id == campaign_id
        ).first()

        if not campaign:
            return {"error": f"广告计划不存在: {campaign_id}"}

        campaign.status = "paused"
        self._session.commit()

        return {"campaign_id": campaign_id, "status": "paused", "message": "投放已暂停 (Mock)"}

    def get_campaign_stats(self, campaign_id: str) -> dict:
        """获取广告投放数据（模拟实时数据）。

        根据预算和出价模拟合理的曝光/点击/消耗数据。
        """
        campaign = self._session.query(AdCampaign).filter(
            AdCampaign.campaign_id == campaign_id
        ).first()

        if not campaign:
            return {"error": f"广告计划不存在: {campaign_id}"}

        # 模拟投放数据生成
        if campaign.status == "active":
            hours_active = random.randint(1, 72)
            budget = campaign.budget_daily or 100
            bid = campaign.bid_amount or 0.5

            # 模拟数据生成逻辑
            impressions = random.randint(1000, 50_000) * hours_active // 24
            ctr = random.uniform(0.01, 0.08)
            clicks = int(impressions * ctr)
            spend = min(budget * hours_active / 24, budget * random.uniform(0.3, 1.0))
            # 假设每次互动价值0.01-0.05元
            engagement_value = clicks * random.uniform(0.01, 0.05)
            roi = round(engagement_value / max(spend, 0.01), 2)

            # 更新数据库
            campaign.spend = round(spend, 2)
            campaign.impressions = impressions
            campaign.clicks = clicks
            campaign.roi = roi
            self._session.commit()

        return {
            "campaign_id": campaign_id,
            "platform": campaign.platform,
            "status": campaign.status,
            "budget_daily": campaign.budget_daily,
            "bid_amount": campaign.bid_amount,
            "spend": campaign.spend,
            "impressions": campaign.impressions,
            "clicks": campaign.clicks,
            "roi": campaign.roi,
            "cpm": round(campaign.spend / campaign.impressions * 1000, 2) if campaign.impressions > 0 else 0,
            "cpc": round(campaign.spend / campaign.clicks, 4) if campaign.clicks > 0 else 0,
        }

    def suggest_bid(self, platform: str = "xiaohongshu", target: str = "engagement") -> dict:
        """基于平台历史数据，给出出价建议。"""
        campaigns = self._session.query(AdCampaign).filter(
            AdCampaign.platform == platform,
            AdCampaign.status.in_(["active", "stopped"]),
        ).all()

        if not campaigns:
            # 无历史数据时的默认建议
            defaults = {
                "xiaohongshu": {"engagement": 0.3, "exposure": 0.1, "follower": 1.0},
                "douyin": {"engagement": 0.5, "exposure": 0.15, "follower": 1.5},
            }
            bid = defaults.get(platform, {}).get(target, 0.5)
            return {
                "platform": platform,
                "target": target,
                "suggested_bid": bid,
                "confidence": "low",
                "note": "无历史投放数据，使用平台默认建议",
            }

        # 分析历史ROI，推荐最优出价区间
        good_campaigns = [c for c in campaigns if c.roi and c.roi > 1.0]
        if good_campaigns:
            avg_bid = sum(c.bid_amount or 0.5 for c in good_campaigns) / len(good_campaigns)
            avg_roi = sum(c.roi for c in good_campaigns) / len(good_campaigns)
        else:
            avg_bid = 0.5
            avg_roi = 0.8

        suggested = round(avg_bid * (1.0 if avg_roi > 1.5 else 0.9), 2)

        return {
            "platform": platform,
            "target": target,
            "suggested_bid": suggested,
            "bid_range": [round(suggested * 0.7, 2), round(suggested * 1.3, 2)],
            "confidence": "medium" if campaigns else "low",
            "historical_avg_roi": round(avg_roi, 2),
            "note": f"基于 {len(campaigns)} 个历史计划分析",
        }

    def close(self):
        """关闭数据库会话。"""
        self._session.close()
