"""
调色滤镜 — 基础色彩调整与预设滤镜。

功能：
- 亮度/对比度/饱和度调整
- 色温调整
- 预设滤镜风格（自然/暖色/冷色/电影/复古等）
"""

import numpy as np


# 预设滤镜参数
FILTER_PRESETS = {
    "natural": {
        "brightness": 1.0,
        "contrast": 1.0,
        "saturation": 1.0,
        "temperature": 0,    # -100到100, 正=暖, 负=冷
    },
    "warm_vivid": {
        "brightness": 1.05,
        "contrast": 1.1,
        "saturation": 1.2,
        "temperature": 20,
    },
    "cool_moody": {
        "brightness": 0.9,
        "contrast": 1.15,
        "saturation": 0.8,
        "temperature": -20,
    },
    "desaturated_film": {
        "brightness": 0.95,
        "contrast": 1.2,
        "saturation": 0.4,
        "temperature": 5,
    },
    "bright_clean": {
        "brightness": 1.1,
        "contrast": 1.0,
        "saturation": 1.05,
        "temperature": 0,
    },
    "vintage": {
        "brightness": 0.9,
        "contrast": 0.95,
        "saturation": 0.7,
        "temperature": 15,
    },
    "tech_blue": {
        "brightness": 1.0,
        "contrast": 1.1,
        "saturation": 1.1,
        "temperature": -25,
    },
}


def apply_filter(clip, filter_name: str):
    """对MoviePy clip应用调色滤镜。

    Args:
        clip: MoviePy VideoClip
        filter_name: 滤镜名称 (natural/warm_vivid/cool_moody/...)
    Returns:
        应用滤镜后的 clip
    """
    preset = FILTER_PRESETS.get(filter_name, FILTER_PRESETS["natural"])

    if preset == FILTER_PRESETS["natural"]:
        return clip  # 无需处理

    brightness = preset["brightness"]
    contrast = preset["contrast"]
    saturation = preset["saturation"]
    temperature = preset["temperature"]

    return clip.fl_image(
        lambda frame: _adjust_frame(
            frame, brightness, contrast, saturation, temperature
        )
    )


def _adjust_frame(
    frame: np.ndarray,
    brightness: float = 1.0,
    contrast: float = 1.0,
    saturation: float = 1.0,
    temperature: float = 0.0,
) -> np.ndarray:
    """对单帧图像进行色彩调整。

    Args:
        frame: HxWxC numpy array (uint8 0-255)
        brightness: 亮度系数
        contrast: 对比度系数
        saturation: 饱和度系数
        temperature: 色温偏移 (-100到100)
    Returns:
        调整后的帧
    """
    # 转换为float
    img = frame.astype(np.float32) / 255.0

    # 亮度
    img = img * brightness

    # 对比度: (img - 0.5) * contrast + 0.5
    img = (img - 0.5) * contrast + 0.5

    # 饱和度
    gray = np.mean(img, axis=2, keepdims=True)
    img = gray + (img - gray) * saturation

    # 色温: 调整R和B通道
    if temperature != 0:
        factor = temperature / 100.0
        # 暖色: 增加R, 减少B
        img[:, :, 0] = np.clip(img[:, :, 0] - factor * 0.1, 0, 1)  # B
        img[:, :, 2] = np.clip(img[:, :, 2] + factor * 0.1, 0, 1)  # R

    # Clip并转回uint8
    img = np.clip(img, 0, 1)
    return (img * 255).astype(np.uint8)
