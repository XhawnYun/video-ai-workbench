"""AI分析页 — 视频上传、12步分析、雷达图、报告下载."""

import sys, json
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st
import pandas as pd


def render():
    st.title("🔍 AI 视频拆解")
    st.caption("12 维度深度分析 · 爆款基因提取")

    col1, col2 = st.columns(2)
    with col1:
        video_file = st.file_uploader("上传视频", type=["mp4", "mov", "avi", "mkv"])
    with col2:
        video_path = st.text_input("或输入视频路径", "")

    c1, c2, c3 = st.columns(3)
    with c1:
        skip_whisper = st.checkbox("跳过语音识别", value=False, help="快速模式")
    with c2:
        skip_demucs = st.checkbox("跳过音源分离", value=True)
    with c3:
        async_mode = st.checkbox("后台任务", value=False)

    if st.button("🔬 开始分析", type="primary", use_container_width=True):
        vp = video_path
        if video_file:
            from tempfile import NamedTemporaryFile
            with NamedTemporaryFile(delete=False, suffix=".mp4") as f:
                f.write(video_file.read()); vp = f.name

        if not vp:
            st.error("请上传视频或输入路径")
        else:
            with st.spinner("分析中 (预计 2-5 分钟)..."):
                try:
                    from src.analyzer.run import analyze_video
                    report = analyze_video(video_path=vp, skip_whisper=skip_whisper,
                                           skip_demucs=skip_demucs)
                    st.session_state["analysis_report"] = report
                    st.success(f"分析完成! 综合评分: {report.scores.get('overall_score',0)}/100")
                except Exception as e:
                    st.error(f"分析失败: {e}")

    report = st.session_state.get("analysis_report")
    if report is None:
        st.info("👆 上传视频并点击「开始分析」")
        return

    # ── Scores ──
    scores = getattr(report, "scores", {}) or {}
    overall = scores.get("overall_score", 0)
    dims = scores.get("dimensions", {})

    st.metric("综合爆款评分", f"{overall}/100")

    if dims:
        labels = {"hook_strength": "钩子力度", "visual_quality": "视觉质量",
                  "audio_appeal": "音频吸引力", "pacing": "节奏感",
                  "information_density": "信息密度"}
        df_scores = pd.DataFrame([
            {"维度": labels.get(k, k), "得分": int(v)} for k, v in dims.items()
        ])
        st.bar_chart(df_scores.set_index("维度"))

    # ── Details ──
    tab1, tab2, tab3 = st.tabs(["场景", "文案", "音频"])
    with tab1:
        scenes = getattr(report, "scenes", [])
        if scenes:
            st.dataframe(pd.DataFrame([{
                "ID": s.get("scene_id", ""), "景别": s.get("shot_type", ""),
                "时长": f"{s.get('duration_sec', 0):.1f}s",
                "起": f"{s.get('start_sec', 0):.1f}s",
            } for s in scenes[:20]]), hide_index=True, use_container_width=True)
    with tab2:
        script = getattr(report, "script", {}) or {}
        st.text_area("全文案", script.get("full_text", ""), height=200)
        kw = script.get("top_keywords", [])
        if kw:
            st.write("关键词:", ", ".join(k[0] if isinstance(k, list) else str(k) for k in kw[:10]))
    with tab3:
        audio = getattr(report, "audio", {}) or {}
        st.json({k: v for k, v in audio.items() if k != "sfx_events"}, expanded=False)

    # ── Download ──
    col_d1, col_d2 = st.columns(2)
    with col_d1:
        st.download_button("📥 JSON 报告", json.dumps(report.to_dict() if hasattr(report, "to_dict") else str(report),
                           ensure_ascii=False, indent=2, default=str).encode("utf-8"),
                           "analysis_report.json", "application/json")
