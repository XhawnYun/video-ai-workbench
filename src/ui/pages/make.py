"""创作中心 — Phase 1.5 一键生成页."""
import sys, json, subprocess
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

MODES = {
    "short_drama_commentary": {
        "label": "Short Drama Commentary", "desc": "Voiceover + subtitles + BGM for drama review content",
        "rw": "hybrid", "ap": "voiceover", "sm": "generated", "bv": 0.14, "dom": "short_drama", "tts": True,
    },
    "raw_mix": {
        "label": "Raw Mix", "desc": "Keep original audio, no subtitles or BGM",
        "rw": "original", "ap": "keep_assets", "sm": "none", "bv": 0.0, "dom": "short_drama", "tts": False,
    },
    "marketing_mix": {
        "label": "Marketing Mix", "desc": "LLM-generated copy + subtitles + light BGM",
        "rw": "llm", "ap": "duck_assets", "sm": "generated", "bv": 0.12, "dom": "", "tts": False,
    },
    "travel_scenery_mix": {
        "label": "Travel Scenery Mix", "desc": "Immersive travel scenery + poetic subtitles + light BGM",
        "rw": "llm", "ap": "mute_assets", "sm": "generated", "bv": 0.18, "dom": "scenery", "tts": False,
    },
}


def render():
    st.title("Make")
    st.caption("One-click short video production")

    c1, c2 = st.columns([1, 2])
    with c1:
        mode = st.selectbox("Production Mode", list(MODES.keys()),
                            format_func=lambda m: MODES[m]["label"])
        p = MODES[mode]
        st.info(f"**{p['label']}**\n\n{p['desc']}")
        if p.get("tts"):
            st.warning("TTS voiceover is not implemented yet. Output uses subtitles + BGM.")

        reports = sorted(Path("outputs/reports").glob("*_report.json")) if Path("outputs/reports").exists() else []
        report_path = st.selectbox("Analysis Report", [str(f) for f in reports] if reports else ["(none)"])
        output_name = st.text_input("Output Name", "demo")

    with c2:
        st.subheader("Advanced")
        with st.expander("Settings", expanded=False):
            rw = st.selectbox("rewrite_mode", ["rule", "llm", "original", "hybrid"],
                              index=["rule","llm","original","hybrid"].index(p["rw"]))
            ap = st.selectbox("audio_policy", ["mute_assets","keep_assets","duck_assets","voiceover"],
                              index=["mute_assets","keep_assets","duck_assets","voiceover"].index(p["ap"]))
            sm = st.selectbox("subtitle_mode", ["generated","source","none"],
                              index=["generated","source","none"].index(p["sm"]))
            bv = st.slider("bgm_volume", 0.0, 0.5, p["bv"], 0.01)
            dom = st.text_input("asset_domain", p["dom"])

        st.divider()
        bc1, bc2, bc3 = st.columns(3)
        with bc1:
            gen = st.button("Generate Storyboard", use_container_width=True)
        with bc2:
            prev = st.button("Preview Render", use_container_width=True)
        with bc3:
            exp = st.button("Export Final", use_container_width=True)

        if gen:
            if report_path == "(none)":
                st.error("Select an analysis report first")
            else:
                with st.spinner("Generating storyboard..."):
                    da = f" --asset-domain {dom}" if dom else ""
                    cmd = f'python run.py rewrite -a "{report_path}" -o {output_name} --nick "short_drama" --rewrite-mode {rw}{da}'
                    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=PROJECT_ROOT)
                    if r.returncode == 0:
                        sb = f"outputs/storyboards/{output_name}.json"
                        st.success(f"Storyboard: {sb}")
                        if Path(sb).exists():
                            d = json.loads(Path(sb).read_text("utf-8"))
                            st.metric("Shots", d.get("shot_count", 0))
                            gbgm = d.get("global_bgm", "")
                            if gbgm: st.caption(f"BGM: {Path(gbgm).name}")
                            hit = sum(1 for s in d.get("storyboard",[]) if s.get("asset_path"))
                            st.metric("Assets Hit", f"{hit}/{d.get('shot_count', 0)}")
                            sfx = sum(1 for s in d.get("storyboard",[]) if s.get("audio",{}).get("sfx"))
                            if sfx: st.caption(f"SFX: {sfx} shots")
                    else:
                        st.error(f"Failed: {r.stderr[:300]}")

        if prev:
            sb = f"outputs/storyboards/{output_name}.json"
            if not Path(sb).exists():
                st.error("Generate storyboard first")
            else:
                with st.spinner("Rendering preview..."):
                    da = f" --asset-domain {dom}" if dom else ""
                    cmd = f'python run.py edit -s {sb} -o outputs/videos --preview --use-assets{da} --audio-policy {ap} --bgm-volume {bv} --subtitle-mode {sm}'
                    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=PROJECT_ROOT)
                    if r.returncode == 0:
                        vp = f"outputs/videos/{output_name}_preview.mp4"
                        st.success(f"Preview: {vp}")
                        if Path(vp).exists(): st.video(vp)
                    else:
                        st.error(f"Failed: {r.stderr[:300]}")

        if exp:
            sb = f"outputs/storyboards/{output_name}.json"
            if not Path(sb).exists():
                st.error("Generate storyboard first")
            else:
                with st.spinner("Exporting final..."):
                    da = f" --asset-domain {dom}" if dom else ""
                    cmd = f'python run.py edit -s {sb} -o outputs/videos --use-assets{da} --audio-policy {ap} --bgm-volume {bv} --subtitle-mode {sm}'
                    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=PROJECT_ROOT)
                    if r.returncode == 0:
                        vp = f"outputs/videos/{output_name}_output.mp4"
                        st.success(f"Exported: {vp}")
                        if Path(vp).exists(): st.video(vp)
                    else:
                        st.error(f"Failed: {r.stderr[:300]}")
