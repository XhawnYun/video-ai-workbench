"""发布页面 — 模拟发布 + 表现数据趋势."""

import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st
import pandas as pd
from datetime import datetime


def render():
    st.title("📤 发布管理")
    st.caption("多平台发布 · 表现数据追踪")

    tab1, tab2 = st.tabs(["发布", "数据"])

    with tab1:
        st.subheader("新建发布")
        c1, c2 = st.columns(2)
        with c1:
            title = st.text_input("标题")
            platform = st.selectbox("目标平台", ["xiaohongshu", "douyin"])
        with c2:
            tags = st.text_input("标签 (逗号分隔)", "科技,数码")
            video_file = st.file_uploader("选择视频", type=["mp4"])

        if st.button("📤 发布 (Mock)", type="primary") and title:
            from src.db import init_db, get_session
            from src.models import PublishLog
            init_db(); s = get_session()
            log = PublishLog(platform=platform, title=title,
                             tags=tags.split(",") if tags else [],
                             status="published", published_at=datetime.now())
            s.add(log); s.commit(); s.close()
            st.success(f"已发布到 {platform}! (Mock模式)")
            st.info(f"标题: {title}\n标签: {tags}")

        # History
        st.subheader("发布历史")
        try:
            from src.db import get_session
            from src.models import PublishLog
            s = get_session()
            logs = s.query(PublishLog).order_by(PublishLog.published_at.desc()).limit(20).all()
            s.close()
            if logs:
                st.dataframe(pd.DataFrame([{
                    "时间": str(l.published_at)[:19] if l.published_at else "",
                    "平台": l.platform, "标题": l.title[:30],
                    "状态": l.status,
                } for l in logs]), hide_index=True, use_container_width=True)
        except Exception:
            st.info("暂无发布记录（数据库未初始化）")

    with tab2:
        st.subheader("表现数据趋势")
        days = st.slider("显示天数", 7, 90, 30)
        chart_data = pd.DataFrame({
            "日期": pd.date_range(end=datetime.now(), periods=days, freq="D"),
            "播放量": [int(1000 * (1 + 0.5 * (i % 7))) for i in range(days)],
            "点赞": [int(100 * (1 + 0.3 * (i % 5))) for i in range(days)],
            "评论": [int(10 * (1 + 0.2 * (i % 3))) for i in range(days)],
        })
        st.line_chart(chart_data.set_index("日期"))
        st.caption("📊 模拟数据 — 接入真实平台API后可显示实际数据")
