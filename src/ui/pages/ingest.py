"""Asset Ingest Center — Phase 2.0 素材导入中心."""
import sys, json, subprocess
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st
import pandas as pd


def render():
    st.title("📥 素材导入中心")
    st.caption("Asset Ingest Center — 自动识别、分类、质检、入库")

    tab1, tab2, tab3 = st.tabs(["📂 扫描导入", "📊 质检报告", "⚙️ 索引维护"])

    with tab1:
        _render_ingest_tab()
    with tab2:
        _render_report_tab()
    with tab3:
        _render_index_tab()


def _render_ingest_tab():
    col1, col2, col3 = st.columns(3)
    with col1:
        from_dir = st.text_input("输入目录", value="assets/inbox",
                                 help="扫描此目录下的所有视频/图片")
    with col2:
        mode = st.selectbox("操作模式", ["copy", "move"],
                            help="copy=复制到目标库, move=移动")
    with col3:
        min_score = st.slider("最低置信度", 0.10, 0.50, 0.25, 0.05,
                              help="CLIP分类置信度低于此值标记为unknown")

    col_a, col_b = st.columns(2)
    with col_a:
        strict_q = st.checkbox("严格质检", value=True,
                               help="fitness/wrong_domain/low_quality 直接拒绝")
    with col_b:
        target_lib = st.selectbox("目标库", ["auto", "production", "reference", "rejected"],
                                  help="auto=自动路由")

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        scan_btn = st.button("🔍 扫描待分类", use_container_width=True)
    with c2:
        dry_run_btn = st.button("📋 Dry-Run 预览", use_container_width=True)
    with c3:
        apply_btn = st.button("✅ 确认入库", use_container_width=True, type="primary")
    with c4:
        reindex_btn = st.button("🔄 重建索引", use_container_width=True)

    # ── Scan files ──
    if scan_btn or dry_run_btn:
        p = Path(from_dir)
        if not p.exists():
            st.error(f"目录不存在: {from_dir}")
        else:
            video_exts = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
            files = []
            for ext in video_exts:
                files.extend(p.rglob(f"*{ext}"))
                files.extend(p.rglob(f"*{ext.upper()}"))
            files = sorted(set(files))
            if not files:
                st.warning(f"未发现媒体文件: {from_dir}")
            else:
                st.success(f"发现 {len(files)} 个文件")
                file_data = []
                for fp in files:
                    size_mb = round(fp.stat().st_size / (1024*1024), 1)
                    file_data.append({"文件名": fp.name, "大小(MB)": size_mb, "路径": str(fp)})
                st.dataframe(pd.DataFrame(file_data), use_container_width=True)
                st.session_state["ingest_files"] = file_data

    # ── Dry-run ──
    if dry_run_btn:
        with st.spinner("Classifying with CLIP..."):
            cmd = [sys.executable, "run.py", "assets", "ingest",
                   "--from-dir", from_dir]
            if not strict_q:
                cmd.append("--no-strict-quality")
            result = subprocess.run(cmd, capture_output=True, text=True, cwd=PROJECT_ROOT, timeout=300)
            st.text(result.stdout)
            if result.returncode != 0:
                st.error(result.stderr[-500:] if result.stderr else "Unknown error")

            # Load report
            rp = Path("assets/index/ingest_report.json")
            if rp.exists():
                report = json.loads(rp.read_text("utf-8"))
                st.session_state["ingest_report"] = report

    # ── Apply ──
    if apply_btn:
        with st.spinner("Applying..."):
            cmd = [sys.executable, "run.py", "assets", "ingest",
                   "--from-dir", from_dir, "--apply", "--mode", mode]
            if not strict_q:
                cmd.append("--no-strict-quality")
            result = subprocess.run(cmd, capture_output=True, text=True, cwd=PROJECT_ROOT, timeout=300)
            st.text(result.stdout)
            if result.returncode == 0:
                st.success(f"Ingest complete! Mode: {mode}")
                # Auto index
                st.info("Running auto-index...")
                subprocess.run([sys.executable, "run.py", "assets", "index",
                               "--library", "production", "--media-type", "video", "--limit", "999"],
                              capture_output=True, cwd=PROJECT_ROOT, timeout=120)
                st.success("Index updated!")
            else:
                st.error(result.stderr[-500:] if result.stderr else "Ingest failed")

    # ── Re-index ──
    if reindex_btn:
        with st.spinner("Rebuilding CLIP index..."):
            r = subprocess.run([sys.executable, "run.py", "assets", "index",
                               "--library", "production", "--media-type", "video", "--limit", "999"],
                              capture_output=True, text=True, cwd=PROJECT_ROOT, timeout=300)
            st.text(r.stdout[-500:])
            st.success("Index rebuilt!")


def _render_report_tab():
    rp = Path("assets/index/ingest_report.json")
    if not rp.exists():
        st.info("暂无质检报告。请先运行扫描导入")
        return

    report = json.loads(rp.read_text("utf-8"))
    files = report.get("files", [])
    stats = report.get("stats", {})
    dry = "DRY-RUN" if report.get("dry_run") else "APPLIED"

    st.subheader(f"Ingest Report ({dry})")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Production", stats.get("production", 0))
    c2.metric("Reference", stats.get("reference", 0))
    c3.metric("Rejected", stats.get("rejected", 0))
    c4.metric("Needs Review", stats.get("needs_review", 0))

    if files:
        rows = []
        for e in files:
            rows.append({
                "File": e.get("file_name", ""),
                "Type": e.get("media_type", ""),
                "Domain": e.get("suggested_domain", ""),
                "Category": e.get("suggested_category", ""),
                "Confidence": f"{e.get('confidence', 0):.3f}",
                "Quality Flags": ", ".join(e.get("quality_flags", [])),
                "Decision": e.get("decision", ""),
                "Target": e.get("target_path", ""),
            })
        st.dataframe(pd.DataFrame(rows), use_container_width=True, height=400)

    # Audit
    audit_path = Path("assets/index/audit_visual.json")
    if audit_path.exists():
        audit = json.loads(audit_path.read_text("utf-8"))
        st.subheader("Visual Audit")
        flagged = audit.get("flagged", [])
        st.metric("Flagged", len(flagged))
        if flagged:
            af = []
            for f in flagged[:20]:
                af.append({"File": Path(f["file_path"]).name,
                           "Flags": ", ".join(f.get("quality_flags", [])),
                           "Score": f.get("visual_score", 0)})
            st.dataframe(pd.DataFrame(af), use_container_width=True)


def _render_index_tab():
    st.subheader("索引维护")

    c1, c2 = st.columns(2)
    with c1:
        if st.button("🔨 Build CLIP Index (production video)", use_container_width=True):
            with st.spinner("Building CLIP index..."):
                r = subprocess.run([sys.executable, "run.py", "assets", "index",
                                   "--library", "production", "--media-type", "video", "--limit", "999"],
                                  capture_output=True, text=True, cwd=PROJECT_ROOT, timeout=300)
                st.text(r.stdout[-500:])
                st.success("Done!")

    with c2:
        if st.button("🔍 Audit Visual Quality", use_container_width=True):
            with st.spinner("Running visual audit..."):
                r = subprocess.run([sys.executable, "run.py", "assets", "audit-visual",
                                   "--library", "production", "--apply"],
                                  capture_output=True, text=True, cwd=PROJECT_ROOT, timeout=300)
                st.text(r.stdout[-500:])
                st.success("Audit complete!")

    if st.button("🧹 Lint (short_drama)", use_container_width=True):
        with st.spinner("Linting..."):
            r = subprocess.run([sys.executable, "run.py", "assets", "lint", "--asset-domain", "short_drama"],
                              capture_output=True, text=True, cwd=PROJECT_ROOT, timeout=60)
            st.text(r.stdout[-1000:])

    if st.button("📊 Stats", use_container_width=True):
        with st.spinner("Loading stats..."):
            r = subprocess.run([sys.executable, "run.py", "assets", "stats"],
                              capture_output=True, text=True, cwd=PROJECT_ROOT, timeout=30)
            st.text(r.stdout[-500:])
