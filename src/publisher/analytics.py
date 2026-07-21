"""
投流分析引擎 — ROI分析、预算优化建议、内容排名。

功能：
- 基于表现数据计算ROI
- 智能预算分配建议（按内容表现梯度分配）
- 内容排名与淘汰建议
- 投流策略生成
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from loguru import logger

from src.config import get_config
from src.db import get_session
from src.models import Performance, AdCampaign, PublishLog


class AdAnalytics:
    """投流分析器。

    用法:
        analytics = AdAnalytics()
        analytics.analyze_roi()           # ROI分析
        analytics.suggest_budget(500.0)   # 基于500元总预算给出分配建议
        analytics.rank_content()          # 内容排名
    """

    def __init__(self):
        self._session = get_session()

    def analyze_roi(self, campaign_id: Optional[int] = None) -> list[dict]:
        """分析广告投放ROI。

        Args:
            campaign_id: 指定广告计划ID，为空则分析所有
        Returns:
            每个计划的ROI分析结果
        """
        try:
            query = self._session.query(AdCampaign)
            if campaign_id:
                query = query.filter(AdCampaign.id == campaign_id)

            campaigns = query.all()
            results = []

            for camp in campaigns:
                roi = camp.roi
                spend = camp.spend
                impressions = camp.impressions
                clicks = camp.clicks

                # CPM (千次曝光成本)
                cpm = (spend / impressions * 1000) if impressions > 0 else 0
                # CPC (单次点击成本)
                cpc = (spend / clicks) if clicks > 0 else 0
                # ROI评级
                if roi > 3.0:
                    grade = "优秀"
                elif roi > 1.5:
                    grade = "良好"
                elif roi > 1.0:
                    grade = "持平"
                elif roi > 0.5:
                    grade = "亏损"
                else:
                    grade = "严重亏损"

                results.append({
                    "campaign_id": camp.campaign_id,
                    "platform": camp.platform,
                    "spend": spend,
                    "impressions": impressions,
                    "clicks": clicks,
                    "roi": roi,
                    "cpm": round(cpm, 2),
                    "cpc": round(cpc, 4),
                    "grade": grade,
                })

            if results:
                total_spend = sum(r["spend"] for r in results)
                total_impressions = sum(r["impressions"] for r in results)
                total_clicks = sum(r["clicks"] for r in results)
                avg_roi = sum(r["roi"] for r in results) / len(results)

                logger.info(
                    f"ROI分析完成: {len(results)} 个计划, "
                    f"总消耗={total_spend:.1f}元, "
                    f"平均ROI={avg_roi:.2f}, "
                    f"总曝光={total_impressions}, "
                    f"总点击={total_clicks}"
                )

            return results
        finally:
            pass  # 调用方负责关闭 session

    def suggest_budget(
        self,
        total_budget: float = 500.0,
        platform: str = "xiaohongshu",
    ) -> dict:
        """基于历史表现数据，给出智能预算分配建议。

        策略：
        - 60% 预算分配给ROI最高的前20%内容
        - 30% 预算分配给中等表现内容
        - 10% 预算用于新内容测试

        Args:
            total_budget: 总预算（元）
            platform: 目标平台
        Returns:
            预算分配方案
        """
        try:
            # 获取表现数据
            performances = self._session.query(Performance).filter(
                Performance.platform == platform
            ).all()

            if not performances:
                logger.warning(f"平台 {platform} 无历史表现数据，使用默认分配")
                return {
                    "platform": platform,
                    "total_budget": total_budget,
                    "strategy": "默认均分（无历史数据）",
                    "allocations": [],
                    "suggested_bid": round(total_budget / 3, 2),
                }

            # 按互动率排名
            ranked = sorted(
                performances,
                key=lambda p: (p.interaction_rate or 0) * (p.play_count or 0),
                reverse=True,
            )

            total = len(ranked)
            top_count = max(1, int(total * 0.2))
            mid_count = max(1, int(total * 0.3))

            top_posts = ranked[:top_count]
            mid_posts = ranked[top_count:top_count + mid_count]
            test_posts = ranked[top_count + mid_count:]

            allocation = {
                "platform": platform,
                "total_budget": total_budget,
                "strategy": "表现梯度分配（60/30/10）",
                "top_performers": {
                    "budget": round(total_budget * 0.6, 2),
                    "count": len(top_posts),
                    "avg_interaction_rate": round(
                        sum(p.interaction_rate or 0 for p in top_posts) / len(top_posts), 4
                    ),
                    "per_post": round(total_budget * 0.6 / len(top_posts), 2),
                    "post_ids": [p.platform_post_id for p in top_posts],
                },
                "mid_performers": {
                    "budget": round(total_budget * 0.3, 2),
                    "count": len(mid_posts),
                    "per_post": round(total_budget * 0.3 / len(mid_posts), 2) if mid_posts else 0,
                },
                "new_content_test": {
                    "budget": round(total_budget * 0.1, 2),
                    "count": max(1, int(total * 0.1)),
                    "per_post": round(total_budget * 0.1 / max(1, int(total * 0.1)), 2),
                },
                "suggested_bid": round(total_budget * 0.6 / len(top_posts), 2) if top_posts else 0.5,
            }

            logger.info(
                f"预算建议生成: {platform}, "
                f"总预算={total_budget}元, "
                f"顶级={len(top_posts)}篇, "
                f"建议单篇出价={allocation['suggested_bid']}元"
            )

            return allocation
        finally:
            pass

    def rank_content(self, platform: Optional[str] = None) -> list[dict]:
        """内容排名 — 综合表现评分。

        评分维度：
        - 传播力 (30%): play_count 归一化
        - 互动率 (30%): interaction_rate
        - 完播率 (20%): completion_rate
        - 性价比 (20%): 互动/花费 (如有广告)

        Returns:
            按综合得分降序排列的内容列表
        """
        try:
            query = self._session.query(Performance)
            if platform:
                query = query.filter(Performance.platform == platform)

            performances = query.all()
            if not performances:
                return []

            max_plays = max(p.play_count for p in performances) or 1
            max_interaction = max(p.interaction_rate or 0 for p in performances) or 0.001
            max_completion = max(p.completion_rate or 0 for p in performances) or 0.001

            ranked = []
            for p in performances:
                play_score = min(1, p.play_count / max_plays) * 30
                interaction_score = min(1, (p.interaction_rate or 0) / max_interaction) * 30
                completion_score = min(1, (p.completion_rate or 0) / max_completion) * 20

                # 性价比：查找关联广告花费
                campaign = self._session.query(AdCampaign).filter(
                    AdCampaign.publish_log_id == p.publish_log_id
                ).first()
                if campaign and campaign.spend > 0:
                    engagement = p.like_count + p.comment_count + p.share_count
                    cost_efficiency = min(1, engagement / campaign.spend / 100) * 20
                else:
                    cost_efficiency = 10  # 无广告=中等性价比

                total_score = round(play_score + interaction_score + completion_score + cost_efficiency, 1)

                ranked.append({
                    "post_id": p.platform_post_id,
                    "platform": p.platform,
                    "total_score": total_score,
                    "breakdown": {
                        "play_score": round(play_score, 1),
                        "interaction_score": round(interaction_score, 1),
                        "completion_score": round(completion_score, 1),
                        "cost_efficiency": round(cost_efficiency, 1),
                    },
                    "plays": p.play_count,
                    "likes": p.like_count,
                    "interaction_rate": p.interaction_rate,
                })

            ranked.sort(key=lambda x: x["total_score"], reverse=True)

            # 标记建议
            for item in ranked:
                if item["total_score"] >= 80:
                    item["suggestion"] = "重点投流"
                elif item["total_score"] >= 60:
                    item["suggestion"] = "维持投放"
                elif item["total_score"] >= 40:
                    item["suggestion"] = "观察优化"
                else:
                    item["suggestion"] = "建议淘汰"

            logger.info(f"内容排名完成: {len(ranked)} 条, 最高分={ranked[0]['total_score'] if ranked else 0}")

            return ranked
        finally:
            pass

    def close(self):
        """关闭数据库会话。"""
        self._session.close()
