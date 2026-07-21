"""
PIL-based text renderer — creates ImageClip-compatible frames without ImageMagick.

Replaces MoviePy TextClip on Windows where ImageMagick is unavailable.
"""

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _get_font(font_name: str, font_size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a font, falling back to default if not found."""
    font_paths = {
        "Microsoft YaHei": "C:/Windows/Fonts/msyh.ttc",
        "SimHei": "C:/Windows/Fonts/simhei.ttf",
        "Arial": "C:/Windows/Fonts/arial.ttf",
    }
    path = font_paths.get(font_name)
    if path:
        try:
            return ImageFont.truetype(path, font_size)
        except (OSError, IOError):
            pass
    try:
        return ImageFont.load_default()
    except (OSError, IOError):
        return ImageFont.load_default()


def _wrap_text(text: str, font, max_width: int, draw) -> list[str]:
    """Wrap text to fit within max_width pixels."""
    lines = []
    for paragraph in text.split("\n"):
        if not paragraph:
            lines.append("")
            continue
        words = paragraph.split()
        current_line = ""
        for word in words:
            test_line = current_line + (" " if current_line else "") + word
            bbox = draw.textbbox((0, 0), test_line, font=font)
            if bbox[2] - bbox[0] <= max_width:
                current_line = test_line
            else:
                if current_line:
                    lines.append(current_line)
                current_line = word
        if current_line:
            lines.append(current_line)
    return lines


def render_text_image(
    text: str,
    size: tuple[int, int],
    font_name: str = "Microsoft YaHei",
    font_size: int = 48,
    color: str = "white",
    stroke_color: str = "black",
    stroke_width: int = 2,
    align: str = "center",
) -> np.ndarray:
    """Render text to a transparent RGBA numpy array.

    Args:
        text: Text to render (supports \\n for line breaks)
        size: (width, height) of the output image
        font_name: Font family name
        font_size: Font size in points
        color: Text color (name or hex)
        stroke_color: Outline/stroke color
        stroke_width: Stroke width in pixels
        align: Horizontal alignment ("left", "center", "right")

    Returns:
        RGBA numpy array (HxWx4, uint8) — transparent background
    """
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = _get_font(font_name, font_size)

    max_width = size[0] - 20
    lines = _wrap_text(text, font, max_width, draw)

    # Calculate total text height
    line_heights = []
    for line in lines:
        bbox = draw.textbbox((0, 0), line or " ", font=font)
        line_heights.append(bbox[3] - bbox[1])
    total_height = sum(line_heights) + (len(lines) - 1) * 4  # 4px line spacing

    # Vertical centering
    y_start = max(0, (size[1] - total_height) // 2)

    # Draw each line
    y = y_start
    for line, lh in zip(lines, line_heights):
        if line:
            bbox = draw.textbbox((0, 0), line, font=font)
            text_width = bbox[2] - bbox[0]

            if align == "center":
                x = (size[0] - text_width) // 2
            elif align == "right":
                x = size[0] - text_width - 10
            else:
                x = 10

            # Draw stroke (outline) by rendering offset copies
            if stroke_width > 0:
                for dx in range(-stroke_width, stroke_width + 1):
                    for dy in range(-stroke_width, stroke_width + 1):
                        if dx == 0 and dy == 0:
                            continue
                        draw.text((x + dx, y + dy), line, fill=stroke_color, font=font)

            # Draw main text
            draw.text((x, y), line, fill=color, font=font)

        y += lh + 4

    return np.array(img)
