"""
Script / copywriting analysis — Whisper transcription + structure analysis.

Features:
- faster-whisper speech recognition with word-level timestamps
- Copywriting structure classification (hook / pain_point / solution / social_proof / CTA)
- jieba + TF-IDF keyword extraction
- Speech rate calculation (chars/sec)
- Sentence-level segmentation

Top-level entry:
    analyze_script(audio_path) → dict
"""

import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Optional

import numpy as np
from loguru import logger


# ═══════════════════════════════════════════════════════════════
# Top-level API
# ═══════════════════════════════════════════════════════════════

def analyze_script(
    audio_path: str | Path,
    whisper_model: str = "medium",
    device: str = "cpu",
    compute_type: str = "int8",
) -> dict:
    """Full script analysis pipeline: transcribe + structure + keywords.

    Args:
        audio_path: Path to audio file (WAV recommended, or video with audio track)
        whisper_model: faster-whisper model size (tiny / base / small / medium / large-v3)
        device: Computation device (cpu / cuda)
        compute_type: Quantization (float32 / float16 / int8)

    Returns:
        {
            "full_text": str,
            "segments": [{"start_sec", "end_sec", "text", "words": [...], "type": str, "keywords": [...]}],
            "structure": {"hook_pct": float, "pain_point_pct": float, ...},
            "language": str,
            "speech_rate_chars_per_sec": float,
            "top_keywords": [[word, score], ...],
        }
    """
    analyzer = ScriptAnalyzer(
        whisper_model=whisper_model,
        device=device,
        compute_type=compute_type,
    )
    return analyzer.full_analysis(str(audio_path))


# ═══════════════════════════════════════════════════════════════
# Analyzer Class
# ═══════════════════════════════════════════════════════════════

class ScriptAnalyzer:
    """Script / copywriting dimension analyzer."""

    # Keyword patterns for structure classification
    STRUCTURE_PATTERNS = {
        "hook": [
            "你知道吗", "居然", "天呐", "绝了", "震惊", "揭秘",
            "千万不要", "百分之", "原来", "终于", "did you know",
            "你敢信", "不可思议", "注意看", "别眨眼",
            "99%", "90%", "80%",
        ],
        "pain_point": [
            "是不是", "有没有", "每次", "总是", "经常", "烦恼",
            "困扰", "问题", "痛点", "难受", "麻烦", "崩溃",
            "受不了", "太坑", "智商税", "别再",
        ],
        "solution": [
            "但是", "不过", "其实", "只需要", "用这个", "方法",
            "技巧", "推荐", "试试", "分享", "记住",
            "告诉你", "学会", "一招", "秘诀", "关键",
        ],
        "social_proof": [
            "已经", "很多人", "大家都在", "好评", "回购",
            "实测", "数据", "证明", "效果", "真的",
            "说真的", "确实", "信我", "用过",
        ],
        "cta": [
            "关注", "点赞", "收藏", "评论区", "私信",
            "链接", "店铺", "下单", "购买", "follow",
            "转发", "艾特", "@", "主页",
        ],
    }

    def __init__(
        self,
        whisper_model: str = "medium",
        device: str = "cpu",
        compute_type: str = "int8",
    ):
        self.whisper_model = whisper_model
        self.device = device
        self.compute_type = compute_type
        self._model = None

    # ── Transcription ──────────────────────────────────────────

    def transcribe(self, audio_path: str | Path) -> dict:
        """Transcribe audio to text with word-level timestamps.

        Returns:
            {
                "full_text": str,
                "segments": [{"start_sec": float, "end_sec": float, "text": str,
                              "words": [{"word": str, "start": float, "end": float, "probability": float}]}],
                "language": str,
            }
        """
        logger.info("Whisper speech recognition starting...")

        try:
            from faster_whisper import WhisperModel

            if self._model is None:
                self._model = WhisperModel(
                    self.whisper_model,
                    device=self.device,
                    compute_type=self.compute_type,
                )

            logger.info(f"Audio path: {audio_path}")
            logger.info(f"Audio exists: {Path(audio_path).exists()}")
            logger.info(f"Audio size: {os.path.getsize(str(audio_path))}")
            logger.info(f"Whisper model: {self.whisper_model}")
            logger.info(f"Device: {self.device}")
            logger.info(f"Compute type: {self.compute_type}")

            logger.info("Whisper VAD disabled for debugging")

            segments_raw, info = self._model.transcribe(
                str(audio_path),
                beam_size=5,
                word_timestamps=True,
                vad_filter=False,
            )

            logger.info(f"Language: {info.language}")

            segments = []
            full_text_parts = []
            seg_count = 0

            for seg in segments_raw:
                seg_count += 1
                logger.info(
                    f"SEG[{seg_count}] {seg.start:.2f}-{seg.end:.2f}: {seg.text}"
                )
                words = []
                if seg.words is not None:
                    for w in seg.words:
                        words.append({
                            "word": w.word,
                            "start": round(w.start, 3),
                            "end": round(w.end, 3),
                            "probability": round(w.probability, 3),
                        })

                segments.append({
                    "start_sec": round(seg.start, 2),
                    "end_sec": round(seg.end, 2),
                    "text": seg.text.strip(),
                    "words": words,
                })
                full_text_parts.append(seg.text.strip())

            full_text = "".join(full_text_parts)
            logger.info(f"Total segments: {seg_count}")
            logger.info(f"Speech recognition complete: {len(segments)} segments, "
                        f"{len(full_text)} characters")

            return {
                "full_text": full_text,
                "segments": segments,
                "language": info.language,
            }

        except ImportError:
            logger.warning("faster-whisper not installed, returning empty result")
            return {"full_text": "", "segments": [], "language": "zh"}
        except Exception as e:
            logger.error(f"Speech recognition failed: {e}")
            return {"full_text": "", "segments": [], "language": "zh"}

    # ── Structure Analysis ─────────────────────────────────────

    def analyze_structure(self, segments: list[dict]) -> dict:
        """Classify each segment into a structure type (hook/pain_point/etc.).

        Returns:
            {
                "structure": {"hook_pct": float, "pain_point_pct": float, ...},
                "segments_typed": [{..., "type": str, "keywords": [...]}],
            }
        """
        if not segments:
            return {
                "structure": {"hook_pct": 0.0, "pain_point_pct": 0.0, "solution_pct": 0.0,
                              "social_proof_pct": 0.0, "cta_pct": 0.0},
                "segments_typed": [],
            }

        total_duration = max(seg.get("end_sec", 0) for seg in segments)

        typed_segments = []
        type_durations: dict[str, float] = {
            "hook": 0.0, "pain_point": 0.0, "solution": 0.0,
            "social_proof": 0.0, "cta": 0.0,
        }

        for seg in segments:
            text = seg.get("text", "")
            duration = seg.get("end_sec", 0) - seg.get("start_sec", 0)

            seg_type = self._classify_segment(text)
            keywords = self._extract_segment_keywords(text)

            typed_segments.append({
                **seg,
                "type": seg_type,
                "keywords": keywords,
            })

            type_durations[seg_type] += max(duration, 0)

        total = sum(type_durations.values())
        if total > 0:
            structure = {f"{k}_pct": round(v / total, 3) for k, v in type_durations.items()}
        else:
            structure = {f"{k}_pct": 0.0 for k in type_durations}

        return {
            "structure": structure,
            "segments_typed": typed_segments,
        }

    def _classify_segment(self, text: str) -> str:
        """Classify a text segment via keyword matching."""
        scores: dict[str, int] = {}
        for type_name, keywords in self.STRUCTURE_PATTERNS.items():
            scores[type_name] = sum(1 for kw in keywords if kw in text)

        if max(scores.values()) == 0:
            return "solution"  # default fallback

        return max(scores, key=scores.get)

    def _extract_segment_keywords(self, text: str, top_n: int = 5) -> list[str]:
        """Extract keywords from a single segment using jieba TF-IDF."""
        return extract_keywords(text, top_n=top_n)

    # ── Full Pipeline ──────────────────────────────────────────

    def full_analysis(self, audio_path: str | Path) -> dict:
        """Run the complete script analysis pipeline.

        Returns:
            {
                "full_text": str,
                "segments": [...],
                "structure": {...},
                "language": str,
                "speech_rate_chars_per_sec": float,
                "top_keywords": [[word, score], ...],
            }
        """
        transcription = self.transcribe(str(audio_path))
        full_text = transcription.get("full_text", "")
        segments = transcription.get("segments", [])

        structure = self.analyze_structure(segments)

        # Speech rate: characters per second of net speech time
        total_speech_sec = sum(
            s.get("end_sec", 0) - s.get("start_sec", 0)
            for s in segments
        )
        char_count = len(full_text)
        speech_rate = round(char_count / max(total_speech_sec, 0.1), 1)

        # Global keyword extraction via jieba TF-IDF
        top_keywords = extract_keywords(full_text, top_n=10, with_scores=True)

        return {
            "full_text": full_text,
            "segments": structure["segments_typed"],
            "structure": structure["structure"],
            "language": transcription.get("language", "zh"),
            "speech_rate_chars_per_sec": speech_rate,
            "top_keywords": top_keywords,
        }


# ═══════════════════════════════════════════════════════════════
# Shared Utilities
# ═══════════════════════════════════════════════════════════════

def extract_keywords(
    text: str,
    top_n: int = 10,
    with_scores: bool = False,
) -> list:
    """Extract top-N keywords using jieba TF-IDF.

    Args:
        text: Input text (Chinese)
        top_n: Number of keywords to return
        with_scores: If True, return [[word, score], ...]; else [word, ...]

    Returns:
        List of keywords (or [word, score] pairs if with_scores=True)
    """
    if not text or not text.strip():
        return []

    try:
        import jieba
        import jieba.analyse

        keywords = jieba.analyse.extract_tags(
            text,
            topK=top_n,
            withWeight=with_scores,
            allowPOS=(),
        )

        if with_scores:
            return [[kw, round(score, 4)] for kw, score in keywords]
        return list(keywords)

    except ImportError:
        logger.debug("jieba not available, using simple frequency approach")
        return _simple_keywords(text, top_n, with_scores)


def _simple_keywords(
    text: str,
    top_n: int = 10,
    with_scores: bool = False,
) -> list:
    """Fallback keyword extraction without jieba."""
    cleaned = re.sub(r"[，。！？、""'（）【】《》\s,.!?\"'()\[\]]+", " ", text)
    words = cleaned.split()
    candidates = [w for w in words if 2 <= len(w) <= 6]

    freq = Counter(candidates)
    total = max(sum(freq.values()), 1)

    if with_scores:
        return [[w, round(c / total, 4)] for w, c in freq.most_common(top_n)]
    return [w for w, _ in freq.most_common(top_n)]


# ═══════════════════════════════════════════════════════════════
# CLI Entry Point
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import argparse
    import json

    logger.remove()
    logger.add(
        sys.stderr, level="INFO",
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>",
        colorize=True,
    )

    parser = argparse.ArgumentParser(description="Video script / copywriting analysis")
    parser.add_argument("--input", "-i", required=True,
                        help="Input audio/video path")
    parser.add_argument("--output", "-o", default=None,
                        help="Output JSON file path (optional)")
    parser.add_argument("--model", default="medium",
                        help="Whisper model size (default: medium)")
    parser.add_argument("--device", "-d", default="cpu",
                        help="Computation device (default: cpu)")
    parser.add_argument("--compute-type", default="int8",
                        choices=["float32", "float16", "int8"],
                        help="Whisper quantization (default: int8)")
    parser.add_argument("--keywords-only", action="store_true",
                        help="Only extract keywords from text input (no audio)")
    args = parser.parse_args()

    if args.keywords_only:
        # Text-only mode: read text from --input as a file
        text = Path(args.input).read_text(encoding="utf-8")
        kw = extract_keywords(text, top_n=20, with_scores=True)
        print(json.dumps(kw, ensure_ascii=False, indent=2))
    else:
        result = analyze_script(
            audio_path=args.input,
            whisper_model=args.model,
            device=args.device,
            compute_type=args.compute_type,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))

        if args.output:
            Path(args.output).write_text(
                json.dumps(result, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            print(f"\nSaved to: {args.output}")
