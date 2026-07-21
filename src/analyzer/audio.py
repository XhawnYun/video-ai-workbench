"""
Audio analysis — BGM separation, BPM/key detection, SFX identification.

Features:
- Source separation (demucs: vocals + accompaniment; fallback: librosa HPSS)
- BGM style classification & BPM detection via librosa
- Voice feature analysis (gender, speed, pitch)
- SFX event detection via onset-based short-time energy spikes

Top-level entry:
    analyze_audio(video_path) → dict
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np
from loguru import logger


def _temp_dir() -> str:
    """Get temp directory from config if available, else system default."""
    try:
        from src.config import get_config
        return get_config().temp_dir
    except Exception:
        return tempfile.gettempdir()


# ═══════════════════════════════════════════════════════════════
# Top-level API
# ═══════════════════════════════════════════════════════════════

def analyze_audio(
    video_path: str | Path,
    demucs_model: str = "htdemucs",
    device: str = "cpu",
) -> dict:
    """Run full audio analysis on a video file.

    Args:
        video_path: Path to video file
        demucs_model: demucs model name (htdemucs / htdemucs_ft / htdemucs_6s)
        device: Computation device (cpu / cuda)

    Returns:
        {
            "has_bgm": bool, "bgm_genre": str, "bgm_bpm": float,
            "bgm_key": str, "voice_gender": str,
            "voice_speed_chars_per_sec": float, "voice_pitch_mean_hz": float,
            "sfx_events": [{"time_sec": float, "type": str, "duration": float}],
            "bgm_path": str, "vocals_path": str,
        }
    """
    analyzer = AudioAnalyzer(demucs_model=demucs_model, device=device)
    return analyzer.analyze(str(video_path))


# ═══════════════════════════════════════════════════════════════
# Analyzer Class
# ═══════════════════════════════════════════════════════════════

class AudioAnalyzer:
    """Audio dimension analyzer."""

    def __init__(
        self,
        demucs_model: str = "htdemucs",
        device: str = "cpu",
    ):
        self.demucs_model = demucs_model
        self.device = device
        self._separator = None

    def analyze(self, video_path: str | Path) -> dict:
        """Run complete audio analysis on a video.

        Returns:
            {
                "has_bgm": bool,
                "bgm_genre": str,
                "bgm_bpm": float,
                "bgm_key": str,
                "voice_gender": str,
                "voice_speed_chars_per_sec": float,
                "voice_pitch_mean_hz": float,
                "sfx_events": [{"time_sec": float, "type": str, "duration": float}],
                "bgm_path": str,
                "vocals_path": str,
            }
        """
        logger.info(f"Audio analysis start: {Path(video_path).name}")

        # Step 1: Extract audio track
        audio_path = self._extract_audio(video_path)
        if audio_path is None:
            logger.warning("视频无音频轨道，跳过音频分析")
            return self._empty_result()

        # Step 2: Separate BGM and vocals (demucs)
        bgm_path, vocals_path = self._separate_sources(audio_path)

        # Step 3: BGM analysis
        bgm_info = self._analyze_bgm(bgm_path) if bgm_path else {}

        # Step 4: Voice analysis
        voice_info = self._analyze_voice(vocals_path) if vocals_path else {}

        # Step 5: SFX detection
        sfx_events = self._detect_sfx(audio_path)

        # Clean up temp audio if different from original
        if audio_path and audio_path != str(video_path):
            try:
                os.remove(audio_path)
            except Exception:
                pass

        result = {
            **bgm_info,
            **voice_info,
            "sfx_events": sfx_events,
            "bgm_path": bgm_path or "",
            "vocals_path": vocals_path or "",
        }
        logger.info("Audio analysis complete")
        return result

    # ── Audio Extraction ───────────────────────────────────────

    def _get_ffmpeg_exe(self) -> str:
        """Get FFmpeg executable path from config, or system PATH fallback."""
        try:
            from src.config import get_config
            cfg = get_config()
            ffmpeg_path = cfg.ffmpeg.get("executable", "ffmpeg")
            if Path(ffmpeg_path).exists():
                return ffmpeg_path
        except Exception:
            pass
        return "ffmpeg"

    def _extract_audio(self, video_path: str | Path) -> Optional[str]:
        """Extract audio track from video via FFmpeg (librosa fallback)."""
        try:
            tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False, dir=_temp_dir())
            tmp.close()

            ffmpeg_exe = self._get_ffmpeg_exe()
            cmd = [
                ffmpeg_exe, "-y", "-i", str(video_path),
                "-vn", "-acodec", "pcm_s16le",
                "-ar", "44100", "-ac", "2",
                tmp.name,
            ]
            subprocess.run(cmd, capture_output=True, check=True, timeout=120)
            return tmp.name

        except FileNotFoundError:
            logger.warning("FFmpeg not found, falling back to librosa")
            try:
                import librosa
                import soundfile as sf

                y, sr = librosa.load(str(video_path), sr=44100, mono=False)
                tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False, dir=_temp_dir())
                tmp.close()
                sf.write(tmp.name, y.T if y.ndim > 1 else y, sr)
                return tmp.name
            except Exception as e:
                logger.error(f"Audio extraction failed: {e}")
                return None
        except subprocess.CalledProcessError:
            logger.warning("视频无音频轨道，跳过音频分析")
            return None
        except Exception as e:
            logger.warning(f"音频提取失败: {e}")
            return None

    # ── Source Separation ──────────────────────────────────────

    def _separate_sources(self, audio_path: str) -> tuple[Optional[str], Optional[str]]:
        """Separate BGM and vocals using demucs (hpss fallback).

        Returns:
            (bgm_path, vocals_path) — either may be None on failure.
        """
        try:
            return self._demucs_separate(audio_path)
        except ImportError as e:
            import traceback
            logger.exception(f"Demucs ImportError: {repr(e)}")
            logger.error(traceback.format_exc())
        except Exception as e:
            import traceback
            logger.exception(f"Demucs Exception: {repr(e)}")
            logger.error(traceback.format_exc())

        return self._hpss_separate(audio_path)

    def _demucs_separate(self, audio_path: str) -> tuple[Optional[str], Optional[str]]:
        """Use demucs 4.x programmatic API for source separation."""
        logger.info("===== DEMUCS START =====")
        logger.info(f"audio_path={audio_path}")
        logger.info(f"model={self.demucs_model}")
        logger.info(f"device={self.device}")

        import torch
        logger.info("Imported torch")

        from demucs.separate import apply_model
        logger.info("Imported demucs modules")

        from demucs.pretrained import get_model

        out_dir = Path(tempfile.mkdtemp(prefix="demucs_", dir=_temp_dir()))
        base = Path(audio_path).stem

        logger.info("Loading model...")
        model = get_model(name=self.demucs_model)
        logger.info("Model loaded")
        model.to(self.device)

        logger.info("Loading wav via librosa...")
        import librosa as _librosa
        wav_np, sr = _librosa.load(audio_path, sr=model.samplerate, mono=False)
        if wav_np.ndim == 1:
            wav_np = wav_np[None, :]
        wav = torch.tensor(wav_np, dtype=torch.float32)
        wav = wav.unsqueeze(0)
        logger.info("Wav loaded")
        wav = wav.to(self.device)

        logger.info(f"wav.shape={tuple(wav.shape)}")
        logger.info("Applying model...")
        with torch.no_grad():
            sources = apply_model(
                model, wav,
                shifts=1, split=True,
                device=self.device, progress=False,
            )
        logger.info(f"sources.shape={tuple(sources.shape)}")
        logger.info(f"model.sources={model.sources}")

        sources = sources[0]

        stem_dict = {}
        for idx, source_name in enumerate(model.sources):
            stem_dict[source_name] = sources[idx]

        logger.info("Model applied")

        # stem_dict: {source_name: tensor}
        import soundfile as sf

        logger.info("Saving stems...")
        vocals_path: Optional[str] = None
        bgm_path: Optional[str] = None

        for source_name, source_tensor in stem_dict.items():
            audio_np = source_tensor.cpu().numpy().T  # (samples, channels)
            out_file = out_dir / f"{source_name}.wav"
            sf.write(str(out_file), audio_np, model.samplerate)

        # Check common source names: vocals / other / accompaniment
        vocals_candidates = ["vocals", "vocals.wav"]
        bgm_candidates = ["other", "no_vocals", "accompaniment"]
        for name in vocals_candidates:
            candidate = out_dir / name
            if candidate.exists():
                vocals_path = str(candidate)
                break
        for name in bgm_candidates:
            candidate = out_dir / name
            if candidate.exists():
                bgm_path = str(candidate)
                break

        # If no explicit bgm source, sum non-vocal sources
        if bgm_path is None and vocals_path is not None:
            bgm_tensor = None
            for source_name, source_tensor in stem_dict.items():
                if "vocal" not in source_name.lower():
                    if bgm_tensor is None:
                        bgm_tensor = source_tensor
                    else:
                        bgm_tensor = bgm_tensor + source_tensor
            if bgm_tensor is not None:
                bgm_out = out_dir / "accompaniment.wav"
                sf.write(str(bgm_out), bgm_tensor.cpu().numpy().T, model.samplerate)
                bgm_path = str(bgm_out)

        logger.info("===== DEMUCS END =====")
        return bgm_path, vocals_path

    def _hpss_separate(self, audio_path: str) -> tuple[Optional[str], Optional[str]]:
        """Simpler frequency-domain separation via HPSS (harmonic + percussive)."""
        try:
            import librosa
            import soundfile as sf

            y, sr = librosa.load(audio_path, sr=44100, mono=True)

            y_harmonic, y_percussive = librosa.effects.hpss(y, margin=3.0)

            tmp_bgm = tempfile.NamedTemporaryFile(suffix="_bgm.wav", delete=False, dir=_temp_dir())
            tmp_bgm.close()
            sf.write(tmp_bgm.name, y_percussive + y_harmonic * 0.3, sr)

            tmp_vocals = tempfile.NamedTemporaryFile(suffix="_vocals.wav", delete=False, dir=_temp_dir())
            tmp_vocals.close()
            sf.write(tmp_vocals.name, y_harmonic, sr)

            return tmp_bgm.name, tmp_vocals.name

        except Exception as e:
            logger.error(f"HPSS separation failed: {e}")
            return None, None

    # ── BGM Analysis ───────────────────────────────────────────

    def _analyze_bgm(self, bgm_path: str) -> dict:
        """Analyze BGM features: BPM, genre, key."""
        result = {
            "has_bgm": True,
            "bgm_genre": "unknown",
            "bgm_bpm": 0.0,
            "bgm_key": "unknown",
        }

        try:
            import librosa

            y, sr = librosa.load(bgm_path, sr=22050, duration=30.0)

            # --- BPM detection ---
            tempo, beats = librosa.beat.beat_track(y=y, sr=sr)
            result["bgm_bpm"] = round(float(tempo.item() if hasattr(tempo, 'item') else tempo), 1)

            # Beat positions for downstream use
            if len(beats) > 0:
                beat_times = librosa.frames_to_time(beats, sr=sr)
            else:
                beat_times = np.array([])

            # --- Genre classification (rule-based) ---
            spectral_centroid = np.mean(librosa.feature.spectral_centroid(y=y, sr=sr))
            spectral_rolloff = np.mean(librosa.feature.spectral_rolloff(y=y, sr=sr))
            zero_crossing = np.mean(librosa.feature.zero_crossing_rate(y))
            mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=13)
            mfcc_var = np.var(mfcc, axis=1)

            # Spectral flatness → "noisiness" (electronic vs acoustic)
            spectral_flatness = np.mean(librosa.feature.spectral_flatness(y=y))

            if result["bgm_bpm"] > 120 and spectral_flatness > 0.3:
                result["bgm_genre"] = "electronic_upbeat"
            elif result["bgm_bpm"] > 100 and spectral_centroid > 2000:
                result["bgm_genre"] = "pop"
            elif spectral_centroid < 1000 and result["bgm_bpm"] < 90:
                result["bgm_genre"] = "ambient_lofi"
            elif zero_crossing > 0.1 and spectral_flatness < 0.2:
                result["bgm_genre"] = "rock_energetic"
            elif spectral_flatness < 0.15:
                result["bgm_genre"] = "acoustic_calm"
            else:
                result["bgm_genre"] = "instrumental"

            # --- Key estimation via chroma ---
            try:
                chroma = librosa.feature.chroma_cqt(y=y, sr=sr, bins_per_octave=24)
            except Exception:
                chroma = librosa.feature.chroma_stft(y=y, sr=sr)
            chroma_mean = np.mean(chroma, axis=1)
            key_idx = int(np.argmax(chroma_mean))
            keys = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
            # Major/minor heuristic: compare relative third interval energy
            mode_idx = 0 if np.mean(chroma_mean[[4, 5, 6, 7]]) > np.mean(chroma_mean[[0, 1, 2]]) else 1
            modes = ["major", "minor"]
            result["bgm_key"] = f"{keys[key_idx % 12]}_{modes[mode_idx]}"

        except Exception as e:
            logger.debug(f"BGM analysis partial failure: {e}")

        return result

    # ── Voice Analysis ─────────────────────────────────────────

    def _analyze_voice(self, vocals_path: str) -> dict:
        """Analyze voice features: gender, speed, pitch."""
        result = {
            "voice_gender": "none",
            "voice_speed_chars_per_sec": 0.0,
            "voice_pitch_mean_hz": 0.0,
        }

        try:
            import librosa

            y, sr = librosa.load(vocals_path, sr=22050, duration=30.0)

            # Check if voice is present (energy threshold)
            rms = librosa.feature.rms(y=y)
            if np.mean(rms) < 0.01:
                result["voice_gender"] = "none"
                return result

            # --- Pitch estimation (pYIN) ---
            f0, voiced_flag, _ = librosa.pyin(
                y, fmin=80, fmax=600, sr=sr,
                frame_length=2048,
            )
            voiced_f0 = f0[voiced_flag] if voiced_flag is not None else np.array([])

            if len(voiced_f0) > 0:
                mean_pitch = float(np.mean(voiced_f0))
                result["voice_pitch_mean_hz"] = round(mean_pitch, 1)

                if mean_pitch < 165:
                    result["voice_gender"] = "male"
                elif mean_pitch > 180:
                    result["voice_gender"] = "female"
                else:
                    result["voice_gender"] = "unclear"
            else:
                result["voice_gender"] = "none"

            # --- Speech rate (onset-based approximation) ---
            onset_env = librosa.onset.onset_strength(y=y, sr=sr)
            onset_frames = librosa.onset.onset_detect(onset_envelope=onset_env, sr=sr)
            if len(onset_frames) > 0:
                duration = min(len(y) / sr, 30.0)
                onsets_per_sec = len(onset_frames) / max(duration, 0.1)
                # Rough heuristic: each onset ~2.5 Chinese characters
                result["voice_speed_chars_per_sec"] = round(onsets_per_sec * 2.5, 1)

        except Exception as e:
            logger.debug(f"Voice analysis partial failure: {e}")

        return result

    # ── SFX Detection ──────────────────────────────────────────

    def _detect_sfx(self, audio_path: str) -> list[dict]:
        """Detect sound effect events via short-time energy spikes."""
        events: list[dict] = []

        try:
            import librosa

            y, sr = librosa.load(audio_path, sr=22050)

            hop_length = 512
            rms = librosa.feature.rms(y=y, hop_length=hop_length)[0]
            times = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=hop_length)

            # Energy change rate
            rms_diff = np.diff(rms, prepend=rms[0])
            threshold = float(np.mean(rms_diff) + 2.0 * np.std(rms_diff))

            # Find energy spike positions
            peaks = np.where(rms_diff > threshold)[0]

            for i, peak in enumerate(peaks):
                # Merge adjacent detections (within 5 frames ≈ 0.12s)
                if i > 0 and peak - peaks[i - 1] < 5:
                    continue

                time_sec = float(times[min(peak, len(times) - 1)])
                peak_rms = float(rms[min(peak, len(rms) - 1)])

                if peak_rms > 0.3:
                    sfx_type = "whoosh"
                elif peak_rms > 0.15:
                    sfx_type = "ding"
                else:
                    sfx_type = "click"

                events.append({
                    "time_sec": round(time_sec, 2),
                    "type": sfx_type,
                    "duration": 0.3,
                })

        except Exception as e:
            logger.debug(f"SFX detection failed: {e}")

        return events[:20]

    # ── Helpers ────────────────────────────────────────────────

    @staticmethod
    def _empty_result() -> dict:
        return {
            "has_bgm": False,
            "bgm_genre": "unknown",
            "bgm_bpm": 0.0,
            "bgm_key": "unknown",
            "voice_gender": "none",
            "voice_speed_chars_per_sec": 0.0,
            "voice_pitch_mean_hz": 0.0,
            "sfx_events": [],
            "bgm_path": "",
            "vocals_path": "",
        }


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

    parser = argparse.ArgumentParser(description="Video audio analysis")
    parser.add_argument("--input", "-i", required=True,
                        help="Input video path")
    parser.add_argument("--output", "-o", default=None,
                        help="Output JSON file path (optional)")
    parser.add_argument("--demucs-model", default="htdemucs",
                        help="demucs model name (default: htdemucs)")
    parser.add_argument("--device", "-d", default="cpu",
                        help="Computation device (default: cpu)")
    parser.add_argument("--skip-demucs", action="store_true",
                        help="Skip demucs separation, use HPSS fallback")
    args = parser.parse_args()

    analyzer = AudioAnalyzer(demucs_model=args.demucs_model, device=args.device)

    if args.skip_demucs:
        analyzer._demucs_separate = analyzer._hpss_separate  # force hpss fallback

    result = analyzer.analyze(args.input)

    print(json.dumps(result, ensure_ascii=False, indent=2))

    if args.output:
        Path(args.output).write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"\nSaved to: {args.output}")
