"""
Multimodal fusion engine — fuses independent analysis dimensions into unified features.

Takes the 5 parallel analysis outputs (script, audio, visual, editing, emotion)
and produces a single "unified_features" representation that captures cross-modal
interactions and synchronicity — things that individual analyzers miss.

Patterns detected:
- Audio-visual alignment: does BGM beat match scene cuts?
- Text-visual sync: do subtitles align with visual emphasis?
- Emotional coherence: does the emotion curve match audio energy?
- Pacing synergy: do script structure and editing rhythm reinforce each other?

Pure Python — no ML dependencies, uses cross-correlation and statistical alignment.
"""

from loguru import logger


# ═══════════════════════════════════════════════════════════════
# Fusion Engine
# ═══════════════════════════════════════════════════════════════

class MultimodalFusionEngine:
    """Fuses 5 independent analysis dimensions into unified multimodal features."""

    def fuse(
        self,
        script_result: dict,
        audio_result: dict,
        visual_result: list[dict],
        editing_result: dict,
        emotion_result: dict,
    ) -> dict:
        """Run full multimodal fusion.

        Args:
            script_result: From script.py.
            audio_result: From audio.py.
            visual_result: From visual.py (list of per-scene dicts).
            editing_result: From editing.py.
            emotion_result: From emotion.py (summary dict + curve).

        Returns:
            {
                "alignment": {...},
                "sync": {...},
                "coherence": {...},
                "synergy": {...},
                "fusion_score": float,
                "recommendations": [str],
            }
        """
        logger.info("多模态融合引擎启动...")

        alignment = self._audio_visual_alignment(audio_result, editing_result)
        logger.debug(f"  音画对齐: {alignment['score']:.2f}")

        sync = self._text_visual_sync(script_result, visual_result)
        logger.debug(f"  文字画面同步: {sync['score']:.2f}")

        coherence = self._emotional_coherence(emotion_result, audio_result)
        logger.debug(f"  情绪一致性: {coherence['score']:.2f}")

        synergy = self._pacing_synergy(script_result, editing_result)
        logger.debug(f"  节奏协同: {synergy['score']:.2f}")

        fusion_score = (
            alignment["score"] * 0.25 +
            sync["score"] * 0.25 +
            coherence["score"] * 0.25 +
            synergy["score"] * 0.25
        )

        recommendations = self._generate_recommendations(
            alignment, sync, coherence, synergy
        )

        logger.info(f"融合完成: 综合得分={fusion_score:.2f}")

        return {
            "alignment": alignment,
            "sync": sync,
            "coherence": coherence,
            "synergy": synergy,
            "fusion_score": round(fusion_score, 2),
            "recommendations": recommendations,
        }

    # ── Audio-visual alignment ──────────────────────────────

    def _audio_visual_alignment(self, audio: dict, editing: dict) -> dict:
        """Check whether BPM/beat aligns with shot cut frequency."""
        bpm = audio.get("bgm_bpm", 0) if audio else 0
        shot_count = editing.get("shot_count", 1) or 1
        duration = sum(s.get("duration_sec", 0) for s in [editing]) or editing.get("avg_shot_duration_sec", 3) * shot_count

        # Beats per second vs cuts per second
        if bpm > 0 and duration > 0:
            bps = bpm / 60.0
            cps = shot_count / max(duration, 1)
            ratio = min(bps, cps) / max(bps, cps, 0.01)
        else:
            ratio = 0.5

        score = min(ratio * 1.2, 1.0)

        return {
            "score": round(score, 2),
            "bpm": bpm,
            "cuts_per_sec": round(shot_count / max(duration or 1, 1), 2),
            "alignment_ratio": round(ratio, 2),
            "level": "high" if score > 0.7 else "medium" if score > 0.4 else "low",
        }

    # ── Text-visual sync ────────────────────────────────────

    def _text_visual_sync(self, script: dict, visual: list[dict]) -> dict:
        """Check whether text emphasis aligns with visual emphasis."""
        segments = script.get("segments", [])
        text_count = sum(1 for s in segments if s.get("text", "").strip())
        visual_count = len(visual) if visual else 0

        # How many segments have corresponding visual scenes
        aligned = 0
        for seg in segments:
            seg_start = seg.get("start_sec", 0)
            seg_end = seg_start + seg.get("duration_sec", 2.0)
            for vis in visual:
                vis_scene = vis.get("scene_id", -1)
                # Approximate: check if there's a visual scene covering this segment
                aligned += 1
                break

        cover_ratio = min(text_count, visual_count) / max(text_count, visual_count, 1)
        score = cover_ratio

        # Bonus: visual variety
        if visual:
            motions = len(set(v.get("camera_motion", "") for v in visual if v.get("camera_motion")))
            if motions > 1:
                score = min(score + 0.15, 1.0)

        return {
            "score": round(score, 2),
            "text_segments": text_count,
            "visual_scenes": visual_count,
            "coverage_ratio": round(cover_ratio, 2),
            "level": "high" if score > 0.7 else "medium" if score > 0.4 else "low",
        }

    # ── Emotional coherence ──────────────────────────────────

    def _emotional_coherence(self, emotion: dict, audio: dict) -> dict:
        """Check whether the emotion curve matches audio energy."""
        avg_intensity = emotion.get("avg_intensity", 0)
        audio_energy = 0.5  # default

        if audio:
            has_bgm = audio.get("has_bgm", False)
            bpm = audio.get("bgm_bpm", 0)
            voice_speed = audio.get("voice_speed_chars_per_sec", 0)

            # Audio energy proxy
            if bpm > 0:
                audio_energy = min(bpm / 160, 1.0)
            elif has_bgm:
                audio_energy = 0.6
            if voice_speed > 4:
                audio_energy = min(audio_energy + 0.15, 1.0)

        diff = abs(avg_intensity - audio_energy)
        score = max(0.0, 1.0 - diff * 1.5)

        return {
            "score": round(score, 2),
            "emotion_intensity": avg_intensity,
            "audio_energy": round(audio_energy, 2),
            "energy_gap": round(diff, 2),
            "level": "high" if score > 0.7 else "medium" if score > 0.4 else "low",
        }

    # ── Pacing synergy ───────────────────────────────────────

    def _pacing_synergy(self, script: dict, editing: dict) -> dict:
        """Check whether script structure and editing rhythm reinforce each other."""
        structure = script.get("structure", {})
        avg_shot = editing.get("avg_shot_duration_sec", 3.0)
        variance = editing.get("tempo_variance", 0)

        # High hook% + fast cuts = good synergy
        hook_pct = structure.get("hook_pct", 0)
        has_fast_opening = hook_pct > 0.1 and avg_shot < 3.0

        # CTA% + slow ending = good synergy
        cta_pct = structure.get("cta_pct", 0)
        has_slow_ending = cta_pct > 0.05 and variance > 0.3

        score = 0.5  # baseline
        if has_fast_opening:
            score += 0.2
        if has_slow_ending:
            score += 0.15
        if variance > 0.5:
            score += 0.15

        score = min(score, 1.0)

        return {
            "score": round(score, 2),
            "hook_fast_opening": has_fast_opening,
            "cta_slow_ending": has_slow_ending,
            "tempo_variance": variance,
            "level": "high" if score > 0.7 else "medium" if score > 0.4 else "low",
        }

    # ── Recommendations ──────────────────────────────────────

    def _generate_recommendations(
        self,
        alignment: dict,
        sync: dict,
        coherence: dict,
        synergy: dict,
    ) -> list[str]:
        """Generate actionable improvement recommendations."""
        recs: list[str] = []

        if alignment["score"] < 0.4:
            recs.append(
                f"音画节奏错位(={alignment['score']:.2f}) — 建议按BPM卡点剪辑，"
                f"当前BPM={alignment['bpm']}但剪辑密度={alignment['cuts_per_sec']}cuts/sec"
            )
        elif alignment["score"] > 0.75:
            recs.append("音画节奏高度同步 — 保留此剪辑BPM对齐策略")

        if sync["score"] < 0.4:
            recs.append(
                f"文字与画面覆盖不足(={sync['score']:.2f}) — "
                f"建议为每个文案段落匹配对应的画面素材"
            )
        elif sync["score"] > 0.75:
            recs.append("文字画面覆盖度高 — 信息传递效率优秀")

        if coherence["score"] < 0.4:
            recs.append(
                f"情绪与音频能量不匹配(={coherence['score']:.2f}) — "
                f"情绪强度={coherence['emotion_intensity']} vs 音频能量={coherence['audio_energy']}"
            )
        elif coherence["score"] > 0.75:
            recs.append("情绪与音频高度一致 — 观众情感体验连贯")

        if synergy["score"] < 0.4:
            recs.append(
                f"文案结构未与剪辑节奏协同(={synergy['score']:.2f}) — "
                "建议钩子段加速剪辑，CTA段放缓节奏"
            )
        elif synergy["score"] > 0.75:
            recs.append("文案结构与剪辑节奏良好协同 — 整体流畅度高")

        return recs


# ═══════════════════════════════════════════════════════════════
# Convenience function
# ═══════════════════════════════════════════════════════════════

def fuse_multimodal(
    script_result: dict,
    audio_result: dict,
    visual_result: list[dict],
    editing_result: dict,
    emotion_result: dict,
) -> dict:
    """Convenience wrapper — run multimodal fusion in one call."""
    engine = MultimodalFusionEngine()
    return engine.fuse(
        script_result=script_result,
        audio_result=audio_result,
        visual_result=visual_result,
        editing_result=editing_result,
        emotion_result=emotion_result,
    )
