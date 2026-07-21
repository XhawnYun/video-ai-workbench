"""
素材管理页 — 素材库浏览、搜索、扫描、上传、统计。
"""

import io
import os
from datetime import datetime
from pathlib import Path

import streamlit as st
from PIL import Image

from src.config import get_config
from src.db import get_session
from src.models import Asset


def show():
    st.title("素材管理")
    st.caption("多源素材索引、搜索与管理")

    cfg = get_config()
    session = get_session()

    # ── 顶部统计 ───────────────────────────────────────────
    try:
        total = session.query(Asset).count()
        videos = session.query(Asset).filter(Asset.media_type == "video").count()
        images = session.query(Asset).filter(Asset.media_type == "image").count()
        audios = session.query(Asset).filter(Asset.media_type == "audio").count()
    except Exception:
        total = videos = images = audios = 0

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("素材总数", total)
    with c2:
        st.metric("视频", videos)
    with c3:
        st.metric("图片", images)
    with c4:
        st.metric("音频", audios)

    st.divider()

    # ── 搜索 + 操作栏 ─────────────────────────────────────
    col1, col2, col3, col4 = st.columns([2, 1, 1, 1])
    with col1:
        search_query = st.text_input("搜索素材", placeholder="输入文件名关键词...", key="asset_search")
    with col2:
        media_filter = st.selectbox("类型", ["全部", "video", "image", "audio"], key="asset_filter")
    with col3:
        if st.button("扫描本地目录", use_container_width=True, key="scan_btn"):
            with st.spinner("正在扫描素材目录..."):
                try:
                    from src.assets.scanner import scan_directory
                    result = scan_directory()
                    st.success(f"扫描完成！新增 {result.get('new', 0)} 个，跳过 {result.get('skipped', 0)} 个")
                except Exception as e:
                    st.error(f"扫描失败: {e}")
            st.rerun()
    with col4:
        uploaded_file = st.file_uploader(
            "上传",
            type=["mp4", "mov", "jpg", "jpeg", "png", "webp", "mp3", "wav"],
            key="asset_upload",
            label_visibility="collapsed",
        )
        if uploaded_file:
            _handle_upload(uploaded_file, cfg)

    # ── 相似度搜索 ────────────────────────────────────────
    with st.expander("图片相似度搜索", expanded=False):
        sim_col1, sim_col2 = st.columns([2, 1])
        with sim_col1:
            sim_image = st.file_uploader(
                "上传图片进行相似搜索",
                type=["jpg", "jpeg", "png", "webp"],
                key="similarity_upload",
            )
        with sim_col2:
            sim_threshold = st.slider("相似度阈值", 0.0, 1.0, 0.5, 0.05, key="sim_threshold")

        if sim_image:
            st.info("CLIP 相似度匹配功能需要安装: pip install open-clip-torch transformers")
            st.caption("当前展示文件名模糊匹配结果:")

    st.divider()

    # ── 素材列表 ──────────────────────────────────────────
    try:
        query = session.query(Asset)

        if media_filter != "全部":
            query = query.filter(Asset.media_type == media_filter)
        if search_query:
            query = query.filter(
                Asset.file_path.contains(search_query)
                | Asset.tags.contains(search_query)
            )

        assets = query.order_by(Asset.created_at.desc()).limit(50).all()

        if assets:
            st.caption(f"显示 {len(assets)} 个素材")

            for a in assets:
                with st.container(border=True):
                    c1, c2, c3, c4 = st.columns([1, 3, 1, 1])
                    with c1:
                        # Thumbnail preview
                        path = Path(a.file_path) if a.file_path else None
                        if path and path.exists() and path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
                            try:
                                img = Image.open(path)
                                img.thumbnail((120, 120))
                                st.image(img, use_container_width=True)
                            except Exception:
                                _media_type_icon(a.media_type)
                        else:
                            _media_type_icon(a.media_type)
                    with c2:
                        file_name = path.name if path else "未知文件"
                        st.markdown(f"**{file_name}**")
                        st.caption(f"路径: {a.file_path or '未知'}")
                        tags = a.tags or []
                        if tags:
                            tag_text = " ".join(f"`#{t}`" for t in (tags if isinstance(tags, list) else [tags]))
                            st.caption(tag_text)
                    with c3:
                        st.caption(f"类型: {a.media_type or '未识别'}")
                        st.caption(f"来源: {a.source or '手动'}")
                        if a.resolution:
                            st.caption(f"分辨率: {a.resolution}")
                        if a.duration_sec:
                            st.caption(f"时长: {a.duration_sec:.1f}s")
                    with c4:
                        st.caption(f"{a.file_size_mb:.1f} MB" if a.file_size_mb else "")
                        st.caption(
                            a.created_at.strftime("%Y-%m-%d") if a.created_at else ""
                        )
        else:
            st.info("素材库为空。请扫描本地目录或上传素材。")
            st.caption("素材存放路径:")
            st.code("assets/local/  和  assets/clips/")
            st.caption("或终端扫描:")
            st.code("python run.py assets scan --dir D:/your/videos")
    finally:
        session.close()


def _media_type_icon(media_type: str):
    """Show a colored placeholder icon based on media type."""
    icons = {"video": "🎬", "image": "🖼️", "audio": "🎵"}
    st.markdown(f"### {icons.get(media_type, '📁')}")


def _handle_upload(uploaded_file, cfg):
    """Save uploaded file to assets directory and scan it."""
    assets_dir = Path("assets/local")
    assets_dir.mkdir(parents=True, exist_ok=True)

    file_path = assets_dir / uploaded_file.name
    with open(file_path, "wb") as f:
        f.write(uploaded_file.read())

    st.success(f"已上传: {uploaded_file.name}")

    # Add to DB
    ext = Path(uploaded_file.name).suffix.lower()
    if ext in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
        media_type = "video"
    elif ext in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
        media_type = "image"
    elif ext in (".mp3", ".wav", ".flac", ".aac", ".ogg"):
        media_type = "audio"
    else:
        media_type = "other"

    session = get_session()
    try:
        existing = session.query(Asset).filter(Asset.file_path == str(file_path.resolve())).first()
        if not existing:
            asset = Asset(
                file_path=str(file_path.resolve()),
                source="manual",
                media_type=media_type,
                file_size_mb=file_path.stat().st_size / (1024 * 1024),
                created_at=datetime.now(),
            )
            session.add(asset)
            session.commit()
            st.success(f"已索引到素材库")
        else:
            st.info("素材已存在，跳过索引")
    finally:
        session.close()
    st.rerun()
