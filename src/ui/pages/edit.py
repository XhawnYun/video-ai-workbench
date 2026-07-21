"""视频合成页 — 分镜表 → MP4."""

import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st


def render():
    st.title("🎥 视频合成")
    st.caption("分镜表 → 最终视频 · MoviePy 引擎")

    sb = st.session_state.get("video_storyboard") or st.session_state.get("storyboard")

    col1, col2 = st.columns(2)
    with col1:
        sb_files = sorted(Path("outputs/storyboards").glob("*.json")) if Path("outputs/storyboards").exists() else []
        sb_path = st.selectbox("选择分镜表 JSON", [str(f) for f in sb_files] if sb_files else ["(无)"])
    with col2:
        st.caption("或使用上方洗稿页生成的分镜表")
        if sb:
            st.success(f"已加载: {sb.get('title', '')} ({sb.get('shots', sb.get('storyboard', [])).__len__()} 镜)")

    c1, c2, c3 = st.columns(3)
    with c1:
        preview = st.checkbox("预览模式 (480p)", value=False, help="低分辨率快速合成")
    with c2:
        use_assets = st.checkbox("搜索素材", value=True)
    with c3:
        go = st.button("🎬 合成视频", type="primary", use_container_width=True)

    if go:
        path = sb_path
        if path and path != "(无)":
            with st.spinner("合成中..."):
                try:
                    from src.editor.pipeline import edit_from_storyboard
                    result = edit_from_storyboard(storyboard_path=path, preview=preview, use_assets=use_assets)
                    st.session_state["video_output"] = result
                    st.success(f"合成完成: {result.get('duration_sec', 0):.1f}s, {result.get('file_size_mb', 0):.1f} MB")
                except Exception as e:
                    st.error(f"合成失败: {e}")
        else:
            st.error("请选择分镜表文件")

    out = st.session_state.get("video_output")
    if out and out.get("output_path"):
        op = out["output_path"]
        st.video(op)
        with open(op, "rb") as f:
            st.download_button("📥 下载视频", f.read(), Path(op).name, "video/mp4")
