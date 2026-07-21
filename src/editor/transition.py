"""
转场效果库 — 镜头间的过渡效果 (MoviePy v1 API)。

支持: cut / crossfade / slide / zoom / fade
"""

from loguru import logger


def apply_transitions(clips: list, shots: list[dict], strength: str = "normal"):
    """Phase 1.6: visible transitions with logging.

    Args:
        clips: List of MoviePy clips to concatenate.
        shots: Corresponding shot dicts with transition_out/transition_duration.
        strength: "subtle" | "normal" | "strong" — adjusts duration and opacity.
    """
    from moviepy.editor import concatenate_videoclips, CompositeVideoClip, ColorClip
    import numpy as npx

    # Strength multipliers
    STRENGTH_MAP = {
        "subtle": {"dur_scale": 0.6, "opacity_scale": 0.5, "zoom_scale": 0.5},
        "normal": {"dur_scale": 1.0, "opacity_scale": 1.0, "zoom_scale": 1.0},
        "strong": {"dur_scale": 1.5, "opacity_scale": 1.2, "zoom_scale": 1.5},
    }
    sm = STRENGTH_MAP.get(strength, STRENGTH_MAP["normal"])

    if not clips:
        return None
    if len(clips) == 1:
        return clips[0]

    processed = []
    for i, clip in enumerate(clips):
        trans_in = shots[i].get("transition_out", "cut") if i > 0 else "none"
        trans_dur = shots[i].get("transition_duration", 0.4) if i > 0 else 0.0
        trans_dur *= sm["dur_scale"]

        try:
            if trans_in in ("fade", "fade_in", "fade_out"):
                from moviepy.video.fx.fadein import fadein
                clip = clip.fx(fadein, max(0.2, trans_dur))
            elif trans_in == "flash":
                dur = clip.duration or 0.5
                flash_dur = min(0.15 * sm["dur_scale"], dur)
                flash_opacity = min(1.0, 0.8 * sm["opacity_scale"])
                flash = ColorClip(clip.size, color=(255,255,255), duration=flash_dur)
                clip = CompositeVideoClip([clip, flash.set_opacity(flash_opacity).set_start(max(0, dur - flash_dur))])
            elif trans_in == "slide_left":
                w, h = clip.size
                dur = max(clip.duration or 1, 0.01)
                clip = clip.set_position(lambda t, w=w, d=dur: (int(w * max(0, (1 - t/d))), 0))
            elif trans_in == "zoom_blur":
                dur = max(clip.duration or 1, 0.01)
                zoom_amount = 0.06 * sm["zoom_scale"]
                clip = clip.resize(lambda t, za=zoom_amount: 1.0 + za * max(0, (1 - t/dur)))
            elif trans_in == "crossfade":
                clip = clip.crossfadein(trans_dur)
            logger.info(f"  Transition applied: shot#{i} -> shot#{i+1} {trans_in} {trans_dur:.2f}s [strength={strength}]")
        except Exception as e:
            logger.info(f"  Transition fallback to cut: reason={e}")

        processed.append(clip)

    # Phase 1.4: no padding to preserve duration
    return concatenate_videoclips(processed, method="compose")



def _flash_transition(clip):
    """Phase 1.3: white flash transition."""
    try:
        from moviepy.editor import ColorClip, CompositeVideoClip
        dur = clip.duration or 0.5
        flash = ColorClip(clip.size, color=(255, 255, 255), duration=min(0.1, dur))
        return CompositeVideoClip([clip, flash.set_opacity(0.7).set_start(max(0, dur - 0.1))])
    except Exception:
        return clip


def _slide_transition(clip, direction: str = "left"):
    """滑动转场特效。"""
    try:
        w, h = clip.size
        dur = max(clip.duration, 0.01)

        if direction == "left":
            return clip.set_position(lambda t: (int(w * (1 - t / dur)), 0))
        elif direction == "right":
            return clip.set_position(lambda t: (int(-w * (1 - t / dur)), 0))
        elif direction == "up":
            return clip.set_position(lambda t: (0, int(h * (1 - t / dur))))
        elif direction == "down":
            return clip.set_position(lambda t: (0, int(-h * (1 - t / dur))))
        return clip
    except Exception:
        return clip
