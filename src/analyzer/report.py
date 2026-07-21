"""
Report generator — aggregate all analysis dimensions into structured JSON + HTML.

Features:
- Full JSON report with all analysis dimensions
- Viral factor scoring (delegates to radar.ViralScorer)
- Matplotlib radar chart saved as PNG
- Self-contained HTML report with inline styles

Top-level entry:
    generate_report(video_path, scenes, visual, audio, script, editing) → dict
"""

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

from loguru import logger


# ═══════════════════════════════════════════════════════════════
# Top-level API
# ═══════════════════════════════════════════════════════════════

def generate_report(
    video_path: str | Path,
    scenes: list[dict],
    visual_results: list[dict],
    audio_result: dict,
    script_result: dict,
    editing_result: dict,
    output_dir: str | Path | None = None,
    emotion_curve: list[dict] = None,
    emotion_summary: dict = None,
    hook_result: dict = None,
    multimodal_result: dict = None,
    viral_formula: dict = None,
    platform_result: dict = None,
    speech_result: dict = None,
) -> dict:
    """Aggregate all dimensions into a structured report.

    Args:
        video_path: Path to the original video file
        scenes: Scene list from scene.py
        visual_results: Visual analysis list from visual.py
        audio_result: Audio analysis dict from audio.py
        script_result: Script analysis dict from script.py
        editing_result: Editing analysis dict from editing.py
        output_dir: Directory for saved files (default: from config)
        emotion_curve: Emotion timeline from emotion.py (V2)
        emotion_summary: Emotion stats from emotion.py (V2)
        hook_result: Hook classification from hook.py (V2)
        multimodal_result: Fusion result from multimodal.py (V2)
        viral_formula: Formula synthesis from viral_formula.py (V2)
        platform_result: Platform scores from platform.py (V2)

    Returns:
        Full report dict with V2 dimensions.
        Also saves JSON, radar PNG, radar HTML, and full HTML report.
    """
    from src.config import get_config

    cfg = get_config()

    if output_dir is None:
        output_dir = Path(cfg.paths.outputs_dir) / "reports"
    else:
        output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    video_path = Path(video_path)

    # Merge scene data with visual data
    scenes_with_visual = []
    for i, scene in enumerate(scenes):
        vis = visual_results[i] if i < len(visual_results) else {}
        scenes_with_visual.append({**scene, "visual": vis})

    duration = sum(s.get("duration_sec", 0) for s in scenes)

    # Build temp report for scoring
    temp_report = {
        "meta": {
            "duration_sec": round(duration, 2),
        },
        "scenes": scenes_with_visual,
        "audio": audio_result,
        "script": script_result,
        "editing": editing_result,
    }

    # Viral scoring
    from .radar import ViralScorer
    scorer = ViralScorer()
    viral_result = scorer.score(temp_report)

    # Full report
    report = {
        "meta": {
            "video_path": str(video_path),
            "video_name": video_path.name,
            "duration_sec": round(duration, 2),
            "analysis_time": datetime.now().isoformat(),
            "analyzer_version": "2.0.0",
        },
        "scenes": scenes_with_visual,
        "audio": audio_result,
        "script": script_result,
        "editing": editing_result,
        "viral_factors": viral_result,
        # ── V2: new analysis dimensions ────────────────────
        "emotion": {
            "summary": emotion_summary or {},
            "curve": emotion_curve or [],
        },
        "hook": hook_result or {},
        "multimodal": multimodal_result or {},
        "viral_formula": viral_formula or {},
        "platform": platform_result or {},
        "speech_rate": speech_result or {},
    }

    # Save files
    stem = video_path.stem
    json_path = output_dir / f"{stem}_report.json"
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    logger.info(f"JSON report saved: {json_path}")

    # Radar chart PNG
    radar_png_path = _save_radar_png(viral_result, output_dir, stem)

    # Radar HTML
    radar_html = scorer.generate_html_radar(viral_result)
    radar_html_path = output_dir / f"{stem}_radar.html"
    radar_html_path.write_text(radar_html, encoding="utf-8")
    logger.info(f"Radar HTML saved: {radar_html_path}")

    # Full HTML report
    html_path = _save_full_html(report, output_dir, stem)
    logger.info(f"HTML report saved: {html_path}")

    report["report_files"] = {
        "json": str(json_path),
        "html": str(html_path),
        "radar_html": str(radar_html_path),
        "radar_png": radar_png_path,
    }

    return report


# ═══════════════════════════════════════════════════════════════
# Report Generator Class (backward compat with run.py)
# ═══════════════════════════════════════════════════════════════

class ReportGenerator:
    """Aggregates analysis outputs into structured JSON + HTML report."""

    def __init__(self, output_dir: str = "outputs/reports"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def generate(
        self,
        video_path: str,
        scenes: list[dict],
        visual_results: list[dict],
        audio_result: dict,
        script_result: dict,
        editing_result: dict,
        viral_result: dict,
        emotion_curve: list[dict] = None,
        emotion_summary: dict = None,
        hook_result: dict = None,
        multimodal_result: dict = None,
        viral_formula: dict = None,
        platform_result: dict = None,
        speech_result: dict = None,
    ) -> dict:
        """Generate the full analysis report JSON."""
        video_path = Path(video_path)

        scenes_with_visual = []
        for i, scene in enumerate(scenes):
            vis = visual_results[i] if i < len(visual_results) else {}
            scenes_with_visual.append({**scene, "visual": vis})

        duration = sum(s.get("duration_sec", 0) for s in scenes)

        return {
            "meta": {
                "video_path": str(video_path),
                "video_name": video_path.name,
                "duration_sec": round(duration, 2),
                "analysis_time": datetime.now().isoformat(),
                "analyzer_version": "2.0.0",
            },
            "scenes": scenes_with_visual,
            "audio": audio_result,
            "script": script_result,
            "editing": editing_result,
            "viral_factors": viral_result,
            "emotion": {
                "summary": emotion_summary or {},
                "curve": emotion_curve or [],
            },
            "hook": hook_result or {},
            "multimodal": multimodal_result or {},
            "viral_formula": viral_formula or {},
            "platform": platform_result or {},
            "speech_rate": speech_result or {},
        }

    def save_json(self, report: dict, video_name: str) -> str:
        json_path = self.output_dir / f"{Path(video_name).stem}_report.json"
        json_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        logger.info(f"JSON report saved: {json_path}")
        return str(json_path)

    def save_html(self, report: dict, radar_html: str, video_name: str) -> str:
        return _save_full_html(report, self.output_dir, Path(video_name).stem)


# ═══════════════════════════════════════════════════════════════
# HTML Report Builder
# ═══════════════════════════════════════════════════════════════

def _save_full_html(report: dict, output_dir: Path, stem: str) -> str:
    """Build and save the self-contained HTML report with V2 visualizations."""
    meta = report["meta"]
    viral = report.get("viral_factors", {})
    dims = viral.get("dimensions", {})
    editing = report.get("editing", {})
    audio = report.get("audio", {})
    script = report.get("script", {})

    # ── V2 data ───────────────────────────────────────────────
    hook = report.get("hook", {})
    emotion_data = report.get("emotion", {})
    emotion_summary = emotion_data.get("summary", {})
    emotion_curve = emotion_data.get("curve", [])
    formula = report.get("viral_formula", {})
    platform = report.get("platform", {})
    speech_rate = report.get("speech_rate", {})

    dim_labels = {
        "hook_strength": "Hook Strength",
        "visual_quality": "Visual Quality",
        "audio_appeal": "Audio Appeal",
        "pacing": "Pacing",
        "information_density": "Info Density",
    }
    struct_labels = {
        "hook_pct": "Hook",
        "pain_point_pct": "Pain Point",
        "solution_pct": "Solution",
        "social_proof_pct": "Social Proof",
        "cta_pct": "CTA",
    }

    dim_rows = ""
    for k, v in dims.items():
        label = dim_labels.get(k, k)
        color = "#4CAF50" if v >= 70 else "#FF9800" if v >= 40 else "#f44336"
        dim_rows += f"""
        <tr>
          <td>{label}</td>
          <td><div class="bar-bg"><div class="bar-fill" style="width:{v}%;background:{color}"></div></div></td>
          <td style="color:{color};font-weight:bold">{v}</td>
        </tr>"""

    struct_rows = ""
    structure = script.get("structure", {})
    for k, v in structure.items():
        label = struct_labels.get(k, k)
        struct_rows += f'<span class="tag">{label}: {int(v * 100)}%</span> '

    top_keywords = script.get("top_keywords", [])
    if top_keywords:
        kw_rows = " ".join(
            f'<span class="tag kw">{w[0] if isinstance(w, list) else w}</span>'
            for w in top_keywords[:10]
        )
    else:
        kw_rows = '<span style="color:#888">N/A</span>'

    trans_list = editing.get("transitions", [])
    trans_text = ", ".join(f'{t["type"]}({t["count"]})' for t in trans_list) or "N/A"

    scene_rows = _build_scene_html(report["scenes"][:20])

    # ── Hook card ─────────────────────────────────────────────
    hook_type = hook.get("type", "?")
    hook_score = hook.get("score", 0)
    hook_reasons = hook.get("reasons", [])
    hook_all = hook.get("all_scores", {})
    hook_bars = ""
    for htype, hscore in sorted(hook_all.items(), key=lambda x: -x[1]):
        pct = int(hscore * 100)
        hcolor = "#4CAF50" if pct >= 60 else "#FF9800" if pct >= 30 else "#f44336"
        hook_bars += f"""
        <div class="hook-bar-row">
          <span class="hook-bar-label">{htype}</span>
          <div class="bar-bg" style="flex:1;margin:0 8px"><div class="bar-fill" style="width:{pct}%;background:{hcolor}"></div></div>
          <span style="color:{hcolor};font-size:12px;font-weight:bold">{pct}%</span>
        </div>"""
    hook_reason_items = "".join(f"<li>{r}</li>" for r in hook_reasons[:5]) or "<li style='color:#888'>N/A</li>"

    # ── Viral formula card ────────────────────────────────────
    f_hook = formula.get("hook", "?")
    f_emotion = formula.get("emotion", "?")
    f_editing = formula.get("editing", "?")
    f_subtitle = formula.get("subtitle_style", "?")
    f_bgm = formula.get("bgm_type", "?")
    f_score = formula.get("viral_score", 0)
    replicable = formula.get("replicable_elements", [])
    replicable_items = "".join(f"<li>{e}</li>" for e in replicable) if replicable else "<li style='color:#888'>N/A</li>"

    # ── Emotion curve JSON (sampled) ──────────────────────────
    _EMOTION_COLORS = {
        "curiosity": "#FFD700", "surprise": "#FF6B6B", "anxiety": "#FF8C00",
        "anger": "#FF4500", "excitement": "#00FF88", "sadness": "#6495ED",
        "neutral": "#888888",
    }
    curve_sample = emotion_curve
    if len(curve_sample) > 120:
        step = max(1, len(curve_sample) // 100)
        curve_sample = curve_sample[::step]
    ec_labels = json.dumps([p["sec"] for p in curve_sample], ensure_ascii=False)
    ec_values = json.dumps([p["intensity"] for p in curve_sample])
    ec_colors = json.dumps([_EMOTION_COLORS.get(p["emotion"], "#888") for p in curve_sample])

    # ── Platform radar JSON ───────────────────────────────────
    plat_keys = ["duration", "speech_rate", "subtitle_density", "editing_frequency", "bgm_bpm", "emotion_match"]
    plat_labels_cn = ["时长", "语速", "字幕密度", "剪辑频率", "BGM-BPM", "情绪匹配"]
    plat_labels_js = json.dumps(plat_labels_cn, ensure_ascii=False)
    plat_dy = json.dumps([platform.get("douyin", {}).get("dimensions", {}).get(k, 0) * 100 for k in plat_keys])
    plat_xhs = json.dumps([platform.get("xiaohongshu", {}).get("dimensions", {}).get(k, 0) * 100 for k in plat_keys])
    plat_ks = json.dumps([platform.get("kuaishou", {}).get("dimensions", {}).get(k, 0) * 100 for k in plat_keys])
    plat_best = platform.get("best_platform", "?")
    plat_best_label = {"douyin": "抖音", "xiaohongshu": "小红书", "kuaishou": "快手"}.get(plat_best, "?")

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Video Breakdown Report — {meta["video_name"]}</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<style>
  * {{ margin:0; padding:0; box-sizing:border-box; }}
  body {{ font-family:'Microsoft YaHei','Segoe UI',sans-serif; background:#0f0f23; color:#e0e0e0; padding:24px; }}
  .container {{ max-width:960px; margin:0 auto; }}
  h1 {{ color:#e94560; margin-bottom:4px; font-size:24px; }}
  .meta {{ color:#888; font-size:13px; margin-bottom:24px; }}
  .grid {{ display:grid; grid-template-columns:1fr 1fr; gap:20px; margin-bottom:20px; }}
  .card {{ background:#1a1a2e; border-radius:12px; padding:20px; }}
  .card h3 {{ color:#fff; margin-bottom:12px; border-bottom:1px solid #333; padding-bottom:8px; font-size:15px; }}
  .card.full {{ grid-column:1/-1; }}
  table {{ width:100%; border-collapse:collapse; }}
  td {{ padding:6px 8px; font-size:13px; }}
  .bar-bg {{ background:#333; border-radius:4px; height:14px; overflow:hidden; width:120px; }}
  .bar-fill {{ height:100%; border-radius:4px; }}
  .tag {{ display:inline-block; background:#e9456033; color:#e94560; padding:2px 10px; border-radius:12px; margin:3px; font-size:12px; }}
  .tag.kw {{ background:#4CAF5033; color:#4CAF50; }}
  .scene-card {{ background:#ffffff08; border-radius:8px; padding:12px; margin-bottom:6px; }}
  .scene-meta {{ color:#888; font-size:12px; }}
  .overall {{ text-align:center; }}
  .overall .num {{ font-size:56px; color:#e94560; font-weight:bold; }}

  /* ── V2: hook card ─────────────────────────────── */
  .hook-score {{ font-size:36px; font-weight:bold; }}
  .hook-bar-row {{ display:flex; align-items:center; margin:4px 0; }}
  .hook-bar-label {{ font-size:11px; color:#aaa; width:55px; flex-shrink:0; }}
  .hook-reasons {{ font-size:12px; color:#ccc; line-height:1.7; padding-left:18px; }}

  /* ── V2: formula card ──────────────────────────── */
  .formula-item {{ margin-bottom:8px; }}
  .formula-item .flabel {{ color:#888; font-size:11px; display:block; }}
  .formula-item .fval {{ color:#e0e0e0; font-size:13px; }}
  .replicable-list {{ font-size:13px; color:#ccc; line-height:1.8; padding-left:18px; }}
  .formula-score {{ font-size:28px; font-weight:bold; color:#00BFA5; }}

  /* ── V2: chart wrappers ────────────────────────── */
  .chart-wrap {{ position:relative; height:350px; margin:0 auto; }}
  .chart-wrap.radar {{ height:420px; }}
  .platform-badge {{ display:inline-block; padding:4px 14px; border-radius:16px; font-size:13px; font-weight:bold; }}
</style>
</head>
<body>
<div class="container">
  <h1>Short Video Breakdown Report</h1>
  <div class="meta">
    File: {meta["video_name"]} | Duration: {meta["duration_sec"]}s | Analyzed: {meta["analysis_time"][:19]}
  </div>

  <div class="card overall">
    <div class="num">{viral.get("overall_score", 0)}<span style="font-size:20px;color:#888">/100</span></div>
    <div style="color:#888">Viral Potential Score</div>
  </div>

  <!-- ═══ V2: Hook Analysis (前3秒钩子分析) ═══ -->
  <div class="card full" style="margin-bottom:20px">
    <h3>前3秒钩子分析</h3>
    <div class="grid" style="margin-bottom:0">
      <div>
        <div class="hook-score" style="color:{'#4CAF50' if hook_score >= 0.6 else '#FF9800' if hook_score >= 0.3 else '#f44336'}">{int(hook_score * 100)}<span style="font-size:16px;color:#888">/100</span></div>
        <div style="color:#888;font-size:12px;margin-top:4px">Hook Type: <strong style="color:#e94560">{hook_type}</strong></div>
        <ul class="hook-reasons" style="margin-top:8px">{hook_reason_items}</ul>
      </div>
      <div>
        <div style="color:#888;font-size:12px;margin-bottom:8px">All Archetype Scores</div>
        {hook_bars}
      </div>
    </div>
  </div>

  <div class="grid">
    <div class="card">
      <h3>Viral Factor Scores</h3>
      <table>{dim_rows}</table>
    </div>
    <div class="card">
      <h3>Script Structure</h3>
      <p style="margin-bottom:8px">{struct_rows}</p>
      <p style="margin-top:12px;color:#888;font-size:12px;">Keywords</p>
      <p>{kw_rows}</p>
      <p style="margin-top:8px;color:#aaa;font-size:12px;">
        Speech rate: {script.get("speech_rate_chars_per_sec", 0)} chars/s |
        Language: {script.get("language", "?")} |
        Full text length: {len(script.get("full_text", ""))} chars
      </p>
    </div>
  </div>

  <div class="grid">
    <div class="card">
      <h3>Editing Rhythm</h3>
      <table>
        <tr><td>Shots</td><td><strong>{editing.get("shot_count", 0)}</strong></td></tr>
        <tr><td>Avg shot duration</td><td>{editing.get("avg_shot_duration_sec", 0)}s</td></tr>
        <tr><td>Tempo variance</td><td>{editing.get("tempo_variance", 0)}</td></tr>
        <tr><td>Transitions</td><td>{trans_text}</td></tr>
        <tr><td>Text overlays</td><td>{len(editing.get("text_appearances", []))}</td></tr>
      </table>
    </div>
    <div class="card">
      <h3>Audio Features</h3>
      <table>
        <tr><td>BGM</td><td>{"Yes" if audio.get("has_bgm") else "No"} | {audio.get("bgm_genre","?")} | {audio.get("bgm_bpm",0)} BPM</td></tr>
        <tr><td>Key</td><td>{audio.get("bgm_key","?")}</td></tr>
        <tr><td>Voice</td><td>{audio.get("voice_gender","?")} | pitch {audio.get("voice_pitch_mean_hz",0)}Hz</td></tr>
        <tr><td>SFX events</td><td>{len(audio.get("sfx_events",[]))}</td></tr>
      </table>
    </div>
  </div>

  <!-- ═══ V2: Speech Rate Card ═══ -->
  <div class="card full" style="margin-bottom:20px">
    <h3>语速分析</h3>
    <div style="display:flex;gap:32px;flex-wrap:wrap">
      <div style="text-align:center">
        <div style="font-size:32px;font-weight:bold;color:#00BFA5">{speech_rate.get("chars_per_second", 0)}</div>
        <div style="color:#888;font-size:11px">字/秒</div>
      </div>
      <div style="text-align:center">
        <div style="font-size:32px;font-weight:bold;color:#e94560">{speech_rate.get("words_per_second", 0)}</div>
        <div style="color:#888;font-size:11px">词/秒</div>
      </div>
      <div style="text-align:center">
        <div style="font-size:24px;font-weight:bold;color:#FF9800">{speech_rate.get("speech_density", "?")}</div>
        <div style="color:#888;font-size:11px">语音密度</div>
      </div>
      <div style="text-align:center">
        <div style="font-size:24px;font-weight:bold">{speech_rate.get("pause_ratio", 0):.3f}</div>
        <div style="color:#888;font-size:11px">停顿比</div>
      </div>
      <div style="text-align:center">
        <div style="font-size:24px;font-weight:bold">{speech_rate.get("avg_segment_duration", 0)}s</div>
        <div style="color:#888;font-size:11px">均段时长</div>
      </div>
      <div style="text-align:center">
        <div style="font-size:24px;font-weight:bold">{speech_rate.get("total_speech_duration", 0)}s</div>
        <div style="color:#888;font-size:11px">总语音时长</div>
      </div>
    </div>
  </div>

  <!-- ═══ V2: Viral Formula Card + Replicable Elements ═══ -->
  <div class="grid" style="margin-bottom:20px">
    <div class="card">
      <h3>爆款公式</h3>
      <div style="text-align:center;margin-bottom:12px">
        <div class="formula-score">{f_score}<span style="font-size:14px;color:#888">/100</span></div>
        <div style="color:#888;font-size:11px">Viral Formula Score</div>
      </div>
      <div class="formula-item"><span class="flabel">Hook Formula</span><span class="fval">{f_hook[:80]}</span></div>
      <div class="formula-item"><span class="flabel">Emotion Drive</span><span class="fval">{f_emotion[:80]}</span></div>
      <div class="formula-item"><span class="flabel">Editing Style</span><span class="fval">{f_editing[:80]}</span></div>
      <div class="formula-item"><span class="flabel">Subtitle Style</span><span class="fval">{f_subtitle}</span></div>
      <div class="formula-item"><span class="flabel">BGM Strategy</span><span class="fval">{f_bgm}</span></div>
    </div>
    <div class="card">
      <h3>可复制元素</h3>
      <ul class="replicable-list">{replicable_items}</ul>
    </div>
  </div>

  <div class="card full">
    <h3>Scene Details ({len(report["scenes"])} total)</h3>
    {scene_rows}
  </div>

  <!-- ═══ V2: Emotion Curve Chart ═══ -->
  <div class="card full" style="margin-top:20px">
    <h3>情绪曲线</h3>
    <div style="color:#888;font-size:12px;margin-bottom:4px">
      Dominant: <strong style="color:#e94560">{emotion_summary.get("dominant_emotion", "?")}</strong> |
      Avg Intensity: {emotion_summary.get("avg_intensity", 0):.2f} |
      Peak: {emotion_summary.get("peak_emotion", "?")}@{emotion_summary.get("peak_sec", 0)}s |
      Diversity: {emotion_summary.get("emotion_diversity", 0)}
    </div>
    <div class="chart-wrap"><canvas id="emotionChart"></canvas></div>
  </div>

  <!-- ═══ V2: Platform Radar Chart ═══ -->
  <div class="card full" style="margin-top:20px">
    <h3>平台适配分析</h3>
    <div style="text-align:center;margin-bottom:8px">
      <span style="color:#888;font-size:13px">Best Platform: </span>
      <span class="platform-badge" style="background:#e9456033;color:#e94560">{plat_best_label}</span>
    </div>
    <div class="chart-wrap radar"><canvas id="platformRadar"></canvas></div>
  </div>

  <div class="card full" style="margin-top:20px">
    <h3>Full Transcript</h3>
    <p style="font-size:13px;color:#aaa;line-height:1.8">{
        script.get("full_text", "N/A")[:800] or "N/A"
    }</p>
  </div>
</div>

<script>
// ═══ Emotion Curve — Line Chart ═══
(function() {{
  var ctx = document.getElementById('emotionChart');
  if (!ctx) return;
  new Chart(ctx, {{
    type: 'line',
    data: {{
      labels: {ec_labels},
      datasets: [{{
        label: 'Emotion Intensity',
        data: {ec_values},
        borderColor: 'rgb(233, 69, 96)',
        borderWidth: 1.5,
        pointRadius: 2,
        pointBackgroundColor: {ec_colors},
        tension: 0.3,
        fill: false,
      }}]
    }},
    options: {{
      responsive: true,
      maintainAspectRatio: false,
      plugins: {{
        legend: {{ display: false }},
        tooltip: {{
          callbacks: {{
            label: function(ctx) {{ return 'Intensity: ' + ctx.raw.toFixed(2); }}
          }}
        }}
      }},
      scales: {{
        x: {{
          title: {{ display: true, text: 'Time (s)', color: '#888' }},
          ticks: {{ color: '#888', maxTicksLimit: 20 }},
          grid: {{ color: '#ffffff0a' }}
        }},
        y: {{
          title: {{ display: true, text: 'Intensity', color: '#888' }},
          min: 0, max: 1,
          ticks: {{ color: '#888', stepSize: 0.2 }},
          grid: {{ color: '#ffffff0a' }}
        }}
      }}
    }}
  }});
}})();

// ═══ Platform Radar — 3-Platform Comparison ═══
(function() {{
  var ctx = document.getElementById('platformRadar');
  if (!ctx) return;
  new Chart(ctx, {{
    type: 'radar',
    data: {{
      labels: {plat_labels_js},
      datasets: [
        {{
          label: '抖音',
          data: {plat_dy},
          backgroundColor: 'rgba(233, 69, 96, 0.15)',
          borderColor: 'rgb(233, 69, 96)',
          borderWidth: 2,
          pointBackgroundColor: 'rgb(233, 69, 96)',
        }},
        {{
          label: '小红书',
          data: {plat_xhs},
          backgroundColor: 'rgba(0, 191, 165, 0.15)',
          borderColor: 'rgb(0, 191, 165)',
          borderWidth: 2,
          pointBackgroundColor: 'rgb(0, 191, 165)',
        }},
        {{
          label: '快手',
          data: {plat_ks},
          backgroundColor: 'rgba(255, 152, 0, 0.15)',
          borderColor: 'rgb(255, 152, 0)',
          borderWidth: 2,
          pointBackgroundColor: 'rgb(255, 152, 0)',
        }}
      ]
    }},
    options: {{
      responsive: true,
      maintainAspectRatio: false,
      scales: {{
        r: {{
          beginAtZero: true,
          max: 100,
          ticks: {{ stepSize: 20, backdropColor: 'transparent', color: '#888', font: {{ size: 10 }} }},
          pointLabels: {{ color: '#ccc', font: {{ size: 12 }} }},
          grid: {{ color: '#ffffff15' }},
          angleLines: {{ color: '#ffffff15' }}
        }}
      }},
      plugins: {{
        legend: {{ position: 'bottom', labels: {{ color: '#ccc', font: {{ size: 12 }}, padding: 16 }} }}
      }}
    }}
  }});
}})();
</script>
</body>
</html>"""

    html_path = output_dir / f"{stem}_report.html"
    html_path.write_text(html, encoding="utf-8")
    return str(html_path)


def _build_scene_html(scenes: list[dict]) -> str:
    rows = ""
    for s in scenes[:20]:
        vis = s.get("visual", {})
        colors = vis.get("dominant_colors", [])
        color_swatches = " ".join(
            f'<span style="display:inline-block;width:12px;height:12px;background:{c};border-radius:2px;margin:0 1px" title="{c}"></span>'
            for c in colors[:3]
        )
        rows += f"""
        <div class="scene-card">
          <strong>#{s["scene_id"]}</strong>
          <span class="scene-meta"> | {s["start_sec"]}s-{s["end_sec"]}s | {s.get("shot_type","?")} | {vis.get("camera_motion","?")}</span>
          <span class="scene-meta"> | {vis.get("subject_position","?")}</span>
          <div style="margin-top:4px;">
            <span class="tag">{vis.get("composition","?")}</span>
            <span class="tag">{vis.get("color_temp","?")}</span>
            <span class="tag">b{vis.get("brightness",0):.2f}</span>
            <span class="tag">s{vis.get("saturation",0):.2f}</span>
            {color_swatches}
          </div>
        </div>"""
    if len(scenes) > 20:
        rows += f'<p style="color:#888;font-size:12px;margin-top:6px">... and {len(scenes) - 20} more scenes</p>'
    return rows


# ═══════════════════════════════════════════════════════════════
# Matplotlib Radar Chart PNG
# ═══════════════════════════════════════════════════════════════

def _save_radar_png(viral_result: dict, output_dir: Path, stem: str) -> str:
    """Generate and save a radar chart PNG via matplotlib.

    Returns:
        Absolute path to the PNG file, or empty string on failure.
    """
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import numpy as np

        dims = viral_result.get("dimensions", {})
        labels = list(dims.keys())
        values = list(dims.values())

        if not labels:
            return ""

        label_names = {
            "hook_strength": "Hook Strength",
            "visual_quality": "Visual Quality",
            "audio_appeal": "Audio Appeal",
            "pacing": "Pacing",
            "information_density": "Info Density",
        }
        display_labels = [label_names.get(l, l) for l in labels]

        num_vars = len(labels)
        angles = np.linspace(0, 2 * np.pi, num_vars, endpoint=False).tolist()
        values_plot = values + [values[0]]
        angles += angles[:1]

        fig, ax = plt.subplots(figsize=(6, 6), subplot_kw=dict(polar=True))
        fig.patch.set_facecolor("#1a1a2e")
        ax.set_facecolor("#1a1a2e")

        ax.fill(angles, values_plot, color="#e94560", alpha=0.25)
        ax.plot(angles, values_plot, color="#e94560", linewidth=2)
        ax.scatter(angles[:-1], values, color="#e94560", s=60, zorder=5)

        ax.set_xticks(angles[:-1])
        ax.set_xticklabels(display_labels, color="#ccc", fontsize=10)
        ax.set_ylim(0, 100)
        ax.set_yticks([20, 40, 60, 80, 100])
        ax.set_yticklabels(["20", "40", "60", "80", "100"], color="#888", fontsize=8)
        ax.grid(color="#ffffff1a")

        overall = viral_result.get("overall_score", 0)
        ax.set_title(f"Viral Potential Score: {overall}/100",
                     color="#e94560", fontsize=14, pad=20)

        png_path = output_dir / f"{stem}_radar.png"
        fig.savefig(str(png_path), dpi=150, bbox_inches="tight",
                    facecolor=fig.get_facecolor())
        plt.close(fig)

        logger.info(f"Radar PNG saved: {png_path}")
        return str(png_path)

    except ImportError:
        logger.debug("matplotlib not installed, skipping radar PNG")
        return ""
    except Exception as e:
        logger.warning(f"Radar PNG generation failed: {e}")
        return ""


# ═══════════════════════════════════════════════════════════════
# CLI Entry Point
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import argparse

    logger.remove()
    logger.add(
        sys.stderr, level="INFO",
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
        colorize=True,
    )

    parser = argparse.ArgumentParser(description="Generate analysis report from pre-computed JSON files")
    parser.add_argument("--video", "-v", required=True,
                        help="Original video file path")
    parser.add_argument("--scenes", "-s", required=True,
                        help="Scene JSON (from scene.py)")
    parser.add_argument("--visual", required=True,
                        help="Visual analysis JSON (from visual.py)")
    parser.add_argument("--audio", "-a", required=True,
                        help="Audio analysis JSON (from audio.py)")
    parser.add_argument("--script", "-c", required=True,
                        help="Script analysis JSON (from script.py)")
    parser.add_argument("--editing", "-e", required=True,
                        help="Editing analysis JSON (from editing.py)")
    parser.add_argument("--output-dir", "-o", default=None,
                        help="Report output directory")
    args = parser.parse_args()

    def _load(path):
        return json.loads(Path(path).read_text(encoding="utf-8"))

    report = generate_report(
        video_path=args.video,
        scenes=_load(args.scenes),
        visual_results=_load(args.visual),
        audio_result=_load(args.audio),
        script_result=_load(args.script),
        editing_result=_load(args.editing),
        output_dir=args.output_dir,
    )

    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
