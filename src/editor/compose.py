"""
MoviePy compositing engine — turn storyboard JSON into final rendered video.

Pipeline per shot:
  1. Load / create video clip (asset or color placeholder)
  2. Fit to target duration (speed-ramp or trim)
  3. Resize to target resolution
  4. Apply color filter
  5. Overlay subtitle text
  6. Mix audio (continuous BGM + per-shot SFX)
  7. Concatenate with transitions

Supports --preview mode (480p low-res) for quick iteration.
"""

import gc
import os
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from loguru import logger


class VideoComposer:
    """MoviePy-based video compositor.

    Reads a shot list (from storyboard JSON) and renders a final MP4.
    Missing assets are replaced with solid-color placeholders.

    Usage:
        composer = VideoComposer(resolution=(1080, 1920))
        composer.compose(shots, output_path="output.mp4", preview=True)
    """

    def __init__(
        self,
        resolution: tuple[int, int] = (1080, 1920),
        fps: int = 30,
        video_codec: str = "libx264",
        audio_codec: str = "aac",
        bitrate: str = "5000k",
        transition_duration: float = 0.3,
    ):
        self.resolution = resolution
        self.fps = fps
        self.video_codec = video_codec
        self.audio_codec = audio_codec
        self.bitrate = bitrate
        self.transition_duration = transition_duration

        # Phase 2.3.4: resource registry for clean shutdown (WinError 6 fix)
        self._resource_registry: list = []
        self._closed_resources: set = set()

        # Ensure FFmpeg path is set for MoviePy's imageio backend
        from src.config import get_config

        cfg = get_config()
        ffmpeg_exe = cfg.ffmpeg.get("executable", "ffmpeg")
        if ffmpeg_exe and Path(ffmpeg_exe).exists():
            os.environ["IMAGEIO_FFMPEG_EXE"] = ffmpeg_exe
            logger.info(f"FFmpeg 路径: {ffmpeg_exe}")

    def _register(self, clip) -> object:
        """Register a MoviePy clip for cleanup. Returns the clip unchanged."""
        if clip is not None:
            self._resource_registry.append(clip)
        return clip

    def _safe_close(self, clip) -> None:
        """Idempotent close — only closes each clip once."""
        if clip is None:
            return
        cid = id(clip)
        if cid in self._closed_resources:
            return
        self._closed_resources.add(cid)
        try:
            # Detach audio first to avoid zombie audio reader processes
            if hasattr(clip, 'audio') and clip.audio is not None:
                try:
                    audio = clip.audio
                    if hasattr(audio, 'close'):
                        audio.close()
                    elif hasattr(audio, 'reader') and hasattr(audio.reader, 'close_proc'):
                        audio.reader.close_proc()
                except Exception:
                    pass
            if hasattr(clip, 'close'):
                clip.close()
        except (OSError, ProcessLookupError, ValueError):
            pass  # already closed
        except Exception:
            pass

    def _safe_close_all(self) -> None:
        """Close all registered resources in reverse order (children first)."""
        for clip in reversed(self._resource_registry):
            self._safe_close(clip)
        self._resource_registry.clear()
        self._closed_resources.clear()

    @staticmethod
    def ensure_even_size(w: int, h: int) -> tuple:
        """Phase 1.8.2: ensure width and height are even."""
        return (w if w % 2 == 0 else w - 1, h if h % 2 == 0 else h - 1)

    # ── Main entry ──────────────────────────────────────────────

    def compose(
        self,
        shots: list[dict],
        output_path: str | Path,
        global_bgm: Optional[str] = None,
        global_bgm_volume: float = 0.3,
        preview: bool = False,
        audio_policy: str = "mute_assets",
        subtitle_mode: str = "generated",
        subtitle_policy: str = "auto",
        fit_mode: str = "auto",
        transition_strength: str = "normal",
        motion_strength: str = "",
        quality_profile: str = "quick_preview",
        voiceover_file: Optional[str] = None,
        expected_duration: float = 0.0,
        progress_callback: Optional[Callable[[int], None]] = None,
        allow_placeholders: bool = False,
    ) -> str:
        """Render a shot list into a video file.

        Phase 2.3.3: two-phase rendering —
          Phase A: pre-render each shot to temp MP4 at target resolution
          Phase B: concatenate pre-rendered clips with transitions + audio

        Args:
            shots: Shot dicts (from storyboard["storyboard"]).
            output_path: Where to write the MP4.
            allow_placeholders: If False, any asset load failure raises immediately.
        """
        if not shots:
            raise ValueError("分镜表为空，无法合成")

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Phase 2.3: quality profile presets
        QUALITY_PRESETS = {
            "quick_preview": ((480, 854), "1500k"),
            "review": ((720, 1280), "3000k"),
            "final": ((1080, 1920), "5000k"),
        }
        if preview:
            effective_resolution, effective_bitrate = (480, 854), "1500k"
            if quality_profile == "quick_preview":
                logger.info("QUICK PREVIEW — NOT FOR QUALITY REVIEW")
        elif quality_profile in QUALITY_PRESETS:
            effective_resolution, effective_bitrate = QUALITY_PRESETS[quality_profile]
        else:
            effective_resolution, effective_bitrate = self.resolution, self.bitrate

        # Phase 1.4: store policies for use in _build_shot_clip
        self._audio_policy = audio_policy
        self._subtitle_mode = subtitle_mode
        self._subtitle_policy = subtitle_policy
        self._fit_mode = fit_mode
        self._transition_strength = transition_strength
        self._motion_strength = motion_strength or "subtle"
        self._allow_placeholders = allow_placeholders

        tw, th = self.ensure_even_size(effective_resolution[0], effective_resolution[1])
        logger.info(
            f"开始视频合成: {len(shots)} 个镜头, "
            f"分辨率 {tw}x{th} ({quality_profile})"
            + (" [预览模式]" if preview else "")
        )

        # ── Phase A: Pre-render each shot to temp MP4 ──────────
        job_id = uuid.uuid4().hex[:8]
        temp_dir = Path(os.environ.get("TEMP", os.environ.get("TMP", "D:/temp")))
        temp_dir = temp_dir / "video_ai_workbench" / job_id
        temp_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"Temp dir: {temp_dir}")

        pre_rendered: list[str] = []
        all_temp_clips: list = []

        try:
            for i, shot in enumerate(shots):
                cid = shot.get("clip_id", "")
                cstart = shot.get("asset_start_sec", 0) or shot.get("clip_start_sec", 0)
                cend = shot.get("asset_end_sec", 0) or shot.get("clip_end_sec", 0)
                shot_id = shot.get("shot_id", i + 1)
                logger.info(
                    f"  [{i + 1}/{len(shots)}] shot #{shot_id} "
                    f"({shot.get('shot_type', '?')}, "
                    f"{shot.get('duration_sec', shot.get('duration', 0))}s) "
                    f"pre-render start"
                )
                if cid:
                    logger.info(f"    clip: {cid} {cstart:.1f}-{cend:.1f}s")
                primary = shot.get("asset_path", "") or "(none)"
                fallback = shot.get("asset_fallback", "") or ""
                logger.info(f"    primary={Path(primary).name if primary and primary != '(none)' else primary}")
                if fallback:
                    fb_display = fallback if isinstance(fallback, str) else f"list[{len(fallback)}]"
                    logger.info(f"    fallback={Path(fb_display).name if isinstance(fallback, str) and fallback else fb_display}")

                # Phase 2.3.4: duration defense — validate before pre-render
                shot_dur = shot.get("duration_sec", shot.get("duration", 3.0))
                if cstart < cend:
                    avail = cend - cstart
                    if avail < shot_dur - 0.2:
                        msg = (
                            f"RUNTIME_DURATION_TOO_SHORT: shot#{shot_id} "
                            f"available={avail:.1f}s required={shot_dur:.1f}s "
                            f"clip={cid} range={cstart:.1f}-{cend:.1f}s"
                        )
                        logger.error(msg)
                        if not allow_placeholders:
                            raise RuntimeError(
                                f"{msg} — cannot stretch {avail:.1f}s to {shot_dur:.1f}s "
                                f"without allow_placeholders"
                            )

                clip = None
                temp_path = temp_dir / f"shot_{i:03d}.mp4"
                try:
                    clip = self._build_shot_clip(shot, (tw, th))
                    # Write pre-rendered clip to temp file
                    clip.write_videofile(
                        str(temp_path),
                        fps=self.fps,
                        codec=self.video_codec,
                        bitrate=effective_bitrate,
                        preset="ultrafast",
                        threads=2,
                        ffmpeg_params=["-pix_fmt", "yuv420p"],
                        logger=None,
                    )
                    pre_rendered.append(str(temp_path))
                    logger.info(
                        f"    shot #{shot_id} pre-render complete → "
                        f"{temp_path.stat().st_size / 1024:.0f} KB"
                    )
                except Exception as exc:
                    logger.error(
                        f"RUNTIME_ASSET_LOAD_FAILED:\n"
                        f"  shot={shot_id}\n"
                        f"  asset={primary}\n"
                        f"  clip_id={cid}\n"
                        f"  range={cstart}-{cend}\n"
                        f"  reason={exc}"
                    )
                    if not allow_placeholders:
                        raise RuntimeError(
                            f"Shot #{shot_id} asset load failed and allow_placeholders=False. "
                            f"Error: {exc}"
                        ) from exc
                    # With allow_placeholders, create a placeholder MP4
                    self._write_placeholder_mp4(str(temp_path), (tw, th),
                                                shot.get("duration_sec", shot.get("duration", 3.0)))
                    pre_rendered.append(str(temp_path))
                finally:
                    if clip is not None:
                        try:
                            clip.close()
                        except Exception:
                            pass
                    del clip
                    gc.collect()
                    logger.info(f"    shot #{shot_id} resources closed, memory cleanup complete")

                if progress_callback:
                    progress_callback(int((i + 1) / len(shots) * 70))

            # ── Phase B: Concatenate pre-rendered clips ─────────
            logger.info("Phase B: loading pre-rendered clips...")
            from moviepy.editor import VideoFileClip

            clips = []
            for p in pre_rendered:
                try:
                    c = self._register(VideoFileClip(p))
                    clips.append(c)
                    all_temp_clips.append(c)
                except Exception as exc:
                    logger.error(f"Failed to load pre-rendered clip {p}: {exc}")
                    raise

            logger.info(f"Concatenating {len(clips)} pre-rendered clips with transitions...")
            from .transition import apply_transitions
            final_clip = self._register(apply_transitions(clips, shots, strength=self._transition_strength))
            all_temp_clips.append(final_clip)

            # Canvas fit (should already be at target from pre-render, but verify)
            fw, fh = tw, th
            old_sz = final_clip.size
            logger.info(f"  Source size: {old_sz[0]}x{old_sz[1]}")
            logger.info(f"  Target canvas: {fw}x{fh}")
            if old_sz != (fw, fh):
                from moviepy.editor import CompositeVideoClip as CVCF
                final_clip = self._fit_to_canvas(final_clip, old_sz[0], old_sz[1], fw, fh)
                logger.info(f"  Final clip size after fit: {final_clip.size[0]}x{final_clip.size[1]}")
            else:
                logger.info(f"  Final clip size: {final_clip.size[0]}x{final_clip.size[1]} (matches target)")

            # ── Audio mix ─────────────────────────────────
            final_clip = self._mix_per_shot_audio(final_clip, shots)
            if global_bgm and Path(global_bgm).exists():
                logger.info(f"混合全局 BGM: {Path(global_bgm).name}")
                final_clip = self._mix_global_audio(final_clip, global_bgm, global_bgm_volume)

            # Voiceover
            if voiceover_file and Path(voiceover_file).exists():
                logger.info(f"混合旁白音轨: {Path(voiceover_file).name}")
                try:
                    from moviepy.editor import AudioFileClip, CompositeAudioClip as CAC
                    vo = AudioFileClip(str(voiceover_file))
                    vo_dur = vo.duration or 0
                    logger.info(f"  Voiceover duration: {vo_dur:.1f}s")
                    if final_clip.audio is not None:
                        try:
                            final_clip = final_clip.set_audio(None)
                        except Exception:
                            pass
                    if global_bgm and Path(global_bgm).exists():
                        bgm = AudioFileClip(str(global_bgm)).volumex(global_bgm_volume * 0.6)
                        from moviepy.editor import afx
                        if bgm.duration < vo_dur:
                            try:
                                bgm = bgm.fx(afx.audio_loop, duration=vo_dur)
                            except Exception:
                                pass
                        mixed_audio = CAC([vo, bgm.set_duration(vo_dur)])
                        final_clip = final_clip.set_audio(mixed_audio)
                    else:
                        final_clip = final_clip.set_audio(vo)
                    if vo_dur > 0:
                        expected_duration = vo_dur
                        logger.info(f"  Video aligned to voiceover: {vo_dur:.1f}s")
                except Exception as e:
                    logger.warning(f"Voiceover load failed: {e}")

            if progress_callback:
                progress_callback(85)

            # ── Duration alignment ──────────────────────────
            final_duration = expected_duration if expected_duration > 0 else (final_clip.duration or 1.0)
            final_clip = final_clip.set_duration(final_duration)
            if final_clip.audio is not None:
                try:
                    final_clip = final_clip.set_audio(
                        final_clip.audio.subclip(0, final_duration)
                    )
                    logger.info(f"  Audio trimmed to video duration: {final_duration:.1f}s")
                except Exception as e:
                    logger.warning(f"  Audio trim failed: {e}")

            # ── Export ───────────────────────────────────────
            # Phase 2.4.3C.2: write to .partial first, rename atomically on success.
            # Prevents damaged files (e.g. missing moov atom) from persisting
            # as seemingly-valid outputs.
            partial_path = output_path.parent / (output_path.stem + ".partial.mp4")
            ffmpeg_params = ["-pix_fmt", "yuv420p", "-movflags", "+faststart",
                             "-profile:v", "main", "-level", "4.0", "-shortest"]
            logger.info(
                f"渲染导出: {output_path} (via {partial_path.name}) "
                f"(codec={self.video_codec}, bitrate={effective_bitrate}, yuv420p, duration={final_duration:.1f}s)"
            )
            try:
                final_clip.write_videofile(
                    str(partial_path),
                    fps=self.fps,
                    codec=self.video_codec,
                    audio_codec=self.audio_codec,
                    bitrate=effective_bitrate,
                    preset="medium",
                    threads=4,
                    ffmpeg_params=ffmpeg_params,
                    logger=None,
                )
            except Exception:
                # Write failed — remove partial, do NOT leave damaged file
                try:
                    final_clip.close()
                except Exception:
                    pass
                if partial_path.exists():
                    try:
                        partial_path.unlink()
                        logger.warning(f"Removed failed partial: {partial_path}")
                    except Exception:
                        pass
                raise
            finally:
                try:
                    final_clip.close()
                except Exception:
                    pass

            # Post-export validation on partial
            self._validate_export(partial_path, (tw, th), final_duration)

            # Validation passed — atomic rename to final
            if output_path.exists():
                output_path.unlink()
            shutil.move(str(partial_path), str(output_path))
            logger.info(f"Atomic rename: {partial_path.name} → {output_path.name}")

            if progress_callback:
                progress_callback(100)

            file_size_mb = (
                output_path.stat().st_size / (1024 * 1024)
                if output_path.exists()
                else 0
            )
            logger.info(
                f"视频合成完成: {output_path} "
                f"({final_duration:.1f}s, {file_size_mb:.1f} MB)"
            )
            return str(output_path)

        finally:
            # ── Cleanup (Phase 2.3.4: resource registry for WinError 6 fix) ──
            self._safe_close_all()
            del all_temp_clips
            gc.collect()
            # Remove temp directory
            try:
                shutil.rmtree(str(temp_dir), ignore_errors=True)
                logger.info(f"Temp dir cleaned: {temp_dir}")
            except Exception:
                pass

    # ── Shot builder ────────────────────────────────────────────

    def _build_shot_clip(self, shot: dict, target_resolution: tuple[int, int]):
        """Build a single shot clip: asset + filter + subtitle.

        Args:
            shot: Shot dict with asset_path, duration_sec, filter, etc.
            target_resolution: (width, height) — may differ in preview mode.
        """
        from moviepy.editor import (
            VideoFileClip, ImageClip, ColorClip, CompositeVideoClip,
        )
        from .filter import apply_filter

        duration = shot.get("duration_sec", shot.get("duration", 3.0))
        asset_path = shot.get("asset_path", "")
        fallback = shot.get("asset_fallback", "")
        asset_start = shot.get("asset_start_sec", 0.0)
        asset_end = shot.get("asset_end_sec", 0.0)
        asset_muted_flag = shot.get("asset_muted", True)

        # -- Load asset --
        clip = self._load_asset(asset_path, fallback, duration, target_resolution)

        # Phase 1.2: subclip if start/end specified
        if asset_start > 0 and asset_end > asset_start and clip.duration:
            try:
                clip = clip.subclip(asset_start, min(asset_end, clip.duration))
            except Exception:
                pass

        # Phase 1.4: audio policy driven mute
        if self._audio_policy in ("mute_assets", "voiceover"):
            if asset_muted_flag:
                try:
                    clip = clip.without_audio()
                except AttributeError:
                    try:
                        clip = clip.set_audio(None)
                    except Exception:
                        pass
        # keep_assets / duck_assets: keep original audio

        # -- Fit duration --
        clip = self._fit_duration(clip, duration)

        # Phase 2.1.3: fit with shot_type awareness
        sw, sh = clip.size
        tw, th = target_resolution
        stype = shot.get("shot_type", "")
        logger.info(
            f"  source_size={sw}x{sh} target_size={tw}x{th} fit_mode={self._fit_mode} "
            f"shot_type={stype} motion_strength={self._motion_strength}"
        )
        clip = self._fit_to_canvas(clip, sw, sh, tw, th, shot_type=stype)

        # -- Filter --
        filter_name = shot.get("filter", shot.get("filter_preset", "natural"))
        if filter_name and filter_name != "natural":
            clip = apply_filter(clip, filter_name)
            logger.debug(f"    滤镜: {filter_name}")

        # -- Subtitle overlay (REMOVED — was rendering subtitle_text causing ghosting) --

        # Phase 1.3: motion effect
        motion = shot.get("motion_effect", "none")
        if motion and motion != "none":
            try:
                clip = self._apply_motion(clip, motion, duration)
            except Exception:
                pass  # fallback to original

        # Phase 2.1.2: Subtitle — respect subtitle_mode, render display_subtitle ONLY
        if self._subtitle_mode == "none":
            sub_text = ""
        else:
            sub_text = shot.get("display_subtitle", "")
            if not sub_text and self._subtitle_mode == "generated":
                sub_text = shot.get("subtitle_text", shot.get("subtitle", ""))
            if not sub_text and self._subtitle_mode == "source":
                sub_text = shot.get("source_text", "")
        if sub_text:
            sub_text = self._clean_subtitle(sub_text)
            sub_text = self._normalize_subtitle(sub_text)
            # Phase 1.9.3: policy-driven overlay
            policy = self._subtitle_policy
            if policy in ("cover_source", "cover_source_compact", "cover_source_full", "cover_source_aggressive"):
                try:
                    from moviepy.editor import ColorClip
                    w, h = target_resolution
                    if policy == "cover_source_compact":
                        cover_h = int(h * 0.15)
                        cover_opacity = 0.45
                    elif policy == "cover_source_aggressive":
                        cover_h = int(h * 0.38)
                        cover_opacity = 0.65
                    elif policy == "cover_source_full":
                        cover_h = int(h * 0.24)
                        cover_opacity = 0.55
                    else:
                        cover_h = int(h * 0.25)
                        cover_opacity = 0.55
                    cover = ColorClip((w, cover_h), color=(0, 0, 0)).set_duration(duration).set_opacity(cover_opacity)
                    cover = cover.set_position(("center", h - cover_h))
                    clip = CompositeVideoClip([clip, cover])
                except Exception:
                    pass
            try:
                sub_clip = self._make_subtitle_clip(sub_text, duration, target_resolution, policy)
                clip = CompositeVideoClip([clip, sub_clip.set_duration(duration)])
            except Exception:
                pass  # subtitle failure must not crash compose

            # Phase 2.1.2: per-shot subtitle stats
            ss = getattr(self, '_subtitle_stats', {})
            if ss:
                sw, sh = target_resolution
                logger.info(
                    f"  Subtitle: {ss.get('lines',0)} lines, font={ss.get('font_size',0)}px, "
                    f"safe_width={ss.get('safe_width',0)}px, bar={ss.get('bar_w',0)}x{ss.get('bar_h',0)}"
                )

        # Phase 1.8.2: normalize to target canvas after all effects
        from moviepy.editor import CompositeVideoClip as CVC2
        clip = clip.set_duration(duration)
        actual_w, actual_h = clip.size
        target_w, target_h = self.ensure_even_size(target_resolution[0], target_resolution[1])
        if (actual_w, actual_h) != (target_w, target_h):
            clip = self._fit_to_canvas(clip, actual_w, actual_h, target_w, target_h,
                                       shot_type=shot.get("shot_type", ""))
        return clip

    def _fit_to_canvas(self, clip, sw, sh, tw, th, shot_type: str = ""):
        """Phase 2.1.3: fit clip to target canvas without stretching.

        close_up + aspect mismatch → contain_blur to avoid face cropping.
        """
        from moviepy.editor import CompositeVideoClip as CVC, ImageClip as ICl
        mode = self._fit_mode
        # Determine aspect ratio
        is_landscape = sw > sh * 1.2 if sw > 0 and sh > 0 else False
        is_portrait = sh > sw * 1.2 if sw > 0 and sh > 0 else False
        target_aspect = tw / max(th, 1)
        source_aspect = sw / max(sh, 1)
        aspect_mismatch = abs(source_aspect - target_aspect) > 0.3
        effective_mode = mode
        if mode == "auto":
            if is_portrait:
                effective_mode = "cover_crop_safe"
            elif is_landscape:
                effective_mode = "contain_blur"
            else:
                effective_mode = "cover_crop_safe"
        # Phase 2.1.3: close_up with aspect mismatch → contain_blur
        if "cover_crop" in effective_mode and shot_type == "close_up" and aspect_mismatch:
            effective_mode = "contain_blur"
            logger.debug(f"  close_up + aspect mismatch ({source_aspect:.2f} vs {target_aspect:.2f}) → contain_blur")
        if effective_mode == "contain_black":
            scale = min(tw / max(sw, 1), th / max(sh, 1))
            nw, nh = int(sw * scale), int(sh * scale)
            nw -= nw % 2; nh -= nh % 2
            bg_arr = np.full((th, tw, 3), (0, 0, 0), dtype=np.uint8)
            bg = ICl(bg_arr, duration=clip.duration or 1)
            fg = clip.resize(newsize=(nw, nh)).set_position("center")
            return CVC([bg, fg])
        elif effective_mode == "contain_blur":
            try:
                from PIL import Image, ImageFilter
                bg = clip.resize(newsize=(tw, th))
                bg = bg.fl_image(lambda f: Image.fromarray(f).filter(ImageFilter.GaussianBlur(20)).__array__())
            except Exception:
                bg_arr = np.full((th, tw, 3), (10, 10, 20), dtype=np.uint8)
                bg = ICl(bg_arr, duration=clip.duration or 1)
            scale = min(tw / max(sw, 1), th / max(sh, 1))
            nw, nh = int(sw * scale), int(sh * scale)
            nw -= nw % 2; nh -= nh % 2
            fg = clip.resize(newsize=(nw, nh)).set_position("center")
            return CVC([bg, fg])
        else:  # cover_crop or cover_crop_safe
            # Scale to cover target canvas completely
            base_scale = max(tw / max(sw, 1), th / max(sh, 1))
            if effective_mode == "cover_crop_safe":
                # Apply 2% extra scale for safety margin
                scale = base_scale * 1.02
            else:
                scale = base_scale
            # Ensure scaled dimensions >= target
            nw = int(sw * scale)
            nh = int(sh * scale)
            if nw < tw:
                nw = tw
                scale = tw / max(sw, 1)
                nh = int(sh * scale)
            if nh < th:
                nh = th
                scale = th / max(sh, 1)
                nw = int(sw * scale)
            nw -= nw % 2; nh -= nh % 2
            clip = clip.resize(newsize=(nw, nh))
            x = max(0, (nw - tw) // 2)
            y = max(0, (nh - th) // 2)
            return clip.crop(x1=x, y1=y, x2=x+tw, y2=y+th)

    
    def _load_asset(
        self, asset_path: str, fallback, duration: float,
        resolution: tuple[int, int],
    ):
        """Load asset clip. Phase 2.3.3: raises on failure when allow_placeholders=False.

        Args:
            asset_path: Primary asset path.
            fallback: str, list[str], or empty — fallback asset paths.
            duration: Clip duration in seconds.
            resolution: (width, height).

        Returns:
            VideoFileClip or ImageClip.

        Raises:
            RuntimeError: When both primary and fallback fail and allow_placeholders=False.
        """
        from moviepy.editor import VideoFileClip, ImageClip

        # ── Normalize fallback to list ──
        fallback_list: list[str] = []
        if isinstance(fallback, list):
            fallback_list = [str(f) for f in fallback if f]
        elif isinstance(fallback, str) and fallback.strip():
            fallback_list = [fallback]

        # ── Build ordered list of paths to try ──
        paths_to_try: list[str] = []
        if asset_path and str(asset_path).strip():
            paths_to_try.append(str(asset_path))
        paths_to_try.extend(fallback_list)

        errors: list[str] = []

        for p in paths_to_try:
            if not p or not Path(p).exists():
                if p:
                    errors.append(f"not found: {Path(p).name}")
                continue
            ext = Path(p).suffix.lower()
            try:
                if ext in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
                    clip = VideoFileClip(p)
                    if clip is not None and clip.size[0] > 0:
                        return clip
                    errors.append(f"VideoFileClip returned empty: {Path(p).name}")
                elif ext in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
                    return ImageClip(p).set_duration(duration)
            except Exception as e:
                errors.append(f"load failed {Path(p).name}: {e}")
                continue

        # ── All paths failed ──
        error_detail = "; ".join(errors) if errors else "no paths provided"
        if not self._allow_placeholders:
            raise RuntimeError(
                f"RUNTIME_ASSET_LOAD_FAILED: "
                f"primary={Path(asset_path).name if asset_path else '(none)'}, "
                f"fallback_count={len(fallback_list)}, "
                f"reason={error_detail}"
            )

        # Placeholder — only when explicitly allowed
        logger.warning(f"素材加载全部失败 ({error_detail})，使用占位画面 (allow_placeholders=True)")
        return self._make_placeholder_clip(resolution, duration)

    def _make_placeholder_clip(self, resolution: tuple[int, int], duration: float):
        """Phase 2.3.3: low-memory placeholder using uint8 (NOT int64)."""
        from moviepy.editor import ImageClip
        w, h = resolution
        colors = [
            (30, 30, 50), (40, 40, 60), (50, 30, 40),
            (30, 50, 40), (50, 40, 30),
        ]
        idx = hash(str(duration)) % len(colors)
        color = colors[idx]
        # Use uint8 to avoid 21 MiB allocation for 720x1280
        arr = np.full((h, w, 3), color, dtype=np.uint8)
        return ImageClip(arr, duration=duration)

    def _write_placeholder_mp4(self, output_path: str, resolution: tuple[int, int],
                                duration: float):
        """Write a placeholder MP4 at target resolution (only when allow_placeholders=True)."""
        clip = self._make_placeholder_clip(resolution, duration)
        try:
            clip.write_videofile(
                output_path,
                fps=self.fps,
                codec=self.video_codec,
                bitrate="1500k",
                preset="ultrafast",
                threads=1,
                ffmpeg_params=["-pix_fmt", "yuv420p"],
                logger=None,
            )
        finally:
            try:
                clip.close()
            except Exception:
                pass

    def _fit_duration(self, clip, target: float):
        """Make clip match target duration: loop if too short, trim if too long."""
        if clip.duration is None:
            return clip.set_duration(target)

        if clip.duration < target - 0.05:
            from moviepy.editor import concatenate_videoclips

            repeats = int(target / max(clip.duration, 0.01)) + 1
            clip = concatenate_videoclips([clip] * repeats)
        return clip.subclip(0, target)

    # ── Subtitle / text ─────────────────────────────────────────

    # ── Phase 1.3: Motion effects ──────────────────────────

    def _apply_motion(self, clip, motion: str, duration: float):
        """Phase 2.1.3: apply zoom/pan with motion_strength control."""
        ms = self._motion_strength
        if ms == "none":
            return clip
        # Strength multipliers
        zoom_amount = {"subtle": 0.015, "normal": 0.05}.get(ms, 0.03)
        pan_amount = {"subtle": 0.01, "normal": 0.03}.get(ms, 0.02)
        w, h = clip.size
        if motion == "slow_zoom_in":
            return clip.resize(lambda t, za=zoom_amount: 1.0 + za * min(t / max(duration, 0.01), 1.0))
        elif motion == "slow_zoom_out":
            return clip.resize(lambda t, za=zoom_amount: 1.0 + za - za * min(t / max(duration, 0.01), 1.0))
        elif motion == "slight_pan_left":
            return clip.set_position(lambda t, pa=pan_amount: (-int(w * pa * min(t / max(duration, 0.01), 1.0)), "center"))
        elif motion == "slight_pan_right":
            return clip.set_position(lambda t, pa=pan_amount: (int(w * pa * min(t / max(duration, 0.01), 1.0)), "center"))
        return clip

    # ── Subtitle / text ─────────────────────────────────────────

    # Phase 1.6: BANNED_WORDS for subtitle cleaning
    BANNED_WORDS = {"技巧", "效率", "质量", "方法", "框架", "这个技巧", "效率提升", "工作质量"}

    @staticmethod
    def _clean_subtitle(text: str) -> str:
        """Phase 1.6: remove banned generic words, truncate to 20 chars."""
        for bw in sorted(VideoComposer.BANNED_WORDS, key=len, reverse=True):
            text = text.replace(bw, "")
        # Remove leading modifiers
        text = re.sub(r"^(注意！|记住！|关键是！|重点来了！|真的！|绝了！|天哪！)", "", text)
        text = text.strip()[:20]
        return text

    @staticmethod
    def _normalize_subtitle(text: str) -> str:
        """Phase 2.1.2: normalize subtitle — max 20 chars, 2 lines, 10 chars/line."""
        if not text:
            return ""
        import re
        text = re.sub(r"^(注意！|记住！|关键是！|重点来了！|真的！|绝了！|天哪！|震惊！|反转来了！)", "", text)
        text = text[:20]
        return text.strip()

    def _make_subtitle_clip(
        self, text: str, duration: float, resolution: tuple[int, int],
        policy: str = "auto",
    ):
        """Phase 2.1.2: subtitle with safe area, auto-shrink, PIL rendering."""
        from moviepy.editor import ImageClip
        from PIL import Image, ImageDraw, ImageFont
        import numpy as npx
        w, h = resolution

        # Normalize text
        text = self._normalize_subtitle(text)
        if not text:
            return None

        # ── Safe area ──
        # Scale safe_margin proportionally to canvas width
        base_width = 480  # preview reference
        safe_margin = int(36 * w / base_width)  # 36px at 480w → ~81px at 1080w
        safe_width = w - 2 * safe_margin

        # ── Font sizing ──
        if policy == "cover_source_compact":
            font_size = 34
            max_chars_per_line = 9
        elif policy == "top_title":
            font_size = 40
            max_chars_per_line = 10
        elif policy == "cover_source_full":
            font_size = 36
            max_chars_per_line = 10
        else:
            font_size = 38
            max_chars_per_line = 10

        # ── Line wrapping ──
        if len(text) > max_chars_per_line:
            mid = len(text) // 2
            for offset in range(4):
                if mid + offset < len(text) and text[mid + offset] in " ，。！？,.!?":
                    mid = mid + offset + 1; break
                if mid - offset >= 0 and text[mid - offset] in " ，。！？,.!?":
                    mid = mid - offset + 1; break
            line1 = text[:mid].strip()[:max_chars_per_line]
            line2 = text[mid:].strip()[:max_chars_per_line]
            display_text = line1 + "\n" + line2
        else:
            display_text = text[:max_chars_per_line]

        lines = display_text.split("\n")
        line_count = min(len(lines), 2)

        # ── Auto-shrink font to fit safe_width ──
        try:
            pil_font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", font_size)
        except Exception:
            try:
                pil_font = ImageFont.truetype("C:/Windows/Fonts/simhei.ttf", font_size)
            except Exception:
                pil_font = ImageFont.load_default()
        max_line_len = max((len(l) for l in lines), default=1)
        # Measure actual text width
        dummy_img = Image.new("RGBA", (1, 1))
        draw = ImageDraw.Draw(dummy_img)
        while font_size > 20:
            try:
                pil_font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", font_size)
            except Exception:
                pil_font = ImageFont.load_default()
            test_line = max(lines, key=len) if lines else "测"
            bbox = draw.textbbox((0, 0), test_line, font=pil_font)
            text_w = bbox[2] - bbox[0]
            if text_w <= safe_width - 20:  # 20px padding inside bar
                break
            font_size -= 2

        # ── Bar dimensions ──
        bar_pad_x = 20
        bar_pad_y = 16
        text_height_total = int(font_size * 1.4 * line_count)
        bar_w = min(safe_width, text_w + 2 * bar_pad_x)
        bar_h = text_height_total + 2 * bar_pad_y
        # Phase 2.1.2: ensure even dimensions for H.264
        if bar_w % 2 != 0:
            bar_w += 1
        if bar_h % 2 != 0:
            bar_h += 1
        if text_height_total % 2 != 0:
            text_height_total += 1

        # ── Position (bottom safe area) ──
        if policy == "top_title":
            y_base = safe_margin
        else:
            y_base = h - safe_margin - bar_h - int(h * 0.02)  # bottom with 2% margin

        bar_x = (w - bar_w) // 2  # centered

        # ── Render PIL composite ──
        subtitle_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        # Background bar
        bar_bg = Image.new("RGBA", (bar_w, bar_h), (0, 0, 0, 180))
        subtitle_img.paste(bar_bg, (bar_x, y_base), bar_bg)

        # Draw text centered on bar
        text_layer = Image.new("RGBA", (bar_w, bar_h), (0, 0, 0, 0))
        text_draw = ImageDraw.Draw(text_layer)
        text_y = bar_pad_y
        for line in lines:
            line_bbox = text_draw.textbbox((0, 0), line, font=pil_font)
            line_w = line_bbox[2] - line_bbox[0]
            line_x = (bar_w - line_w) // 2
            # Stroke outline
            for dx, dy in [(-1,-1),(-1,1),(1,-1),(1,1)]:
                text_draw.text((line_x + dx, text_y + dy), line, font=pil_font, fill=(0, 0, 0, 200))
            # White fill
            text_draw.text((line_x, text_y), line, font=pil_font, fill=(255, 255, 255, 255))
            text_y += int(font_size * 1.4)

        subtitle_img.paste(text_layer, (bar_x, y_base), text_layer)

        sub_clip = ImageClip(npx.array(subtitle_img), duration=duration)

        # Stats for logging
        self._subtitle_stats = {
            "lines": line_count,
            "font_size": font_size,
            "safe_width": safe_width,
            "bar_w": bar_w,
            "bar_h": bar_h,
        }

        # Wrap in CompositeVideoClip with explicit size for FFmpeg compatibility
        from moviepy.editor import CompositeVideoClip as CVC
        return CVC([sub_clip], size=(w, h)).set_duration(duration)

    # ── Audio ───────────────────────────────────────────────────

    # --- Phase 1.8.2: Export validation ---

    def _validate_export(self, output_path, target_resolution, expected_duration):
        """Phase 1.9.3: validate exported video — resolution, duration, audio sync."""
        from pathlib import Path
        op = Path(output_path)
        if not op.exists() or op.stat().st_size < 100000:
            logger.warning(f"Export validation: file too small or missing, re-encoding...")
            self._reencode_compat(output_path, target_resolution)
            return

        try:
            from moviepy.editor import VideoFileClip
            v = VideoFileClip(str(output_path))
            w, h = v.size
            video_dur = v.duration or 0
            has_audio = v.audio is not None
            audio_dur = v.audio.duration if v.audio else 0
            v.close()
            issues = []
            tw, th = self.ensure_even_size(target_resolution[0], target_resolution[1])
            if (w, h) != (tw, th):
                issues.append(f"size {w}x{h} != target {tw}x{th}")
            if w % 2 != 0 or h % 2 != 0:
                issues.append(f"odd dimensions {w}x{h}")
            # Phase 1.9.3: duration checks
            if expected_duration > 0 and abs(video_dur - expected_duration) >= 0.5:
                issues.append(f"video duration {video_dur:.1f}s != expected {expected_duration:.1f}s")
            if audio_dur > 0 and audio_dur > video_dur + 0.5:
                issues.append(f"audio duration {audio_dur:.1f}s > video {video_dur:.1f}s (audio overflow)")
            if issues:
                logger.warning(f"Export validation FAIL: {'; '.join(issues)}, re-encoding...")
                self._reencode_compat(output_path, target_resolution)
            else:
                logger.info(f"Export validation: PASS ({w}x{h}, video={video_dur:.1f}s, audio={audio_dur:.1f}s, sync=OK)")
        except Exception as e:
            logger.warning(f"Export validation error: {e}, re-encoding...")
            self._reencode_compat(output_path, target_resolution)

    def _reencode_compat(self, output_path, target_resolution):
        """Re-encode with FFmpeg to ensure compatibility."""
        import subprocess, shutil
        tw, th = self.ensure_even_size(target_resolution[0], target_resolution[1])
        compat_path = str(output_path).replace('.mp4', '_compat.mp4')
        cmd = [
            'ffmpeg', '-y', '-i', str(output_path),
            '-vf', f'scale={tw}:{th},format=yuv420p',
            '-c:v', 'libx264', '-profile:v', 'main', '-level', '4.0',
            '-c:a', 'aac', '-movflags', '+faststart',
            '-preset', 'veryfast',
            compat_path
        ]
        try:
            subprocess.run(cmd, capture_output=True, timeout=120)
            if Path(compat_path).exists() and Path(compat_path).stat().st_size > 100000:
                Path(output_path).unlink()
                shutil.move(compat_path, str(output_path))
                logger.info(f"Re-encoded compatible mp4: {output_path}")
        except Exception as e:
            logger.warning(f"Re-encode failed: {e}")

    # --- Audio ---

    def _mix_global_audio(self, clip, bgm_path: str, volume: float):
        """Loop a single BGM track across the entire video."""
        from moviepy.editor import (
            AudioFileClip, CompositeAudioClip, concatenate_audioclips,
        )

        total_dur = clip.duration or 0
        if total_dur <= 0:
            return clip

        try:
            bgm = AudioFileClip(bgm_path)
            if bgm.duration < total_dur:
                repeats = int(total_dur / max(bgm.duration, 0.01)) + 1
                bgm = concatenate_audioclips([bgm] * repeats)
            bgm = bgm.subclip(0, total_dur).volumex(volume)
            bgm = bgm.audio_fadein(0.5).audio_fadeout(0.5)

            if clip.audio is not None:
                mixed = CompositeAudioClip([clip.audio, bgm])
            else:
                mixed = bgm
            return clip.set_audio(mixed)
        except Exception as e:
            logger.warning(f"全局 BGM 加载失败: {e}")
            return clip

    def _mix_per_shot_audio(self, clip, shots: list[dict]):
        """Phase 1.3: per-shot audio with SFX support."""
        # Also mix in SFX on top of BGM
        clip = self._mix_sfx(clip, shots)
        return self._mix_per_shot_bgm(clip, shots)

    def _mix_sfx(self, clip, shots: list[dict]):
        """Phase 1.3: mix SFX on top of video at shot boundaries."""
        from moviepy.editor import AudioFileClip, CompositeAudioClip
        from moviepy.audio.AudioClip import AudioClip
        import numpy as npx

        total_dur = clip.duration or 0
        if total_dur <= 0 or not shots:
            return clip

        sfx_clips = []
        current_time = 0.0

        for shot in shots:
            dur = shot.get("duration_sec", shot.get("duration", 2.0))
            audio = shot.get("audio", {})
            sfx_path = audio.get("sfx", "")
            sfx_vol = audio.get("sfx_volume", 0.5)

            if sfx_path and Path(sfx_path).exists():
                try:
                    sfx = AudioFileClip(sfx_path).volumex(sfx_vol)
                    # Place SFX at shot start
                    silence_before = AudioClip(
                        make_frame=lambda t: npx.array([0.0, 0.0]),
                        duration=current_time, fps=44100)
                    sfx_with_silence = CompositeAudioClip([silence_before, sfx])
                    sfx_clips.append(sfx_with_silence)
                    logger.info(f"SFX applied: shot#{shot.get('shot_id','?')} {Path(sfx_path).name}")
                except Exception as e:
                    logger.debug(f"SFX load failed [{Path(sfx_path).name}]: {e}")

            current_time += dur

        if sfx_clips:
            try:
                all_audio = sfx_clips[:]
                if clip.audio is not None:
                    all_audio.insert(0, clip.audio)
                mixed = CompositeAudioClip(all_audio)
                return clip.set_audio(mixed)
            except Exception as e:
                logger.warning(f"SFX mix failed: {e}")
        return clip

    def _mix_per_shot_bgm(self, clip, shots: list[dict]):
        """Apply per-shot audio from each shot's audio config."""
        from moviepy.editor import (
            AudioFileClip, CompositeAudioClip, concatenate_audioclips,
        )
        from moviepy.audio.AudioClip import AudioClip

        total_dur = clip.duration or 0
        if total_dur <= 0 or not shots:
            return clip

        audio_clips = []
        current_time = 0.0

        for shot in shots:
            dur = shot.get("duration_sec", shot.get("duration", 2.0))
            audio = shot.get("audio", {})

            bgm_path = audio.get("bgm", "")
            bgm_vol = audio.get("bgm_volume", 0.3)
            sfx_path = audio.get("sfx", "")

            if bgm_path and Path(bgm_path).exists():
                try:
                    bgm = AudioFileClip(bgm_path)
                    if bgm.duration < dur:
                        repeats = int(dur / max(bgm.duration, 0.01)) + 1
                        bgm = concatenate_audioclips([bgm] * repeats)
                    bgm = bgm.subclip(0, dur).volumex(bgm_vol)
                    bgm = bgm.audio_fadein(0.3).audio_fadeout(0.3)
                    silence = AudioClip(
                        make_frame=lambda t: np.array([0.0, 0.0]),
                        duration=current_time,
                        fps=44100,
                    )
                    bgm = concatenate_audioclips([silence, bgm])
                    audio_clips.append(bgm)
                except Exception as e:
                    logger.debug(
                        f"BGM 加载失败 [{Path(bgm_path).name}]: {e}"
                    )

            if sfx_path and Path(sfx_path).exists():
                try:
                    sfx = AudioFileClip(sfx_path)
                    silence = AudioClip(
                        make_frame=lambda t: np.array([0.0, 0.0]),
                        duration=current_time,
                        fps=44100,
                    )
                    sfx = concatenate_audioclips([silence, sfx])
                    audio_clips.append(sfx)
                except Exception as e:
                    logger.debug(
                        f"SFX 加载失败 [{Path(sfx_path).name}]: {e}"
                    )

            current_time += dur

        if audio_clips:
            try:
                if clip.audio is not None:
                    audio_clips.insert(0, clip.audio)
                mixed = CompositeAudioClip(audio_clips)
                return clip.set_audio(mixed)
            except Exception as e:
                logger.warning(f"音频混合失败: {e}")

        return clip
