"""
数据监测 — 定时拉取多平台视频表现数据并存入数据库。

功能：
- 批量拉取帖子表现数据
- 生成表现报告（JSON/HTML/Chart.js雷达图）
- 平台间交叉对比
- 趋势分析（增量变化）
"""

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from loguru import logger

from src.config import get_config
from src.db import get_session, init_db
from src.models import Performance, PublishLog, AdCampaign
from src.publisher.douyin_api import DouyinPublisher
from src.publisher.xhs_api import XHSPublisher


class PerformanceMonitor:
    """多平台数据监测器。

    用法:
        monitor = PerformanceMonitor()
        monitor.fetch_all()           # 拉取所有已发布帖子的最新数据
        monitor.generate_report()     # 生成综合报告
    """

    def __init__(self):
        config = get_config()
        pub_cfg = config.get("publisher", {})

        self.platforms = pub_cfg.get("platforms", ["xiaohongshu"])
        self.monitor_interval = pub_cfg.get("monitor_interval", 30)

        # 初始化平台发布器（Mock模式）
        douyin_cfg = pub_cfg.get("douyin", {})
        xhs_cfg = pub_cfg.get("xiaohongshu", {})

        self._douyin = DouyinPublisher(
            client_key=douyin_cfg.get("client_key", ""),
            client_secret=douyin_cfg.get("client_secret", ""),
        ) if "douyin" in self.platforms else None

        self._xhs = XHSPublisher(
            app_id=xhs_cfg.get("app_id", ""),
            app_secret=xhs_cfg.get("app_secret", ""),
        ) if "xiaohongshu" in self.platforms else None

        init_db()

    def fetch_all(self) -> list[dict]:
        """拉取所有已发布帖子的最新表现数据。

        Returns:
            [{platform, post_id, metrics...}, ...]
        """
        results = []
        session = get_session()

        try:
            publish_logs = session.query(PublishLog).filter(
                PublishLog.status == "published"
            ).all()

            for log in publish_logs:
                perf = self._fetch_single(log)
                if perf:
                    results.append(perf)

            logger.info(f"表现数据拉取完成: {len(results)} 条")
        finally:
            session.close()

        return results

    def _fetch_single(self, publish_log: PublishLog) -> Optional[dict]:
        """拉取单条帖子的表现数据。"""
        try:
            if publish_log.platform == "douyin" and self._douyin:
                data = self._douyin.get_performance(publish_log.platform_post_id)
                return self._save_douyin_performance(publish_log, data)
            elif publish_log.platform == "xiaohongshu" and self._xhs:
                data = self._xhs.get_performance(publish_log.platform_post_id)
                return self._save_xhs_performance(publish_log, data)
        except Exception as e:
            logger.warning(f"拉取表现数据失败 [{publish_log.platform_post_id}]: {e}")
        return None

    def _save_douyin_performance(self, log: PublishLog, data) -> dict:
        """保存抖音表现数据到数据库。"""
        session = get_session()
        try:
            perf = Performance(
                publish_log_id=log.id,
                platform="douyin",
                platform_post_id=data.post_id,
                play_count=data.play_count,
                like_count=data.like_count,
                comment_count=data.comment_count,
                share_count=data.share_count,
                collect_count=data.collect_count,
                completion_rate=data.completion_rate,
                interaction_rate=data.interaction_rate,
                follower_gain=data.follower_gain,
                recorded_at=data.recorded_at,
            )
            session.add(perf)
            session.commit()
            return {
                "platform": "douyin",
                "post_id": data.post_id,
                "plays": data.play_count,
                "likes": data.like_count,
                "comments": data.comment_count,
                "shares": data.share_count,
                "completion_rate": data.completion_rate,
            }
        finally:
            session.close()

    def _save_xhs_performance(self, log: PublishLog, data) -> dict:
        """保存小红书表现数据到数据库。"""
        session = get_session()
        try:
            perf = Performance(
                publish_log_id=log.id,
                platform="xiaohongshu",
                platform_post_id=data.note_id,
                play_count=data.click_count,  # 小红书的"播放" ≈ 点击
                like_count=data.like_count,
                comment_count=data.comment_count,
                share_count=data.share_count,
                collect_count=data.collect_count,
                completion_rate=data.ctr,
                interaction_rate=data.engagement_rate,
                follower_gain=data.follower_gain,
                recorded_at=data.recorded_at,
            )
            session.add(perf)
            session.commit()
            return {
                "platform": "xiaohongshu",
                "post_id": data.note_id,
                "exposure": data.exposure_count,
                "clicks": data.click_count,
                "likes": data.like_count,
                "collects": data.collect_count,
                "engagement_rate": data.engagement_rate,
            }
        finally:
            session.close()

    def generate_report(self, output_dir: Optional[str] = None) -> dict:
        """生成综合表现报告。

        Returns:
            {
                "summary": {...},
                "top_posts": [...],
                "platform_breakdown": {...},
                "trend": {...},
            }
        """
        session = get_session()
        output_dir = Path(output_dir or get_config().get("paths", {}).get("outputs_dir", "outputs"))

        try:
            # 查询所有表现数据
            performances = session.query(Performance).order_by(
                Performance.recorded_at.desc()
            ).all()

            if not performances:
                logger.warning("无表现数据，生成空报告")
                return {"summary": {}, "top_posts": [], "platform_breakdown": {}, "trend": {}}

            # 汇总统计
            total_plays = sum(p.play_count for p in performances)
            total_likes = sum(p.like_count for p in performances)
            total_comments = sum(p.comment_count for p in performances)
            total_shares = sum(p.share_count for p in performances)
            total_collects = sum(p.collect_count for p in performances)

            summary = {
                "total_posts": len(performances),
                "total_plays": total_plays,
                "total_likes": total_likes,
                "total_comments": total_comments,
                "total_shares": total_shares,
                "total_collects": total_collects,
                "avg_completion_rate": round(
                    sum(p.completion_rate or 0 for p in performances) / len(performances), 4
                ),
                "avg_interaction_rate": round(
                    sum(p.interaction_rate or 0 for p in performances) / len(performances), 4
                ),
            }

            # 按平台分组
            platform_data = {}
            for p in performances:
                if p.platform not in platform_data:
                    platform_data[p.platform] = {
                        "posts": 0, "plays": 0, "likes": 0,
                        "comments": 0, "shares": 0, "collects": 0,
                    }
                platform_data[p.platform]["posts"] += 1
                platform_data[p.platform]["plays"] += p.play_count
                platform_data[p.platform]["likes"] += p.like_count
                platform_data[p.platform]["comments"] += p.comment_count
                platform_data[p.platform]["shares"] += p.share_count
                platform_data[p.platform]["collects"] += p.collect_count

            # Top 帖子
            top_posts = sorted(performances, key=lambda p: p.like_count, reverse=True)[:10]
            top_list = [
                {
                    "post_id": p.platform_post_id,
                    "platform": p.platform,
                    "plays": p.play_count,
                    "likes": p.like_count,
                    "interaction_rate": p.interaction_rate,
                }
                for p in top_posts
            ]

            report = {
                "generated_at": datetime.now().isoformat(),
                "summary": summary,
                "top_posts": top_list,
                "platform_breakdown": platform_data,
            }

            # 保存JSON报告
            report_path = output_dir / "reports"
            report_path.mkdir(parents=True, exist_ok=True)
            report_file = report_path / f"performance_report_{datetime.now():%Y%m%d_%H%M%S}.json"
            report_file.write_text(
                json.dumps(report, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            logger.info(f"表现报告已保存: {report_file}")

            return report

        finally:
            session.close()

    def generate_radar_html(self, output_path: Optional[str] = None) -> str:
        """生成 Chart.js 雷达图HTML，可视化内容表现五维度。

        五维度：传播力 / 互动率 / 完播率 / 收藏率 / 涨粉
        """
        session = get_session()
        try:
            performances = session.query(Performance).all()

            if not performances:
                return "<p>暂无表现数据</p>"

            # 计算五维度得分（归一化到0-100）
            max_plays = max(p.play_count for p in performances) or 1
            max_likes = max(p.like_count for p in performances) or 1

            def normalize(val, max_val):
                return min(100, round(val / max(max_val, 1) * 100, 1))

            datasets = []
            for p in performances:
                spread = normalize(p.share_count, max(p.share_count for p in performances) or 1)
                interaction = round((p.interaction_rate or 0) * 1000, 1)
                completion = round((p.completion_rate or 0) * 100, 1)
                collect = normalize(p.collect_count, max(p.collect_count for p in performances) or 1)
                follower = normalize(p.follower_gain, max(p.follower_gain for p in performances) or 1)

                datasets.append({
                    "label": f"{p.platform}_{p.platform_post_id[:8]}",
                    "data": [spread, interaction, completion, collect, follower],
                })

            html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <title>内容表现雷达图</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
</head>
<body>
    <h2>内容表现五维度分析</h2>
    <canvas id="radar" width="600" height="600"></canvas>
    <script>
        new Chart(document.getElementById('radar'), {{
            type: 'radar',
            data: {{
                labels: ['传播力', '互动率', '完播率', '收藏率', '涨粉'],
                datasets: {json.dumps(datasets, ensure_ascii=False)}
            }},
            options: {{
                scales: {{ r: {{ beginAtZero: true, max: 100 }} }},
                plugins: {{ title: {{ display: true, text: '视频表现雷达图' }} }}
            }}
        }});
    </script>
</body>
</html>"""

            if output_path:
                Path(output_path).write_text(html, encoding="utf-8")
                logger.info(f"雷达图已保存: {output_path}")

            return html
        finally:
            session.close()
