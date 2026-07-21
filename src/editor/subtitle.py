"""
字幕渲染 — SRT字幕解析与视频叠加。

功能：
- 解析SRT格式字幕文件
- 从分镜表JSON生成SRT字幕
- 字幕样式（字体/大小/颜色/描边/位置）
- 逐帧字幕渲染
"""

from pathlib import Path
from typing import Optional


def shots_to_srt(shots: list[dict]) -> str:
    """将分镜表转换为SRT字幕格式。

    Args:
        shots: 分镜列表，每个包含 start_sec, duration_sec, subtitle_text
    Returns:
        SRT格式字符串
    """
    srt_lines = []
    index = 1
    current_time = 0.0

    for shot in shots:
        text = shot.get("subtitle_text", "") or shot.get("script_text", "")
        if not text:
            current_time += shot.get("duration_sec", 2.0)
            continue

        start = current_time
        end = current_time + shot.get("duration_sec", 2.0)
        current_time = end

        srt_lines.append(str(index))
        srt_lines.append(f"{_sec_to_srt_time(start)} --> {_sec_to_srt_time(end)}")
        srt_lines.append(text)
        srt_lines.append("")
        index += 1

    return "\n".join(srt_lines)


def parse_srt(srt_source: str | Path) -> list[dict]:
    """解析SRT字幕文件或字符串。

    Returns:
        [{"index": int, "start_sec": float, "end_sec": float, "text": str}, ...]
    """
    source = Path(srt_source)
    if source.exists():
        content = source.read_text(encoding="utf-8")
    else:
        content = str(srt_source)
    blocks = content.strip().split("\n\n")
    result = []

    for block in blocks:
        lines = block.strip().split("\n")
        if len(lines) < 3:
            continue

        try:
            index = int(lines[0])
            times = lines[1].split(" --> ")
            start = _srt_time_to_sec(times[0])
            end = _srt_time_to_sec(times[1])
            text = "\n".join(lines[2:])

            result.append({
                "index": index,
                "start_sec": start,
                "end_sec": end,
                "text": text,
            })
        except (ValueError, IndexError):
            continue

    return result


class SubtitleConfig:
    """字幕样式配置。"""

    def __init__(
        self,
        font: str = "Microsoft YaHei",
        font_size: int = 48,
        color: str = "white",
        stroke_color: str = "black",
        stroke_width: int = 2,
        position: tuple = ("center", "bottom"),
        margin_bottom: int = 120,
    ):
        self.font = font
        self.font_size = font_size
        self.color = color
        self.stroke_color = stroke_color
        self.stroke_width = stroke_width
        self.position = position
        self.margin_bottom = margin_bottom


def create_subtitle_clip(
    text: str,
    duration: float,
    resolution: tuple = (1080, 1920),
    config: Optional[SubtitleConfig] = None,
):
    """创建单条字幕Clip（PIL渲染，无需ImageMagick）。

    Args:
        text: 字幕文字
        duration: 持续时间（秒）
        resolution: 视频分辨率
        config: 字幕样式配置
    Returns:
        MoviePy ImageClip (RGBA overlay)
    """
    from moviepy.editor import ImageClip
    from .text_renderer import render_text_image

    cfg = config or SubtitleConfig()

    text_width = resolution[0] - 80
    line_count = max(1, len(text) // 15 + text.count("\n") + 1)
    text_height = int(cfg.font_size * 1.6 * line_count) + 40

    frame = render_text_image(
        text=text,
        size=(text_width, text_height),
        font_name=cfg.font,
        font_size=cfg.font_size,
        color=cfg.color,
        stroke_color=cfg.stroke_color,
        stroke_width=cfg.stroke_width,
        align="center",
    )

    y_pos = resolution[1] - cfg.margin_bottom - text_height // 2

    return ImageClip(frame, duration=duration).set_position(("center", y_pos))


def _sec_to_srt_time(seconds: float) -> str:
    """将秒数转换为SRT时间戳格式 HH:MM:SS,mmm。"""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _srt_time_to_sec(srt_time: str) -> float:
    """将SRT时间戳转换为秒数。"""
    parts = srt_time.replace(",", ":").split(":")
    h, m, s, ms = int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3])
    return h * 3600 + m * 60 + s + ms / 1000
