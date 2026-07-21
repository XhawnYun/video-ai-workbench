"""洗稿+分镜页 — 文案重写、分镜生成、手动编辑."""

import sys, json
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st
import pandas as pd


def render():
    st.title("✍️ 智能洗稿 · 分镜生成")
    st.caption("爆款基因提取 → 文案重写 → 自动分镜")

    col1, col2, col3 = st.columns(3)
    with col1:
        report_files = sorted(Path("outputs/reports").glob("*_report.json")) if Path("outputs/reports").exists() else []
        report_path = st.selectbox("选择分析报告", [str(f) for f in report_files] if report_files else ["(无)"])
    with col2:
        style = st.selectbox("文案风格", ["口语化", "专业感", "幽默", "悬疑"])
    with col3:
        nick = st.text_input("内容领域", "科技数码")

    c1, c2, c3 = st.columns(3)
    with c1:
        use_llm = st.checkbox("LLM 增强", value=False)
    with c2:
        use_assets = st.checkbox("搜索素材", value=True)
    with c3:
        go = st.button("🚀 生成分镜表", type="primary", use_container_width=True)

    if go and report_path and report_path != "(无)":
        with st.spinner("生成分镜表..."):
            try:
                from src.rewriter.script_gen import generate_storyboard
                result = generate_storyboard(analysis_path=report_path, nick=nick,
                                             style=style, use_llm=use_llm,
                                             use_asset_search=use_assets)
                st.session_state["storyboard"] = result
                st.success(f"分镜表生成完成: {result.get('shots', 0)} 镜")
            except Exception as e:
                st.error(f"生成失败: {e}")

    sb = st.session_state.get("storyboard")
    if sb is None:
        st.info("👆 选择分析报告并点击「生成分镜表」")
        return

    shots = sb.get("storyboard", sb.get("shots", []))
    if not shots:
        st.warning("分镜表为空"); return

    st.subheader(f"分镜预览 · {sb.get('title', '')} ({len(shots)} 镜)")
    cols = st.columns(4)
    cols[0].metric("镜头数", len(shots))
    cols[1].metric("总时长", f"{sb.get('duration_total_sec', 0):.0f}s")
    cols[2].metric("平均", f"{sb.get('duration_total_sec', 0) / max(len(shots), 1):.1f}s/镜")

    # Editable table
    df_data = []
    for i, s in enumerate(shots):
        df_data.append({
            "镜号": s.get("shot_id", i + 1),
            "文案": (s.get("script_text") or s.get("scene_description") or "")[:40],
            "景别": s.get("shot_type", "medium"),
            "运镜": s.get("camera_motion", "static"),
            "时长(s)": s.get("duration_sec", s.get("duration", 2.0)),
            "情绪": s.get("emotion_target", s.get("emotion", "")),
        })
    edited = st.data_editor(pd.DataFrame(df_data), num_rows="dynamic", use_container_width=True, key="sb_edit")

    # Export
    c1, c2 = st.columns(2)
    with c1:
        st.download_button("📥 导出 JSON", json.dumps(sb, ensure_ascii=False, indent=2, default=str).encode("utf-8"),
                           f"{sb.get('title','storyboard')}.json", "application/json")
    with c2:
        if st.button("🎥 发送到合成"):
            st.session_state["video_storyboard"] = sb
            st.success("已发送到合成页面 →")
