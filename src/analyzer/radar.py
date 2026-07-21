"""
爆款要素雷达图 — 多维度评分与可视化。

维度：
- hook_strength: 钩子力度
- visual_quality: 画面质量
- audio_appeal: 音频吸引力
- pacing: 剪辑节奏
- information_density: 信息密度
"""

import json
from pathlib import Path
from typing import Optional


class ViralScorer:
    """爆款要素评分器。"""

    def score(self, analysis_data: dict) -> dict:
        """基于完整拆解数据计算各维度得分。

        Args:
            analysis_data: 完整的拆解JSON数据
        Returns:
            {
                "overall_score": int,       # 0-100
                "dimensions": {
                    "hook_strength": int,
                    "visual_quality": int,
                    "audio_appeal": int,
                    "pacing": int,
                    "information_density": int,
                }
            }
        """
        dims = {}

        # 1. 钩子力度 (0-100)
        dims["hook_strength"] = self._score_hook(analysis_data)

        # 2. 画面质量 (0-100)
        dims["visual_quality"] = self._score_visual(analysis_data)

        # 3. 音频吸引力 (0-100)
        dims["audio_appeal"] = self._score_audio(analysis_data)

        # 4. 剪辑节奏 (0-100)
        dims["pacing"] = self._score_pacing(analysis_data)

        # 5. 信息密度 (0-100)
        dims["information_density"] = self._score_info_density(analysis_data)

        overall = sum(dims.values()) / len(dims)

        return {
            "overall_score": round(overall),
            "dimensions": dims,
        }

    def _score_hook(self, data: dict) -> int:
        """钩子力度：前5秒是否有强钩子。"""
        script = data.get("script", {})
        segments = script.get("segments", [])

        if not segments:
            return 40

        # 前5秒的segment类型
        early_segments = [s for s in segments if s.get("start_sec", 99) < 5.0]
        if not early_segments:
            return 30

        # 钩子类型占比
        hook_count = sum(1 for s in early_segments if s.get("type") == "hook")
        hook_ratio = hook_count / len(early_segments)

        # 开头文案长度（信息量）
        early_text = "".join(s.get("text", "") for s in early_segments)
        text_length = len(early_text)

        score = hook_ratio * 60 + min(text_length / 20 * 40, 40)
        return min(round(score), 100)

    def _score_visual(self, data: dict) -> int:
        """画面质量：运镜多样性、色彩、构图。"""
        scenes = data.get("scenes", [])
        if not scenes:
            return 50

        score = 50

        # 运镜多样性
        motions = set()
        for scene in scenes:
            vis = scene.get("visual", {})
            motion = vis.get("camera_motion", "static")
            motions.add(motion)

        motion_bonus = min(len(motions) * 10, 20)
        score += motion_bonus

        # 色彩饱和度（适中为佳）
        sats = []
        for scene in scenes:
            vis = scene.get("visual", {})
            sat = vis.get("saturation", 0.5)
            sats.append(sat)

        if sats:
            avg_sat = sum(sats) / len(sats)
            # 0.3-0.7为佳
            if 0.3 <= avg_sat <= 0.7:
                score += 15
            else:
                score += 5

        # 构图多样性
        comps = set()
        for scene in scenes:
            vis = scene.get("visual", {})
            comp = vis.get("composition", "center")
            comps.add(comp)

        score += min(len(comps) * 5, 15)

        return min(score, 100)

    def _score_audio(self, data: dict) -> int:
        """音频吸引力。"""
        audio = data.get("audio", {})
        score = 40

        if audio.get("has_bgm"):
            score += 15

        bpm = audio.get("bgm_bpm", 0)
        if 80 <= bpm <= 160:
            score += 10  # 适中BPM

        if audio.get("voice_gender") not in ("none", None):
            score += 15

        if audio.get("voice_speed_chars_per_sec", 0) > 3:
            score += 10  # 适中的语速

        sfx_count = len(audio.get("sfx_events", []))
        score += min(sfx_count * 2, 10)

        return min(score, 100)

    def _score_pacing(self, data: dict) -> int:
        """剪辑节奏。"""
        editing = data.get("editing", {})
        score = 40

        avg_dur = editing.get("avg_shot_duration_sec", 5.0)

        # 短视频最佳节奏：1.5-3秒/镜头
        if 1.0 <= avg_dur <= 3.0:
            score += 30
        elif 0.5 <= avg_dur <= 5.0:
            score += 15

        # 节奏变化（有一定变化比完全一致好）
        variance = editing.get("tempo_variance", 0)
        if 0.5 < variance < 5.0:
            score += 15
        elif variance > 0.1:
            score += 5

        # 转场多样性
        transitions = editing.get("transitions", [])
        if len(transitions) > 1:
            score += 15

        return min(score, 100)

    def _score_info_density(self, data: dict) -> int:
        """信息密度。"""
        script = data.get("script", {})
        duration = data.get("meta", {}).get("duration_sec", 60)
        score = 30

        # 文本总量
        full_text = script.get("full_text", "")
        chars_per_sec = len(full_text) / max(duration, 1)
        if 3 <= chars_per_sec <= 8:
            score += 30
        elif 1 <= chars_per_sec <= 12:
            score += 15

        # 结构完整性
        structure = script.get("structure", {})
        non_zero_types = sum(1 for v in structure.values() if v > 0)
        score += non_zero_types * 8

        # 关键词丰富度
        all_keywords = set()
        for seg in script.get("segments", []):
            all_keywords.update(seg.get("keywords", []))

        score += min(len(all_keywords) * 2, 10)

        return min(score, 100)

    def generate_html_radar(self, viral_data: dict, output_path: Optional[str] = None) -> str:
        """生成雷达图HTML。

        Returns:
            HTML字符串
        """
        dims = viral_data.get("dimensions", {})
        labels = list(dims.keys())
        values = list(dims.values())
        overall = viral_data.get("overall_score", 0)

        label_names = {
            "hook_strength": "钩子力度",
            "visual_quality": "画面质量",
            "audio_appeal": "音频吸引",
            "pacing": "剪辑节奏",
            "information_density": "信息密度",
        }

        labels_zh = json.dumps([label_names.get(l, l) for l in labels], ensure_ascii=False)
        values_json = json.dumps(values)

        html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<style>
  body {{ font-family: 'Microsoft YaHei', sans-serif; display:flex; justify-content:center; align-items:center; min-height:100vh; background:#0f0f23; margin:0; }}
  .card {{ background:#1a1a2e; border-radius:16px; padding:40px; width:600px; box-shadow:0 0 40px rgba(233,69,96,0.15); }}
  h2 {{ color:#fff; text-align:center; margin:0 0 4px; }}
  .score {{ color:#e94560; text-align:center; font-size:48px; font-weight:bold; margin:8px 0 24px; }}
  .chart-container {{ width:400px; height:400px; margin:0 auto; }}
</style>
</head>
<body>
<div class="card">
  <h2>爆款要素雷达图</h2>
  <div class="score">{overall}<span style="font-size:20px;color:#888">/100</span></div>
  <div class="chart-container">
    <canvas id="radar"></canvas>
  </div>
</div>
<script>
new Chart(document.getElementById('radar'), {{
  type: 'radar',
  data: {{
    labels: {labels_zh},
    datasets: [{{
      label: '评分',
      data: {values_json},
      backgroundColor: 'rgba(233,69,96,0.2)',
      borderColor: '#e94560',
      borderWidth: 2,
      pointBackgroundColor: '#e94560',
      pointRadius: 5,
    }}]
  }},
  options: {{
    responsive: true,
    scales: {{
      r: {{
        beginAtZero: true,
        max: 100,
        ticks: {{ color: '#888', backdropColor: 'transparent' }},
        grid: {{ color: 'rgba(255,255,255,0.1)' }},
        pointLabels: {{ color: '#ccc', font: {{ size: 14 }} }},
      }}
    }},
    plugins: {{ legend: {{ display: false }} }}
  }}
}});
</script>
</body>
</html>"""

        if output_path:
            Path(output_path).write_text(html, encoding="utf-8")
            logger.info(f"雷达图已保存: {output_path}")

        return html
