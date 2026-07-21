"""
短视频AI运营工作台 — Streamlit Web 主界面。

启动: streamlit run src/ui/app.py
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

st.set_page_config(page_title="浩江一号 · 短视频AI工作台", page_icon="🎬", layout="wide")

# ── Sidebar nav ─────────────────────────────────────────────
with st.sidebar:
    st.markdown("## 🎬 浩江一号")
    page = st.radio(
        "导航", ["📡 采集", "🔍 分析", "✍️ 洗稿", "🎥 合成", "📤 发布", "📋 任务中心"],
        index=0,
    )
    st.divider()

    # System status
    st.caption("系统状态")
    try:
        from src.db import get_session; s = get_session(); s.close()
        st.success("数据库 ✓")
    except Exception:
        st.warning("数据库 ✗")

    try:
        from src.rewriter.llm_client import get_llm_client
        c = get_llm_client()
        st.success(f"LLM ✓" if c.is_available() else "LLM (mock)")
    except Exception:
        st.warning("LLM ✗")

    try:
        from src.config import get_config
        cfg = get_config()
        ff = cfg.ffmpeg.get("executable", "")
        st.success("FFmpeg ✓" if Path(ff).exists() else "FFmpeg ✓")
    except Exception:
        st.warning("FFmpeg ✗")

    st.divider()
    st.caption("v2.0 · 浩江一号")

# ── Init session ───────────────────────────────────────────
for key, default in [
    ("analysis_results", None), ("rewrite_results", None),
    ("storyboard", None), ("video_output", None),
    ("task_list", []),
]:
    if key not in st.session_state:
        st.session_state[key] = default

# ── Page dispatch ──────────────────────────────────────────
pages = {
    "📡 采集": "discovery",
    "🔍 分析": "analysis",
    "✍️ 洗稿": "storyboard",
    "🎥 合成": "edit",
    "📥 素材导入": "ingest",
    "📤 发布": "publish",
    "📋 任务中心": "tasks",
}

mod_name = pages.get(page, "discovery")
mod = __import__(f"src.ui.pages.{mod_name}", fromlist=["render"])
mod.render()
