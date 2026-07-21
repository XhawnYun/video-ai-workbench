"""
剪映草稿生成器 — 将分镜表转换为剪映桌面版草稿Json。

⚠️ 实验性功能：
- 剪映草稿JSON格式无官方文档，基于社区逆向工程
- 版本更新可能不兼容
- 当前实现：生成基本的时间线结构，素材引用和文字层
- 使用方式：生成后放入剪映草稿目录，手动打开调整并导出
"""

import json
from pathlib import Path
from datetime import datetime
from typing import Optional

from loguru import logger


def generate_jianying_draft(
    storyboard: dict,
    output_dir: Optional[str | Path] = None,
) -> str:
    """生成剪映草稿文件。

    草稿目录结构：
        draft_folder/
        └── draft_content.json    # 核心时间线数据
        └── draft_meta_info.json  # 草稿元信息

    Args:
        storyboard: 分镜表
        output_dir: 输出目录
    Returns:
        草稿文件夹路径
    """
    output_dir = Path(output_dir or "outputs/videos")
    draft_name = f"jianying_{storyboard.get('title', 'draft')[:20]}"
    draft_dir = output_dir / draft_name
    draft_dir.mkdir(parents=True, exist_ok=True)

    shots = storyboard.get("storyboard", [])

    # 构建剪映草稿JSON
    draft_content = _build_draft_content(storyboard, shots)
    draft_meta = _build_draft_meta(storyboard)

    # 写入文件
    content_path = draft_dir / "draft_content.json"
    content_path.write_text(
        json.dumps(draft_content, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    meta_path = draft_dir / "draft_meta_info.json"
    meta_path.write_text(
        json.dumps(draft_meta, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    logger.info(f"剪映草稿已生成: {draft_dir}")
    logger.warning(
        "剪映草稿为实验性功能，"
        "请在剪映中手动验证和调整。"
        "如需自动导出，建议使用MoviePy方案。"
    )

    return str(draft_dir)


def _build_draft_content(storyboard: dict, shots: list[dict]) -> dict:
    """构建剪映 draft_content.json 结构。

    基于对剪映v3.x草稿格式的逆向分析，构建最小可用的时间线。
    包含：主轨道(main_track) + 文字轨道(text_track) + 音频轨道(audio_track)
    """
    # 素材库
    materials = {"videos": [], "audios": [], "texts": []}

    for shot in shots:
        asset_path = shot.get("asset_path", "")
        if asset_path:
            materials["videos"].append({
                "id": f"material_{shot['shot_id']}",
                "path": asset_path,
                "type": "video" if Path(asset_path).suffix.lower() != ".jpg" else "image",
                "duration": int(shot["duration_sec"] * 1_000_000),  # 微秒
            })

    # BGM
    audio = shots[0].get("audio", {}) if shots else {}
    bgm_path = audio.get("bgm", "")
    if bgm_path and Path(bgm_path).exists():
        materials["audios"].append({
            "id": "bgm_main",
            "path": bgm_path,
            "type": "music",
        })

    # 时间线主轨道
    total_duration_us = int(
        storyboard.get("duration_total_sec", sum(s["duration_sec"] for s in shots)) * 1_000_000
    )

    # 构建轨道
    main_track = _build_main_video_track(shots, materials)
    text_track = _build_text_track(shots)
    audio_track = _build_audio_track(shots, materials)

    tracks = [
        {"id": "main", "type": "video", "clips": main_track},
        {"id": "text", "type": "text", "clips": text_track},
        {"id": "audio", "type": "audio", "clips": audio_track},
    ]

    return {
        "version": "3.0.0",
        "platform": {"os": "windows"},
        "materials": materials,
        "tracks": tracks,
        "duration": total_duration_us,
    }


def _build_main_video_track(shots: list[dict], materials: dict) -> list[dict]:
    """构建主视频轨道。"""
    clips = []
    current_time_us = 0

    for shot in shots:
        dur_us = int(shot["duration_sec"] * 1_000_000)
        material_id = f"material_{shot['shot_id']}"

        clip = {
            "id": f"clip_{shot['shot_id']}",
            "material_id": material_id if material_id in [m["id"] for m in materials["videos"]] else "",
            "target_timerange": {
                "start": current_time_us,
                "duration": dur_us,
            },
            "source_timerange": {
                "start": 0,
                "duration": dur_us,
            },
        }

        # 转场
        trans = shot.get("transition", "cut")
        if trans == "dissolve":
            clip["transition"] = {
                "name": "cross_dissolve",
                "duration": 500_000,  # 0.5s
            }

        clips.append(clip)
        current_time_us += dur_us

    return clips


def _build_text_track(shots: list[dict]) -> list[dict]:
    """构建文字/字幕轨道。"""
    clips = []
    current_time_us = 0

    for shot in shots:
        dur_us = int(shot["duration_sec"] * 1_000_000)
        text = shot.get("subtitle_text", "") or shot.get("script_text", "")

        if text:
            clips.append({
                "id": f"text_{shot['shot_id']}",
                "content": text,
                "style": {
                    "font": "Microsoft YaHei",
                    "font_size": 48,
                    "color": "#FFFFFF",
                    "stroke_color": "#000000",
                    "stroke_width": 2,
                    "alignment": "center",
                    "position": {"x": 0.5, "y": 0.85},
                },
                "target_timerange": {
                    "start": current_time_us,
                    "duration": dur_us,
                },
            })

        current_time_us += dur_us

    return clips


def _build_audio_track(shots: list[dict], materials: dict) -> list[dict]:
    """构建音频轨道。"""
    clips = []
    current_time_us = 0

    for shot in shots:
        dur_us = int(shot["duration_sec"] * 1_000_000)
        audio = shot.get("audio", {})

        bgm_path = audio.get("bgm", "")
        sfx_path = audio.get("sfx", "")
        bgm_vol = audio.get("bgm_volume", 0.3)

        if bgm_path and Path(bgm_path).exists():
            clips.append({
                "id": f"audio_bgm_{shot['shot_id']}",
                "material_id": "bgm_main" if "bgm_main" in [m["id"] for m in materials["audios"]] else "",
                "volume": bgm_vol,
                "target_timerange": {
                    "start": current_time_us,
                    "duration": dur_us,
                },
            })

        if sfx_path and Path(sfx_path).exists():
            clips.append({
                "id": f"audio_sfx_{shot['shot_id']}",
                "path": sfx_path,
                "volume": 1.0,
                "target_timerange": {
                    "start": current_time_us,
                    "duration": min(dur_us, 2_000_000),
                },
            })

        current_time_us += dur_us

    return clips


def _build_draft_meta(storyboard: dict) -> dict:
    """构建剪映草稿元信息。"""
    return {
        "name": storyboard.get("title", "AI生成视频"),
        "create_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "platform": "windows",
        "version": "3.0.0",
    }
