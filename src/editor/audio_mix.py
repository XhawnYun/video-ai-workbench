"""
音频混音 — BGM循环、人声轨道、音效时间轴对齐 (MoviePy v1 API)。
"""

from pathlib import Path
from typing import Optional

import numpy as np
from loguru import logger


class AudioMixer:
    """多轨道音频混音器。"""

    def __init__(self, sample_rate: int = 44100):
        self.sample_rate = sample_rate

    def mix_for_shot(
        self,
        duration_sec: float,
        bgm_path: Optional[str] = None,
        bgm_volume: float = 0.3,
        sfx_path: Optional[str] = None,
        sfx_time: float = 0.0,
    ):
        """为单个镜头创建混合音轨。"""
        from moviepy.editor import AudioFileClip, CompositeAudioClip

        audio_clips = []

        # BGM轨道
        if bgm_path and Path(bgm_path).exists():
            try:
                bgm = AudioFileClip(bgm_path)

                # 循环以匹配镜头时长
                if bgm.duration < duration_sec:
                    from moviepy.editor import concatenate_audioclips
                    repeats = int(duration_sec / bgm.duration) + 1
                    bgm = concatenate_audioclips([bgm] * repeats)

                bgm = bgm.subclip(0, duration_sec)
                bgm = bgm.volumex(bgm_volume)

                fade = min(0.5, duration_sec / 4)
                if fade > 0:
                    bgm = bgm.audio_fadein(fade).audio_fadeout(fade)

                audio_clips.append(bgm)
            except Exception as e:
                logger.debug(f"BGM加载失败 [{bgm_path}]: {e}")

        # 音效轨道
        if sfx_path and Path(sfx_path).exists():
            try:
                sfx = AudioFileClip(sfx_path)

                if sfx_time > 0:
                    from moviepy.audio.AudioClip import AudioClip
                    silence = AudioClip(
                        lambda t: np.array([0.0, 0.0]),
                        duration=sfx_time,
                        fps=self.sample_rate,
                    )
                    from moviepy.editor import concatenate_audioclips
                    sfx = concatenate_audioclips([silence, sfx])

                audio_clips.append(sfx)
            except Exception as e:
                logger.debug(f"SFX加载失败 [{sfx_path}]: {e}")

        if not audio_clips:
            return None
        if len(audio_clips) == 1:
            return audio_clips[0]

        return CompositeAudioClip(audio_clips)

    def mix_full_video(
        self,
        shots: list[dict],
        bgm_path: Optional[str] = None,
        bgm_volume: float = 0.3,
    ):
        """为整个视频创建混合音轨。"""
        from moviepy.editor import AudioFileClip, CompositeAudioClip, concatenate_audioclips
        from moviepy.audio.AudioClip import AudioClip

        total_duration = sum(s.get("duration_sec", 2.0) for s in shots)
        audio_clips = []

        # 全局BGM
        if bgm_path and Path(bgm_path).exists():
            try:
                bgm = AudioFileClip(bgm_path)

                if bgm.duration < total_duration:
                    repeats = int(total_duration / bgm.duration) + 1
                    bgm = concatenate_audioclips([bgm] * repeats)

                bgm = bgm.subclip(0, total_duration)
                bgm = bgm.volumex(bgm_volume)
                bgm = bgm.audio_fadein(0.5).audio_fadeout(0.5)
                audio_clips.append(bgm)
            except Exception as e:
                logger.warning(f"全局BGM加载失败: {e}")

        # 各镜头的音效（按时间轴对齐）
        current_time = 0.0
        for shot in shots:
            duration = shot.get("duration_sec", 2.0)
            audio = shot.get("audio", {})
            sfx_path = audio.get("sfx", "")

            if sfx_path and Path(sfx_path).exists():
                try:
                    sfx = AudioFileClip(sfx_path)
                    silence = AudioClip(
                        lambda t: np.array([0.0, 0.0]),
                        duration=current_time,
                        fps=self.sample_rate,
                    )
                    sfx = concatenate_audioclips([silence, sfx])
                    audio_clips.append(sfx)
                except Exception:
                    pass

            current_time += duration

        if not audio_clips:
            return None
        if len(audio_clips) == 1:
            return audio_clips[0]

        return CompositeAudioClip(audio_clips)
