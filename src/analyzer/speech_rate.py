"""
Speech rate analyzer — computes detailed speech metrics from transcribed segments.

Pure Python — uses jieba.lcut for word-level segmentation.
"""

from dataclasses import dataclass, field

from loguru import logger


@dataclass
class SpeechRateResult:
    """Detailed speech rate metrics computed from transcription segments."""

    chars_per_second: float = 0.0
    words_per_second: float = 0.0
    pause_ratio: float = 0.0
    speech_density: str = "low"
    speech_density_value: float = 0.0
    avg_segment_duration: float = 0.0
    total_speech_duration: float = 0.0

    def to_dict(self) -> dict:
        return {
            "chars_per_second": self.chars_per_second,
            "words_per_second": self.words_per_second,
            "pause_ratio": self.pause_ratio,
            "speech_density": self.speech_density,
            "speech_density_value": self.speech_density_value,
            "avg_segment_duration": self.avg_segment_duration,
            "total_speech_duration": self.total_speech_duration,
        }


def _classify_density(chars_per_second: float) -> tuple[str, float]:
    """Classify speech density from chars_per_second.

    Returns:
        (label, normalized_value 0.0-1.0)
    """
    if chars_per_second < 2.0:
        return "low", max(0.0, chars_per_second / 2.0)
    elif chars_per_second < 4.0:
        return "medium", 0.25 + (chars_per_second - 2.0) / 8.0
    elif chars_per_second < 6.0:
        return "high", 0.5 + (chars_per_second - 4.0) / 8.0
    else:
        return "very_high", min(1.0, 0.75 + (chars_per_second - 6.0) / 16.0)


class SpeechRateAnalyzer:
    """Analyze speech rate and density from transcribed segments.

    Usage:
        analyzer = SpeechRateAnalyzer()
        result = analyzer.analyze(script_result)
    """

    def analyze(self, script_result: dict) -> SpeechRateResult:
        """Compute speech rate metrics from script_result segments.

        Args:
            script_result: Dict from ScriptAnalyzer.full_analysis() with:
                - full_text: str
                - segments: [{"start_sec", "end_sec", "text", ...}, ...]

        Returns:
            SpeechRateResult with all fields populated.
            Returns defaults on empty/missing data.
        """
        try:
            segments = script_result.get("segments", [])
            full_text = script_result.get("full_text", "")

            if not segments:
                logger.info("Speech rate: no segments, returning defaults")
                return SpeechRateResult()

            # ── Total speech duration ─────────────────────────
            total_speech = sum(
                max(s.get("end_sec", 0) - s.get("start_sec", 0), 0)
                for s in segments
            )

            if total_speech <= 0:
                logger.info("Speech rate: zero speech duration, returning defaults")
                return SpeechRateResult()

            # ── chars_per_second ──────────────────────────────
            char_count = len(full_text)
            chars_per_sec = round(char_count / total_speech, 1)

            # ── words_per_second ──────────────────────────────
            try:
                import jieba
                words = jieba.lcut(full_text)
                word_count = len([w for w in words if w.strip()])
            except ImportError:
                word_count = char_count  # fallback: treat each char as a word
            words_per_sec = round(word_count / total_speech, 1)

            # ── avg_segment_duration ──────────────────────────
            seg_count = len(segments)
            avg_seg_dur = round(total_speech / seg_count, 2)

            # ── pause_ratio ───────────────────────────────────
            if seg_count > 1:
                last_end = max(s.get("end_sec", 0) for s in segments)
                first_start = min(s.get("start_sec", 0) for s in segments)
                total_span = max(last_end - first_start, 0.1)
                pause_duration = total_span - total_speech
                pause_ratio = round(max(0.0, pause_duration / total_span), 3)
            else:
                pause_ratio = 0.0

            # ── speech_density ────────────────────────────────
            density_label, density_value = _classify_density(chars_per_sec)

            result = SpeechRateResult(
                chars_per_second=chars_per_sec,
                words_per_second=words_per_sec,
                pause_ratio=pause_ratio,
                speech_density=density_label,
                speech_density_value=round(density_value, 3),
                avg_segment_duration=avg_seg_dur,
                total_speech_duration=round(total_speech, 2),
            )

            logger.info(
                f"Speech rate: {chars_per_sec} chars/s, {words_per_sec} words/s, "
                f"pause={pause_ratio:.2f}, density={density_label}, "
                f"avg_seg={avg_seg_dur}s, total={total_speech:.1f}s"
            )
            return result

        except Exception as e:
            logger.warning(f"Speech rate analysis failed: {e}")
            return SpeechRateResult()
