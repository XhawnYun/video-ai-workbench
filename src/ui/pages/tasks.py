"""任务中心 — 后台任务监控 (分析/合成)."""

import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st
import pandas as pd
from datetime import datetime


def render():
    st.title("📋 任务中心")
    st.caption("后台分析任务 · 爬虫任务 · 合成任务")

    tab1, tab2 = st.tabs(["分析任务", "爬虫任务"])

    with tab1:
        st.subheader("分析任务 (analysis_tasks.db)")
        try:
            from src.analyzer.task_manager import TaskManager
            mgr = TaskManager()
            tasks = mgr.list_tasks(limit=50)
            if tasks:
                df = pd.DataFrame([{
                    "任务ID": t["task_id"][:12],
                    "视频": Path(t.get("video_path", "")).name,
                    "状态": t["status"], "进度": f"{t['progress']}%",
                    "创建": str(t.get("created_at", ""))[:19],
                } for t in tasks])
                st.dataframe(df, hide_index=True, use_container_width=True)

                selected = st.multiselect("选择要删除的任务", [t["task_id"] for t in tasks if t["status"] in ("completed", "failed")])
                if selected and st.button("🗑️ 删除选中"):
                    for tid in selected:
                        mgr.delete_task(tid)
                    st.rerun()
            else:
                st.info("暂无分析任务")
        except Exception as e:
            st.warning(f"分析任务DB不可用: {e}")

    with tab2:
        st.subheader("爬虫任务 (crawler_tasks.db)")
        try:
            from src.crawler.task_queue import get_crawler_queue
            q = get_crawler_queue()
            tasks = q.list_tasks(limit=50)
            if tasks:
                df = pd.DataFrame([{
                    "任务ID": t["task_id"][:12],
                    "平台": t["platform"], "关键词": t["keyword"],
                    "状态": t["status"], "结果数": len(t.get("result", []) or []),
                    "创建": str(t.get("created_at", ""))[:19],
                } for t in tasks])
                st.dataframe(df, hide_index=True, use_container_width=True)

                selected = st.multiselect("选择删除", [t["task_id"] for t in tasks if t["status"] in ("completed", "failed")])
                if selected and st.button("🗑️ 删除选中爬虫任务"):
                    for tid in selected:
                        q.delete_task(tid)
                    st.rerun()
            else:
                st.info("暂无爬虫任务")
        except Exception as e:
            st.warning(f"爬虫任务DB不可用: {e}")

    # Refresh
    if st.button("🔄 刷新"):
        st.rerun()
