"""复用图表组件。"""
import json

import streamlit as st
import streamlit.components.v1 as components


def radar_chart(
    datasets: list[dict],
    title: str = "五维度雷达图",
    height: int = 400,
    labels: list[str] | None = None,
):
    """渲染 Chart.js 雷达图。

    Args:
        datasets: [{"label": "视频A", "data": [85,70,90,60,75]}, ...]
        title: 标题
        height: 图表高度
        labels: 自定义轴标签，默认使用五维度指标
    """
    if labels is None:
        labels = ["传播力", "互动率", "完播率", "收藏率", "涨粉"]

    html = f"""<!DOCTYPE html>
<html>
<head>
    <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
</head>
<body>
    <canvas id="radar" style="max-height:{height}px"></canvas>
    <script>
        new Chart(document.getElementById('radar'), {{
            type: 'radar',
            data: {{
                labels: {json.dumps(labels, ensure_ascii=False)},
                datasets: {json.dumps(datasets, ensure_ascii=False)}
            }},
            options: {{
                responsive: true,
                maintainAspectRatio: false,
                scales: {{ r: {{ beginAtZero: true, max: 100, ticks: {{ stepSize: 20 }} }} }},
                plugins: {{ title: {{ display: true, text: '{title}', font: {{ size: 16 }} }} }}
            }}
        }});
    </script>
</body>
</html>"""
    components.html(html, height=height + 40, scrolling=False)


def metric_card(label: str, value, delta=None, prefix="", suffix=""):
    """渲染单个指标卡片。"""
    st.metric(
        label=label,
        value=f"{prefix}{value:,}{suffix}" if isinstance(value, (int, float)) else value,
        delta=delta,
    )


def metric_row(metrics: list[dict], columns: int = 4):
    """渲染一行指标卡片。

    Args:
        metrics: [{"label": "播放量", "value": 10000, "delta": "+5%"}, ...]
        columns: 列数
    """
    cols = st.columns(columns)
    for i, m in enumerate(metrics):
        with cols[i % columns]:
            metric_card(
                label=m.get("label", ""),
                value=m.get("value", 0),
                delta=m.get("delta"),
                prefix=m.get("prefix", ""),
                suffix=m.get("suffix", ""),
            )


def status_tag(status: str) -> str:
    """根据状态返回对应的颜色标签。"""
    colors = {
        "published": "green",
        "draft": "gray",
        "pending": "orange",
        "failed": "red",
        "active": "green",
        "paused": "orange",
        "stopped": "gray",
        "approved": "green",
        "reviewing": "blue",
    }
    color = colors.get(status, "gray")
    return f":{color}[{status}]"
