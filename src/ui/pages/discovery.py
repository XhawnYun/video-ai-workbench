"""采集页面 — 多平台热点发现."""

import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st
import pandas as pd
from datetime import datetime


def render():
    st.title("📡 热点采集")
    st.caption("多平台实时热点监控 · 批量下载到素材库")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        platform = st.selectbox("平台", ["xiaohongshu", "douyin"])
    with col2:
        keyword = st.text_input("关键词", "科技数码")
    with col3:
        max_results = st.number_input("最大数量", 5, 200, 30)
    with col4:
        min_likes = st.number_input("最低点赞", 0, 100000, 100)

    c1, c2 = st.columns([1, 3])
    with c1:
        go = st.button("🚀 开始采集", type="primary", use_container_width=True)
    with c2:
        headless = st.checkbox("无头模式", value=True, help="无需打开Chrome窗口")

    if go:
        with st.spinner(f"正在采集 [{platform}] '{keyword}' ..."):
            try:
                if platform == "xiaohongshu":
                    from src.crawler.xiaohongshu import XiaohongshuCrawler
                    crawler = XiaohongshuCrawler(min_likes=min_likes, headless=headless)
                    results = crawler.search(keyword=keyword, max_results=max_results)
                else:
                    from src.crawler.douyin import DouyinCrawler
                    crawler = DouyinCrawler(min_likes=min_likes, headless=headless)
                    results = crawler.search(keyword=keyword, max_results=max_results)
                st.session_state["crawl_results"] = results
                st.success(f"采集完成: {len(results)} 条")
            except Exception as e:
                st.error(f"采集失败: {e}")
                st.session_state["crawl_results"] = []

    results = st.session_state.get("crawl_results", [])
    if results:
        st.subheader(f"采集结果 ({len(results)} 条)")
        df_data = []
        for r in results:
            pub = r.get("publish_time", "")
            pub_str = str(pub)[:10] if pub else ""
            df_data.append({
                "✓": False, "标题": (r.get("title") or "")[:35],
                "作者": r.get("author_name", ""),
                "点赞": r.get("like_count", 0),
                "时间": pub_str,
                "url": r.get("url", r.get("video_url", "")),
            })
        df = pd.DataFrame(df_data)
        edited = st.data_editor(df, column_config={"✓": st.column_config.CheckboxColumn("选择")},
                                hide_index=True, use_container_width=True, key="crawl_tbl")
        if st.button(f"📥 下载选中到素材库"):
            selected_idx = [i for i, row in edited.iterrows() if row.get("✓")]
            dest = Path("assets/local"); dest.mkdir(parents=True, exist_ok=True)
            count = 0
            for idx in selected_idx:
                if idx < len(results):
                    url = results[idx].get("url", results[idx].get("video_url", ""))
                    if url:
                        try:
                            import requests
                            r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
                            if r.status_code == 200:
                                (dest / f"{results[idx].get('video_id','v')}_{idx}.mp4").write_bytes(r.content)
                                count += 1
                        except Exception: pass
            st.success(f"已下载 {count}/{len(selected_idx)} 个视频到 {dest}")

        csv = pd.DataFrame(results).to_csv(index=False).encode("utf-8-sig")
        st.download_button("📄 导出 CSV", csv, f"{platform}_{keyword}_{datetime.now():%Y%m%d}.csv")
